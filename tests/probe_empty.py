"""验证：无参数空打能否稳定拿到账号池（用来重写采集器）。"""
import io, re, ssl, sys, time, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def get(url, timeout=12):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}),
                                    timeout=timeout, context=ctx) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return None, ""

def extract(html):
    m = re.search(r"defaultTarget\s*:\s*[\"']([^\"']+)[\"']", html)
    if not m: return None
    t = m.group(1)
    uid = re.search(r"remix_userid=([0-9]+)", t)
    key = re.search(r"remix_userkey=([0-9a-fA-F]+)", t)
    h = re.match(r"https?://([^/]+)", t)
    return {"host": h.group(1) if h else "", "uid": uid.group(1) if uid else "",
            "key": key.group(1) if key else ""}

# 空参数连打 15 次，看能拿多少不同账号、耗时多少
print("空参数连打 15 次：")
uids = {}
t0 = time.time()
for i in range(15):
    st, html = get("https://s.gamelives.xyz/")
    info = extract(html) if st == 200 else None
    if info and info["uid"]:
        if info["uid"] not in uids:
            uids[info["uid"]] = info["key"]
    print(f"  {i+1:2d}: status={st} uid={info['uid'] if info else '-':<12} 累计唯一={len(uids)}")
elapsed = time.time() - t0
print()
print(f"耗时 {elapsed:.1f}s，平均 {elapsed/15:.2f}s/次")
print(f"唯一账号 {len(uids)} 个 / 15 次请求  → 命中率 {len(uids)/15*100:.0f}%")
print()
print("前 5 个账号:")
for uid, key in list(uids.items())[:5]:
    print(f"  remix_userid={uid}  remix_userkey={key}")
