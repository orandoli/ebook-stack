import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
B = "http://127.0.0.1:8090"

print("=== 26h2.tech 为什么没进池 ===")
req = urllib.request.Request(B + "/api/probe", data=json.dumps({"domain": "https://26h2.tech"}).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=90) as r:
    p = json.loads(r.read().decode())
print(f"  判定: {p['verdict']}  ok={p['ok']}")
print(f"  说明: {p.get('detail','')[:120]}")
for c in p.get("checks", []):
    print(f"    [{c['step']}] status={c.get('status')} {c.get('verdict','')} {str(c.get('error',''))[:60]}")

print()
print("=== 用池里两个可用账号各搜一次 ===")
for acc in ("86110101-xyz", "zh-fin101-ru"):
    req = urllib.request.Request(B + "/api/search",
        data=json.dumps({"query": "python", "count": 2, "account": acc}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        s = json.loads(r.read().decode())
    print(f"  {acc}: ok={s.get('ok')} account={s.get('account')} 条数={len(s.get('results') or [])}")
    for b in (s.get("results") or [])[:2]:
        print(f"      {b.get('id')}  {(b.get('title') or '')[:40]}")
