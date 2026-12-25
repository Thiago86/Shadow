#!/usr/bin/env python3
"""Turn harness output into a picture and count visible steps along the tile grid.

    view.py scene_dir picture.png
"""
import sys
import numpy as np
from PIL import Image

W, H = 1560, 720

def light(d):
    load = lambda n: np.fromfile(f'{d}/{n}', np.float32).reshape(H, W, 4)[..., :3]
    return load('out0.bin') + load('out1.bin')

def tile_steps(d, img):
    """Pixels on a tile border where the light jumps although the surface there is continuous."""
    lum = img.mean(2)
    surf = np.fromfile(f'{d}/t_normal.bin', np.float32).reshape(H, W, 4)[..., :3]
    z = np.fromfile(f'{d}/t_depth_cs.bin', np.float32).reshape(H, W, 4)[..., 0]
    z = 0.1 * 1000 / (1000 - z * 999.9)
    count = 0
    for axis in (0, 1):
        l, n, zz = (np.swapaxes(a, 0, axis) for a in (lum, surf, z))
        for b in range(32, l.shape[0] - 1, 32):
            jump = np.abs(l[b] - l[b - 1])
            around = np.maximum(np.abs(l[b - 1] - l[b - 2]), np.abs(l[b + 1] - l[b]))
            same = np.all(np.abs(n[b] - n[b - 1]) < 1e-3, -1) & (np.abs(zz[b] - zz[b - 1]) < .3)
            count += int(np.sum(same & (jump - around > 0.006)))
    return count

if __name__ == '__main__':
    d, out = sys.argv[1:3]
    img = light(d)
    print('tile-border steps:', tile_steps(d, img))
    n = np.fromfile(f'{d}/t_normal.bin', np.float32).reshape(H, W, 4)[..., :3]
    base = (n[..., 1:2] > .9) * .02 + .02
    c = np.nan_to_num(img + base)
    c = np.clip(c / (1 + c), 0, 1) ** (1 / 2.2)
    Image.fromarray((c * 255).astype(np.uint8)).save(out)
