#!/usr/bin/env python3
"""
Checks native/sync.c and native/pools.c inside a patched libsekiro.so: several emulated threads
call the engine's functions, which lead to the new ones, and take turns at any instruction.

    python3 threadtest.py <patched libsekiro.so> [seed]
"""

import struct
import sys

from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0

from phone import BASE, DONE, ROOM, Library, Phone, Threads, check

WAIT_ONE, WAIT_MANY = 0xa15dc94, 0x11af489c             # the imports, called with the PC's registers
SET_EVENT, RESET_EVENT = 0x11af4be8, 0x9eec63c
RELEASE_SEMAPHORE, RELEASE_MUTEX = 0xa168f14, 0xa446174
ENTER, LEAVE, TRY_ENTER = 0x9e156ec, 0x9e171a8, 0x11af5068
SPIN_LOCK = 0x9eb5354
EVENT, SEMAPHORE, MUTEX = 0x12212628, 0x122126e0, 0x12212798
NOTHING = 0xa19ec88                                     # a plain return
FOREVER, TIMEOUT = 0xffffffff, 0x102


class Game(Threads):
    def __init__(self, library, seed, table=True):
        super().__init__(library, seed, (1, 60, 1500)[seed % 3])
        self.nodes, self.handles = [], 0x100
        self.table = self.new(8192)
        self.uc.mem_write(self.table, bytes(8192))
        if table:
            self.write(self.symbols['handle_slots'], struct.pack('<Q', self.table))

    def handle(self, kind, *state):
        """A new object in the engine's tree of handles (a chain is a tree too)."""
        thing = self.new(0x40)
        self.uc.mem_write(thing, struct.pack('<QiiiiQQQ', BASE + kind, 1, 0, 0, 0, 0, 0, 0)
                          + struct.pack('<ii' if kind != EVENT else '<BB', *state) + bytes(8))
        self.handles += 4
        node = self.new(0x30)
        # the highest handle on top: smaller ones to the left
        below = self.nodes[-1][1] if self.nodes else 0
        self.uc.mem_write(node, struct.pack('<QQQQQQ', below, 0, 0, 1, self.handles, thing))
        self.nodes.append((self.handles, node, thing))
        self.write(self.symbols['handle_root'], struct.pack('<Q', node))
        return self.handles

    def object(self, handle):
        return next(o for h, _, o in self.nodes if h == handle)

    def call(self, thread, function, *arguments):
        """An import: rcx, rdx, r8, r9 in the emulated processor, the result in its rax."""
        cpu = thread.cpu
        slots = (8, 0x10, 0x80, 0x88)
        for slot, value in zip(slots, arguments):
            self.uc.mem_write(cpu + slot, struct.pack('<Q', value))
        self.uc.mem_write(cpu + 0x20, struct.pack('<Q', 0x5000))
        yield function, cpu
        assert self.number(cpu + 0x20) == 0x5008, 'rsp'
        return self.number(cpu)

    def wait(self, thread, handle, timeout=FOREVER):
        return (yield from self.call(thread, WAIT_ONE, handle, timeout)) & 0xffffffff

    def wait_many(self, thread, handles, all, timeout=FOREVER):
        at = thread.cpu + 0x200
        self.missing(self.uc, 0, at, 1, 0, None)
        self.uc.mem_write(at, struct.pack(f'<{len(handles)}Q', *handles))
        return (yield from self.call(thread, WAIT_MANY, len(handles), at, all, timeout)) & 0xffffffff

    def error(self, thread):
        return self.number(thread.block + 0x68, 4)

    def start(self, *scripts):
        for script in scripts:
            thread = self.add(None)
            thread.script = script(thread)
        # the first one is the main thread
        self.write(self.symbols['main_thread_pointer'], struct.pack('<Q', self.threads[0].tls))
        self.play()

    def tidy(self):
        """No waiting threads left behind in any object, no references, no lock held."""
        return all(self.number(o + 0x18) == self.number(o + 0x20) and self.number(o + 8, 4) == 1
                   for _, _, o in self.nodes) and not any(self.mutexes.values())


def basics(library):
    game, seen = Game(library, 1), []
    once, always, some = game.handle(EVENT, 0, 0), game.handle(EVENT, 1, 0), game.handle(SEMAPHORE, 2, 5)
    before = game.new(8)

    def script(t):
        seen.append((yield from game.wait(t, once, 0)) == TIMEOUT)
        seen.append((yield from game.call(t, SET_EVENT, once)) == 1)
        seen.append((yield from game.wait(t, once, 0)) == 0)
        seen.append((yield from game.wait(t, once, 0)) == TIMEOUT)
        yield from game.call(t, SET_EVENT, always)
        seen.append((yield from game.wait(t, always, 0)) == 0)
        seen.append((yield from game.wait(t, always)) == 0)
        seen.append((yield from game.call(t, RESET_EVENT, always)) == 1)
        seen.append((yield from game.wait(t, always, 0)) == TIMEOUT)
        seen.append((yield from game.call(t, RELEASE_SEMAPHORE, some, 3, before)) == 1 and game.number(before, 4) == 2)
        seen.append((yield from game.call(t, RELEASE_SEMAPHORE, some, 1, 0)) == 0 and game.error(t) == 298)
        for _ in range(5):
            seen.append((yield from game.wait(t, some, 0)) == 0)
        seen.append((yield from game.wait(t, some, 0)) == TIMEOUT)
        seen.append((yield from game.wait(t, 0x9000, 0)) == FOREVER and game.error(t) == 6)
        seen.append((yield from game.call(t, SET_EVENT, some)) == 0 and game.error(t) == 6)
        seen.append((yield from game.wait_many(t, [once, some], 0, 0)) == TIMEOUT)
        yield from game.call(t, SET_EVENT, always)
        seen.append((yield from game.wait_many(t, [once, always], 1, 0)) == TIMEOUT)
        seen.append((yield from game.wait_many(t, [once, always], 0)) == 1)
        yield from game.call(t, SET_EVENT, once)
        seen.append((yield from game.wait_many(t, [once, always], 1)) == 0)
        start = game.now
        seen.append((yield from game.wait(t, once, 30)) == TIMEOUT and 30e6 <= game.now - start < 32e6)
        seen.append((yield from game.wait_many(t, [once, some], 1, 7)) == TIMEOUT)

    game.start(script)
    check(f'events, semaphores and timeouts of one thread ({seen.count(True)} of {len(seen)})',
          all(seen) and game.tidy())


def forget(library):
    """CloseHandle takes the handle out of the table; the code around the hook goes on as before."""
    game = Game(library, 1)
    handles = [game.handle(EVENT, 1, 1) for _ in range(6)]

    def script(t):
        for h in handles:
            assert (yield from game.wait(t, h, 0)) == 0
    game.start(script)
    known = [h for h in handles if game.number(game.table + 8 * (h // 4 % 1024))]
    closed = handles[2]
    _, node, thing = next(n for n in game.nodes if n[0] == closed)
    game.uc.reg_write(UC_ARM64_REG_X0 + 19, node)
    game.uc.reg_write(UC_ARM64_REG_X0 + 9, 77)
    game.uc.emu_start(BASE + 0xa41e13c, BASE + 0xa41e140)
    left = [h for h in handles if game.number(game.table + 8 * (h // 4 % 1024))]
    check('used handles are in the table, a closed one is not', known == handles and left == handles[:2] + handles[3:])
    check('CloseHandle goes on with the object', game.uc.reg_read(UC_ARM64_REG_X0 + 20) == thing
          and game.uc.reg_read(UC_ARM64_REG_X0 + 19) == node and game.uc.reg_read(UC_ARM64_REG_X0 + 9) == 77)


def jobs(library, seed, table):
    game, done = Game(library, seed, table), []
    work, idle = game.handle(SEMAPHORE, 0, 10000), game.handle(EVENT, 0, 0)
    queue, rounds, size = [], 12, 9

    def main(t):
        for r in range(rounds):
            for j in range(size):
                queue.append((r, j))
                yield from game.call(t, RELEASE_SEMAPHORE, work, 1, 0)
            assert (yield from game.wait(t, idle)) == 0
            assert len(done) == (r + 1) * size, (r, len(done))
        for _ in range(4):
            queue.append(None)
        yield from game.call(t, RELEASE_SEMAPHORE, work, 4, 0)

    def worker(t):
        while True:
            assert (yield from game.wait(t, work)) == 0
            job = queue.pop(0)
            if job is None:
                return
            done.append(job)
            if len(done) % size == 0:
                assert (yield from game.call(t, SET_EVENT, idle)) == 1

    game.start(main, *[worker] * 4)
    counts = [game.number(BASE + game.symbols['shared'] + 8 + 4 * i, 4) for i in range(5)]
    check(f'seed {seed}, {"with" if table else "without"} the table: {len(done)} jobs, 5 threads; '
          f'main thread {counts[0]} waits ({counts[1]} asleep), {counts[2]} signals ({counts[3]} woke another)',
          sorted(done) == [(r, j) for r in range(rounds) for j in range(size)] and game.tidy())


def everything(library, seed):
    """Wait for all, for any, for a mutex; critical sections and the game's spin lock."""
    game = Game(library, seed)
    ready, go = [game.handle(EVENT, 0, 0) for _ in range(3)], game.handle(EVENT, 1, 0)
    mutex, any_of = game.handle(MUTEX, 0, 0), [game.handle(EVENT, 0, 0) for _ in range(3)]
    section, spin = game.new(0x28), game.new(16)
    game.uc.mem_write(section, struct.pack('<QiiQQQ', 0, -1, 0, 0, 0, 0))
    game.uc.mem_write(spin, bytes(16))
    inside, counts, rounds = [], {'section': 0, 'mutex': 0, 'spin': 0, 'try': 0}, 15

    def alone(lock, name=None):
        assert lock not in inside, f'two threads in the {lock}'
        inside.append(lock)
        before = counts[name or lock]
        yield NOTHING, 0                                    # give the others a chance to get in
        counts[name or lock] = before + 1
        inside.remove(lock)

    def main(t):
        for r in range(rounds):
            assert (yield from game.wait_many(t, ready, 1)) == 0
            yield from game.call(t, RESET_EVENT, go)
            for e in any_of:
                yield from game.call(t, SET_EVENT, e)
            left = set(range(3))
            while left:                                     # each worker answers on its event
                which = yield from game.wait_many(t, ready, 0)
                left.remove(which)
            yield from game.call(t, SET_EVENT, go)

    def worker(number):
        def script(t):
            for r in range(rounds):
                inside_section = yield from game.call(t, ENTER, section)
                yield from game.call(t, ENTER, section)     # twice is allowed
                yield from alone('section')
                yield from game.call(t, LEAVE, section)
                yield from game.call(t, LEAVE, section)
                if (yield from game.call(t, TRY_ENTER, section)):
                    yield from alone('section', 'try')
                    yield from game.call(t, LEAVE, section)
                assert (yield from game.wait(t, mutex)) == 0
                yield from alone('mutex')
                assert (yield from game.call(t, RELEASE_MUTEX, mutex)) == 1
                yield from game.call(t, SPIN_LOCK, spin)
                yield from alone('spin')
                game.uc.mem_write(spin + 8, bytes(1))       # freed with a plain write
                yield from game.call(t, SET_EVENT, ready[number])
                assert (yield from game.wait(t, any_of[number])) == 0
                yield from game.call(t, SET_EVENT, ready[number])
                assert (yield from game.wait(t, go, 2000)) == 0
        return script

    game.start(main, *[worker(i) for i in range(3)])
    lock = game.number(section + 0x18)
    check(f'seed {seed}: {rounds} rounds of barriers, mutex, critical section and spin lock with 4 threads',
          counts['section'] == counts['mutex'] == counts['spin'] == 3 * rounds and game.tidy()
          and game.number(lock, 4) == 0 and game.number(section + 8, 4) == 0xffffffff
          and game.number(section + 12, 4) == 0 and game.number(section + 16) == 0)


class Gpu(Phone):
    """The driver's side of the command buffers."""

    def __init__(self, library):
        super().__init__(library)
        self.finished, self.fail, self.pools, self.buffers = 0, False, {}, {}
        self.resets = self.trims = 0
        for address, function in ((0xa2ee770, lambda *_: 0xde), (0xa229620, lambda *_: self.finished),
                                  (0xa2018f4, lambda *_: self.core), (0x11b3ec00, lambda *_: 0),
                                  (0x11b3ec10, lambda *_: 0)):
            self.stub(address, function)
        self.core = self.new(64)
        self.uc.mem_write(self.core + 0x20, struct.pack('<I', 3))
        for i, (at, function) in enumerate(((0x12348b70, self.create), (0x12348b80, self.reset),
                                            (0x12348b88, self.allocate))):
            self.stub(0xa00 + 0x10 * i, function, DONE)
            self.write(at, struct.pack('<Q', DONE + 0xa00 + 0x10 * i))
        self.write(self.symbols['idle_pools'], struct.pack('<Q', self.new(98304)))

    def create(self, device, info, allocator, out, *_):
        kind, _, flags, family = struct.unpack('<iiQII'.replace('iiQ', 'i4xQ'), self.uc.mem_read(info, 24))
        assert (device, kind, flags, family) == (0xde, 39, 1, 3), (device, kind, flags, family)
        pool = 0x10000 + 0x10 * len(self.pools)
        self.pools[pool] = []
        self.uc.mem_write(out, struct.pack('<Q', pool))

    def reset(self, device, pool, flags, *_):
        assert device == 0xde and all(self.buffers[b] <= self.finished for b in self.pools[pool]), 'in use by the GPU'
        self.resets += not flags
        self.trims += flags
        for b in self.pools[pool]:
            self.buffers[b] = -1                            # free

    def allocate(self, device, info, out, *_):
        kind, _, pool, level, count = struct.unpack('<i4xQQiI', self.uc.mem_read(info, 32))
        assert (device, kind, level, count) == (0xde, 40, 1, 1)
        if self.fail:
            return -2
        buffer = 0x900000 + 0x100 * len(self.buffers)
        self.buffers[buffer] = -1
        self.pools[pool].append(buffer)
        self.uc.mem_write(out, struct.pack('<Q', buffer))
        return 0


def command_buffers(library):
    import random
    chance, gpu = random.Random(5), Gpu(library)
    encoders = [gpu.new(0x2700) for _ in range(8)]
    stack = ROOM - 0x10000
    for page in range(stack - 0x1000, stack + 0x1000, 0x1000):
        gpu.missing(gpu.uc, 0, page, 1, 0, None)

    ready, refused = BASE + 0x9f8c430, BASE + 0x9f8c478
    gpu.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), begin=refused, end=refused)

    def buffer(encoder, serial):
        """What begin_segment does from the call of vkAllocateCommandBuffers on."""
        for register, value in ((0, 0xde), (1, stack + 0x60), (2, stack + 0x58), (19, encoder), (22, 1)):
            gpu.uc.reg_write(UC_ARM64_REG_X0 + register, value)
        gpu.uc.reg_write(UC_ARM64_REG_SP, stack)
        gpu.uc.emu_start(BASE + 0x9f8c470, ready, count=100000)
        at = gpu.uc.reg_read(UC_ARM64_REG_PC)
        assert at in (ready, refused) and gpu.uc.reg_read(UC_ARM64_REG_SP) == stack
        assert gpu.uc.reg_read(UC_ARM64_REG_X0 + 19) == encoder
        if at == refused:
            return None
        made = gpu.number(stack + 0x58)
        assert gpu.buffers[made] == -1, 'handed out twice'
        gpu.buffers[made] = serial
        return made

    peak = 0
    for serial in range(1, 200):
        gpu.finished = max(0, serial - chance.choice((2, 2, 3)))
        lists = []
        for _ in range(chance.randint(35, 60)):
            encoder, new = chance.choice(encoders), gpu.new(0x158)
            pool = gpu.run(0x11ac4bc4, new + 0x10, encoder)
            assert pool == 0
            gpu.uc.mem_write(new, struct.pack('<QQ', pool, encoder))
            gpu.uc.mem_write(encoder + 0x2618, struct.pack('<Q', new))
            segments = chance.choice((1, 1, 2, 2, 3, 3, 4, 5, 9)) if chance.random() < 0.98 else 90
            made = [buffer(encoder, serial) for _ in range(segments)]
            assert None not in made and len(set(made)) == segments
            lists.append(new)
        chance.shuffle(lists)
        for new in lists:
            pools, key = struct.unpack('<QQ', gpu.uc.mem_read(new, 16))
            gpu.run(0x11ac51ec, pools, serial, stack + 0x100, key, 3)
        if serial == 100:
            peak = len(gpu.buffers)
            gpu.write(gpu.symbols['shared'] + 28, struct.pack('<i', 10))
    check(f'no buffer is used again before the GPU is done with it; {len(gpu.buffers)} buffers in '
          f'{len(gpu.pools)} pools, {gpu.resets} resets', gpu.resets > 5000)
    check(f'after the first frames hardly any new ones ({peak} at half time)', len(gpu.buffers) <= peak * 1.05)
    check('ten pools that were idle for long gave their memory back', gpu.trims == 10)
    encoder, new = encoders[0], gpu.new(0x158)
    gpu.uc.mem_write(new, struct.pack('<QQ', 0, encoder))
    gpu.uc.mem_write(encoder + 0x2618, struct.pack('<Q', new))
    gpu.fail, gpu.finished = True, 0
    check('a refused buffer is reported, not used', buffer(encoder, 200) is None)
    gpu.run(0x11ac4f90)
    print('      ' + ' | '.join(gpu.logs))


def main():
    library = Library(sys.argv[1])
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    basics(library)
    forget(library)
    for seed in range(first, first + 6):
        jobs(library, seed, seed % 2)
        everything(library, seed)
    command_buffers(library)
    sys.exit(check.failed)


main()
