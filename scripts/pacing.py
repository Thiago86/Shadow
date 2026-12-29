"""
Builds native/*.c and native/entry.S and patches them into libsekiro.so: even frame pacing on
screen, a FRAME-RATE LIMIT that applies without a restart and steps down to what the phone can
hold, no drawing in the background, screen images no larger than the picture, and less work for
the processor (large pages, cheaper virtual calls, all the fast cores in use, events and locks
that only wake the threads they are for, command buffers that are used again).

Needs clang, ld.lld and llvm-objcopy.
"""

import os
import shutil
import struct
import subprocess
import tempfile

NATIVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'native')

# where the new code goes (pacing.ld) and the end of the room for it: the bodies of startup::draw
# and startup::show_message, patched to a plain return, and of the functions replaced below
CAVES = {
    '.cave': (0x11b0df10, 0x11b0eb94), '.cave2': (0x11b0d268, 0x11b0df08),
    '.enter': (0x9e156f0, 0x9e158f4), '.leave': (0x9e171ac, 0x9e17278), '.wait': (0x9e47b94, 0x9e4824c),
    '.spin': (0x9eb5358, 0x9eb5434), '.reset': (0x9eec640, 0x9eec75c), '.set': (0x9fec228, 0x9fec380),
    '.signal': (0xa0ab79c, 0xa0ab884), '.release': (0xa168f18, 0xa1690c8), '.acquire': (0x11ac4bcc, 0x11ac4f90),
    '.trim': (0x11ac4f94, 0x11ac51ec),
}
CAVE = CAVES['.cave'][0]
STATE, STATE_END = 0x12361000, 0x12362000   # the variables (pacing.ld)
BSS_END = 0x123601a8                # where the engine's own end

SN_LOG, MENU_TAIL, IMMEDIATE_LOCK = 0x11ad933c, 0x11b0a73c, 0xa2cbe30
MMAP, PLACE_MAIN_THREAD, SYSCONF = 0x11b3e5d0, 0x11adf51c, 0x11b3e5f0

# (address, instruction before, entry point, 'b' or 'bl'); a number stands for a branch to it
HOOKS = (
    (0x11aa040c, '00013fd6', 'present_entry', 'bl'),          # blr x8: vkQueuePresentKHR
    (0x11aaea88, '00013fd6', 'create_device_entry', 'bl'),    # blr x8: vkCreateDevice
    (0x0a536fbc, '81000054', 'limiter_entry', 'b'),           # b.ne in sn_fps_limit
    (0x11b0a5dc, SN_LOG, 'cap_changed', 'bl'),                # in the menu
    (0x11b0ad18, MENU_TAIL, 'menu_tail_entry', 'b'),          # to the menu's shared bl sn_log
    (0x11a9ffc4, IMMEDIATE_LOCK, 'wait_entry', 'bl'),         # at the start of Present
    (0x11aa0b84, '00013fd6', 'capabilities_entry', 'bl'),     # blr x8: vkGet...CapabilitiesKHR
    (0x11afdc58, PLACE_MAIN_THREAD, 'place_main_thread', 'bl'),  # as the game's main thread starts
    (0x11ad48e0, MMAP, 'big_table', 'bl'),                    # in sn_dispatch_add
    (0x11ad4e10, MMAP, 'big_table', 'bl'),                    # in sn_dispatch_add_nat_table
    (0x09e32518, '54fc9fc8', 'native_call_entry', 'b'),       # stlr x20, [x2]
    (0x09e325dc, '48fc9fc8', 'state_call_entry', 'b'),        # stlr x8, [x2]
    (0x09ee2e34, '48fc9fc8', 'state_jump_entry', 'b'),        # stlr x8, [x2]
    (0x11a4c8bc, 'fd7bbea9', 'span_entry', 'b'),              # stp x29, x30 in sn_pass_span
    (0x0a41e13c, '741640f9', 'forget_entry', 'b'),            # ldr x20, [x19, #0x28] in CloseHandle
    (0x11a79824, '636542bd', 'sampler_entry', 'bl'),          # ldr s3, [x11, #0x264]
    (0x09e313f4, '0a2b40b9', 'job_entry', 'bl'),              # ldr w10, [x24, #0x28]
    (0x09f8c470, 'c0023fd6', 'segment_entry', 'b'),           # blr x22 in begin_segment
)
# where GetSystemInfo and the like ask for the number of processors
HOOKS += tuple((address, SYSCONF, 'processors', 'bl') for address in (
    0x11aeb7d0, 0x11af070c, 0x11af07a4, 0x11af08f0, 0x11af0b88, 0x11af0c94, 0x11af0da4, 0x11af0e78,
    0x11af1010, 0x11af10e8, 0x11af1158, 0x11af11b8, 0x11af120c))
# the same, for functions of the engine that native/sync.c and native/pools.c have new versions of
REPLACED = (
    (0x09e47b90, 'fd7bbaa9', 'wait_objects', 'b'),
    (0x0a0ab798, 'fd7bbea9', 'signal_object', 'b'),           # k_signal_locked
    (0x09fec224, 'ffc301d1', 'set_event', 'b'),
    (0x09eec63c, 'fd7bbda9', 'reset_event', 'b'),
    (0x0a168f14, 'ff8302d1', 'release_semaphore', 'b'),
    (0x09e156ec, 'fd7bbca9', 'enter_critical_section', 'b'),
    (0x09e171a8, 'fd7bbda9', 'leave_critical_section', 'b'),
    (0x09eb5354, 'ff8301d1', 'spin_lock', 'b'),
    (0x11ac51ec, 'ff4302d1', 'give_back', 'b'),               # gxn::list_pool_release
    (0x11ac4f90, 'ff8302d1', 'report_pools', 'b'),            # gxn::cb_report
)
# (address, instruction before, instruction after)
PATCHES = (
    # gxn::list_pool_acquire: no pool until the list needs one (mov x0, xzr; ret)
    (0x11ac4bc4, 'ff0303d1', 'e0031faa'),
    (0x11ac4bc8, 'fd7b06a9', 'c0035fd6'),
    # com_addref: no order with other memory needed to count a reference (ldaddal -> ldadd)
    (0x09e158fc, '2801e8b8', '280128b8'),
    # ovl::draw: the buttons' texture is as large as the screen's images, not half (asr #1 -> #0)
    (0x09f897c0, '087d0113', '087d0013'),
    (0x09f897c8, '297d0113', '297d0013'),
    # dxgi::Present: the times for the log every 100 frames, not every 600 (b.hi -> nop)
    (0x11aa06a8, 'a8160054', '1f2003d5'),
    # the resolutions in the menu: 360, 480, 576 and 720 instead of 480, 576, 648 and 720
    (0x013d0a90, 'e0010000', '68010000'),
    (0x013d0a94, '40020000', 'e0010000'),
    (0x013d0a98, '88020000', '40020000'),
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
        for source, size in (('entry.S', '-O2'), ('pacing.c', '-O2'), ('screen.c', '-O2'),
                             ('boost.c', '-Os'), ('sync.c', '-Os'), ('pools.c', '-Os')):
            objects.append(os.path.join(work, source + '.o'))
            subprocess.run([clang, '--target=aarch64-linux-android29', '-march=armv8.2-a+rcpc', size, '-ffreestanding',
                            '-fno-pic', '-fno-pie', '-fno-builtin', '-fno-stack-protector',
                            '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall',
                            '-ffunction-sections',
                            '-c', os.path.join(NATIVE, source), '-o', objects[-1]], check=True)
        elf = os.path.join(work, 'pacing.elf')
        subprocess.run([tool('ld.lld'), '-T', os.path.join(NATIVE, 'pacing.ld'), '-e', 'present_entry',
                        '--no-pie', '-z', 'norelro', *objects, '-o', elf], check=True)
        headers = subprocess.run([tool('llvm-objdump'), '-h', elf], check=True, capture_output=True, text=True)
        starts = {parts[1]: int(parts[3], 16) for parts in map(str.split, headers.stdout.splitlines())
                  if len(parts) > 4 and parts[1] in CAVES}
        assert starts == {section: start for section, (start, _) in CAVES.items()}, starts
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
    assert symbols['shared'] == STATE, hex(symbols['shared'])
    for section, (start, end) in CAVES.items():
        assert start + len(code[section]) <= end, (section, hex(len(code[section])))
    return code, symbols


def patch(data, file_offset):
    code, symbols = build()

    for address in (0x11b0df08, 0x11b0d260):
        at = file_offset(data, address)
        assert data[at:at + 4] == struct.pack('<I', 0xd65f03c0), 'startup screens must be a plain return'

    changes = [(address, before, branch(address, symbols[name], kind == 'bl'), kind == 'bl')
               for address, before, name, kind in HOOKS + REPLACED]
    changes += [(address, before, bytes.fromhex(after), True) for address, before, after in PATCHES]
    for address, before, new, link in changes:
        at = file_offset(data, address)
        old = bytes.fromhex(before) if isinstance(before, str) else branch(address, before, link)
        assert data[at:at + 4] in (old, new), (hex(address), data[at:at + 4].hex())
        data[at:at + 4] = new

    for section, (start, end) in CAVES.items():
        assert not any(start <= address < end for address, *_ in changes), section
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
    print(f'  frame pacing, self-adjusting limit, background pause, screen images, large pages, '
          f'events and locks, command buffers ({sum(map(len, code.values()))} bytes of code)')
