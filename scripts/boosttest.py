#!/usr/bin/env python3
"""
Checks native/boost.c and the call cache entries of a patched libsekiro.so on an emulated ARM64
processor, with stand-ins for Android's functions.

    python3 boosttest.py <patched libsekiro.so>
"""

import struct
import sys

from unicorn import (UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_MEM_FETCH_UNMAPPED,
                     UC_HOOK_MEM_READ_UNMAPPED, UC_HOOK_MEM_WRITE_UNMAPPED, UC_MODE_ARM, Uc)
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0,
                                 UC_CPU_ARM64_MAX)

import pacing
import relax

RET = struct.pack('<I', 0xd65f03c0)
BASE = 0x7000000000 + 0x11c000          # not a multiple of 2 MB, as on a phone
ROOM, STACK, DONE = 0x7100000000, 0x7200000000, 0x7300000000
HUGE = 0x200000
FAILED = (1 << 64) - 1


class Phone:
    def __init__(self, data, capacities, refuse=()):
        self.data, self.capacities, self.refuse = data, capacities, refuse
        self.symbols = pacing.build()[1]
        self.pages, self.calls, self.logs, self.next = set(), [], [], ROOM
        self.files = []
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
        uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED
                    | UC_HOOK_MEM_FETCH_UNMAPPED, self.missing)
        for address, function in ((0x11b3e5d0, self.mmap), (0x11b3e5e0, self.munmap),
                                  (0x11b3e600, self.mprotect), (0x11b3e9e0, self.madvise),
                                  (0x11b3ea50, self.syscall), (0x11b3e1e0, self.memcpy),
                                  (0x11b3e3d0, self.open), (0x11b3e960, self.read),
                                  (0x11b3e980, lambda *_: 0), (0x11b3e240, lambda *_: 4321),
                                  (0x11b3ee80, self.snprintf), (0x11ad933c, self.log),
                                  (0x11adf51c, self.place)):
            self.stub(address, function)
        uc.mem_map(DONE, 0x1000)
        uc.mem_write(DONE, RET)

    def missing(self, uc, access, address, size, value, user):
        for page in {address & ~0xfff, (address + max(size, 1) - 1) & ~0xfff}:
            if page not in self.pages:
                self.pages.add(page)
                uc.mem_map(page, 0x1000)
                inside = page - BASE
                if 0 <= inside < 0x11b3f000:
                    uc.mem_write(page, bytes(self.data[inside:inside + 0x1000]))
        return True

    def stub(self, address, function):
        self.missing(self.uc, 0, BASE + address, 4, 0, None)
        self.uc.mem_write(BASE + address, RET)

        def call(uc, at, size, user):
            uc.reg_write(UC_ARM64_REG_X0, (function(*(uc.reg_read(UC_ARM64_REG_X0 + i)
                                                      for i in range(6))) or 0) & FAILED)
        self.uc.hook_add(UC_HOOK_CODE, call, begin=BASE + address, end=BASE + address)

    def text(self, address):
        out = b''
        while True:
            c = bytes(self.uc.mem_read(address + len(out), 1))
            if c == b'\0':
                return out.decode()
            out += c

    def mmap(self, at, size, protection, flags, file, offset):
        self.calls.append(('mmap', size, protection, flags))
        if 'mmap' in self.refuse:
            return FAILED
        start, self.next = self.next + 0x5000, self.next + size + 0x10000
        return start

    def munmap(self, at, size, *_):
        self.calls.append(('munmap', at, size))

    def mprotect(self, at, size, protection, *_):
        self.calls.append(('mprotect', at, size, protection))
        return -1 if 'mprotect' in self.refuse else 0

    def madvise(self, at, size, advice, *_):
        self.calls.append(('madvise', at, size, advice))

    def syscall(self, number, *arguments):
        self.calls.append(('syscall', number, *arguments))
        return FAILED if 'mremap' in self.refuse else arguments[4]

    def memcpy(self, to, source, size, *_):
        self.calls.append(('memcpy', to, source, size))
        return to

    def snprintf(self, to, size, form, core, *_):
        text = self.text(form).replace('%d', str(core & 0xffffffff)).encode() + b'\0'
        assert len(text) <= size
        self.uc.mem_write(to, text)

    def open(self, path, *_):
        text = self.text(path)
        core = int(text.split('cpu/cpu')[1].split('/')[0])
        assert text == f'/sys/devices/system/cpu/cpu{core}/cpu_capacity', text
        if core >= len(self.capacities):
            return -1
        self.files.append(b'%d\n' % self.capacities[core])
        return len(self.files) - 1 + 50

    def read(self, file, to, size, *_):
        content = self.files[file - 50]
        assert size >= len(content)
        self.uc.mem_write(to, content)
        return len(content)

    def log(self, form, *arguments):
        text = self.text(form)
        for value in arguments:
            kind = text.find('%')
            if kind < 0:
                break
            shown = self.text(value) if text[kind + 1] == 's' else str(value & 0xffffffff)
            text = text[:kind] + shown + text[kind + 2:]
        self.logs.append(text)

    def place(self, *_):
        """What sn_place_main_thread leaves behind: all cores but the first two of the fastest."""
        top = [i for i, c in enumerate(self.capacities) if c == max(self.capacities)][:2]
        self.main_cores = sum(1 << i for i in top)
        others = sum(1 << i for i in range(len(self.capacities))) & ~self.main_cores
        self.write(0x1235d838, struct.pack('<Q', others))
        self.write(0x1235d938, b'\1')

    def write(self, address, data):
        self.missing(self.uc, 0, BASE + address, len(data), 0, None)
        self.uc.mem_write(BASE + address, data)

    def number(self, address, size=8):
        return int.from_bytes(self.uc.mem_read(address, size), 'little')

    def run(self, address, *arguments):
        self.missing(self.uc, 0, STACK, 1, 0, None)
        self.uc.reg_write(UC_ARM64_REG_SP, STACK)
        self.uc.reg_write(UC_ARM64_REG_LR, DONE)
        for i, value in enumerate(arguments):
            self.uc.reg_write(UC_ARM64_REG_X0 + i, value & FAILED)
        self.uc.emu_start(BASE + address, DONE, count=20_000_000)
        assert self.uc.reg_read(UC_ARM64_REG_PC) == DONE
        return self.uc.reg_read(UC_ARM64_REG_X0)


def check(name, true):
    print(('ok    ' if true else 'FAILED'), name)
    if not true:
        check.failed = True


check.failed = False


def start(data):
    snapdragon_7s, snapdragon_8 = [325] * 4 + [1024] * 4, [870] * 6 + [1024] * 2
    hot = [BASE + a for a in relax.HOT]
    first, last = hot[0] & -HUGE, (hot[1] + HUGE - 1) & -HUGE
    for name, cores, others in (('Snapdragon 7s Gen 2', snapdragon_7s, 0b11101111),
                                ('Snapdragon 8 Elite', snapdragon_8, 0b00111111)):
        phone = Phone(data, cores)
        phone.run(phone.symbols['place_main_thread'])
        check(f'{name}: cores of the other threads {others:#b}',
              phone.number(BASE + 0x1235d838) == others)
        check(f'{name}: main thread noted', phone.number(BASE + phone.symbols['main_thread'], 4) == 4321)
        calls = {c[0]: c for c in phone.calls}
        size = last - first
        copy = calls['memcpy'][1]
        check('busy code goes whole to 2 MB pages', calls['memcpy'][2:] == (first, size)
              and copy % HUGE == 0 and first <= hot[0] and last >= hot[1] and size <= 14 << 20)
        check('large pages asked for the copy', calls['madvise'][1:] == (copy, size, 14))
        check('copy made executable and read only', calls['mprotect'][1:] == (copy, size, 5))
        check('copy put in place of the code', calls['syscall'][1:] == (216, copy, size, size, 3, first))
        room = next(c for c in phone.calls if c[0] == 'mmap')
        freed = [c for c in phone.calls if c[0] == 'munmap']
        check('rest of the memory given back', sum(c[2] for c in freed) == room[1] - size
              and all(c[1] + c[2] <= copy or c[1] >= copy + size for c in freed))
        print('      ' + ' | '.join(phone.logs))
    for refused in ('mmap', 'mprotect', 'mremap'):
        phone = Phone(data, snapdragon_7s, (refused,))
        phone.run(phone.symbols['place_main_thread'])
        maps = sum(c[1] for c in phone.calls if c[0] == 'mmap' and refused != 'mmap')
        check(f'{refused} refused: the original code stays, nothing leaks',
              sum(c[2] for c in phone.calls if c[0] == 'munmap') == maps
              and (refused != 'mprotect' or not any(c[0] == 'syscall' for c in phone.calls)))


def tables(data):
    phone = Phone(data, [1])
    at = phone.run(phone.symbols['big_table'], 0, 1 << 24, 3, 0x22, -1, 0)
    check('call table on 2 MB pages', at % HUGE == 0 and phone.calls[-1] == ('madvise', at, 1 << 24, 14))
    check('and no more memory than before', sum(c[2] for c in phone.calls if c[0] == 'munmap')
          == phone.calls[0][1] - (1 << 24))


def slot(target):
    return (target * 0x9e3779b97f4a7c15 & FAILED) >> 44


def calls(data):
    """Calls through sn_icall_nat_miss and sn_icall_miss with known targets in the tables."""
    table, cache, cpu, reached = ROOM, ROOM + (1 << 25), ROOM + (1 << 26), []
    for name, function, pointer, tag in (('native form', 0x9e32470, 0x1234d620, 0),
                                         ('state form, from native code', 0x9e32470, 0x1234d5f8, 1),
                                         ('state form', 0x9ee2da0, 0x1234d5f8, 1)):
        phone = Phone(data, [1])
        phone.write(pointer, struct.pack('<Q', table))
        phone.write(0x1234d628, b'\0')
        phone.write(0x122187f0, struct.pack('<Q', BASE + 0x1234d628))
        targets = {0x140001000 + 0x40 * i: DONE + 0x100 + 4 * i for i in range(40)}
        phone.missing(phone.uc, 0, cpu, 1, 0, None)
        reached.clear()
        for target, host in targets.items():
            place = table + 16 * slot(target)
            while phone.missing(phone.uc, 0, place, 16, 0, None) and phone.number(place):
                place += 16
            phone.uc.mem_write(place, struct.pack('<QQ', target, host))
            phone.uc.mem_write(host, RET)
        phone.uc.hook_add(UC_HOOK_CODE, lambda uc, at, size, user: reached.append(at),
                          begin=DONE + 0x100, end=DONE + 0x200)
        phone.missing(phone.uc, 0, cache, 8, 0, None)
        written, good = 0, True
        order = list(targets) * 20
        for target in order:
            before = phone.number(cache)
            phone.run(function, cpu, target, cache, 1, 2, 3, 4, 5)
            now = phone.number(cache)
            written += now != before
            if now != before:
                good &= phone.number(now & ~1) == target and now & 1 == tag
        check(f'{name}: every call reaches its function', reached == [targets[t] for t in order])
        check(f'{name}: the cache is filled, then written now and then ({written} of {len(order)})',
              good and 0 < written < len(order) // 3)


def spans(data):
    """sn_pass_span notes the GPU's time in one frame slot only, and there as before."""
    for slot_number, times in ((0, 2), (1, 0), (2, 0)):
        phone, noted = Phone(data, [1]), []
        call = DONE + 0x800
        phone.uc.mem_write(call, RET)
        phone.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: noted.append(uc.reg_read(UC_ARM64_REG_X0 + 1)),
                          begin=call, end=call)
        phone.write(0x12218240, struct.pack('<Q', BASE + 0x12348e58))
        phone.write(0x12348e58, struct.pack('<Q', call))
        phone.write(0x123453d8, struct.pack('<QQI', 0x5001, 0xcb, slot_number))
        phone.write(0x1221d458, struct.pack('<i', -1))
        phone.write(0x12335348 + slot_number * 0x2008, struct.pack('<I', 0))
        phone.run(0x11a4c8bc, 0xcb, 1064, 480, 0x77, 0)
        phone.run(0x11a4c8bc, 0xcb, 0, 0, 0, 1)
        check(f'GPU times in frame slot {slot_number}: {len(noted)}', noted == [1, 0x2000][:times])


def main():
    with open(sys.argv[1], 'rb') as f:
        data = f.read()
    start(data)
    tables(data)
    calls(data)
    spans(data)
    sys.exit(check.failed)


main()
