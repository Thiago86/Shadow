#!/usr/bin/env python3
"""
Runs the engine's own command list code (ensure_list, begin_segment, release_list) of a
libsekiro.so on an emulated ARM64 CPU, with Vulkan replaced by stand-ins that check every use
of a command buffer, and counts how many are created and destroyed per frame.

    python3 cmdbuftest.py <libsekiro.so> [<another libsekiro.so> ...]
"""

import random
import struct
import subprocess
import sys

from pacingtest import MS, Phone, RET, STUBS

ENSURE_LIST, BEGIN_SEGMENT, RELEASE_LIST = 0x9e84b68, 0x9f8c394, 0x9f7b1b8
LISTS, PASSES, FRAMES = 67, 100, 1500       # as in the 23:41-23:43 reports of a v0.35 log
LIST, BUFFER, ENCODERS = 0x2618, 0x22b0, 7


class Engine(Phone):
    def __init__(self, path):
        super().__init__(path)
        uc = self.uc
        self.memory = 0x30000000
        uc.mem_map(self.memory, 0x4000000)
        self.sizes, self.free = {}, {}
        for page in (0x9f04000, 0x9fa7000, 0xa000000, 0xa020000, 0xa07c000, 0xa229000, 0xa44b000,
                     0xa5e7000, 0x11ab3000, 0x11ab2000, 0x12218000, 0x1221e000, 0x12349000):
            self.load_page(uc, 0, page, 1, 0, None)
        relocations = subprocess.run(['readelf', '-r', '--wide', path], capture_output=True, text=True)
        for line in relocations.stdout.splitlines():
            parts = line.split()
            if len(parts) > 4 and 'GLOB_DAT' in parts[2] and parts[0].startswith('0000000012218'):
                uc.mem_write(int(parts[0], 16), struct.pack('<Q', int(parts[3], 16)))
        nothing = lambda *_: 0
        for address, function in (
                (0x11b3e054, self.new), (0xa44bd68, self.delete), (0x11b3e1b0, self.memset),
                (0x11b3ec00, nothing), (0x11b3ec10, nothing), (0xa0004b0, nothing),
                (0xa229620, lambda *_: self.completed), (0xa5e7594, lambda *_: self.frame),
                (0x9f04fb0, lambda *_: 1), (0xa07c9f8, nothing), (0xa0201a8, nothing),
                (0x11ab3030, nothing)):
            self.stub(address, function)
        at = STUBS + 0x400
        for pointer, function in (
                (0x12348b70, self.create_pool), (0x12348b78, nothing), (0x12348b80, self.reset_pool),
                (0x12348b88, self.allocate), (0x12348b90, self.free_buffers), (0x12348b98, self.begin),
                (0x12348ba0, nothing), (0x12348fc0, nothing)):
            uc.mem_write(pointer, struct.pack('<Q', self.stub(at, function)))
            at += 16
        uc.mem_write(0x1221ef98 + 0x10, struct.pack('<Q', 0xdec0))      # vkc::Core: the device
        uc.mem_write(0x1221ef98 + 0x20, struct.pack('<I', 3))           # and its queue family
        uc.mem_write(0x12349710, struct.pack('<f', 1))      # a hash map's load factor, set at startup
        self.frame, self.completed = 1, 0
        self.pools, self.owner = {}, {}     # pool: buffers; buffer: pool
        self.busy, self.blank = {}, set()   # buffer: submission it is in; buffers reset or new
        self.handle = 0x700000000
        self.created = self.destroyed = 0
        self.encoders = [self.new(0x6000) for _ in range(ENCODERS)]
        for encoder in self.encoders:
            uc.mem_write(encoder, b'\1')    # a deferred context

    # memory
    def new(self, size, *_):
        size = (size + 15) & ~15
        if self.free.get(size):
            at = self.free[size].pop()
        else:
            at, self.memory = self.memory, self.memory + size
        self.sizes[at] = size
        self.uc.mem_write(at, bytes(size))
        return at

    def delete(self, at, *_):
        if at:
            self.free.setdefault(self.sizes.pop(at), []).append(at)

    def memset(self, at, value, size, *_):
        self.uc.mem_write(at, bytes([value & 255]) * size)
        return at

    # Vulkan
    def next_handle(self):
        self.handle += 0x40
        return self.handle

    def create_pool(self, device, info, allocator, out, *_):
        assert device == 0xdec0 and self.u32(info) == 39 and self.u32(info + 16) == 1
        assert self.u32(info + 20) == 3, 'queue family'
        pool = self.next_handle()
        self.pools[pool] = set()
        self.uc.mem_write(out, struct.pack('<Q', pool))
        return 0

    def allocate(self, device, info, out, *_):
        pool = self.u64(info + 16)
        assert self.u32(info) == 40 and self.u32(info + 24) == 1 and self.u32(info + 28) == 1
        buffer = self.next_handle()
        self.pools[pool].add(buffer)
        self.owner[buffer] = pool
        self.blank.add(buffer)
        self.created += 1
        self.uc.mem_write(out, struct.pack('<Q', buffer))
        return 0

    def reset_pool(self, device, pool, flags, *_):
        for buffer in self.pools[pool]:
            assert self.busy.get(buffer, 0) <= self.completed, 'reset while the GPU uses it'
            assert buffer not in self.recording, 'reset while recorded'
        self.blank |= self.pools[pool]
        return 0

    def free_buffers(self, device, pool, count, buffers, *_):
        for i in range(count):
            buffer = self.u64(buffers + 8 * i)
            assert self.busy.get(buffer, 0) <= self.completed and buffer not in self.recording
            self.pools[pool].remove(buffer)
            del self.owner[buffer]
            self.blank.discard(buffer)
            self.destroyed += 1

    def begin(self, buffer, info, *_):
        assert buffer in self.owner and buffer in self.blank, 'recorded without a reset'
        self.blank.remove(buffer)
        assert buffer not in self.recording, 'one buffer in two lists'
        self.recording[buffer] = self.frame
        return 0

    def record_list(self, encoder, passes):
        self.call(ENSURE_LIST, encoder)
        for _ in range(passes):
            self.call(BEGIN_SEGMENT, encoder, 0)
        at = self.u64(encoder + LIST)
        # FinishCommandList and submission, as far as the buffers are concerned
        self.uc.mem_write(encoder + LIST, bytes(8))
        self.uc.mem_write(encoder + BUFFER, bytes(8))
        self.uc.mem_write(at + 0x148, struct.pack('<QB', self.frame, 1))
        first, last = self.u64(at + 0x28), self.u64(at + 0x30)
        assert (last - first) // 0x118 == passes
        return at

    def run(self):
        rng = random.Random(3)
        self.recording, alive, report = {}, [], []
        for self.frame in range(1, FRAMES + 1):
            self.completed = max(self.frame - 3, 0)
            before = self.created, self.destroyed
            # A few lists hold most of the passes, which ones and how many changes every frame;
            # the log shows lists of up to 98.
            sizes = [0, 0, 0] + [1] * (LISTS - 3)
            sizes[0] = rng.choice((4, 8, 12, 20, 33))
            sizes[1] = (PASSES - sum(sizes)) // 2
            sizes[2] = PASSES - sum(sizes)
            if rng.random() < .05:
                sizes[0] = rng.randint(60, 98)
            rng.shuffle(sizes)              # worker threads take the lists in any order
            lists = [self.record_list(rng.choice(self.encoders), n) for n in sizes]
            new = [buffer for buffer, frame in self.recording.items() if frame == self.frame]
            self.busy.update(dict.fromkeys(new, self.frame))
            alive.append((lists, new))
            if len(alive) > 2:              # the game drops a list two frames later
                old, buffers = alive.pop(0)
                for buffer in buffers:
                    del self.recording[buffer]
                for at in old:
                    self.call(RELEASE_LIST, at)
            report.append((self.created - before[0], self.destroyed - before[1], len(self.owner)))
        return report


def main(paths):
    for path in paths:
        engine = Engine(path)
        report = engine.run()
        last = report[-60:]
        print(f'{path.split("/")[-1]}: {LISTS} lists, {PASSES} passes a frame; last 60 of {FRAMES} '
              f'frames: {sum(r[0] for r in last) / 60:.1f} buffers created and '
              f'{sum(r[1] for r in last) / 60:.1f} destroyed a frame, {last[-1][2]} alive')


if __name__ == '__main__':
    main(sys.argv[1:])
