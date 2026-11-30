from PIL import Image
from collections import Counter
import pathlib

for name in ("gateway.png", "landing.png"):
    p = pathlib.Path("preview") / name
    im = Image.open(p).convert("RGB")
    w, h = im.size
    small = im.resize((w // 4, h // 4))
    px = list(small.getdata())
    colors = Counter(px)
    top = colors.most_common(5)
    uniq = len(colors)
    # 统计「非背景色」像素占比，判断是否空白
    bg = top[0][0]
    non_bg = sum(c for col, c in colors.items() if col != bg)
    print(f"--- {name} ---")
    print(f"  尺寸: {w}x{h}")
    print(f"  色数: {uniq}  主色: {top[0][0]} 占 {top[0][1]/(len(px))*100:.1f}%")
    print(f"  非主色像素占比: {non_bg/len(px)*100:.1f}%  -> {'有内容' if non_bg/len(px) > 0.02 else '疑似空白!'}")
    print(f"  前5色: {[c for c,_ in top]}")
