"""把真实可用入口加进网关账号池，并验证搜索。"""
import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8091"

def api(path, data=None, timeout=60):
    url = BASE + path
    if data is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(url, data=json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

print("=== 加入账号池 ===")
r = api("/api/pool/account", {"id": "fin101", "domain": "https://zh.fin101.ru",
                              "label": "zlib.pro 线路实测可用"})
print(" ", r)

print()
print("=== 池体检 ===")
p = api("/api/pool", timeout=120)
for a in p["accounts"]:
    pr = a.get("profile") or {}
    print(f"  {a['id']}: ok={a['ok']} domain={a.get('domain','')[:40]}")
    if pr:
        print(f"      email={pr.get('email')} 额度={pr.get('downloadsToday')}/{pr.get('downloadLimit')}")

print()
print("=== 用真入口搜索（走 zlib CLI）===")
try:
    s = api("/api/search", {"query": "三体", "count": 3, "ext": ["epub"]}, timeout=120)
    print("  ok=", s.get("ok"), " account=", s.get("account"), " 条数=", len(s.get("results") or []))
    for b in (s.get("results") or [])[:3]:
        print(f"    {b.get('id')} | {b.get('title','')[:40]} | {b.get('author','')[:20]} | {b.get('extension')}")
    if not s.get("ok"):
        print("  raw:", (s.get("raw") or "")[:400])
except Exception as e:
    print("  失败:", type(e).__name__, str(e)[:300])
