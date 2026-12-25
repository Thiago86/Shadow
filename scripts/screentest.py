#!/usr/bin/env python3
"""
Runs the engine's own create_vk_swapchain, and the background wait at the start of its Present,
from a patched libsekiro.so on an emulated ARM64 CPU, with Android and Vulkan as stand-ins.

    python3 screentest.py <patched libsekiro.so>
"""

import struct
import subprocess
import sys

from unicorn.arm64_const import UC_ARM64_REG_X0

from pacingtest import HEAP, Phone, STUBS

CREATE_SWAPCHAIN, PRESENT_LOCK = 0x11aa0af8, 0x11a9ffc4
WINDOW = 0x1235eda8


class Screen(Phone):
    def __init__(self, path, window, picture):
        super().__init__(path)
        uc = self.uc
        for page in (0x12218000, 0x1221e000, 0x1235e000, 0xa2cb000, 0xa44b000):
            self.load_page(uc, 0, page, 1, 0, None)
        symbols = {}
        relocations = subprocess.run(['readelf', '-r', '--wide', path], capture_output=True, text=True)
        for line in relocations.stdout.splitlines():
            parts = line.split()
            if len(parts) > 4 and 'GLOB_DAT' in parts[2] and parts[0].startswith('0000000012218'):
                uc.mem_write(int(parts[0], 16), struct.pack('<Q', int(parts[3], 16)))
                symbols[parts[4]] = int(parts[3], 16)
        self.window, self.created, self.naps, self.locks = window, [], 0, 0
        self.window_back_after = None
        for i, (name, function) in enumerate({
                'vkGetPhysicalDeviceSurfaceSupportKHR': lambda *_: 0,
                'vkGetPhysicalDeviceSurfaceCapabilitiesKHR': self.capabilities,
                'vkGetPhysicalDeviceSurfaceFormatsKHR': self.formats,
                'vkCreateAndroidSurfaceKHR': self.create_surface,
                'vkCreateSwapchainKHR': self.create_swapchain,
                'vkGetSwapchainImagesKHR': self.images,
                'vkDestroySwapchainKHR': lambda *_: 0}.items()):
            address = symbols[name]
            self.load_page(uc, 0, address, 1, 0, None)
            uc.mem_write(address, struct.pack('<Q', self.stub(STUBS + 0x400 + 16 * i, function)))
        self.stub(0x11b3e054, lambda size, *_: self.alloc(bytes(size)))
        self.stub(0xa44bd68, lambda *_: 0)
        self.stub(0x11b3e1b0, lambda at, *_: at)
        self.stub(0x11b3ea70, self.usleep)
        self.stub(0xa2cbe30, self.lock)
        uc.mem_write(WINDOW, struct.pack('<Q', 0x7391))
        self.chain = self.alloc(bytes(0x100))
        uc.mem_write(self.chain + 0x38, struct.pack('<II', *picture))

    def capabilities(self, physical, surface, out, *_):
        w, h = self.window
        self.uc.mem_write(out, struct.pack('<13I', 3, 64, w, h, 1, 1, 4096, 4096, 1, 1, 1, 1, 0x9f))
        return 0

    def formats(self, physical, surface, count, out, *_):
        self.uc.mem_write(count, struct.pack('<I', 1))
        if out:
            self.uc.mem_write(out, struct.pack('<II', 37, 0))
        return 0

    def create_surface(self, instance, info, allocator, out, *_):
        self.uc.mem_write(out, struct.pack('<Q', 0x5f))
        return 0

    def create_swapchain(self, device, info, allocator, out, *_):
        assert self.u32(info) == 1000001000
        self.created.append((self.u32(info + 44), self.u32(info + 48)))     # imageExtent
        self.uc.mem_write(out, struct.pack('<Q', 0x5c))
        return 0

    def images(self, device, chain, count, out, *_):
        self.uc.mem_write(count, struct.pack('<I', 4))
        if out:
            self.uc.mem_write(out, struct.pack('<4Q', 1, 2, 3, 4))
        return 0

    def usleep(self, microseconds, *_):
        self.naps += microseconds
        if self.window_back_after is not None and self.naps >= self.window_back_after:
            self.uc.mem_write(WINDOW, struct.pack('<Q', 0x7392))

    def lock(self, *_):
        self.locks += 1
        return 0x10c4

    def swapchain_size(self):
        assert self.call(CREATE_SWAPCHAIN, self.chain) & 0xff == 1, self.logs
        size = struct.unpack('<II', self.uc.mem_read(self.chain + 0xb8, 8))
        assert self.created[-1] == size, 'the engine and Vulkan disagree on the size'
        return size

    def present_start(self):
        self.naps, self.locks = 0, 0
        self.uc.reg_write(UC_ARM64_REG_X0 + 19, self.chain)
        assert self.call(PRESENT_LOCK, until=PRESENT_LOCK + 4) == 0x10c4 and self.locks == 1
        return self.naps / 1e6


def main(path):
    for window, picture, expected in (
            ((3120, 1440), (1560, 720), (1560, 720)),
            ((3120, 1440), (0, 0), (1560, 720)),            # before the back buffer exists
            ((3120, 1440), (1248, 576), (1560, 720)),       # a lower RESOLUTION
            ((3120, 1440), (3120, 1440), (3120, 1440)),     # the highest one
            ((2340, 1080), (1560, 720), (1560, 720)),       # a phone set to FHD+
            ((1280, 720), (1280, 720), (1280, 720))):
        size = Screen(path, window, picture).swapchain_size()
        assert size == expected, (window, picture, size)
        print(f'window {window[0]}x{window[1]}, picture {picture[0]}x{picture[1]}: '
              f'screen images {size[0]}x{size[1]}')

    phone = Screen(path, (3120, 1440), (1560, 720))
    phone.swapchain_size()
    assert phone.present_start() == 0                       # on screen: no wait
    phone.uc.mem_write(WINDOW, bytes(8))
    assert phone.present_start() == 0                       # Present gets to release the surface
    phone.uc.mem_write(phone.chain + 0x88, bytes(8))
    assert .99 <= phone.present_start() <= 1.01             # then one frame a second
    assert .99 <= phone.present_start() <= 1.01
    phone.window_back_after = 300000
    assert phone.present_start() <= .32                     # and it is back at once
    assert phone.present_start() == 0
    assert [line for line in phone.logs if line.startswith('background')] == [
        'background: the game waits', 'background: back on screen']
    print('background: one frame a second, back on screen within 20 ms')


if __name__ == '__main__':
    main(sys.argv[1])
