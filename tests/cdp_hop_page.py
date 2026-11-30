"""挖 s.gamelives.xyz 中转页：真实目标域名藏在哪。"""
import io, json, os, re, subprocess, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9343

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
    "--window-position=0,72", "--window-size=1100,900",
    "https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r=93578",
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
ws = websocket.create_connection(ws_url, timeout=60)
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
page = next((t for t in targets.get("targetInfos", []) if t.get("type") == "page"), None)
sid = cmd("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)

time.sleep(5)

print("=" * 70)
print("1) 页面上所有 a[href]")
raw = ev("JSON.stringify([...document.querySelectorAll('a')].map(a=>({h:a.href,t:(a.innerText||'').trim().slice(0,40),oc:a.getAttribute('onclick')})))", sid)
for x in json.loads(raw or "[]"):
    print(f"   {x['h']}")
    if x['t']: print(f"      text={x['t']!r}")
    if x['oc']: print(f"      onclick={x['oc'][:150]}")

print("=" * 70)
print("2) 所有 script 内容（找跳转目标）")
raw = ev("JSON.stringify([...document.querySelectorAll('script')].map(s=>s.textContent||''))", sid)
for s in json.loads(raw or "[]"):
    if len(s.strip()) > 20:
        print("   --- script ---")
        print("   " + s[:2000].replace("\n", "\n   "))

print("=" * 70)
print("3) 全 DOM 外链正则")
dom = ev("document.documentElement.outerHTML", sid) or ""
urls = sorted(set(re.findall(r"https?://[a-zA-Z0-9.\-]+", dom)))
for u in urls:
    if not any(x in u for x in ("gamelives", "google", "cloudflare", "schema.org", "w3.org")):
        print("   ", u)

print("=" * 70)
print("4) 点击『继续访问』")
r = ev("""(() => {
  const els=[...document.querySelectorAll('a,button,div,span')];
  const el=els.find(e=>(e.innerText||'').trim()==='继续访问' || (e.innerText||'').includes('继续访问'));
  if(!el) return 'not found';
  el.click();
  return 'clicked <'+el.tagName+'>';
})()""", sid)
print("   ", r)
time.sleep(7)
print("   跳转后 URL:", ev("location.href", sid))
print("   标题:", (ev("document.title", sid) or "")[:70])

ws.close()
proc.terminate()
