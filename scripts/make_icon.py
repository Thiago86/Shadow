"""make_icon.py <icon.png> <apktool dir>: transparent launcher icons with the whole picture."""
import os
import sys
from PIL import Image

src = Image.open(sys.argv[1]).convert("RGBA")
for name, size in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    src.resize((size, size), Image.LANCZOS).save(f"{sys.argv[2]}/res/mipmap-{name}/ic_launcher.png")

# An adaptive icon is always masked and filled behind, so only the plain PNGs stay.
adaptive = f"{sys.argv[2]}/res/mipmap-anydpi/ic_launcher.xml"
if os.path.exists(adaptive):
    os.remove(adaptive)
