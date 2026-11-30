"""跟随 s.gamelives.xyz 跳板，抓最终落地的 Z-Library 域名。"""
import io, json, os, re, subprocess, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9341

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
    "--window-position=0,72", "--window-size=1100,1000", "about:blank",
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
ws = websocket.create_connection(ws_url, timeout=120)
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

t = cmd("Target.createTarget", {"url": "about:blank"})
sid = cmd("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)
cmd("Page.enable", {}, sid)
cmd("Network.enable", {}, sid)

chain = []
def drain(sec=1.0):
    ws.settimeout(sec)
    try:
        while True:
            m = json.loads(ws.recv())
            if m.get("method") == "Network.requestWillBeSent":
                u = m.get("params", {}).get("request", {}).get("url", "")
                if u and m.get("params", {}).get("type") in ("Document", "XHR", "Fetch"):
                    chain.append(u)
    except Exception:
        pass
    finally:
        ws.settimeout(120)

# 4 条线路都跟一遍
lines = [93578, 78334, 3203, 34489]
for r_ in lines:
    url = f"https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r={r_}"
    print("=" * 70)
    print(f"线路 r={r_}")
    chain.clear()
    cmd("Page.navigate", {"url": url}, sid)
    for _ in range(8):
        time.sleep(1.5)
        drain(1.0)
    drain(0.5)

    final = ev("location.href", sid)
    title = ev("document.title", sid)
    print("  最终 URL:", final)
    print("  标题:", (title or "")[:70])
    hops = []
    for u in chain:
        host = re.sub(r"^https?://", "", u).split("/")[0]
        if not hops or hops[-1] != host:
            hops.append(host)
    print("  主机链:", " -> ".join(hops[:10]))

    body = (ev("document.body?document.body.innerText.slice(0,200):''", sid) or "").replace("\n", " ")
    print("  正文:", body[:160])

ws.close()
proc.terminate()
