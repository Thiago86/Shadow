#!/usr/bin/env python3
"""
Patch libsekiro.so to remove startup screens and watermarks.

Usage:
    python3 patch_so.py <libsekiro.so>

This patches the ARM64 native library to:
- Disable the startup disclaimer screen (DISCLAIMER, TUNE FPS, etc.)
- Remove the TEST BUILD watermark
- Disable the splash screen rendering
- Null out all test/debug text strings
"""

import struct
import sys

ARM64_RET = struct.pack('<I', 0xd65f03c0)        # ret
ARM64_MOV_W0_0 = struct.pack('<I', 0x52800000)    # mov w0, #0

# Functions to patch (file offset -> description)
FUNCTION_PATCHES = {
    # startup module - disclaimer screen
    0x11b0ebdc: ('startup::shown()', 'mov_w0_0+ret'),  # always return false
    0x11b0eb94: ('startup::redraw()', 'ret'),
    0x11b0d260: ('startup::show_message()', 'ret'),
    0x11b0df08: ('startup::draw()', 'ret'),

    # touch::splash module - splash screen with TEST BUILD
    0x11b04b38: ('touch::draw_watermark()', 'ret'),
    0x11b03b80: ('touch::splash::draw()', 'ret'),
    0x11b03964: ('touch::splash::text()', 'ret'),
    0x11b03aa4: ('touch::splash::bar()', 'ret'),
}

# Encoded watermark data to zero
KENC_OFFSET = 0x147d670
KENC_SIZE = 10

# g_shown flag
G_SHOWN_OFFSET = 0x123570e0

# Text strings to null (offset -> size)
STRINGS_TO_NULL = {
    0x13e05a8: 63,   # "THIS GAME IS VERY DEMANDING..."
    0x13e05e8: 28,   # "REDDIT: U/LAZY_PERSIMMON3059"
    0x13e0607: 12,   # "SKIN SHADING"
    0x13eca80: 35,   # "NOT SUPPORTED - IT MAY NOT RUN WELL"
    0x13e0099: 18,   # "trace: frame start"
    0x13e00ac: 21,   # "overlay: setup failed"
    0x13e0594: 19,   # "MessageBox [%s]: %s"
    0x13e8895: 19,   # "MessageBox '%s': %s"
    0x13eb98e: 13,   # "/startup_test"
    0x13e3775: 10,   # "DISCLAIMER"
    0x13ecaa4: 47,   # "TUNE FPS, RESOLUTION AND HEAT IN THE EDIT MENU"
    0x13e8324: 49,   # "NOT FOR SALE  -  FREE TO DISTRIBUTE WITH CREDITS"
    0x13e4038: 18,   # "DEVELOPER: ELITEMV"
}


# The engine only waits for earlier GPU writes when it believes some are pending; the lists of
# lights per screen tile are then read while still being written (square patches on Adreno 830).
# NOP the "not pending, skip the barrier" branch. virtual address -> original b.ne instruction
BARRIER_ALWAYS = {
    0x0a556e28: 'gxn::Encoder::prepare_dispatch()',
    0x09eac0a8: 'gxn::Encoder::begin_pass()',
}
ARM64_NOP = 0xd503201f


def file_offset(data, address):
    table = struct.unpack_from('<Q', data, 32)[0]
    for i in range(struct.unpack_from('<H', data, 56)[0]):
        kind, _, offset, start, _, size = struct.unpack_from('<IIQQQQ', data, table + 56 * i)
        if kind == 1 and start <= address < start + size:
            return offset + address - start
    raise SystemExit(f"address {address:#x} is not in the library")


def patch_barriers(data):
    for address, name in BARRIER_ALWAYS.items():
        off = file_offset(data, address)
        old = struct.unpack_from('<I', data, off)[0]
        if old != ARM64_NOP and old & 0xff00001f != 0x54000001:  # b.ne
            raise SystemExit(f"{name}: unexpected instruction {old:#x}, not patching")
        struct.pack_into('<I', data, off, ARM64_NOP)
        print(f"  barrier always on in {name} ({old:#x} at {off:#x})")


def patch(filepath):
    with open(filepath, 'rb') as f:
        data = bytearray(f.read())

    print(f"Loaded {filepath}: {len(data)} bytes")
    total = 0

    patch_barriers(data)

    # Patch functions
    for off, (name, patch_type) in FUNCTION_PATCHES.items():
        if patch_type == 'mov_w0_0+ret':
            data[off:off + 4] = ARM64_MOV_W0_0
            data[off + 4:off + 8] = ARM64_RET
        else:
            data[off:off + 4] = ARM64_RET
        print(f"  Patched {name} at {off:#x}")
        total += 1

    # Zero kEnc watermark data
    data[KENC_OFFSET:KENC_OFFSET + KENC_SIZE] = b'\x00' * KENC_SIZE
    print(f"  Zeroed kEnc watermark at {KENC_OFFSET:#x}")
    total += 1

    # Zero g_shown
    data[G_SHOWN_OFFSET] = 0
    print(f"  Zeroed g_shown at {G_SHOWN_OFFSET:#x}")
    total += 1

    # Null strings
    for off, length in STRINGS_TO_NULL.items():
        if off + length <= len(data):
            data[off:off + length] = b'\x00' * length
            total += 1
    print(f"  Nulled {len(STRINGS_TO_NULL)} text strings")

    with open(filepath, 'wb') as f:
        f.write(data)

    print(f"\nTotal patches: {total}")


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <libsekiro.so>")
        sys.exit(1)
    patch(sys.argv[1])
