from PIL import Image, ImageChops
import pathlib
a = Image.open("preview/gateway.png").convert("RGB")
b = Image.open("preview/empty.png").convert("RGB")
print("gateway", a.size, "empty", b.size)
if a.size == b.size:
    diff = ImageChops.difference(a, b)
    bbox = diff.getbbox()
    px = list(diff.convert("L").getdata())
    changed = sum(1 for v in px if v > 12)
    print(f"不同像素: {changed} / {len(px)} = {changed/len(px)*100:.1f}%")
    print(f"差异区域: {bbox}")
    # 结果表区域（页面 y≈380..900）单独统计
    w, h = a.size
    region = diff.crop((0, 360, w, min(h, 920))).convert("L")
    rp = list(region.getdata())
    rc = sum(1 for v in rp if v > 12)
    print(f"结果表区域差异: {rc/len(rp)*100:.1f}%  -> {'有搜到结果' if rc/len(rp) > 0.01 else '无差异'}")
else:
    print("尺寸不同，跳过差分")
