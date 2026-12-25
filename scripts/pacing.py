"""
Builds native/pacing.c and native/entry.S and patches them into libsekiro.so:
even frame pacing on screen, and a FRAME-RATE LIMIT that applies without a restart.

Needs clang, ld.lld and llvm-objcopy.
"""

import os
import shutil
import struct
import subprocess
import tempfile

NATIVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'native')

CAVE = 0x11b0df10                   # the start of the unused startup::draw body
CAVE_END = 0x11b0eb94               # startup::redraw
STATE_END = 0x12362000              # the variables are at 0x12361000 (pacing.ld)

# (address, instruction before, entry point, 'b' or 'bl')
HOOKS = (
    (0x11aa040c, '00013fd6', 'present_entry', 'bl'),          # blr x8: vkQueuePresentKHR
    (0x11aaea88, '00013fd6', 'create_device_entry', 'bl'),    # blr x8: vkCreateDevice
    (0x0a536fbc, '81000054', 'limiter_entry', 'b'),           # b.ne in sn_fps_limit
    (0x11b0a5dc, None, 'cap_changed', 'bl'),                  # bl sn_log in the menu
    (0x11b0ad18, None, 'menu_tail_entry', 'b'),               # b to the menu's shared bl sn_log
)
SN_LOG = 0x11ad933c
MENU_TAIL = 0x11b0a73c


def branch(at, to, link):
    offset = to - at
    assert offset % 4 == 0 and -(1 << 27) <= offset < (1 << 27), hex(offset)
    return struct.pack('<I', (0x94000000 if link else 0x14000000) | (offset >> 2) & 0x3ffffff)


def tool(*names):
    for name in names:
        path = shutil.which(name) or shutil.which(name, path='/usr/lib/llvm-18/bin')
        if path:
            return path
    raise SystemExit(f'{names[0]} not found')


def build():
    """Returns the code for the cave and the address of each of its functions."""
    clang = tool('clang')
    with tempfile.TemporaryDirectory() as work:
        objects = []
        for source in ('entry.S', 'pacing.c'):
            objects.append(os.path.join(work, source + '.o'))
            subprocess.run([clang, '--target=aarch64-linux-android29', '-O2', '-ffreestanding',
                            '-fno-pic', '-fno-pie', '-fno-builtin', '-fno-stack-protector',
                            '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall',
                            '-c', os.path.join(NATIVE, source), '-o', objects[-1]], check=True)
        elf = os.path.join(work, 'pacing.elf')
        subprocess.run([tool('ld.lld'), '-T', os.path.join(NATIVE, 'pacing.ld'), '-e', 'present_entry',
                        '--no-pie', '-z', 'norelro', *objects, '-o', elf], check=True)
        raw = os.path.join(work, 'cave.bin')
        subprocess.run([tool('llvm-objcopy'), '-O', 'binary', '--only-section=.cave', elf, raw],
                       check=True)
        with open(raw, 'rb') as f:
            code = f.read()
        symbols = {}
        listing = subprocess.run([tool('llvm-nm'), elf], check=True, capture_output=True, text=True)
        for line in listing.stdout.splitlines():
            address, _, name = line.split()
            symbols[name] = int(address, 16)
    assert symbols['present_entry'] == CAVE and CAVE + len(code) <= CAVE_END, hex(len(code))
    assert symbols['shown_count'] + 4 <= STATE_END
    return code, symbols


def patch(data, file_offset):
    code, symbols = build()

    ret = file_offset(data, CAVE - 8)
    assert data[ret:ret + 4] == struct.pack('<I', 0xd65f03c0), 'startup::draw must be a plain return'

    for address, before, name, kind in HOOKS:
        at = file_offset(data, address)
        new = branch(address, symbols[name], kind == 'bl')
        if before is None:
            before = branch(address, SN_LOG if kind == 'bl' else MENU_TAIL, kind == 'bl').hex()
        assert data[at:at + 4] in (bytes.fromhex(before), new), (hex(address), data[at:at + 4].hex())
        data[at:at + 4] = new

    at = file_offset(data, CAVE)
    data[at:at + len(code)] = code

    # memory for the variables: extend the last (writable) segment
    table, = struct.unpack_from('<Q', data, 32)
    loads = []
    for i in range(struct.unpack_from('<H', data, 56)[0]):
        entry = table + 56 * i
        kind, = struct.unpack_from('<I', data, entry)
        if kind == 1:
            loads.append(entry)
    last = loads[-1]
    start, = struct.unpack_from('<Q', data, last + 16)
    size, = struct.unpack_from('<Q', data, last + 40)
    assert start + size in (0x123601a8, STATE_END), hex(start + size)
    struct.pack_into('<Q', data, last + 40, STATE_END - start)
    print(f'  frame pacing and live frame-rate limit ({len(code)} bytes of code)')
