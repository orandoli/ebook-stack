"""纯 HTTP 抓跳板页，提取真实域名。"""
import io, re, ssl, sys, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def get(url, timeout=20):
    h = {"User-Agent": UA, "Accept": "text/html,*/*"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout, context=ctx) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(3000).decode("utf-8", "replace")
    except Exception as e:
        return None, str(e)

# 跳板页的 r 参数就是线路号，试一批
found = {}
for r_ in [93578, 78334, 3203, 34489, 10001, 20002, 30003]:
    url = f"https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r={r_}"
    st, txt = get(url)
    if st != 200:
        print(f"r={r_}: status={st}")
        continue
    # 提取 defaultTarget
    m = re.search(r"defaultTarget\s*:\s*[\"']([^\"']+)[\"']", txt)
    target = m.group(1) if m else ""
    # 也找 url= 参数形式
    m2 = re.search(r"[?&]url=([^&\"'\s]+)", txt)
    print(f"r={r_}: status=200 defaultTarget={target[:100] if target else '(无)'}")
    if target:
        host = re.sub(r"^https?://", "", target).split("/")[0]
        found[host] = target

print()
print("=== 抽到的域名 ===")
for h, u in found.items():
    print(f"  {h}")
    print(f"    {u[:150]}")

# 再用这些域名试 EAPI
print()
print("=== 验证 EAPI ===")
for h in found:
    st, txt = get(f"https://{h}/eapi/info/domains")
    ok = txt.strip().startswith("{") and '"success"' in txt
    print(f"  {h}: status={st} eapi={'OK' if ok else 'NO'}")
    if ok:
        try:
            import json
            j = json.loads(txt)
            for d in j.get("domains", []):
                print(f"      {d.get('domain')}  contentAvailable={d.get('contentAvailable')}")
        except Exception:
            pass
