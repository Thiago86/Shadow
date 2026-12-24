"""make_icon.py <icon.png> <apktool dir>: launcher icons that keep the whole picture inside Android's mask."""
import sys
import numpy as np
from PIL import Image, ImageDraw

src = Image.open(sys.argv[1]).convert("RGBA")
ys, xs = np.nonzero(np.array(src)[:, :, 3] > 40)
# centre and radius of the visible pixels
cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
radius = np.hypot(xs - cx, ys - cy).max()
BIG = 1728  # 108 dp x 16


def layer(safe_dp):
    scale = safe_dp * 16 / radius
    art = src.resize((round(src.width * scale), round(src.height * scale)), Image.LANCZOS)
    out = Image.new("RGBA", (BIG, BIG))
    out.alpha_composite(art, (round(BIG / 2 - cx * scale), round(BIG / 2 - cy * scale)))
    return out


fg = layer(35)  # the mask shows at least a 36 dp radius
legacy = layer(52)
for name, k in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
    folder = f"{sys.argv[2]}/res/mipmap-{name}"
    fg.resize((round(108 * k),) * 2, Image.LANCZOS).save(f"{folder}/ic_launcher_fg.png")
    legacy.resize((round(48 * k),) * 2, Image.LANCZOS).save(f"{folder}/ic_launcher.png")

# preview: the visible 72 dp under a squircle like Samsung's
if len(sys.argv) > 3:
    view = Image.new("RGBA", (BIG, BIG), "black")
    view.alpha_composite(fg)
    view = view.crop((288, 288, 1440, 1440))
    mask = Image.new("L", view.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 1151, 1151), 400, fill=255)
    out = Image.new("RGBA", view.size, (110, 120, 135, 255))
    out.paste(view, (0, 0), mask)
    out.resize((432, 432), Image.LANCZOS).save(sys.argv[3])
