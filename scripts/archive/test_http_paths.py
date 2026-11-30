"""测试：带 cf_clearance cookie 的纯 HTTP 能不能过 zlib.pro；以及跳板站是否免盾。"""
import io, json, ssl, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

# 读导出的 cookie
def load_netscape(path):
    jar = {}
    try:
        for line in open(path, encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            p = line.rstrip("\n").split("\t")
            if len(p) >= 7:
                jar[p[5]] = p[6]
    except FileNotFoundError:
        pass
    return jar

jar = load_netscape("data/zlib-home/cookies-zlib.txt")
print("导出的 cookie:", list(jar.keys()) or "(无)")

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def get(url, cookie="", ua=UA, timeout=20):
    h = {"User-Agent": ua, "Accept": "text/html,*/*", "Accept-Language": "zh-CN,zh;q=0.9"}
    if cookie:
        h["Cookie"] = cookie
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout, context=ctx) as r:
            return r.status, dict(r.headers), r.read(6000)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), (e.read(2000) if hasattr(e, "read") else b"")
    except Exception as e:
        return None, {}, str(e).encode()

ck = "; ".join(f"{k}={v}" for k, v in jar.items())

tests = [
    ("https://zlib.pro/line.php?id=21865", "zlib.pro line（带 cookie）", ck),
    ("https://zlib.pro/quick.php", "zlib.pro quick（带 cookie）", ck),
    ("https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=93578", "跳板站（无 cookie）", ""),
]
for url, desc, cookie in tests:
    st, hd, body = get(url, cookie)
    txt = body.decode("utf-8", "replace")
    is_cf = "just a moment" in txt.lower() or "正在验证" in txt or "cf-chl" in txt
    print("=" * 70)
    print(f"{desc}")
    print(f"  {url}")
    print(f"  status={st} len={len(txt)} cloudflare={is_cf} server={hd.get('Server','')}")
    # 找链路目标
    import re
    hits = re.findall(r"https?://[a-zA-Z0-9.\-]+\.(?:ru|sk|gd|pro|xyz|dev|com|cc|is|li|fm|gs)[^\s\"'<>]*", txt)
    uniq = []
    for h_ in hits:
        if h_ not in uniq and "cloudflare" not in h_ and "google" not in h_:
            uniq.append(h_)
    if uniq:
        print("  抽到链接:")
        for u in uniq[:8]:
            print("    ", u[:130])
    if is_cf:
        print("  -> 被盾挡")
