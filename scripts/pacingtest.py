#!/usr/bin/env python3
"""
Runs the frame pacing code of a patched libsekiro.so on an emulated ARM64 CPU (unicorn),
with the Android and Vulkan calls replaced by stand-ins, and checks what it does.

    python3 pacingtest.py <patched libsekiro.so>

The screen is modelled as 120 Hz. Present times follow the "frame ms" line of a log taken on a
Galaxy S25 Ultra, so the last table compares what the screen would show with and without
pacing. It is a model: only the "pacing:" line in a real log shows what a phone does.
"""

import random
import re
import struct
import sys

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, Uc
from unicorn.arm64_const import (UC_CPU_ARM64_MAX, UC_ARM64_REG_D0, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
                                 UC_ARM64_REG_SP, UC_ARM64_REG_X0)

import pacing

RET = struct.pack('<I', 0xd65f03c0)
STUBS, STACK, HEAP, DONE = 0x20000000, 0x21000000, 0x22000000, 0x23000000
AUTO = 1 << 63
MS = 1_000_000
VSYNC = 1e9 / 120


class Phone:
    def __init__(self, path):
        with open(path, 'rb') as f:
            data = f.read()
        self.code, self.symbols = pacing.build()
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)        # the game uses LDAPR (ARMv8.3)
        table, = struct.unpack_from('<Q', data, 32)
        segments = []
        for i in range(struct.unpack_from('<H', data, 56)[0]):
            kind, _, off, start, _, filesz, memsz = struct.unpack_from('<IIQQQQQ', data, table + 56 * i)
            if kind == 1:
                segments.append((off, start, filesz, memsz))
        self.mapped = set()
        # the pages the tests touch: hooks and their surroundings, PLT, GOT, variables
        for address, size in ((0xa536000, 0x2000), (0x11aa0000, 0x1000), (0x11aae000, 0x1000),
                              (0x11ad9000, 0x1000), (0x11b0a000, 0x6000), (0x11b3e000, 0x2000),
                              (0x12218000, 0x1000), (0x1221f000, 0x1000), (0x12347000, 0x2000),
                              (0x1234d000, 0x1000), (0x12361000, 0x1000), (0x13e4000, 0x1000)):
            self.map(address, size)
            for off, start, filesz, _ in segments:
                lo, hi = max(address, start), min(address + size, start + filesz)
                if lo < hi:
                    uc.mem_write(lo, data[off + lo - start:off + hi - start])
        for base in (STUBS, STACK, HEAP, DONE):
            self.map(base, 0x20000)
        self.data, self.segments = data, segments
        self.now = 1000 * MS
        self.logs, self.presents, self.shown, self.hint, self.devices = [], [], [], [], []
        self.delays = []
        self.create_results = []
        self.heap = HEAP
        self.stubs = {}
        self.stub(0x11b3e310, self.clock_gettime)
        self.stub(0x11b3e430, self.dlsym)
        self.stub(0x11ad933c, self.sn_log)
        self.stub(0x11b3e1e0, self.memcpy)
        self.present_call = self.stub(STUBS, self.queue_present)
        self.create_call = self.stub(STUBS + 16, self.create_device)
        self.gdpa = self.stub(STUBS + 32, self.get_proc_address)
        self.past = self.stub(STUBS + 48, self.past_timing)
        self.update = self.stub(STUBS + 64, self.update_hint)
        self.set_threads_call = self.stub(STUBS + 80, self.set_threads)
        self.heat_call = self.stub(STUBS + 96, lambda *_: 2)
        self.acquire_call = self.stub(STUBS + 112, lambda *_: 0x7e47)
        for address, function in ((0x11b3e3d0, self.open), (0x11b3e960, self.read),
                                  (0x11b3e980, lambda *_: 0), (0x11b3ee80, self.snprintf),
                                  (0x11b3e2a0, self.strtoull), (0x11b3eff0, self.strncmp),
                                  (0x11b3e240, lambda *_: 1000), (0x11b3e420, self.dlopen)):
            self.stub(address, function)
        self.files, self.open_files, self.hint_threads = {}, [], []
        uc.mem_write(DONE, RET)
        uc.mem_write(0x12348ae8, struct.pack('<Q', self.gdpa))
        uc.mem_write(0x123476d0, struct.pack('<Q', 0x5e55))
        self.gpu_ms = lambda: 24.5
        self.last_screen = 0
        self.pending = []

    def map(self, address, size):
        for page in range(address & ~0xfff, address + size, 0x1000):
            if page not in self.mapped:
                self.uc.mem_map(page, 0x1000)
                self.mapped.add(page)

    def stub(self, address, function):
        self.uc.mem_write(address, RET)

        def run(uc, at, size, user):
            result = function(*[uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(5)])
            uc.reg_write(UC_ARM64_REG_X0, (result or 0) & (1 << 64) - 1)

        self.uc.hook_add(UC_HOOK_CODE, run, begin=address, end=address)
        return address

    # memory helpers
    def alloc(self, data):
        at = self.heap
        self.uc.mem_write(at, data)
        self.heap += (len(data) + 15) & ~15
        return at

    def string(self, at):
        return bytes(self.uc.mem_read(at, 200)).split(b'\0')[0].decode()

    def u32(self, at):
        return struct.unpack('<I', self.uc.mem_read(at, 4))[0]

    def u64(self, at):
        return struct.unpack('<Q', self.uc.mem_read(at, 8))[0]

    def f32(self, at):
        return struct.unpack('<f', self.uc.mem_read(at, 4))[0]

    def call(self, address, *args, until=DONE):
        uc = self.uc
        for i, value in enumerate(args):
            if value is not None:
                uc.reg_write(UC_ARM64_REG_X0 + i, value)
        uc.reg_write(UC_ARM64_REG_SP, STACK + 0x10000)
        uc.reg_write(UC_ARM64_REG_LR, DONE)
        uc.emu_start(address, until, count=200000)
        assert uc.reg_read(UC_ARM64_REG_PC) == until, hex(uc.reg_read(UC_ARM64_REG_PC))
        return uc.reg_read(UC_ARM64_REG_X0)

    # stand-ins
    def clock_gettime(self, clock, out, *_):
        assert clock == 1
        self.uc.mem_write(out, struct.pack('<qq', self.now // 10**9, self.now % 10**9))

    def memcpy(self, to, frm, size, *_):
        self.uc.mem_write(to, bytes(self.uc.mem_read(frm, size)))
        return to

    def format(self, text, first_register):
        uc = self.uc
        integers = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(first_register, 8)]
        floats = [struct.unpack('<d', struct.pack('<Q', uc.reg_read(UC_ARM64_REG_D0 + i)))[0]
                  for i in range(8)]
        stack = uc.reg_read(UC_ARM64_REG_SP)

        def take(queue):
            nonlocal stack
            if queue:
                return queue.pop(0)
            stack += 8
            return None

        def one(match):
            kind = match.group(2)
            if kind == 'f':
                value = take(floats)
                if value is None:
                    value = struct.unpack('<d', self.uc.mem_read(stack - 8, 8))[0]
                return f'%{match.group(1)}f' % value
            value = take(integers)
            if value is None:
                value = self.u64(stack - 8)
            if kind == 's':
                return self.string(value)
            value &= 0xffffffff
            if kind == 'd' and value >= 1 << 31:
                value -= 1 << 32
            return str(value)

        return re.sub(r'%([0-9.]*)([sudf])', one, text)

    def sn_log(self, fmt, *args):
        self.logs.append(self.format(self.string(fmt), 1))

    def snprintf(self, out, size, fmt, *_):
        text = self.format(self.string(fmt), 3).encode()[:size - 1]
        self.uc.mem_write(out, text + b'\0')
        return len(text)

    def open(self, path, flags, *_):
        content = self.files.get(self.string(path))
        if content is None:
            return -1
        self.open_files.append(content() if callable(content) else content)
        return len(self.open_files) - 1

    def read(self, fd, out, size, *_):
        data = self.open_files[fd][:size]
        self.uc.mem_write(out, data)
        return len(data)

    def strtoull(self, text, end, base, *_):
        match = re.match(rb'\s*(\d*)', bytes(self.uc.mem_read(text, 63)))
        self.uc.mem_write(end, struct.pack('<Q', text + match.end()))
        return int(match.group(1) or 0)

    def strncmp(self, a, b, size, *_):
        left, right = (self.string(x)[:size] for x in (a, b))
        return (left > right) - (left < right)

    def dlopen(self, name, flags, *_):
        assert self.string(name) == 'libandroid.so'
        return 0x77

    def set_threads(self, session, ids, count, *_):
        assert session == 0x5e55
        self.hint_threads.append([self.u32(ids + 4 * i) for i in range(count)])
        return 0

    def dlsym(self, handle, name, *_):
        name = self.string(name)
        if handle == 0:
            assert name == 'APerformanceHint_updateTargetWorkDuration'
            return self.update
        assert handle == 0x77
        return {'APerformanceHint_setThreads': self.set_threads_call,
                'AThermal_getCurrentThermalStatus': self.heat_call,
                'AThermal_acquireManager': self.acquire_call}[name]

    def update_hint(self, session, ns, *_):
        self.hint.append((session, ns))

    def create_device(self, physical, info, allocator, out, *_):
        count = self.u32(info + 48)
        names = [self.string(self.u64(self.u64(info + 56) + 8 * i)) for i in range(count)]
        self.devices.append((physical, names))
        result = self.create_results.pop(0) if self.create_results else 0
        if result == 0:
            self.uc.mem_write(out, struct.pack('<Q', 0xdec0))
        return result

    def get_proc_address(self, device, name, *_):
        assert device == 0xdec0 and self.string(name) == 'vkGetPastPresentationTimingGOOGLE'
        return self.past

    def queue_present(self, queue, info, *_):
        times = self.u64(info + 8)
        assert self.u32(times) == 1000092000 and self.u32(times + 16) == 1
        entry = self.u64(times + 24)
        present_id, desired = self.u32(entry), self.u64(entry + 8)
        self.presents.append((self.now, desired))
        # the screen: the first refresh after the GPU is done and the asked time has come
        ready = self.now + self.gpu_ms() * MS
        if desired != AUTO:
            ready = max(ready, desired)
        screen = max(-(-ready // VSYNC) * VSYNC, self.last_screen + VSYNC)
        self.last_screen = screen
        self.shown.append(screen)
        self.delays.append((screen - self.now) / MS)
        self.pending.append((present_id, desired, int(screen)))
        return 0

    def past_timing(self, device, swapchain, count_at, out, *_):
        assert device == 0xdec0 and swapchain == 0x5c
        ready = [p for p in self.pending if p[2] <= self.now][:self.u32(count_at)]
        del self.pending[:len(ready)]
        for i, (present_id, desired, actual) in enumerate(ready):
            self.uc.mem_write(out + 40 * i, struct.pack('<I4xQQQQ', present_id, desired, actual, 0, 0))
        self.uc.mem_write(count_at, struct.pack('<I', len(ready)))
        return 0

    # the calls the game makes
    def set_target(self, fps):
        self.uc.mem_write(0x1234d6f0, struct.pack('<f', 1 / fps))
        self.uc.mem_write(0x1234d6f8, b'\x01')

    def present(self):
        chain, mark = 0xabc0, self.heap
        swapchains = self.alloc(struct.pack('<Q', 0x5c))
        info = self.alloc(struct.pack('<i4xQI4xQI4xQQQ', 1000001001, chain, 1, 0, 1, swapchains, 0, 0))
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_X0 + 8, self.present_call)
        assert self.call(self.symbols['present_entry'], 0x9e, info) == 0
        assert self.u64(info + 8) == chain, 'pNext not restored'
        self.heap = mark

    def run(self, intervals):
        for ms in intervals:
            self.now += int(ms * MS)
            self.present()


def log_like_intervals(count, seed=1):
    """Present intervals in ms, distributed like the 23:42:15 report of a v0.35 log."""
    bins = ((22, 27, 27), (27, 31, 50), (31, 36, 406), (36, 45, 111), (45, 60, 4), (70, 90, 2))
    rng = random.Random(seed)
    pool = []
    for low, high, weight in bins:
        for _ in range(weight):
            # most of the 31-36 ms bin sits at the limiter's 33.3 ms
            pool.append(rng.gauss(33.4, 0.9) if low == 31 else rng.uniform(low, high))
    return [rng.choice(pool) for _ in range(count)]


def table(times):
    steps = [(b - a) / MS for a, b in zip(times, times[1:])]
    share = lambda low, high: 100 * sum(low <= s < high for s in steps) / len(steps)
    return (f'<29 ms {share(0, 29):5.1f}%   33 ms {share(29, 37):5.1f}%   42 ms {share(37, 46):5.1f}%'
            f'   >46 ms {share(46, 1e9):5.1f}%')


def threads_test(path):
    phone = Phone(path)
    at = 0x11af1680                             # the game naming a thread: now thread_named
    offset = phone.symbols['thread_named'] - at
    assert phone.data.find(struct.pack('<I', 0x94000000 | (offset >> 2) & 0x3ffffff)) >= 0
    fmt = 0x13e4651
    off = next(o for o, start, size, _ in phone.segments if start <= fmt < start + size)
    phone.uc.mem_write(fmt, phone.data[fmt + off:fmt + off + 40].split(b'\0')[0] + b'\0')
    names = {1001: 'GXRenderThread', 1002: 'GXWorker:1', 1003: 'GXWorker:2',
             1004: 'FD4JobWorker:0', 1005: 'FD4JobWorker:1', 1006: 'EzWorkPool_TypeA0',
             1007: 'Core.Res.FileLoader'}
    for tid, name in names.items():
        phone.call(phone.symbols['thread_named'], fmt, tid, phone.alloc(name.encode() + b'\0'))
    assert phone.logs[-1] == 'thread 1007 named "Core.Res.FileLoader"'

    clock = [0]
    busy = {1000: 25.0, 1001: 8.0, 1002: 6.0, 1003: 4.0, 1004: 10.0, 1005: 9.0}
    def schedstat(tid):
        return lambda: b'%d %d 7\n' % (clock[0] * busy[tid] * MS, clock[0] * 1.5 * MS)
    for tid in busy:
        phone.files[f'/proc/self/task/{tid}/comm'] = b'x\n'
        phone.files[f'/proc/self/task/{tid}/schedstat'] = schedstat(tid)
    for core in range(8):
        phone.files[f'/sys/devices/system/cpu/cpu{core}/cpufreq/scaling_cur_freq'] = (
            b'%d\n' % (4473600 if core > 5 else 2000000 + core * 1000))
    phone.set_target(60)

    def frames(count):
        for _ in range(count):
            clock[0] += 1
            phone.now += int(33.3 * MS)
            phone.present()

    frames(64)
    assert phone.hint_threads == [[1000, 1001, 1002, 1003, 1004, 1005]], phone.hint_threads
    assert phone.logs[-1] == 'adpf: 6 frame threads in the hint (result 0)'
    frames(1200 - 64)
    assert len(phone.hint_threads) == 1, 'the hint is only changed when threads change'
    lines = [line for line in phone.logs if line.startswith(('threads ms', 'cores'))]
    print('\n'.join(lines[-2:]))
    assert lines[-2] == ('threads ms/frame ran+waited: main 25.0+1.5, render 8.0+1.5, '
                         '2 draw 10.0+3.0 (max 6.0), 2 job 19.0+3.0 (max 10.0)'), lines[-2]
    assert lines[-1] == ('cores MHz 2000 2001 2002 2003 2004 2005 4473 4473, heat level 2'), lines[-1]

    # a thread ends and another is named: the hint and the times follow
    del phone.files['/proc/self/task/1003/comm'], phone.files['/proc/self/task/1003/schedstat']
    busy[1008] = 3.0
    phone.files['/proc/self/task/1008/comm'] = b'x\n'
    phone.files['/proc/self/task/1008/schedstat'] = schedstat(1008)
    phone.call(phone.symbols['thread_named'], fmt, 1008, phone.alloc(b'FD4JobWorker:2\0'))
    frames(64)
    assert phone.hint_threads[-1] == [1000, 1001, 1002, 1004, 1005, 1008], phone.hint_threads[-1]
    frames(600)
    line = [line for line in phone.logs if line.startswith('threads ms')][-1]
    assert '1 draw 6.0+1.5' in line and '3 job' in line, line
    # more threads than slots are left out, not written past the end
    for tid in range(2000, 2040):
        phone.call(phone.symbols['thread_named'], fmt, tid, phone.alloc(b'GXWorker:9\0'))
    frames(600)
    assert len(phone.hint_threads[-1]) <= 24
    # if Android does not let the times be read, the hint still keeps every live thread
    for path in [p for p in phone.files if p.endswith('schedstat')]:
        del phone.files[path]
    phone.call(phone.symbols['thread_named'], fmt, 1009, phone.alloc(b'FD4JobWorker:3\0'))
    frames(64)
    assert phone.hint_threads[-1][0] == 1000 and 1001 in phone.hint_threads[-1]
    print('frame threads: hint covers them, times and clocks logged, ended threads dropped')


def main(path):
    phone = Phone(path)

    # device creation: the extension is added; a refusal falls back to the engine's own list
    names = [phone.alloc(n + b'\0') for n in (b'VK_KHR_swapchain', b'VK_KHR_other')]
    array = phone.alloc(struct.pack('<QQ', *names))
    info = phone.alloc(struct.pack('<i4xQII QI4xQI4xQQ'.replace(' ', ''), 3, 0, 0, 1, 0, 0, 0, 2, array, 0))
    out = phone.alloc(bytes(8))
    for results, expected in (([-7, 0], 2), ([0], 1)):
        phone.create_results, phone.devices = list(results), []
        phone.uc.reg_write(UC_ARM64_REG_X0 + 8, phone.create_call)
        assert phone.call(phone.symbols['create_device_entry'], 0xf5, info, 0, out) == 0
        assert len(phone.devices) == expected
        assert phone.devices[0][1] == ['VK_KHR_swapchain', 'VK_KHR_other', 'VK_GOOGLE_display_timing']
        if expected == 2:
            assert phone.devices[1][1] == ['VK_KHR_swapchain', 'VK_KHR_other']
    assert 'pacing: display timing on' in phone.logs
    print('device creation: extension added, refusal handled')
    phone.heap = HEAP

    # pacing at a 30 FPS limit with regular and then late frames
    phone.set_target(30)
    phone.run([33.3] * 40)
    slots = [d for _, d in phone.presents[-20:]]
    assert all(abs((b - a) - 1e9 / 30) < 100 for a, b in zip(slots, slots[1:])), 'uneven slots'
    now, at = phone.presents[-1]
    assert 28 * MS <= at - now <= 46 * MS, (at - now) / MS
    print(f'steady 30 FPS: slots {(slots[-1] - slots[-2]) / MS:.3f} ms apart, '
          f'{(at - now) / MS:.1f} ms after the present call')
    phone.run([80])                                     # one stutter
    now, at = phone.presents[-1]
    assert at >= now + 28 * MS
    phone.run([600])                                    # a pause (app in the background)
    assert phone.presents[-1][1] != AUTO
    phone.gpu_ms = lambda: 45
    phone.run([45] * 60)                                # too slow for the limit: hold nothing
    assert phone.presents[-1][1] == AUTO
    phone.run([33.3] * 60)
    assert phone.presents[-1][1] != AUTO
    phone.gpu_ms = lambda: 24.5
    print('stutter, pause and a too slow stretch: recovered')

    # a new limit from the menu applies at once, through the game's own limiter hook
    obj = phone.alloc(bytes(0x20))
    phone.uc.mem_write(obj + 0x18, struct.pack('<f', 1 / 60))
    context = phone.alloc(bytes(0x20))
    phone.uc.mem_write(context + 0x18, struct.pack('<Q', obj))

    def limiter():
        phone.call(0xa536f8c, context)
        return round(1 / phone.f32(obj + 0x18), 3)

    assert limiter() == 30
    fmt = phone.alloc(b'touch: frame-rate limit %d (from the next start)\0')
    for cap in (60, 120, 45, 30):
        phone.call(phone.symbols['cap_changed'], fmt, cap)
        assert limiter() == cap, (limiter(), cap)
        assert phone.u32(0x1221f3e4) == cap
        phone.present()
        assert phone.hint[-1] == (0x5e55, 850_000_000 // cap)
        assert phone.logs[-1] == f'touch: frame-rate limit {cap} (applied now)'
    phone.call(phone.symbols['cap_changed'], fmt, 45)      # two changes between two frames
    phone.call(phone.symbols['cap_changed'], fmt, 90)
    assert limiter() == 90
    phone.uc.mem_write(obj + 0x18, struct.pack('<f', 1 / 20))  # a step of the game's own stays
    assert limiter() == 20
    phone.uc.reg_write(UC_ARM64_REG_X0 + 1, 60)
    phone.call(phone.symbols['menu_tail_entry'], fmt, 60, until=0x11b0a740)
    assert phone.logs[-1] == 'touch: frame-rate limit 60 (applied now)'
    print('frame-rate limit: 30 > 60 > 120 > 45 > 30 applied without a restart')

    threads_test(path)

    # what a 120 Hz screen would show, with and without pacing
    for gpu_spread in (1.5, 4.0):
        intervals = log_like_intervals(3000)
        results = {}
        for paced in (False, True):
            phone = Phone(path)
            phone.set_target(30)
            phone.uc.mem_write(phone.symbols['past_timing'], struct.pack('<Q', phone.past))
            phone.uc.mem_write(phone.symbols['device'], struct.pack('<Q', 0xdec0))
            rng = random.Random(2)
            phone.gpu_ms = lambda: rng.gauss(24.6, gpu_spread)
            if not paced:                               # without a limit set, nothing is held
                phone.uc.mem_write(0x1234d6f0, bytes(4))
            phone.run(intervals)
            delay = sum(phone.delays[100:]) / len(phone.delays[100:])
            results[paced] = table(phone.shown[100:]) + f'   present to screen {delay:.0f} ms'
        print(f'screen, GPU 24.6 +-{gpu_spread} ms, present calls like the log:')
        print(f'  as before  {results[False]}')
        print(f'  paced      {results[True]}')
        print('  ' + [line for line in phone.logs if line.startswith('pacing: on screen')][-1])


if __name__ == '__main__':
    main(sys.argv[1])
