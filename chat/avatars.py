"""Random avatar per user, by gender. Drop files named girl<N>.(png|jpg|jpeg|webp) or boy<N>.(png|jpg|jpeg|webp)
into chat/static/img/ (e.g. girl1.jpg, girl2.jpg, boy7.png). They join the random pool automatically, no restart needed.
girl.png / boy.png (no number) are reserved for the home page hero."""
import random, re
from pathlib import Path
IMG = Path(__file__).parent / "static" / "img"
EXT = r"(png|jpe?g|webp)"

def pool(gender):
    pre = "girl" if gender == "Female" else "boy"
    if not IMG.is_dir(): return []
    return [f"img/{p.name}" for p in IMG.iterdir() if re.fullmatch(rf"{pre}\d+\.{EXT}", p.name, re.I)]

def pick(gender):
    items = pool(gender); return random.choice(items) if items else ""

def valid(a):
    return isinstance(a, str) and bool(re.fullmatch(rf"img/(girl|boy)\d+\.{EXT}", a, re.I)) and (IMG / a[4:]).is_file()
