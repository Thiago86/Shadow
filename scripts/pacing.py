"""
Builds native/*.c and native/entry.S and patches them into libsekiro.so: even frame pacing on
screen, a FRAME-RATE LIMIT that applies without a restart and steps down to what the phone can
hold, and command buffers that are reused instead of destroyed and created in every frame.

Needs clang, ld.lld and llvm-objcopy.
"""

import os
import shutil
import struct
import subprocess
import tempfile

NATIVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'native')

# unused code: the bodies of startup::draw and startup::show_message, patched to a plain return
CAVES = {'.cave': (0x11b0df10, 0x11b0eb94), '.cave2': (0x11b0d264, 0x11b0df08)}
CAVE = CAVES['.cave'][0]
STATE_END = 0x12400000              # the variables start at 0x12361000 (pacing.ld)
BSS_END = 0x123601a8                # where the engine's own end

SN_LOG, MENU_TAIL = 0x11ad933c, 0x11b0a73c
POOL_ACQUIRE, POOL_RELEASE = 0x11ac4bc4, 0x11ac51ec

# (address, instruction before, entry point, 'b' or 'bl'); a number stands for a branch to it
HOOKS = (
    (0x11aa040c, '00013fd6', 'present_entry', 'bl'),          # blr x8: vkQueuePresentKHR
    (0x11aaea88, '00013fd6', 'create_device_entry', 'bl'),    # blr x8: vkCreateDevice
    (0x0a536fbc, '81000054', 'limiter_entry', 'b'),           # b.ne in sn_fps_limit
    (0x11b0a5dc, SN_LOG, 'cap_changed', 'bl'),                # in the menu
    (0x11b0ad18, MENU_TAIL, 'menu_tail_entry', 'b'),          # to the menu's shared bl sn_log
    (0x09f8c470, 'c0023fd6', 'take_buffer', 'bl'),            # blr x22: vkAllocateCommandBuffers
    (0x09f7b2bc, POOL_RELEASE, 'give_buffers', 'bl'),         # in release_list
)
# (address, instruction before, instruction after)
PATCHES = (
    (0x09e84bec, POOL_ACQUIRE, '200080d2'),    # ensure_list: a list has no pool (mov x0, #1)
    (0x09f8c474, '400e0034', 'e0fdff34'),      # begin_segment: take_buffer counts new buffers
)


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
    """Returns the code for each cave and the address of each of the functions."""
    clang = tool('clang')
    with tempfile.TemporaryDirectory() as work:
        objects = []
        for source in ('entry.S', 'pacing.c', 'cmdbuf.c'):
            objects.append(os.path.join(work, source + '.o'))
            subprocess.run([clang, '--target=aarch64-linux-android29', '-O2', '-ffreestanding',
                            '-fno-pic', '-fno-pie', '-fno-builtin', '-fno-stack-protector',
                            '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall',
                            '-ffunction-sections',
                            '-c', os.path.join(NATIVE, source), '-o', objects[-1]], check=True)
        elf = os.path.join(work, 'pacing.elf')
        subprocess.run([tool('ld.lld'), '-T', os.path.join(NATIVE, 'pacing.ld'), '-e', 'present_entry',
                        '--no-pie', '-z', 'norelro', *objects, '-o', elf], check=True)
        code = {}
        for section in CAVES:
            raw = os.path.join(work, section + '.bin')
            subprocess.run([tool('llvm-objcopy'), '-O', 'binary', '--only-section=' + section,
                            elf, raw], check=True)
            with open(raw, 'rb') as f:
                code[section] = f.read()
        symbols = {}
        listing = subprocess.run([tool('llvm-nm'), '-S', elf], check=True, capture_output=True,
                                 text=True)
        for line in listing.stdout.splitlines():
            parts = line.split()
            symbols[parts[-1]] = int(parts[0], 16)
            if parts[-2] in 'bB' and len(parts) == 4:          # a variable and its size
                assert int(parts[0], 16) + int(parts[1], 16) <= STATE_END, parts
    assert symbols['present_entry'] == CAVE, hex(symbols['present_entry'])
    for section, (start, end) in CAVES.items():
        assert start + len(code[section]) <= end, (section, hex(len(code[section])))
    return code, symbols


def patch(data, file_offset):
    code, symbols = build()

    for address in (0x11b0df08, 0x11b0d260):
        at = file_offset(data, address)
        assert data[at:at + 4] == struct.pack('<I', 0xd65f03c0), 'startup screens must be a plain return'

    changes = [(address, before, branch(address, symbols[name], kind == 'bl'), kind == 'bl')
               for address, before, name, kind in HOOKS]
    changes += [(address, before, bytes.fromhex(after), True) for address, before, after in PATCHES]
    for address, before, new, link in changes:
        at = file_offset(data, address)
        old = bytes.fromhex(before) if isinstance(before, str) else branch(address, before, link)
        assert data[at:at + 4] in (old, new), (hex(address), data[at:at + 4].hex())
        data[at:at + 4] = new

    for section, (start, end) in CAVES.items():
        at = file_offset(data, start)
        data[at:at + len(code[section])] = code[section]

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
    assert start + size in (BSS_END, STATE_END), hex(start + size)
    struct.pack_into('<Q', data, last + 40, STATE_END - start)
    print(f'  frame pacing, self-adjusting limit, command buffer reuse ({sum(map(len, code.values()))} bytes of code)')
