import io, json, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
B = "http://127.0.0.1:8090"

def req(path, data=None, t=120):
    r = urllib.request.Request(B + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"} if data is not None else {})
    try:
        with urllib.request.urlopen(r, timeout=t) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_raw": e.read(200).decode()}

print("=== 池现状 ===")
st, d = req("/api/pool", t=180)
for a in d.get("accounts") or []:
    pr = a.get("profile") or {}
    print(f"  {a['id']:<18} ok={str(a['ok']):<5} session={str(a.get('hasSession')):<5} 剩={pr.get('daily_remaining')}")

print()
print("=== 搜索仍正常（真实数据）===")
st, s = req("/api/search", {"query": "三体", "count": 3})
print(f"  ok={s.get('ok')} account={s.get('account')} 条数={len(s.get('results') or [])}")
for b in (s.get("results") or [])[:3]:
    print(f"    {b.get('id')}  {(b.get('title') or '')[:38]}")

print()
print("=== quick-add 幂等（重复加同一域名）===")
for i in range(2):
    st, r = req("/api/pool/quick-add", {"domain": "https://article.sk", "tryProvision": False})
    print(f"  第{i+1}次: HTTP {st} account={r.get('account')} total={r.get('total')}")

print()
print("=== 非法域名 ===")
for bad in ("", "abc", "http://"):
    st, r = req("/api/pool/quick-add", {"domain": bad, "tryProvision": False})
    print(f"  {bad!r:<8} -> HTTP {st}")
