#!/usr/bin/env python3
"""
Builds the two shaders app/java/.../LightFix.java puts into the engine's shader cache:

    light.spv   native/light.frag, in place of the game's deferred light shader
    cull.spv    the game's own light culling shader, from the player's shader_cache.bin, which undoes
                test builds that had another one

    fix_light_shader.py shader_cache.bin apk_extracted/assets/fix

They go into the APK's assets and are never committed.
Needs glslangValidator, spirv-opt and spirv-val.
"""
import os
import struct
import subprocess
import sys
import tempfile

CULL = 0x33b1cc41b147ba79
SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'native', 'light.frag')
# GLSL.std.450: FMin, FMax and FClamp may return a NaN; NMin, NMax and NClamp give the other value,
# as Direct3D does. GLSL has no name for them.
NUMBERS = {37: 79, 40: 80, 43: 81}


def cached(cache, key):
    """The SPIR-V of the shader with this hash."""
    with open(cache, 'rb') as f:
        data = f.read()
    at = data.find(struct.pack('<Q', key)) - 8
    assert at >= 0 and data[at:at + 4] == b'SNSC', 'shader not in the cache'
    size, = struct.unpack_from('<I', data, at + 4)
    words, = struct.unpack_from('<I', data, at + 40)
    end = at + 24 + size
    spirv = data[end - 4 * words:end]
    assert spirv[:4] == struct.pack('<I', 0x07230203)
    return spirv


def light(out):
    with tempfile.TemporaryDirectory() as work:
        path = os.path.join(work, 'light.spv')
        subprocess.check_call(['glslangValidator', '--quiet', '-V', SOURCE, '-o', path])
        with open(path, 'rb') as f:
            words = list(struct.unpack('<%dI' % (os.path.getsize(path) // 4), f.read()))
        at = 5
        while at < len(words):
            if words[at] & 0xffff == 12:                    # OpExtInst
                words[at + 4] = NUMBERS.get(words[at + 4], words[at + 4])
            at += words[at] >> 16
        with open(path, 'wb') as f:
            f.write(struct.pack('<%dI' % len(words), *words))
        subprocess.check_call(['spirv-opt', '-O', path, '-o', out])
    subprocess.check_call(['spirv-val', '--target-env', 'vulkan1.1', out])


if __name__ == '__main__':
    cache, folder = sys.argv[1:3]
    os.makedirs(folder, exist_ok=True)
    light(os.path.join(folder, 'light.spv'))
    with open(os.path.join(folder, 'cull.spv'), 'wb') as f:
        f.write(cached(cache, CULL))
