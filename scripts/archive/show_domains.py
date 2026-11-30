import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
with urllib.request.urlopen("http://127.0.0.1:8091/api/domains", timeout=20) as r:
    d = json.loads(r.read().decode())
print("可用域名:", d.get("ok"))
print("检查数:", len(d.get("checked") or []))
print("采集时间:", d.get("finishedAt"))
print("历史次数:", d.get("historyCount"))
print()
print("逐个:")
for c in d.get("checked") or []:
    print(f"  {'OK ' if c.get('ok') else 'NO '} {c['domain']:<40} {c.get('verdict')}")
print()
e = d.get("entries") or {}
for host, info in e.items():
    print(f"入口 {host}: {len(info.get('accounts') or [])} 个账号, 官方域名 {len(info.get('officialDomains') or [])} 个")
