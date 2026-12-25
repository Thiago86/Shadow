#!/usr/bin/env python3
"""
Build the fixed deferred-light pixel shader from the player's own shader_cache.bin.

Every light is made to end inside the sphere the culling shader used to choose its screen tiles.
The game lists lights per 32x32 tile; a light that is still bright at the edge of those tiles
(its own fall-off terms missing or wrong) shows as flat coloured squares. scripts/lighttest
reproduces that with the game's shaders on a CPU Vulkan driver. A light that evaluates to NaN/Inf
is also dropped on its own instead of blacking out the pixel. The output is derived from game
data: it goes into the APK assets and is never committed.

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

# A light may not reach past the sphere (centre, radius) its tiles were chosen from. "within" bounds
# it in 3D; "edge" fades it out at the sphere's outline on screen, which holds even if the
# pixel's depth is wrong. Both leave a correctly lit pixel as it was, except at the very rim.
BOUNDS = '''float outline(vec3 centre, float radius2, vec3 p, float sharpness)
{
    vec3 ray = normalize(p);
    float along = max(dot(centre, ray), 0.0);
    float across2 = max(dot(centre, centre) - along * along, 0.0);
    return clamp(sharpness * (1.0 - across2 / radius2), 0.0, 1.0);
}

// Whether boundedLight / boundedSpot below come out 0 for this pixel: tested first, from only the
// light's position and radius, so a light that can't reach the pixel costs almost nothing.
bool pointMisses(vec3 centre, float radius, vec3 p)
{
    float radius2 = radius * radius;
    vec3 away = centre - p;
    return radius2 > 0.0 && dot(p, p) > 0.0 && dot(away, away) >= radius2;
}

bool spotMisses(vec3 centre, float radius, vec3 p)
{
    float radius2 = radius * radius;
    float along = max(dot(centre, normalize(p)), 0.0);
    return radius2 > 0.0 && dot(p, p) > 0.0 && max(dot(centre, centre) - along * along, 0.0) >= radius2;
}

float boundedLight(float window, vec3 centre, float radius, vec3 p)
{
    float radius2 = radius * radius;
    if (!(radius2 > 0.0) || !(dot(p, p) > 0.0)) return window;
    vec3 away = centre - p;
    float within = clamp(1.0 - dot(away, away) / radius2, 0.0, 1.0);
    return min(window, within) * outline(centre, radius2, p, 4.0);
}

float boundedSpot(float window, vec3 centre, float radius, vec3 p)
{
    float radius2 = radius * radius;
    if (!(radius2 > 0.0) || !(dot(p, p) > 0.0)) return window;
    return window * outline(centre, radius2, p, 8.0);
}

'''


def components(statement):
    """Split '_1 = uvec4(a, b, c, d);' into ('_1', [a, b, c, d])."""
    target, value = statement.split(' = ', 1)
    assert value.startswith('uvec4(') and value.endswith(');'), statement
    parts, depth, part = [], 0, ''
    for c in value[6:-2]:
        depth += (c == '(') - (c == ')')
        if c == ',' and depth == 0:
            parts.append(part.strip())
            part = ''
        else:
            part += c
    return target, parts + [part.strip()]


def skip_if(glsl, at, condition, indent):
    """Leave the light's loop iteration at `at` when `condition` holds, for a light that adds
    nothing to the pixel. Uses the loop's own "skip this light" statements."""
    skip = list(re.finditer(r'if \((_\d+)\.(?:wwww\.x|w) == 0u\)\n +\{\n((?: +_\d+ = uvec4\(.*;\n){2,4}) +continue;\n', glsl[:at]))[-1]
    steps = [line.strip() for line in skip.group(2).splitlines()]
    # Nothing those statements read may have changed since the top of the iteration.
    reads, produced, written = set(), set(), set()
    for step in steps:
        target, parts = components(step)
        for c, part in zip('xyzw', parts):
            if part != f'{target}.{c}':
                for name, swizzle in re.findall(r'(_\d+)\.([xyzw]+)', part):
                    reads |= {f'{name}.{x}' for x in swizzle} - produced
                produced.add(f'{target}.{c}')
    for statement in re.findall(r'_\d+(?:\.\w+)? = .*;', glsl[skip.end():at]):
        target = statement.split(' = ', 1)[0]
        if '.' in target:
            written |= {f'{target.split(".")[0]}.{x}' for x in target.split('.')[1]}
        elif statement.split(' = ', 1)[1].startswith('uvec4('):
            name, parts = components(statement)
            written |= {f'{name}.{c}' for c, part in zip('xyzw', parts if len(parts) == 4 else [''] * 4)
                        if part != f'{name}.{c}'}
        else:
            written |= {f'{target}.{c}' for c in 'xyzw'}
    assert reads and not reads & written, (reads, written)
    body = ''.join(f'{indent}    {step}\n' for step in steps)
    return (glsl[:at] + f'{indent}if ({condition})\n{indent}{{\n'
            f'{body}{indent}    continue;\n{indent}}}\n' + glsl[at:])


def bound_lights(glsl):
    def vec3(buffer, base, first):
        return 'uintBitsToFloat(uvec3(%s))' % ', '.join(
            f'{buffer}._m0[{base} + {first + i}u]' for i in range(3))

    # The view-space position of the pixel: the vector both light loops subtract the lights from.
    position = re.search(r'floatBitsToUint\(\(-uintBitsToFloat\((_\d+)\.xyzx\)\) \+ uintBitsToFloat\(_\d+\.xyzx\)\);', glsl)
    assert position
    p = f'uintBitsToFloat({position.group(1)}.xyz)'

    # Point lights (208 bytes): position at 0, culling radius at 60.
    base = re.search(r'uint (_\d+) = \(\(_\d+\.wwww\.x \* 208u\) \+ 0u\) >> 2u;', glsl).group(1)
    buffer = re.search(r'uvec4\((_\d+)\._m0\[%s\]' % base, glsl).group(1)
    window = re.search(r'vec4 (_\d+) = \(\(-uintBitsToFloat\((_\d+)\.wwww\)\) \* uintBitsToFloat\(_\d+\.wwww\)\) \+ uintBitsToFloat\(uvec4\(1065353216u\)\);\n'
                       r'(?:.*\n){3}( +)\2 = uvec4\(\2\.x, \2\.y, \2\.z, floatBitsToUint\(mix.*\)\.w\);\n', glsl)
    assert window
    w, indent = window.group(2), window.group(3)
    bounded = (f'{indent}{w}.w = floatBitsToUint(boundedLight(uintBitsToFloat({w}.w), {vec3(buffer, base, 0)}, '
               f'uintBitsToFloat({buffer}._m0[{base} + 15u]), {p}));\n')
    glsl = glsl[:window.end()] + bounded + glsl[window.end():]
    glsl = skip_if(glsl, window.end() + len(bounded), f'uintBitsToFloat({w}.w) <= 0.0', indent)
    first = re.search(r'uint %s = .*\n' % base, glsl).end()
    glsl = skip_if(glsl, first, f'pointMisses({vec3(buffer, base, 0)}, '
                   f'uintBitsToFloat({buffer}._m0[{base} + 15u]), {p})', indent)

    # Spot lights (192 bytes): the sphere the culling shader tests is at offset 144.
    base = re.search(r'uint (_\d+) = \(\(_\d+\.wwww\.x \* 192u\) \+ 0u\) >> 2u;', glsl).group(1)
    buffer = re.search(r'uvec4\((_\d+)\._m0\[%s\]' % base, glsl).group(1)
    window = re.search(r'vec4 (_\d+) = uintBitsToFloat\((_\d+)\.wwww\);\n +vec4 (_\d+) = uintBitsToFloat\(uvec4\(0u\)\);\n'
                       r'( +)\2 = uvec4\(\2\.x, \2\.y, \2\.z, floatBitsToUint\(mix\(mix\(max\(\1, \3\).*\n',
                       glsl[glsl.index(f'uint {base} = '):])
    assert window
    at = glsl.index(f'uint {base} = ') + window.end()
    w, indent = window.group(2), window.group(4)
    bounded = (f'{indent}{w}.w = floatBitsToUint(boundedSpot(uintBitsToFloat({w}.w), {vec3(buffer, base, 36)}, '
               f'uintBitsToFloat({buffer}._m0[{base} + 39u]), {p}));\n')
    glsl = glsl[:at] + bounded + glsl[at:]
    glsl = skip_if(glsl, at + len(bounded), f'uintBitsToFloat({w}.w) <= 0.0', indent)
    first = re.search(r'uint %s = .*\n' % base, glsl).end()
    glsl = skip_if(glsl, first, f'spotMisses({vec3(buffer, base, 36)}, '
                   f'uintBitsToFloat({buffer}._m0[{base} + 39u]), {p})', indent)
    print('bounded the point and spot lights; those that miss the pixel or are dark are skipped')
    return glsl.replace('void _60()', BOUNDS + 'void _60()')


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
    # The culling shader lists every light that reaches the tile's screen column, sets bit 15 on
    # those inside the tile's depth range and counts them; the pixel shader skips the others, and
    # the whole tile when that count is 0. A wrong depth range therefore leaves square holes. A
    # light outside the range adds nothing anyway (it is bounded below), so use every listed
    # light: read the count of listed lights (offset 4) for the tile test, not the marked (8).
    glsl, counts = re.subn(r'\* 12u\) \+ 8u\) >> 2u;', '* 12u) + 4u) >> 2u;', glsl)
    assert counts == 1
    glsl, flags = re.subn(r'& uvec4\(32768u\)\)\.w', r'& uvec4(65535u)).w', glsl)
    print(f'ignored {flags} depth flags')
    assert flags == 2
    glsl = bound_lights(glsl)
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
