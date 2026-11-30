import ssl
import urllib.request
import urllib.error
import socket

UA_BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
UA_GO = "Go-http-client/2.0"

TARGETS = [
    ("https://zlib.pro/", "首页"),
    ("https://zlib.pro/eapi/info/domains", "EAPI 探测"),
    ("https://z-lib.gd/", "首页"),
    ("https://z-lib.gd/eapi/info/domains", "EAPI 探测"),
    ("https://1lib.sk/", "首页"),
    ("https://z-library.sk/", "首页"),
    ("https://z-lib.fm/", "首页"),
]

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def probe(url, ua, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            body = r.read(1200)
            return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        body = b""
        try: body = e.read(1200)
        except Exception: pass
        return e.code, dict(e.headers), body
    except Exception as e:
        return None, {}, str(e).encode()

for url, tag in TARGETS:
    st, hd, body = probe(url, UA_GO)
    host = url.split("/")[2]
    srv = hd.get("Server", hd.get("server", ""))
    cf = hd.get("cf-ray", hd.get("CF-RAY", ""))
    ct = hd.get("Content-Type", hd.get("content-type", ""))
    txt = body.decode("utf-8", "replace")[:260].replace("\n", " ")
    print(f"--- {url}")
    print(f"    status={st} server={srv} cf-ray={'yes' if cf else 'no'} ct={ct[:40]}")
    is_json = txt.strip().startswith("{")
    print(f"    json={is_json}  body[:150]={txt[:150]}")
