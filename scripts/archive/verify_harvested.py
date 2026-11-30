"""验证新采到的入口 86110101.xyz 和它的账号能不能真的搜书。"""
import io, json, ssl, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

acc = json.load(open("data/accounts.json", encoding="utf-8"))
print(f"账号库共 {acc['count']} 个")
hosts = {}
for a in acc["accounts"]:
    hosts.setdefault(a["host"], []).append(a)
for h, lst in hosts.items():
    print(f"  {h}: {len(lst)} 个账号")

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def call(host, path, data=None, cookie="", timeout=25):
    h = {"User-Agent": "Go-http-client/2.0", "Cookie": cookie,
         "Accept": "application/json, */*"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request("https://" + host + path, data=body, headers=h,
                                 method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_raw": e.read(400).decode("utf-8", "replace")}
    except Exception as e:
        return None, {"_err": str(e)[:150]}

# 挑前 5 个账号测配额
print()
print("=" * 70)
print("逐个验账号（打 /eapi/user/profile）：")
ok_acc = []
for a in acc["accounts"][:5]:
    ck = f"remix_userid={a['userId']}; remix_userkey={a['userKey']}"
    st, j = call(a["host"], "/eapi/user/profile", cookie=ck)
    u = (j or {}).get("user") or {}
    if st == 200 and u:
        print(f"  ✓ {a['userId']:<12} 额度 {u.get('downloads_today')}/{u.get('downloads_limit')} premium={u.get('isPremium')}")
        ok_acc.append(a)
    else:
        print(f"  ✗ {a['userId']:<12} status={st} {str(j)[:80]}")

# 用可用的那个搜书
if ok_acc:
    a = ok_acc[0]
    ck = f"remix_userid={a['userId']}; remix_userkey={a['userKey']}"
    print()
    print("=" * 70)
    print(f"用账号 {a['userId']} 搜『三体』：")
    st, j = call(a["host"], "/eapi/book/search", {"message": "三体", "limit": 3, "page": 1}, ck)
    print(f"  status={st} success={(j or {}).get('success')}")
    books = (j or {}).get("books") or []
    print(f"  结果 {len(books)} 本")
    for b in books[:3]:
        print(f"    {b.get('id')}:{b.get('hash')}  {b.get('title','')[:38]}  [{b.get('extension')}] {round((b.get('filesize') or 0)/1048576,1)}MB")
