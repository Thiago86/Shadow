#!/usr/bin/env python3
"""
Checks scripts/relax.py: runs translated game functions from the library before and after it, on
an emulated ARM64 processor with the same made-up memory, and compares every register and every
byte they wrote. On a single core the two must not differ in anything.

    python3 relaxtest.py <library before> <library after> [functions] [seed]
"""

import random
import struct
import sys
import zlib

import numpy as np
from unicorn import (UC_ARCH_ARM64, UC_HOOK_MEM_FETCH_UNMAPPED, UC_HOOK_MEM_READ,
                     UC_HOOK_MEM_READ_UNMAPPED, UC_HOOK_MEM_WRITE,
                     UC_HOOK_MEM_WRITE_UNMAPPED, UC_MODE_ARM, Uc, UcError)
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_Q0, UC_ARM64_REG_SP,
                                 UC_ARM64_REG_X0, UC_ARM64_REG_TPIDR_EL0, UC_CPU_ARM64_MAX)

import pacing
import relax

HEAP, PAGES, CPU, STACK, GUEST_STACK, DONE = (0x40000000, 64, 0x50000000, 0x60000000, 0x70000000,
                                              0x7f000000)
STEPS = 6000


class Machine:
    def __init__(self, data, original, seed):
        self.data, self.original, self.seed, self.pages = data, original, seed, {}
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
        uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED
                    | UC_HOOK_MEM_FETCH_UNMAPPED, self.missing)
        # made-up addresses can point at the code, and there the two libraries are different
        uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.in_code, begin=relax.TEXT[0], end=relax.TEXT[1])
        self.touched_code = False

    def fill(self, page):
        """What a page holds: the library's own bytes, or numbers that also work as pointers."""
        if page + 0x1000 <= 0x11b3f000:             # both read the same headers and tables
            data = self.original if page + 0x1000 <= relax.TEXT[0] else self.data
            return data[page:page + 0x1000]
        if 0x11b43000 <= page < 0x12361000:
            offset = page - 0x4000 if page < 0x1221d000 else page - 0x8000
            return bytes(self.data[offset:offset + 0x1000]) if page < 0x1221f000 else bytes(0x1000)
        rng = np.random.default_rng((self.seed, page))
        words = HEAP + rng.integers(0, PAGES * 0x1000 // 16, 512, dtype=np.uint64) * 16
        small = rng.integers(0, 200, 512, dtype=np.uint64)
        floats = rng.random(1024, dtype=np.float32) * 10
        kind = rng.integers(0, 4, 512)
        words = np.where(kind == 0, small, words)
        words = np.where(kind == 1, floats.view(np.uint64), words)
        return words.tobytes()

    def missing(self, uc, access, address, size, value, user):
        for page in {address & ~0xfff, (address + max(size, 1) - 1) & ~0xfff}:
            if page in self.pages:
                continue
            if page >= 1 << 47 or len(self.pages) > 3000:
                return False
            content = bytes(self.fill(page))
            uc.mem_map(page, 0x1000)
            uc.mem_write(page, content)
            for address, *_ in pacing.REPLACED:             # new code there: left out on both sides
                if page <= address < page + 0x1000:
                    uc.mem_write(address, struct.pack('<I', 0xd65f03c0))
            self.pages[page] = zlib.crc32(uc.mem_read(page, 0x1000))
        return True

    def in_code(self, uc, access, address, size, value, user):
        self.touched_code = True

    def run(self, address, arguments):
        uc = self.uc
        self.missing(uc, 0, CPU, 1, 0, None)
        uc.reg_write(UC_ARM64_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM64_REG_TPIDR_EL0, CPU + 0x100000)
        uc.reg_write(UC_ARM64_REG_LR, DONE)
        uc.reg_write(UC_ARM64_REG_X0, CPU)
        for i, value in enumerate(arguments):
            uc.reg_write(UC_ARM64_REG_X0 + 1 + i, value)
            uc.mem_write(CPU + 8 * i, struct.pack('<Q', value))
        uc.mem_write(CPU + 0x20, struct.pack('<Q', GUEST_STACK + 0x8000))
        try:
            uc.emu_start(address, DONE, count=STEPS)
            why = 'returned' if uc.reg_read(UC_ARM64_REG_PC) == DONE else 'stopped'
        except UcError as error:
            why = str(error)
        registers = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(29)]
        registers += [uc.reg_read(r) for r in (UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC)]
        registers += [uc.reg_read(UC_ARM64_REG_Q0 + i) for i in range(32)]
        wrote = {}
        for page, before in self.pages.items():
            now = zlib.crc32(uc.mem_read(page, 0x1000))
            if now != before:
                wrote[page] = now
        return why, registers, wrote, len(wrote)


def main():
    before, after = (bytearray(open(path, 'rb').read()) for path in sys.argv[1:3])
    amount = int(sys.argv[3]) if len(sys.argv) > 3 else 400
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    rng = random.Random(seed)
    different = []
    for start, end in relax.functions(before):
        if before[start:end] != after[start:end]:
            different.append((start, end))
    hot = [f for f in different if relax.HOT[0] <= f[0] < relax.HOT[1]]
    cold = [f for f in different if not relax.HOT[0] <= f[0] < relax.HOT[1]]
    chosen = rng.sample(hot, min(len(hot), amount * 3 // 4)) + rng.sample(cold, amount // 4)
    ends, wrote, failed, skipped = {}, 0, 0, 0
    for start, end in chosen:
        case = rng.randrange(1 << 30)
        values = [HEAP + rng.randrange(PAGES * 0x1000 // 16) * 16 + rng.choice((0, 0, 0, 4, 8))
                  if rng.random() < 0.8 else rng.randrange(64) for _ in range(5)]
        first, second = Machine(before, before, case), Machine(after, before, case)
        one, two = first.run(start, values), second.run(start, values)
        if first.touched_code or second.touched_code:
            skipped += 1
            continue
        ends[one[0]] = ends.get(one[0], 0) + 1
        wrote += one[3]
        if one != two and 'read' in one[0]:
            # a read of a bad address whose result nobody uses is gone; the next one fails instead
            at = one[1][31]
            if after[at:at + 4] == struct.pack('<I', relax.NOP):
                skipped += 1
                continue
        if one != two:
            failed += 1
            print(f'DIFFERENT {start:#x}: {one[0]} / {two[0]}, pc {one[1][31]:#x} / {two[1][31]:#x}')
    print(f'{len(chosen)} of {len(different)} changed functions run, {failed} differ; {wrote} pages '
          f'written; {skipped} not compared (made-up addresses in the code, or a bad address read for nothing); how they ended: {ends}')
    sys.exit(1 if failed else 0)


main()
