#!/usr/bin/env python3
"""
Build the fixed deferred-light pixel shader from the player's own shader_cache.bin.

One light that evaluates to NaN/Inf makes the shader output zero for every light on that pixel,
which shows as square patches (the light lists are per screen tile). The fix drops only the bad
value of the bad light. The output is derived from game data: it goes into the APK assets and
is never committed.

    fix_light_shader.py shader_cache.bin apk_extracted/assets/fix/light.spv
Needs spirv-cross, glslangValidator and spirv-val.
"""
import os, re, struct, subprocess, sys, tempfile

HASH = 0x45442886081b3b94

def spirv_of(cache):
    d = open(cache, 'rb').read()
    o = d.find(struct.pack('<Q', HASH)) - 8
    assert o >= 0 and d[o:o + 4] == b'SNSC', 'shader not in the cache'
    size = struct.unpack_from('<I', d, o + 4)[0]
    words = struct.unpack_from('<I', d, o + 40)[0]
    end = o + 24 + size
    spv = d[end - 4 * words:end]
    assert spv[:4] == struct.pack('<I', 0x07230203)
    return spv

def patch(glsl):
    # log2(0) is -inf, and -inf * 0 is NaN.
    glsl, logs = re.subn(r'log2\(uintBitsToFloat\((_\d+)\.wwww\)\)',
                         r'log2(max(uintBitsToFloat(\1.wwww), vec4(1e-37)))', glsl)
    # The values each light adds to the running totals: specular and diffuse, point and spot.
    sums = 0
    def add(pattern, replacement):
        nonlocal glsl, sums
        glsl, n = re.subn(pattern, replacement, glsl)
        assert n == 1, pattern
        sums += 1
    xyz = r'uintBitsToFloat\((_\d+)\.xyzx\)'
    # point lights
    add(r'(_1703 = floatBitsToUint\(' + xyz + r' \+ )' + xyz, r'\1uintBitsToFloat(finite(\3.xyzx))')
    add(r'_1717 = floatBitsToUint\(\(' + xyz + r' \* uintBitsToFloat\((_\d+)\.wwww\)\) \+ ' + xyz + r'\);',
        r'_1717 = floatBitsToUint(uintBitsToFloat(finite(floatBitsToUint(uintBitsToFloat(\1.xyzx) * '
        r'uintBitsToFloat(\2.wwww)))) + uintBitsToFloat(\3.xyzx));')
    # spot lights
    for name in ('_3026', '_3036'):
        add(r'(' + name + r' = floatBitsToUint\(' + xyz + r' \+ )' + xyz, r'\1uintBitsToFloat(finite(\3.xyzx))')
    # The culling shader lists every light that reaches the tile's screen column and sets bit 15
    # on those inside the tile's depth range; the others are skipped. On Adreno that leaves
    # square holes. A light outside the range adds nothing anyway (its attenuation is zero
    # there), so use every listed light.
    glsl, flags = re.subn(r'& uvec4\(32768u\)\)\.w', r'& uvec4(65535u)).w', glsl)
    print(f'ignored {flags} depth flags')
    assert flags == 2
    helper = ('uvec4 finite(uvec4 v)\n{\n    return mix(v, uvec4(0u), '
              'equal(v & uvec4(2139095040u), uvec4(2139095040u)));\n}\n\nvoid _60()')
    assert glsl.count('void _60()') == 1
    print(f'guarded {logs} log2 and {sums} light sums')
    assert logs >= 2 and sums == 4
    return glsl.replace('void _60()', helper)

def diagnose(glsl):
    """Paint every pixel with the light list of its tile: red = point lights, green = spot
    lights, strong blue = the list points outside the index buffer."""
    # The tile's entry is the pair read from the lookup buffer (_38).
    glsl, n = re.subn(r'( +)(uvec4 (_\d+) = uvec4\(_38\._m0\[(_\d+)\], _38\._m0\[\4 \+ 1u\].*\n)',
                      r'\1\2\1tileList = uvec2(\3.x, \3.y);\n\1tileSeen = true;\n', glsl)
    assert n == 1
    end = '    _57 = uvec4(_57.x, _57.y, _57.z, uvec4(1065353216u).w);\n'
    assert glsl.count(end) == 1
    paint = end + """    if (tileSeen)
    {
        uint points = tileList.y & 65535u, spots = tileList.y >> 16u;
        vec3 colour = vec3(float(points) / 6.0, float(spots) / 6.0, 0.15);
        if (tileList.x + points + spots > uint(_34._m0.length()))
            colour = vec3(0.0, 0.0, 4.0);
        _55 = floatBitsToUint(vec4(colour, 1.0));
        _57 = floatBitsToUint(vec4(0.0, 0.0, 0.0, 1.0));
    }
"""
    glsl = glsl.replace(end, paint)
    return glsl.replace('void _60()', 'uvec2 tileList;\nbool tileSeen = false;\n\nvoid _60()')

def main(cache, out, mode=''):
    with tempfile.TemporaryDirectory() as t:
        a, g, b = os.path.join(t, 'a.spv'), os.path.join(t, 'a.frag'), os.path.join(t, 'b.spv')
        open(a, 'wb').write(spirv_of(cache))
        text = subprocess.check_output(['spirv-cross', '-V', a], text=True)
        open(g, 'w').write(diagnose(patch(text)) if mode == 'diag' else patch(text))
        subprocess.check_call(['glslangValidator', '-V', g, '-o', b])
        subprocess.check_call(['spirv-val', b])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, 'wb').write(open(b, 'rb').read())
    # LightFix also wants the culling shader: the original one, which undoes test builds.
    global HASH
    HASH = 0x33b1cc41b147ba79
    open(os.path.join(os.path.dirname(out), 'cull.spv'), 'wb').write(spirv_of(cache))

if __name__ == '__main__':
    main(*sys.argv[1:4])
