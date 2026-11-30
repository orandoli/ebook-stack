"""直接提取 line.php 里 4 条线路的真实跳转地址（含 onclick / data 属性 / JS 变量）。"""
import io, json, os, re, subprocess, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9340

subprocess.run(["powershell", "-NoProfile", "-Command", r"""
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*_cfuser*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"""], capture_output=True, text=True)
time.sleep(3)

proc = subprocess.Popen([
    CHROME, "--no-first-run", "--no-default-browser-check",
    "--remote-debugging-port=" + str(PORT), "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}",
    "--window-position=0,72", "--window-size=1100,1000",
    "https://zlib.pro/line.php?id=21865",
])

ws_url = None
for _ in range(40):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            ws_url = json.loads(r.read())["webSocketDebuggerUrl"]
            break
    except Exception:
        time.sleep(0.5)

import websocket
ws = websocket.create_connection(ws_url, timeout=90)
_id = [0]

def cmd(method, params=None, session=None):
    _id[0] += 1
    msg = {"id": _id[0], "method": method, "params": params or {}}
    if session:
        msg["sessionId"] = session
    ws.send(json.dumps(msg))
    while True:
        d = json.loads(ws.recv())
        if d.get("id") == _id[0]:
            return None if "error" in d else d.get("result", {})

def ev(expr, sid):
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
    return (r.get("result") or {}).get("value") if r else None

targets = cmd("Target.getTargets") or {}
page = next((t for t in targets.get("targetInfos", []) if t.get("type") == "page"
             and "line.php" in t.get("url", "")), None)
if not page:
    page = next(t for t in targets.get("targetInfos", []) if t.get("type") == "page")
sid = cmd("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)

time.sleep(4)

# 所有带 href 的元素（不只是 a）
print("=" * 70)
print("1) 所有 a[href]:")
raw = ev("JSON.stringify([...document.querySelectorAll('a')].map(a=>({h:a.href, raw:a.getAttribute('href'), t:(a.innerText||'').trim().slice(0,30), oc:a.getAttribute('onclick'), ds:JSON.stringify(a.dataset)})))", sid)
for x in json.loads(raw or "[]"):
    print(f"   href={x['h']}")
    print(f"      raw={x['raw']} text={x['t']!r}")
    if x['oc']: print(f"      onclick={x['oc'][:120]}")
    if x['ds'] and x['ds'] != '{}': print(f"      dataset={x['ds'][:120]}")

print("=" * 70)
print("2) 页面里的内联脚本（找线路地址）")
raw = ev("JSON.stringify([...document.querySelectorAll('script')].map(s=>s.textContent||'').filter(t=>t.length>0))", sid)
scripts = json.loads(raw or "[]")
for s in scripts:
    if re.search(r"http|line|url|href|go\(", s, re.I):
        print("   ---")
        print("   " + s[:1500].replace("\n", "\n   "))

print("=" * 70)
print("3) 全 DOM 里的外链（正则扫）")
dom = ev("document.documentElement.outerHTML", sid) or ""
urls = set(re.findall(r"https?://[a-zA-Z0-9.\-]+(?:/[^\s\"'<>]*)?", dom))
for u in sorted(urls):
    if "zlib.pro" not in u and "google" not in u and "cloudflare" not in u:
        print("   ", u)

print("=" * 70)
print("4) 点击『立即访问』看跳到哪")
# 找第一个含「立即访问」的可点元素，点它
r = ev("""(() => {
  const els = [...document.querySelectorAll('a,button')];
  const el = els.find(e => (e.innerText||'').includes('立即访问'));
  if (!el) return 'not found';
  el.click();
  return 'clicked: ' + (el.tagName) + ' ' + (el.getAttribute('href')||el.getAttribute('onclick')||'');
})()""", sid)
print("   ", r)
time.sleep(5)
print("   点击后 URL:", ev("location.href", sid))

ws.close()
proc.terminate()
