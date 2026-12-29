"""
Runs functions of a patched libsekiro.so on an emulated ARM64 processor, with stand-ins for
Android's functions. Used by the *test.py scripts here.
"""

import random
import struct

from unicorn import (UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_MEM_FETCH_UNMAPPED,
                     UC_HOOK_MEM_READ_UNMAPPED, UC_HOOK_MEM_WRITE_UNMAPPED, UC_MODE_ARM, Uc)
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
                                 UC_ARM64_REG_TPIDR_EL0, UC_ARM64_REG_X0, UC_CPU_ARM64_MAX)

import pacing

RET = struct.pack('<I', 0xd65f03c0)
BASE = 0x7000000000 + 0x11c000          # not a multiple of 2 MB, as on a phone
ROOM, STACK, DONE = 0x7100000000, 0x7200000000, 0x7300000000
FAILED = (1 << 64) - 1
PAGE = 0x1000


def check(name, true):
    print(('ok    ' if true else 'FAILED'), name)
    if not true:
        check.failed = True


check.failed = False


class Library:
    """The file, as Android's linker puts it in memory."""

    def __init__(self, path):
        with open(path, 'rb') as f:
            self.data = f.read()
        table, = struct.unpack_from('<Q', self.data, 32)
        self.segments, dynamic = [], {}
        for i in range(struct.unpack_from('<H', self.data, 56)[0]):
            kind, _, off, start, _, size, room = struct.unpack_from('<IIQQQQQ', self.data, table + 56 * i)
            if kind == 1:
                self.segments.append((start, off, size))
                self.end = start + room
            elif kind == 2:
                for at in range(off, off + size, 16):
                    tag, value = struct.unpack_from('<QQ', self.data, at)
                    dynamic[tag] = value
        self.moved = {}                     # page: addresses in it that hold one of the library's
        self.words = {}                     # address: value, from the symbol table
        self.descriptors = []               # TLS variables
        at, base = self.offset(dynamic[0x6fffe000]), 0          # DT_ANDROID_RELR
        for word, in struct.iter_unpack('<Q', self.data[at:at + dynamic[0x6fffe001]]):
            places = [word] if not word & 1 else [base + 8 * i for i in range(63) if word >> (i + 1) & 1]
            base = word + 8 if not word & 1 else base + 63 * 8
            for place in places:
                self.moved.setdefault(place & -PAGE, []).append(place)
        at, names = self.offset(dynamic[7]), self.offset(dynamic[6])            # DT_RELA, DT_SYMTAB
        for place, info, addend in struct.iter_unpack('<QQq', self.data[at:at + dynamic[8]]):
            if info & 0xffffffff in (257, 1025):        # ABS64, GLOB_DAT
                value, = struct.unpack_from('<Q', self.data, names + 24 * (info >> 32) + 8)
                self.words[place] = BASE + value + addend if value else 0
            elif info & 0xffffffff == 1031:             # TLSDESC
                self.descriptors.append(place)

    def offset(self, address):
        return next(off + address - start for start, off, size in self.segments if start <= address < start + size)

    def page(self, at):
        out = bytearray(PAGE)
        for start, off, size in self.segments:
            first, last = max(start, at), min(start + size, at + PAGE)
            if first < last:
                out[first - at:last - at] = self.data[off + first - start:off + last - start]
        for place in self.moved.get(at, ()):
            value, = struct.unpack_from('<Q', out, place - at)
            struct.pack_into('<Q', out, place - at, value + BASE)
        for place, value in self.words.items():
            if at <= place < at + PAGE:
                struct.pack_into('<Q', out, place - at, value)
        return bytes(out)


class Phone:
    def __init__(self, library):
        self.library = library
        self.symbols = pacing.build()[1]
        self.pages, self.next, self.logs, self.switch = {DONE}, ROOM, [], False
        self.functions = {}
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
        uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED
                    | UC_HOOK_MEM_FETCH_UNMAPPED, self.missing)
        uc.mem_map(DONE, PAGE)
        uc.mem_write(DONE, RET)
        self.stub(0x11ad933c, self.log)
        self.stub(0x11b3e054, self.new)                     # operator new
        self.stub(0xa44bd68, lambda *_: 0)                  # operator delete
        self.stub(0x11b3e1b0, self.memset)
        self.stub(0x11b3e1e0, self.memcpy)
        self.stub(0x11b3e210, self.memcpy)                  # memmove

    def missing(self, uc, access, address, size, value, user):
        for page in {address & -PAGE, (address + max(size, 1) - 1) & -PAGE}:
            if page not in self.pages:
                self.pages.add(page)
                uc.mem_map(page, PAGE)
                if 0 <= page - BASE < self.library.end:
                    uc.mem_write(page, self.library.page(page - BASE))
        return True

    def stub(self, address, function, base=BASE):
        """Calls function(x0, x1, ...) in place of the code there."""
        known, address = base + address in self.functions, base + address
        self.functions[address] = function
        if known:
            return
        self.missing(self.uc, 0, address, 4, 0, None)
        self.uc.mem_write(address, RET)

        def call(uc, at, size, user):
            uc.reg_write(UC_ARM64_REG_X0, (self.functions[address](*(uc.reg_read(UC_ARM64_REG_X0 + i)
                                                                     for i in range(8))) or 0) & FAILED)
            if self.switch:                                 # stopped here: go on after the call
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        self.uc.hook_add(UC_HOOK_CODE, call, begin=address, end=address)

    def new(self, size, *_):
        start, self.next = self.next, self.next + (size + 31 & -16)
        for page in range(start & -PAGE, start + size, PAGE):
            self.missing(self.uc, 0, page, 1, 0, None)
        return start

    def memset(self, to, value, size, *_):
        self.uc.mem_write(to, bytes([value & 255]) * size)
        return to

    def memcpy(self, to, source, size, *_):
        if size:
            self.uc.mem_write(to, bytes(self.uc.mem_read(source, size)))
        return to

    def text(self, address):
        out = b''
        while True:
            c = bytes(self.uc.mem_read(address + len(out), 1))
            if c == b'\0':
                return out.decode()
            out += c

    def log(self, form, *arguments):
        text, out, values = self.text(form), '', iter(arguments)
        while '%' in text:
            before, text = text.split('%', 1)
            kind = next(i for i, c in enumerate(text) if c.isalpha() and c != 'l')
            value = next(values)
            out += before + (self.text(value) if text[kind] == 's' else
                             '%x' % value if text[kind] == 'x' else str(value & 0xffffffff))
            text = text[kind + 1:]
        self.logs.append(out + text)

    def write(self, address, data):
        """To the library's memory."""
        self.missing(self.uc, 0, BASE + address, len(data), 0, None)
        self.uc.mem_write(BASE + address, data)

    def number(self, address, size=8):
        self.missing(self.uc, 0, address, size, 0, None)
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


class Thread:
    def __init__(self, number, script):
        self.number, self.script = number, script
        self.stack = STACK + 0x100000 * (number + 1)
        self.tls = STACK + 0x100000 * (number + 1) + 0x40000
        self.cpu = STACK + 0x100000 * (number + 1) + 0x80000        # the emulated PC's processor
        self.state = None                   # its registers
        self.waits = None                   # for ('futex', address) or ('mutex', address)
        self.until = None                   # wakes up by itself then, ns
        self.result = None
        self.calls = 0


class Threads(Phone):
    """Several threads, each a Python generator that yields (address, arguments...) to call and
    gets back x0. They take turns after a random number of instructions."""

    COUNTER, FREQUENCY = 0xd53be040, 0xd53be000             # mrs xN, cntvct_el0 / cntfrq_el0
    SECOND = 19_200_000

    def __init__(self, library, seed=1, slow=1):
        """The clock runs `slow` times faster than on a phone, so waits take long and threads sleep."""
        super().__init__(library)
        self.random, self.slow = random.Random(seed), slow
        self.threads, self.now, self.running = [], 1_000_000_000, None
        self.mutexes = {}
        self.sleeps = self.wakes = 0
        for address, function in ((0x11b3ec00, self.mutex_lock), (0x11b3ef40, self.mutex_try),
                                  (0x11b3ec10, self.mutex_unlock), (0x11b3ea50, self.syscall),
                                  (0x11b3e4c0, lambda *_: self.running.tls),                # pthread_self
                                  (0x11b3e4f0, self.pause), (0x11b3e620, self.pause),       # yield, nanosleep
                                  (0x11b3e240, lambda *_: 9000 + self.running.number),      # gettid
                                  (0x9fa77c0, lambda *_: self.running.cpu)):                # sn_thread_self
            self.stub(address, function)
        self.uc.mem_write(DONE + 0x900, RET)                # finds a TLS variable
        self.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.reg_write(UC_ARM64_REG_X0, 0x600),
                         begin=DONE + 0x900, end=DONE + 0x900)
        self.write(self.symbols['wait_times_tls'], struct.pack('<Q', DONE + 0x900))
        self.clocks()

    def clocks(self):
        """The processor's clock follows self.now."""
        for section, (start, end) in pacing.CAVES.items():
            code = self.library.data[start:end]
            for at in range(0, len(code) & -4, 4):
                word, = struct.unpack_from('<I', code, at)
                if word & ~31 not in (self.COUNTER, self.FREQUENCY):
                    continue

                def tick(uc, address, size, word):
                    value = self.SECOND if word & ~31 == self.FREQUENCY else self.now * self.SECOND // 10**9
                    uc.reg_write(UC_ARM64_REG_X0 + (word & 31), value)
                self.uc.hook_add(UC_HOOK_CODE, tick, word, begin=BASE + start + at + 4, end=BASE + start + at + 4)

    def add(self, script):
        thread = Thread(len(self.threads), script)
        for page in range(thread.tls - 0x1000, thread.tls + 0x1000, PAGE):
            self.missing(self.uc, 0, page, 1, 0, None)
        block = self.new(256)                               # the Windows thread block
        self.missing(self.uc, 0, thread.cpu + 0x2340, 8, 0, None)
        self.uc.mem_write(thread.cpu + 0x2340, struct.pack('<Q', block))
        self.missing(self.uc, 0, thread.cpu + 0x43e0, 4, 0, None)
        self.uc.mem_write(thread.cpu + 0x43e0, struct.pack('<I', 100 + thread.number))
        self.missing(self.uc, 0, thread.cpu, 0x100, 0, None)
        thread.block = block
        self.threads.append(thread)
        return thread

    # stand-ins; to make the thread wait they set .waits, and stop() ends its turn
    def stop(self):
        self.switch = True
        self.uc.emu_stop()

    def pause(self, *_):
        self.now += 2000
        self.stop()

    def mutex_try(self, mutex, *_):
        if self.mutexes.get(mutex):
            return 16                                       # EBUSY
        self.mutexes[mutex] = self.running
        self.uc.mem_write(mutex, b'\1\0')
        return 0

    def mutex_lock(self, mutex, *_):
        assert self.mutexes.get(mutex) is not self.running, 'locked twice'
        if self.mutex_try(mutex):
            self.running.waits = ('mutex', mutex)
            self.stop()

    def mutex_unlock(self, mutex, *_):
        assert self.mutexes[mutex] is self.running, 'not the owner'
        self.mutexes[mutex] = None
        self.uc.mem_write(mutex, b'\0\0')
        waiting = [t for t in self.threads if t.waits == ('mutex', mutex)]
        if waiting:
            thread = self.random.choice(waiting)
            thread.waits = None
            self.mutexes[mutex] = thread
            self.uc.mem_write(mutex, b'\2\0')

    def syscall(self, number, address, operation, value, timeout, *_):
        assert number == 98 and operation & 128, (number, operation)
        if operation & 127 == 0:                            # wait
            if self.number(address, 4) != value & 0xffffffff:
                return -1
            self.sleeps += 1
            self.running.waits = ('futex', address)
            if timeout:
                seconds, ns = struct.unpack('<qq', self.uc.mem_read(timeout, 16))
                assert seconds >= 0 and 0 <= ns < 10**9
                self.running.until = self.now + seconds * 10**9 + ns
            self.stop()
            return 0
        assert operation & 127 == 1, operation              # wake
        self.wakes += 1
        for thread in self.threads:
            if value and thread.waits == ('futex', address):
                thread.waits = thread.until = None
                value -= 1
        return 0

    def play(self, longest=400, steps=3_000_000):
        """Runs all threads to the end of their scripts."""
        left = list(self.threads)
        while left:
            steps -= 1
            assert steps, 'endless'
            for t in left:
                if t.until is not None and t.until <= self.now:
                    t.waits = t.until = None
            ready = [t for t in left if not t.waits]
            if not ready:
                times = [t.until for t in left if t.until is not None]
                assert times, f'all threads wait: {[(t.number, t.calls, t.waits) for t in left]}'
                self.now = min(times)
                continue
            thread = self.running = self.random.choice(ready)
            if thread.state is None:
                try:
                    address, *arguments = thread.script.send(thread.result)
                except StopIteration:
                    left.remove(thread)
                    continue
                thread.calls += 1
                self.uc.reg_write(UC_ARM64_REG_TPIDR_EL0, thread.tls)
                self.uc.reg_write(UC_ARM64_REG_SP, thread.stack)
                self.uc.reg_write(UC_ARM64_REG_LR, DONE)
                kept = [self.random.getrandbits(64) for _ in range(10)]     # x19 to x28
                for i, value in enumerate(kept):
                    self.uc.reg_write(UC_ARM64_REG_X0 + 19 + i, value)
                thread.kept = kept
                for i, value in enumerate(arguments):
                    self.uc.reg_write(UC_ARM64_REG_X0 + i, value & FAILED)
                at = BASE + address
            else:
                self.uc.context_restore(thread.state)
                at = self.uc.reg_read(UC_ARM64_REG_PC)
            count = self.random.randint(1, longest)
            self.switch = False
            self.uc.emu_start(at, DONE, count=count)
            self.now += (20 + count // 4) * self.slow
            if self.uc.reg_read(UC_ARM64_REG_PC) == DONE and not thread.waits:
                thread.state, thread.result = None, self.uc.reg_read(UC_ARM64_REG_X0)
                assert self.uc.reg_read(UC_ARM64_REG_SP) == thread.stack
                assert [self.uc.reg_read(UC_ARM64_REG_X0 + 19 + i) for i in range(10)] == thread.kept
            else:
                thread.state = self.uc.context_save()
