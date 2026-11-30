import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

for path in ("/api/accounts", "/api/domains"):
    with urllib.request.urlopen("http://127.0.0.1:8091" + path, timeout=25) as r:
        d = json.loads(r.read().decode())
    print("=" * 55, path)
    if "count" in d:
        print("  账号库:", d["count"], "个")
        for h, v in (d.get("hosts") or {}).items():
            print(f"    {h}: {v['count']} 个")
    if "ok" in d:
        print("  可用域名:", d.get("ok"))
        print("  检查数:", len(d.get("checked") or []))
