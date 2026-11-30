import io, json, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

B = "http://127.0.0.1:8090"
def post(p, d, t=600):
    req = urllib.request.Request(B + p, data=json.dumps(d).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode())

print("=== 触发采集（8 次，含 provisioning）===")
print(" ", post("/api/harvest", {"count": 8, "workers": 4}))

for i in range(80):
    time.sleep(4)
    with urllib.request.urlopen(B + "/api/harvest-state", timeout=30) as r:
        s = json.loads(r.read().decode())["state"]
    if not s.get("running"):
        print(f"\n[{i*4}s] 完成")
        print("  账号:", s.get("accounts"), "命中率:", s.get("yieldRate"))
        print("  可用域名:", s.get("ok"))
        print("  入池:", s.get("fed"))
        pf = s.get("provisionFailed") or []
        if pf:
            print("  未入池:")
            for f in pf:
                print(f"    {f.get('host')}: {f.get('reason','')[:70]}")
        if s.get("error"):
            print("  错误:", s["error"])
        break
    else:
        print(f"  [{i*4}s] running...")

print()
print("=== 池状态（关键：session 是否真有了）===")
with urllib.request.urlopen(B + "/api/pool", timeout=180) as r:
    p = json.loads(r.read().decode())
for a in p.get("accounts") or []:
    pr = a.get("profile") or {}
    print(f"  {a['id']:<20} ok={str(a['ok']):<5} hasSession={a.get('hasSession')} "
          f"额度={pr.get('daily_amount')}/{pr.get('daily_allowed')} 剩={pr.get('daily_remaining')}")
