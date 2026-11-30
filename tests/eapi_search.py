"""用真 cookie 调 EAPI 搜书，验证整条链路通不通。"""
import io, os, json, ssl, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

HOST = "https://zh.fin101.ru"
COOKIE = os.environ["EBOOK_DEBUG_COOKIE"]

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def call(path, data=None, timeout=30):
    h = {"User-Agent": "Go-http-client/2.0", "Cookie": COOKIE,
         "Accept": "application/json, */*"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(HOST + path, data=body, headers=h,
                                 method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read(600).decode("utf-8", "replace")
        return e.code, {"_raw": raw}
    except Exception as e:
        return None, {"_err": str(e)[:200]}

# 1) 搜索
print("=" * 70)
print("1) POST /eapi/book/search  q=三体")
st, j = call("/eapi/book/search", {"message": "三体", "limit": 3, "page": 1})
print("  status:", st, " success:", j.get("success"))
books = j.get("books") or j.get("results") or []
print("  结果数:", len(books))
for b in books[:5]:
    print(f"    id={b.get('id')} hash={b.get('hash')}")
    print(f"    title={b.get('title')}")
    print(f"    author={b.get('author')}  year={b.get('year')}  ext={b.get('extension')}")
    print(f"    size={b.get('filesize')}  lang={b.get('language')}")
    print()

# 2) 拿一本书的下载链接（不真下，只看接口）
if books:
    b = books[0]
    bid, bhash = b.get("id"), b.get("hash")
    print("=" * 70)
    print(f"2) GET /eapi/book/{bid}/{bhash}/file  （只取下载地址，不下载）")
    st2, j2 = call(f"/eapi/book/{bid}/{bhash}/file")
    print("  status:", st2)
    if isinstance(j2, dict):
        print("  keys:", list(j2.keys())[:10])
        d = j2.get("file") or j2
        if isinstance(d, dict):
            url = d.get("downloadLink") or d.get("url") or ""
            print("  downloadLink:", (url[:150] + "...") if url else "(无)")
