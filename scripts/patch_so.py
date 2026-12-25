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

import pacing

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


# The Steam stand-in answers ISteamUser::BLoggedOn with 1, so the game tries to reach its
# servers. This is the address of that answer in kSteamAnswers.
STEAM_LOGGED_ON = 0x122108e8


def file_offset(data, vaddr):
    table, = struct.unpack_from('<Q', data, 32)
    for i in range(struct.unpack_from('<H', data, 56)[0]):
        kind, _, off, start, _, size = struct.unpack_from('<IIQQQQ', data, table + 56 * i)
        if kind == 1 and start <= vaddr < start + size:
            return off + vaddr - start
    raise SystemExit(f'{vaddr:#x} is not in the file')


def patch_offline(data):
    off = file_offset(data, STEAM_LOGGED_ON)
    value, = struct.unpack_from('<Q', data, off)
    if value not in (0, 1):
        raise SystemExit('unexpected value for BLoggedOn, different library?')
    struct.pack_into('<Q', data, off, 0)
    print('  Steam reports: not logged on')


# touch::on_input clears the "controller present" byte on every screen touch (strb wzr, [x0,
# #0x134]); XInputGetState then answers ERROR_DEVICE_NOT_CONNECTED and the game drops the pad.
PAD_FORGET = 0x11affdd4
# The same answer was given from boot until the first pad button or stick (cmp w8, #1; b.ne).
# The game looks for its pad while it starts, so report the controller as connected from the
# start; with nothing pressed it sends no input.
PAD_UNSEEN = 0x11acc048


def patch_pad(data):
    nop = bytes.fromhex('1f2003d5')
    for address, old in ((PAD_FORGET, '1fd00439'), (PAD_UNSEEN, '21feff54')):
        at = file_offset(data, address)
        assert data[at:at + 4] in (bytes.fromhex(old), nop), data[at:at + 4].hex()
        data[at:at + 4] = nop
    print('  controller reported as connected')


# The game tells Android how long each frame's work took (ADPF hint session), and Android sets
# the CPU clocks from that. dxgi::Present reported the frame time minus every wait of its thread,
# including waits for the other threads and the GPU, so a slow frame could look like an easy one
# and get a lower clock. Now only the frame limiter's Sleep is left out (blocked_ns returns that
# counter alone), and the target asked for is 85% of the frame, to keep some headroom.
PACING = (
    (0x11aa1388, '2001088b', 'e00315aa'),  # blocked_ns: add x0, x9, x8 -> mov x0, x21
    (0x11a9fcc4, '09409952', '09109f52'),  # target: 1e9 / cap -> 850e6 / cap (low half)
    (0x11a9fccc, '4973a772', '2955a672'),  # (high half)
)


def patch_pacing(data):
    for address, old, new in PACING:
        at = file_offset(data, address)
        assert data[at:at + 4] in (bytes.fromhex(old), bytes.fromhex(new)), data[at:at + 4].hex()
        data[at:at + 4] = bytes.fromhex(new)
    print('  frame work reported to Android includes waits; 15% headroom')


# The engine can note where the presenting thread waits and which thread ends each wait, and
# logs it every 600 frames. It was only done when a file named "wait_sites" existed.
WAIT_SITES = (0x11ad9c54, 'e9179f1a', '29008052')   # cset w9, eq -> mov w9, #1


def patch_wait_sites(data):
    address, old, new = WAIT_SITES
    at = file_offset(data, address)
    assert data[at:at + 4] in (bytes.fromhex(old), bytes.fromhex(new)), data[at:at + 4].hex()
    data[at:at + 4] = bytes.fromhex(new)
    print('  the log says what the presenting thread waits for')


def patch(filepath):
    with open(filepath, 'rb') as f:
        data = bytearray(f.read())

    print(f"Loaded {filepath}: {len(data)} bytes")
    total = 0
    patch_offline(data)
    total += 1
    patch_pad(data)
    total += 1
    patch_pacing(data)
    total += 1
    patch_wait_sites(data)
    total += 1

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

    # New code goes into startup::draw, patched to a plain return above
    pacing.patch(data, file_offset)
    total += 1

    with open(filepath, 'wb') as f:
        f.write(data)

    print(f"\nTotal patches: {total}")


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <libsekiro.so>")
        sys.exit(1)
    patch(sys.argv[1])
