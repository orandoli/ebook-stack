"""验证 zh.fin101.ru 是不是真 Z-Library EAPI 入口。"""
import io, json, ssl, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, "zweb")
import os
os.environ.setdefault("HOME", os.path.abspath("tests/.probehome"))

TARGET = "https://zh.fin101.ru"
KEY = os.environ["EBOOK_DEBUG_USER_KEY"]
UID = os.environ["EBOOK_DEBUG_USER_ID"]

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def get(url, ua="Go-http-client/2.0", cookie=None, timeout=20):
    h = {"User-Agent": ua, "Accept": "application/json, */*"}
    if cookie: h["Cookie"] = cookie
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, dict(r.headers), r.read(3000)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), (e.read(1500) if hasattr(e, "read") else b"")
    except Exception as e:
        return None, {}, str(e).encode()

cookie = f"remix_userid={UID}; remix_userkey={KEY}"

for path, desc in [
    ("/eapi/info/domains", "EAPI 域名信息"),
    ("/eapi/user/profile", "EAPI 账号信息（需登录）"),
    ("/", "首页"),
]:
    print("=" * 70)
    print(f"{desc}: {TARGET}{path}")
    st, hd, body = get(TARGET + path, cookie=cookie)
    print(f"  status={st}  server={hd.get('Server','')}  ct={hd.get('Content-Type','')[:40]}")
    txt = body.decode("utf-8", "replace")
    print(f"  body[:400]={txt[:400]}")
    if txt.strip().startswith("{"):
        try:
            j = json.loads(txt)
            print(f"  JSON keys: {list(j.keys())[:10]}")
        except Exception as e:
            print(f"  JSON parse fail: {e}")
