"""make_icon.py <icon.png> <apktool dir> [preview.png]
Adaptive icon: the whole picture, over a backdrop taken from its own art so the launcher's shape is not a flat colour."""
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

src = Image.open(sys.argv[1]).convert("RGBA")
res = sys.argv[2] + "/res"
ys, xs = np.nonzero(np.array(src)[:, :, 3] > 40)
cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
radius = np.hypot(xs - cx, ys - cy).max()
BIG = 1728  # 108 dp x 16

scale = 35 * 16 / radius  # the mask shows at least a 36 dp radius
art = src.resize((round(src.width * scale), round(src.height * scale)), Image.LANCZOS)
fg = Image.new("RGBA", (BIG, BIG))
fg.alpha_composite(art, (round(BIG / 2 - cx * scale), round(BIG / 2 - cy * scale)))

# the middle of the picture (sky and coat, no ring or letters), blurred and darkened
w, h = src.size
bg = src.crop((round(w * .25), round(h * .12), round(w * .75), round(h * .62))).convert("RGB")
bg = bg.resize((BIG, BIG), Image.BICUBIC).filter(ImageFilter.GaussianBlur(45))
bg = ImageEnhance.Brightness(bg).enhance(.8).convert("RGBA")

for name, k in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
    folder = f"{res}/mipmap-{name}"
    fg.resize((round(108 * k),) * 2, Image.LANCZOS).save(f"{folder}/ic_launcher_fg.png")
    bg.resize((round(108 * k),) * 2, Image.LANCZOS).save(f"{folder}/ic_launcher_bg.png")
    src.resize((round(48 * k),) * 2, Image.LANCZOS).save(f"{folder}/ic_launcher.png")

os.makedirs(f"{res}/mipmap-anydpi", exist_ok=True)
with open(f"{res}/mipmap-anydpi/ic_launcher.xml", "w") as out:
    out.write('''<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@mipmap/ic_launcher_bg" />
    <foreground android:drawable="@mipmap/ic_launcher_fg" />
</adaptive-icon>
''')

if len(sys.argv) > 3:  # the visible 72 dp under a squircle like Samsung's
    view = bg.copy()
    view.alpha_composite(fg)
    view = view.crop((288, 288, 1440, 1440))
    mask = Image.new("L", view.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 1151, 1151), 400, fill=255)
    out = Image.new("RGBA", view.size, (110, 120, 135, 255))
    out.paste(view, (0, 0), mask)
    out.resize((432, 432), Image.LANCZOS).save(sys.argv[3])
