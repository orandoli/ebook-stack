"""清理桩账号，只留真实入口；并把可用域名写进 .env。"""
import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8091"
def api(path, data=None, timeout=60):
    req = urllib.request.Request(BASE + path,
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

for aid in ("acc-1", "acc-2", "acc-3"):
    try:
        print("移除", aid, "->", api("/api/pool/remove", {"id": aid}))
    except Exception as e:
        print("移除", aid, "失败:", str(e)[:100])

print()
p = api("/api/pool", timeout=120)
print("剩余账号:")
for a in p["accounts"]:
    pr = a.get("profile") or {}
    print(f"  {a['id']}  ok={a['ok']}  {a.get('domain','')}  额度={pr.get('downloadsToday')}/{pr.get('downloadLimit')}")
