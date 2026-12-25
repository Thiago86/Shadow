#!/usr/bin/env python3
"""
Diagnostic for the square light patches: the screen is split in three strips (1560 px wide
render), separated by white lines, each building the point/spot lights in a different way.

    left    the current fix
    middle  the pixel shader ignores the tile lists and walks the light buffers
    right   the culling shader skips its screen-column test (every light in every tile)

    light_split_test.py shader_cache.bin apk_extracted/assets/fix
Output is derived from game data and is never committed.
"""
import os, re, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fix_light_shader as fix

CULL = 0x33b1cc41b147ba79
LEFT, RIGHT = 520, 1040

def sub(glsl, pattern, replacement, count=1):
    glsl, n = re.subn(pattern, replacement, glsl)
    assert n == count, (pattern, n)
    return glsl

def pixel(glsl):
    mid = f'(gl_FragCoord.x >= {LEFT}.0 && gl_FragCoord.x < {RIGHT}.0)'
    # light counts of the tile: replace with the size of the light buffers
    glsl = sub(glsl, r'( +)(_219 = uvec4\(_219\.x, _219\.y, _219\.z, \(_256\.yyyy & uvec4\(65535u\)\)\.w\);\n)',
               rf'\1\2\1if {mid} _219.w = min(uint(_42._m0.length()) / 52u, 128u);' '\n')
    glsl = sub(glsl, r'( +)(_69 = uvec4\(_69\.x, \(_69\.yyyy >> \(uvec4\(16u\) & uvec4\(31u\)\)\)\.y, _69\.z, _69\.w\);\n)',
               rf'\1\2\1if {mid} _69.y = min(uint(_46._m0.length()) / 48u, 128u);' '\n')
    # light index: the loop counter instead of the list entry
    for var, counter in (('_318', '_307'), ('_307', '_296')):
        glsl = sub(glsl, rf'( +)({var} = uvec4\({var}\.x, {var}\.y, {var}\.z, uvec4\(_34\._m0\[(_\d+)\], .*\n)',
                   rf'\1\2\1if {mid} {var}.w = {counter}.w | 65536u;' '\n')
    glsl = sub(glsl, r'if \(_69\.xxxx\.x != 0u\)(\s*\{\s*discard;)', rf'if (_69.xxxx.x != 0u && !{mid})\1')
    end = '    _57 = uvec4(_57.x, _57.y, _57.z, uvec4(1065353216u).w);\n'
    assert glsl.count(end) == 1
    return glsl.replace(end, end + f"""    if (abs(gl_FragCoord.x - {LEFT}.0) < 2.0 || abs(gl_FragCoord.x - {RIGHT}.0) < 2.0)
        _55 = floatBitsToUint(vec4(4.0, 4.0, 4.0, 1.0));
""")

def compute(glsl):
    right = f'(gl_WorkGroupID.x * _15._m0[19u].y >= {RIGHT}u)'
    # point lights: the four column planes
    glsl = sub(glsl, r'if \(_119\.wwww\.x != 0u\)(\n +\{\n +_119 = uvec4\(_119\.x, _119\.y, _119\.z, floatBitsToUint\(uintBitsToFloat\(_122\.zzzz\))',
               rf'if (_119.wwww.x != 0u || {right})\1')
    glsl = sub(glsl, r'( +)(_109 = uvec4\(mix\(_716\.zzzz, _119\.wwww, .*\n)',
               rf'\1\2\1if {right} _109.x |= 32768u;' '\n')
    # spot lights
    glsl = sub(glsl, r'if \(_122\.xxxx\.x != 0u\)(\n +\{\n +uint _\d+ = \(\(_119\.wwww\.x \* 192u\) \+ 128u\))',
               rf'if (_122.xxxx.x != 0u || {right})\1')
    glsl = sub(glsl, r'( +)(_122 = uvec4\(mix\(_716\.xxxx, _122\.yyyy, .*\n)',
               rf'\1\2\1if {right} _122.x |= 32768u;' '\n')
    return glsl

def build(cache, shader_hash, stage, change, out):
    with tempfile.TemporaryDirectory() as t:
        a, g, b = (os.path.join(t, n) for n in ('a.spv', 'a.' + stage, 'b.spv'))
        fix.HASH = shader_hash
        open(a, 'wb').write(fix.spirv_of(cache))
        open(g, 'w').write(change(subprocess.check_output(['spirv-cross', '-V', a], text=True)))
        subprocess.check_call(['glslangValidator', '-V', g, '-o', b])
        subprocess.check_call(['spirv-val', b])
        open(out, 'wb').write(open(b, 'rb').read())

if __name__ == '__main__':
    cache, folder = sys.argv[1:3]
    os.makedirs(folder, exist_ok=True)
    build(cache, fix.HASH, 'frag', lambda s: pixel(fix.patch(s)), os.path.join(folder, 'light.spv'))
    build(cache, CULL, 'comp', compute, os.path.join(folder, 'cull.spv'))
