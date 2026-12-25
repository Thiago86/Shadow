#!/usr/bin/env python3
"""Make up a small scene (floor, wall, a figure and five point lights) for harness.cpp.

    scene.py outdir [good|nofalloff|noradiusterm|nodepth|both|spotfar|badculldepth]

good          consistent light data
nofalloff     the light's attenuation terms (offsets 12 and 28) are zero
noradiusterm  only the 1/r^2 term (offset 12) is zero
nodepth       the lighting shader (not the culling one) reads depth 0 everywhere
both          nofalloff and nodepth together
spotfar       the spot lights' reach is huge, so they never fall off with distance
badculldepth  the culling shader (not the lighting one) reads a wrong depth everywhere
crowd         many small point lights scattered over the room (lots of lights per tile)
"""
import os, sys
import numpy as np

W, H = 1560, 720
NEAR, FAR = 0.1, 1000.0
P11 = 1 / np.tan(np.radians(43) / 2)
P00 = P11 / (W / H)
PITCH, EYE = np.radians(16), 2.6  # camera tilted down, height above the floor
# world position (floor at y = 0), culling radius, colour
LIGHTS = [((0.3, 1.0, 4.2), 1.9, (1.0, 0.75, 0.25)), ((-2.3, 0.6, 5.0), 2.0, (0.25, 1.0, 0.35)),
          ((2.5, 0.6, 5.2), 2.1, (0.25, 1.0, 0.35)), ((0.0, 0.3, 3.4), 1.3, (1.0, 0.2, 0.15)),
          ((-1.2, 2.4, 12.5), 1.2, (1.0, 0.55, 0.15))]


def to_view(p):
    x, y, z = p[0], p[1] - EYE, p[2]
    c, s = np.cos(PITCH), np.sin(PITCH)
    return (x, y * c + z * s, -y * s + z * c)


# spot lights: world position, direction, half angle in degrees, range, colour
SPOTS = [((-1.4, 2.8, 6.5), (0.0, -1.0, -0.25), 32, 4.0, (0.3, 0.5, 1.0)),
         ((3.2, 1.6, 7.5), (-0.8, -0.55, 0.0), 26, 4.5, (1.0, 0.4, 0.9))]


def spot_row(pos, aim, half, reach, colour):
    s = np.array(to_view(pos))
    d = np.array(to_view(np.add(pos, aim))) - s
    d /= np.linalg.norm(d)
    u = np.cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < .9 else (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    t = np.tan(np.radians(half))
    plane = lambda n: (*n, -float(np.dot(n, s)))
    centre = s + d * reach / 2
    radius = np.hypot(reach / 2, reach * t)
    row = np.zeros(48, np.float32)
    row[0:4] = (*s, reach)
    row[4:8] = (*(np.array(colour) * .5), 1 / reach)
    row[8:11] = np.array(colour) * 3
    row[12], row[13] = .3, .5
    row[16:20], row[20:24] = plane(u / t), plane(v / t)
    row[24:28], row[28:32] = plane(d), plane(d)
    row[33], row[34] = centre[2] - radius, centre[2] + radius
    row[36:40] = (*centre, radius)
    return row


def main(out, mode):
    os.makedirs(out, exist_ok=True)
    save = lambda name, a: a.astype(a.dtype).tofile(os.path.join(out, name))
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = ((xs + .5) / W * 2 - 1) / P00
    dy = (1 - (ys + .5) / H * 2) / P11
    c, sn = np.cos(PITCH), np.sin(PITCH)
    # A back wall at world z = 14, the floor at world y = 0 and a standing figure at z = 4.6.
    z = (14.0 / np.maximum(c + dy * sn, 1e-3)).astype(np.float32)
    normal = np.zeros((H, W, 3), np.float32) + (0, -sn, -c)
    down = sn - dy * c
    floor = np.where(down > 1e-4, EYE / np.maximum(down, 1e-4), 1e9)
    hit = floor < z
    z[hit], normal[hit] = floor[hit], (0, c, -sn)
    figure_z = 4.6 / (c + dy * sn)
    height = EYE + figure_z * (dy * c - sn)
    figure = (np.abs(dx * figure_z) < .3) & (height > 0) & (height < 1.75) & (figure_z < z)
    z[figure], normal[figure] = figure_z[figure], (0, -sn, -c)

    def rgba(a):
        t = np.zeros((H, W, 4), np.float32)
        t[..., :a.shape[2]] = a
        return t
    depth = FAR / (FAR - NEAR) * (1 - NEAR / z)
    flat = lambda *v: np.broadcast_to(np.array(v, np.float32), (H, W, len(v)))
    save('t_depth_cs.bin', rgba(np.full_like(depth[..., None], .5) if mode == 'badculldepth' else depth[..., None]))
    save('t_depth.bin', rgba(depth[..., None] * (0 if mode in ('nodepth', 'both') else 1)))
    save('t_normal.bin', rgba(normal * .5 + .5))
    save('t_rough.bin', rgba(flat(.3, .2)))
    save('t_albedo.bin', rgba(flat(.7, .7, .7)))
    save('t_ao.bin', rgba(flat(1, 1, 1)))

    lights = list(LIGHTS)
    if mode == 'crowd':
        rng = np.random.default_rng(1)
        for _ in range(60):
            lights.append(((rng.uniform(-5, 5), rng.uniform(.1, 2.5), rng.uniform(3, 13.5)),
                           rng.uniform(.5, 2.5), tuple(rng.uniform(.1, 1, 3))))
    points = np.zeros((len(lights), 52), np.float32)
    for row, (pos, radius, colour) in zip(points, lights):
        row[0:3] = to_view(pos)
        row[3] = 0 if mode in ('nofalloff', 'noradiusterm', 'both') else 1 / radius ** 2
        row[4:7] = np.array(colour) * .5
        row[7] = 0 if mode in ('nofalloff', 'both') else 1 / radius
        row[8:11] = np.array(colour) * 2
        row[12], row[13] = .3, .5
        row[15] = radius
    save('points.bin', points)
    spots = np.stack([spot_row(*l) for l in SPOTS])
    if mode == 'spotfar':
        spots[:, 3], spots[:, 7] = 1e6, 1e-6
    save('spots.bin', spots)

    u = lambda a: np.frombuffer(np.array(a, np.uint32).tobytes(), np.float32)[0]
    zrow3 = (0, 0, -(FAR - NEAR) / (NEAR * FAR), 1 / NEAR)
    cs = np.zeros((20, 4), np.float32)
    cs[2], cs[3] = (0, 0, 0, 1), zrow3
    cs[7] = (W, H, 1 / W, 1 / H)
    cs[13][0], cs[14][1] = P00, P11
    cs[17] = [u(len(lights)), 0, u(len(SPOTS)), u(100000)]
    cs[18] = (NEAR, FAR, 1.0, 0.0)
    cs[19] = [u(32), u(2), 0, 0]
    save('cs_cb0.bin', cs)
    ps = np.zeros((18, 4), np.float32)
    ps[0], ps[1], ps[2], ps[3] = (1 / P00, 0, 0, 0), (0, 1 / P11, 0, 0), (0, 0, 0, 1), zrow3
    ps[4], ps[5], ps[6] = (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0)
    save('ps_cb0.bin', ps)
    b8 = np.zeros((63, 4), np.float32)
    b8[56] = [u(32), u((W + 31) // 32), 0, 0]
    b8[62][2] = 1.0
    save('ps_cb8.bin', b8)

main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'good')
