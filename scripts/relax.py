"""
Cheaper memory accesses in the translated game code.

The PC processor shows every write to the other cores in program order. To copy that, the
translator made nearly every write of the game a store-release (stlr), many reads a
load-acquire (ldapr), and put a full barrier (dmb ish) before each unaligned write. ARM cores
pay for that at every single access: the write waits until all the earlier ones are done.

The order only matters where threads talk to each other, and there the game uses critical
sections, events and interlocked instructions, which keep their own ordering. So here:

- In the functions that use most of the CPU (the linker placed them together), and that contain
  no interlocked instruction, reads and writes become plain ones. Writes of small constants stay
  ordered: that is how a flag is raised, a state changes or a spin lock is released.
- In the rest of the code only the two halves of a 16 byte (SSE) write and writes of SSE values
  change. They carry matrices and positions, not signals.
- Reads whose result nobody uses are left out.

Box64, which runs the same game on phones, does without this ordering altogether by default.
"""

import bisect
import re
import struct

import numpy as np

# The functions the port's author found to be the busiest, sorted by use instead of by address.
HOT = (0x9e102c4, 0xa81a000)
TEXT = (0x2aed6a0, 0x11b3e000)
# calls that mean "this function waits for another thread"
SPIN = (0x11adaa6c, 0xaabd0bc, 0x9eb5354)   # sn_pause, its long branch, sn_native_spinlock

DMB, NOP = 0xd5033bbf, 0xd503201f
RDTSC_ISB = 0x9e1d9e8                       # sn_op_rdtsc: the game's profiler reads the clock often


def is_ldapr(x):
    return (x & 0x3ffffc00) == 0x38bfc000


def is_stlr(x):
    return (x & 0x3ffffc00) == 0x089ffc00


def is_atomic(x):
    """LSE atomics, compare and swap, exclusive and load-acquire (ldar) instructions."""
    return ((((x & 0x3b200c00) == 0x38200000) & ~is_ldapr(x)) | ((x & 0x3fa07c00) == 0x08a07c00)
            | ((x & 0xbfa07c00) == 0x08207c00) | ((x & 0x3f800000) == 0x08000000)
            | ((x & 0x3ffffc00) == 0x08dffc00))


def functions(data):
    """(start, end) of every translated function, from the symbol table."""
    table, = struct.unpack_from('<Q', data, 40)
    size, count, names = struct.unpack_from('<HHH', data, 58)
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, table + size * i) for i in range(count)]
    symtab = next(s for s in sections if s[1] == 2)
    strings = sections[symtab[6]][4]
    kind = np.dtype([('name', '<u4'), ('info', 'u1'), ('other', 'u1'), ('section', '<u2'),
                     ('value', '<u8'), ('size', '<u8')])
    symbols = np.frombuffer(data, kind, symtab[5] // 24, symtab[4])
    symbols = symbols[((symbols['info'] & 15) == 2) & (symbols['size'] > 0)]
    name = re.compile(rb'[nf]_[0-9a-f]{9}\0')
    found = set()
    for offset, value, length in zip(symbols['name'].tolist(), symbols['value'].tolist(),
                                     symbols['size'].tolist()):
        if name.match(data, strings + offset):
            found.add((value, value + length))
    return sorted(found)


def written(x):
    """The general registers an instruction writes, as far as the values looked at here go."""
    if (x & 0x1c000000) == 0x10000000 or (x & 0x0e000000) == 0x0a000000:    # data processing
        return (x & 31,)
    if (x & 0x3a000000) == 0x28000000 and (x >> 22) & 1 and not (x >> 26) & 1:           # ldp
        return (x & 31, (x >> 10) & 31)
    if (x & 0x3a000000) == 0x38000000 and (x >> 22) & 3 and not (x >> 26) & 1:           # ldr
        return (x & 31,)
    if from_vector(x):
        return (x & 31,)
    return ()


def from_vector(x):
    """fmov from a floating point register, mov from half of a vector register."""
    return (x & 0x7f3ffc00) in (0x1e260000, 0x1e260000 | 0x60000000) or (x & 0xffbffc00) == 0x9e260000 \
        or (x & 0xbfe0fc00) == 0x0e003c00


def is_constant(x):
    """movz, movn, mov of a bit pattern."""
    return ((x & 0x1f800000) == 0x12800000 and (x >> 29) & 3 in (0, 2)) or (x & 0x7f8003e0) == 0x320003e0


def is_branch(x):
    return (x & 0x7c000000) == 0x14000000 or (x & 0xff000000) == 0x54000000 \
        or (x & 0x7c000000) == 0x34000000 or (x & 0xfe000000) == 0xd6000000


def source(code, at, register):
    """What a register holds at an instruction: 'zero', 'constant', 'vector' or 'other'."""
    if register == 31:
        return 'zero'
    for i in range(at - 1, max(0, at - 80) - 1, -1):
        x = code[i]
        if register < 18 and ((x & 0xfc000000) == 0x94000000 or (x & 0xfffffc1f) == 0xd63f0000):
            return 'other'                          # a call may have changed it
        if register in written(x):
            if (x & 0x7f800000) == 0x72800000:      # movk: the rest of a longer constant
                continue
            return 'constant' if is_constant(x) else 'vector' if from_vector(x) else 'other'
    return 'other'


def places(code, at, register):
    """The address in a register as (register, offset), to see which writes go side by side."""
    for i in range(at - 1, max(0, at - 40) - 1, -1):
        x = code[i]
        if register in written(x):
            if (x & 0xffc00000) == 0x91000000:      # add, immediate
                return (register, 0), ((x >> 5) & 31, (x >> 10) & 0xfff)
            break
    return (register, 0),


def on_stack(code, at, register, defined):
    """Whether an address was made from the game's stack pointer (at 0x20 in the processor state)."""
    for _ in range(8):
        before = defined.get(register, ())
        i = bisect.bisect_left(before, at) - 1
        if i < 0:
            return False
        at = before[i]
        x = code[at]
        if (x & 0xff800000) in (0x91000000, 0xd1000000):                # add or sub, immediate
            register = (x >> 5) & 31
        elif (x & 0xffe0ffe0) == 0xaa0003e0:                            # mov
            register = (x >> 16) & 31
        else:
            return (x & 0xfffffc00) == 0xf9401000 and (x >> 5) & 31 in (0, 19)
    return False


def definitions(code):
    found = {}
    for i, x in enumerate(code):
        for register in written(x):
            found.setdefault(register, []).append(i)
    return found


def plain_store(x):
    """(register, base, offset, bytes) of a write, or None. Register -1: from a vector register."""
    size = x >> 30
    if (x & 0x3e000000) == 0x3c000000 and ((x >> 22) & 3 == 0 or (x >> 22) & 3 == 2 and size == 0) \
            or (x & 0xbf400000) == 0x0d000000:      # str of b, h, s, d or q; st1 of one element
        return -1, (x >> 5) & 31, None, 0
    if (x & 0x3fc00000) == 0x39000000:
        return x & 31, (x >> 5) & 31, ((x >> 10) & 0xfff) << size, 1 << size
    if (x & 0x3fe00c00) == 0x38000000:              # stur
        offset = (x >> 12) & 0x1ff
        return x & 31, (x >> 5) & 31, offset - 512 if offset > 255 else offset, 1 << size
    if (x & 0x3fe00c00) == 0x38200800:              # str with a register offset
        return x & 31, (x >> 5) & 31, None, 1 << size
    return None


def patch(data, file_offset):
    base = file_offset(data, TEXT[0]) - TEXT[0]
    assert base == 0, 'the code is expected at the same place in the file and in memory'
    words = np.frombuffer(data, '<u4', (TEXT[1] - TEXT[0]) // 4, TEXT[0]).copy()
    first = TEXT[0] // 4

    # functions where threads meet: with interlocked instructions, or waiting in a loop
    index = np.nonzero((words & 0xfc000000) == 0x94000000)[0]
    offset = (words[index] & 0x3ffffff).astype(np.int64)
    offset = np.where(offset & (1 << 25), offset - (1 << 26), offset)
    target = (index + first + offset) * 4
    waits = is_atomic(words)
    waits[index[np.isin(target, SPIN)]] = True
    waits = np.concatenate(([0], np.cumsum(waits)))

    load, store = is_ldapr(words), is_stlr(words)
    barrier = words == DMB
    result = words & 31
    unused = ((result == 31) & ((words >> 26) & 1 == 0) & ((words >> 22) & 3 != 0)
              & (((words & 0x3b000000) == 0x39000000) | ((words & 0x3b200c00) == 0x38000000)
                 | ((words & 0x3b200c00) == 0x38200800))
              & ~(((words >> 30) == 3) & ((words >> 22) & 3 == 2)))      # prfm
    busy = np.concatenate(([0], np.cumsum(load | store | barrier | unused)))

    count = dict.fromkeys(('reads', 'writes', 'barriers', 'unused', 'kept', 'functions', 'left'), 0)
    after = words.copy()
    for start, end in functions(data):
        a, b = start // 4 - first, end // 4 - first
        if a < 0 or b > len(words) or busy[a] == busy[b]:
            continue
        if waits[a] != waits[b]:
            count['left'] += 1
            continue
        hot = HOT[0] <= start < HOT[1]
        count['functions'] += 1
        code = words[a:b].tolist()
        after_code = after[a:b]

        for i in np.nonzero(unused[a:b])[0].tolist():
            after_code[i] = NOP
            count['unused'] += 1
        for i in np.nonzero(load[a:b])[0].tolist():
            x = code[i]
            if x & 31 == 31:
                after_code[i] = NOP
                count['unused'] += 1
            elif hot and x >> 30:                   # one byte reads look at flags: still ordered
                after_code[i] = x & 0xc0000000 | 0x39400000 | x & 0x3ff
                count['reads'] += 1

        defined = definitions(code) if hot else {}

        def relaxed(at, value, size, half, address):
            """Whether a write can go without the order."""
            what = 'vector' if value < 0 else source(code, at, value)
            if half or what == 'vector':
                return True
            if not hot:
                return False
            if what == 'zero' or what == 'constant' and size < 8:
                return on_stack(code, at, address, defined)
            return True

        # aligned writes
        stores, sides = [], {}
        for i in np.nonzero(store[a:b])[0].tolist():
            x = code[i]
            stores.append((i, x, places(code, i, (x >> 5) & 31)))
            if x >> 30 == 3:
                for register, offset in stores[-1][2]:
                    sides.setdefault((register, offset), []).append(i)
        for i, x, where in stores:
            half = x >> 30 == 3 and any(j != i and abs(j - i) <= 8 for register, offset in where
                                        for beside in (offset - 8, offset + 8)
                                        for j in sides.get((register, beside), ()))
            if relaxed(i, x & 31, 1 << (x >> 30), half, (x >> 5) & 31):
                after_code[i] = x & 0xc0000000 | 0x39000000 | x & 0x3ff
                count['writes'] += 1
            else:
                count['kept'] += 1

        # unaligned writes: a barrier, then a plain one
        slow = []
        for i in np.nonzero(barrier[a:b])[0].tolist():
            for j in range(i + 1, min(i + 12, len(code))):
                x = code[j]
                if is_branch(x) or x == DMB:
                    break
                write = plain_store(x)
                if write:
                    if write[1] not in (19, 31):    # not the processor state or the stack
                        slow.append((i, j, write))
                        break
                elif (x & 0x0a000000) == 0x08000000 and ((x >> 5) & 31) not in (19, 31):
                    break                           # another kind of access
        for i, j, (value, register, offset, size) in slow:
            half = size == 8 and offset is not None and any(
                abs(k - j) <= 8 and other[1] == register and other[2] is not None
                and abs(other[2] - offset) == 8 and other[3] == 8 for _, k, other in slow)
            if relaxed(j, value, size, half, register):
                after_code[i] = NOP
                count['barriers'] += 1

    isb = RDTSC_ISB // 4 - first
    assert after[isb] in (0xd5033fdf, NOP), hex(after[isb])
    after[isb] = NOP

    data[TEXT[0]:TEXT[0] + 4 * len(words)] = after.tobytes()
    print('  game code: {reads} reads and {writes} writes without waiting, {barriers} barriers and '
          '{unused} unused reads less ({kept} writes stay ordered, {left} functions untouched)'.format(**count))
    return words, after
