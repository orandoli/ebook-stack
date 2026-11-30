import io, json, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8091"

def api(path, data=None, timeout=60):
    req = urllib.request.Request(BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

print("=== 1. 触发采集（3 次）===")
r = api("/api/harvest", {"count": 3, "workers": 2})
print(" ", r)

print()
print("=== 2. 轮询进度 ===")
for i in range(30):
    time.sleep(2)
    st = api("/api/harvest-state")
    s = st["state"]
    print(f"  [{i*2}s] running={s.get('running')} accounts={s.get('accounts')} ok={len(s.get('ok') or [])}")
    if not s.get("running"):
        break

print()
print("=== 3. 最终状态 ===")
st = api("/api/harvest-state")
s = st["state"]
print("  账号:", s.get("accounts"), " 命中率:", s.get("yieldRate"))
print("  可用域名:", s.get("ok"))
print("  已入池:", s.get("fed"))
print("  存储:", s.get("store"))
if s.get("error"):
    print("  错误:", s["error"])

print()
print("=== 4. 域名清单接口 ===")
d = api("/api/domains")
print("  可用:", d.get("ok"))
print("  检查:", len(d.get("checked") or []))
for c in (d.get("checked") or [])[:4]:
    print(f"    {'OK' if c.get('ok') else 'NO'} {c['domain']:<40} {c.get('verdict')}")

print()
print("=== 5. 账号库接口 ===")
a = api("/api/accounts")
print("  累计:", a.get("count"))
for h, v in (a.get("hosts") or {}).items():
    print(f"    {h}: {v['count']} 个")
