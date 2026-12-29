#!/usr/bin/env python3
"""
Checks native/boost.c and the call cache entries of a patched libsekiro.so on an emulated ARM64
processor, with stand-ins for Android's functions.

    python3 boosttest.py <patched libsekiro.so>
"""

import struct
import sys

from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0

import relax
from phone import BASE, DONE, FAILED, RET, ROOM, Library, Phone, check

HUGE = 0x200000


class Boosted(Phone):
    def __init__(self, library, capacities=(1,), refuse=(), large=12288):
        super().__init__(library)
        self.capacities, self.refuse, self.large = capacities, refuse, large
        self.calls, self.files = [], []
        for address, function in ((0x11b3e5d0, self.mmap), (0x11b3e5e0, self.munmap),
                                  (0x11b3e600, self.mprotect), (0x11b3e9e0, self.madvise),
                                  (0x11b3ea50, self.syscall), (0x11b3e1e0, self.copy),
                                  (0x11b3e3d0, self.open), (0x11b3e960, self.read),
                                  (0x11b3e980, lambda *_: 0), (0x11b3e240, lambda *_: 4321),
                                  (0x11b3ee80, self.snprintf), (0x11adf51c, self.place),
                                  (0x11b3e700, self.affinity)):
            self.stub(address, function)

    def mmap(self, at, size, protection, flags, *_):
        self.calls.append(('mmap', size, protection, flags))
        if 'mmap' in self.refuse:
            return FAILED
        start, self.next = self.next + 0x5000 & -4096, self.next + size + 0x10000
        return start

    def munmap(self, at, size, *_):
        self.calls.append(('munmap', at, size))

    def mprotect(self, at, size, protection, *_):
        self.calls.append(('mprotect', at, size, protection))
        return -1 if 'mprotect' in self.refuse else 0

    def madvise(self, at, size, advice, *_):
        self.calls.append(('madvise', at, size, advice))

    def syscall(self, number, *arguments):
        self.calls.append(('syscall', number, *arguments[:5]))
        return FAILED if 'mremap' in self.refuse else arguments[4]

    def copy(self, to, source, size, *_):
        self.calls.append(('memcpy', to, source, size))
        return to

    def affinity(self, thread, size, cores, *_):
        self.calls.append(('affinity', thread, self.number(cores, size)))

    def snprintf(self, to, size, form, core, *_):
        text = self.text(form).replace('%d', str(core & 0xffffffff)).encode() + b'\0'
        assert len(text) <= size
        self.uc.mem_write(to, text)

    def open(self, path, *_):
        text = self.text(path)
        if text == '/proc/self/smaps_rollup':
            self.files.append(b'Rss: 1234 kB\nAnonHugePages: %8d kB\nShmemPmdMapped: 77 kB\n' % self.large)
            return len(self.files) - 1 + 50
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

    def place(self, *_):
        """What sn_place_main_thread leaves behind: all cores but the first two of the fastest."""
        top = [i for i, c in enumerate(self.capacities) if c == max(self.capacities)][:2]
        self.main_cores = sum(1 << i for i in top)
        others = sum(1 << i for i in range(len(self.capacities))) & ~self.main_cores
        self.write(0x1235d838, struct.pack('<Q', others))
        self.write(0x1235d8b8, struct.pack('<Q', self.main_cores))
        self.write(0x1235d938, b'\1')


def start(library):
    snapdragon_7s, snapdragon_8 = [325] * 4 + [1024] * 4, [870] * 6 + [1024] * 2
    hot = [BASE + a for a in relax.HOT]
    first, last = hot[0] & -HUGE, (hot[1] + HUGE - 1) & -HUGE
    for name, cores, render, others in (('Snapdragon 7s Gen 2', snapdragon_7s, 0xf0, 0xff),
                                        ('Snapdragon 8 Elite', snapdragon_8, 0xc0, 0x3f)):
        phone = Boosted(library, cores)
        phone.run(phone.symbols['place_main_thread'])
        shared = BASE + phone.symbols['shared']
        check(f'{name}: cores {others:#x} for the other threads, {render:#x} for the render worker',
              phone.number(BASE + 0x1235d838) == others and phone.number(BASE + 0x1235d8b8) == render)
        equal = render == 0xf0
        check('and the main thread\'s ' + ('are all the fast ones' if equal else 'stay as they were'),
              [c for c in phone.calls if c[0] == 'affinity'] == [('affinity', 0, 0xf0)] * equal
              and [phone.number(shared + 32), phone.number(shared + 40)] == [0xf0 * equal, 0xff * equal])
        check('main thread noted, room for the handles and the idle pools', phone.number(shared, 4) == 4321
              and phone.number(BASE + phone.symbols['handle_slots']) + 8192
              == phone.number(BASE + phone.symbols['idle_pools']) != 8192)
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
    for refused in ('mmap', 'mprotect', 'mremap', 'large pages'):
        phone = Boosted(library, snapdragon_7s, (refused,), 0 if refused == 'large pages' else 2048)
        phone.run(phone.symbols['place_main_thread'])
        maps = sum(c[1] for c in phone.calls if c[0] == 'mmap' and refused != 'mmap')
        check(f'{refused} refused: the original code stays, nothing leaks',
              sum(c[2] for c in phone.calls if c[0] == 'munmap') == maps
              and (refused in ('mremap', 'mmap') or not any(c[0] == 'syscall' for c in phone.calls)))


def tables(library):
    phone = Boosted(library)
    at = phone.run(phone.symbols['big_table'], 0, 1 << 24, 3, 0x22, -1, 0)
    check('call table on 2 MB pages', at % HUGE == 0 and phone.calls[-1] == ('madvise', at, 1 << 24, 14))
    check('and no more memory than before', sum(c[2] for c in phone.calls if c[0] == 'munmap')
          == phone.calls[0][1] - (1 << 24))


def slot(target):
    return (target * 0x9e3779b97f4a7c15 & FAILED) >> 44


def calls(library):
    """Calls through sn_icall_nat_miss and sn_icall_miss with known targets in the tables."""
    table, cache, cpu, reached = ROOM, ROOM + (1 << 25), ROOM + (1 << 26), []
    for name, function, pointer, tag in (('native form', 0x9e32470, 0x1234d620, 0),
                                         ('state form, from native code', 0x9e32470, 0x1234d5f8, 1),
                                         ('state form', 0x9ee2da0, 0x1234d5f8, 1)):
        phone = Boosted(library)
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


def spans(library):
    """sn_pass_span notes the GPU's time in one frame slot only, and there as before."""
    for slot_number, times in ((0, 2), (1, 0), (2, 0)):
        phone, noted = Boosted(library), []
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
    library = Library(sys.argv[1])
    start(library)
    tables(library)
    calls(library)
    spans(library)
    sys.exit(check.failed)


main()
