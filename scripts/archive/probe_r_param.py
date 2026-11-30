"""实验：r 参数到底是什么？任意值都能用吗？和账号有关联吗？"""
import io, json, re, ssl, sys, time, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def get(url, timeout=15):
    h = {"User-Agent": UA, "Accept": "text/html,*/*"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout, context=ctx) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return None, str(e)[:100]

def extract(html):
    m = re.search(r"defaultTarget\s*:\s*[\"']([^\"']+)[\"']", html)
    if not m:
        return None
    t = m.group(1)
    uid = re.search(r"remix_userid=([0-9]+)", t)
    key = re.search(r"remix_userkey=([0-9a-fA-F]+)", t)
    host = re.match(r"https?://([^/]+)", t)
    return {"host": host.group(1) if host else "", "uid": uid.group(1) if uid else "",
            "key": key.group(1) if key else "", "target": t}

# 测试不同 r 值
tests = [
    ("r=1", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=1"),
    ("r=2", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=2"),
    ("r=99999999", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=99999999"),
    ("r=00000", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=00000"),
    ("r=abc", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=abc"),
    ("r=-1", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=-1"),
    ("无 r", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN"),
    ("只有 token", "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r="),
    ("换 token", "https://s.gamelives.xyz/?token=wrong&r=93578"),
    ("无 token 无 r", "https://s.gamelives.xyz/"),
]

results = []
for label, url in tests:
    st, html = get(url)
    info = extract(html) if st == 200 else None
    results.append((label, st, info))
    uid = info["uid"] if info else "-"
    host = info["host"] if info else "-"
    print(f"{label:<14} status={st}  host={host:<20} uid={uid}")

print()
print("=" * 70)
print("同一 r 反复请求，看返回是否稳定：")
for i in range(3):
    st, html = get("https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=93578")
    info = extract(html) if st == 200 else None
    print(f"  第{i+1}次: uid={info['uid'] if info else '-'}")
    time.sleep(1)

print()
print("=" * 70)
print("结论推断：")
uids = [r[2]["uid"] for r in results if r[2] and r[2]["uid"]]
print(f"  拿到 {len(uids)} 个 uid，去重后 {len(set(uids))} 个")
print(f"  uid 列表: {uids}")
all_same_host = all((r[2] or {}).get("host") == "zh.fin101.ru" for r in results if r[2])
print(f"  域名是否全为 zh.fin101.ru: {all_same_host}")
