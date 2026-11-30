import io, json, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

B = "http://127.0.0.1:8090"
def post(p, d, t=300):
    req = urllib.request.Request(B + p, data=json.dumps(d).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode())

print("=== 真实下载：三体全集 ===")
r = post("/api/download", {"id": "5458629:8a3a87"})
print("  job:", r)

for i in range(40):
    time.sleep(3)
    with urllib.request.urlopen(B + "/api/jobs", timeout=30) as resp:
        jobs = json.loads(resp.read().decode())["jobs"]
    if jobs and jobs[0].get("status") in ("done", "error"):
        j = jobs[0]
        print(f"  [{i*3}s] status={j['status']}")
        if j.get("path"):
            print("  name:", j.get("name"))
            print("  path:", j.get("path"))
            print("  size:", j.get("size"))
        if j.get("error"):
            print("  error:", j["error"][:400])
        break
    print(f"  [{i*3}s] {jobs[0]['status'] if jobs else '?'}")

print()
print("=== 落盘文件 ===")
with urllib.request.urlopen(B + "/api/files", timeout=30) as resp:
    fs = json.loads(resp.read().decode())["files"]
for f in fs[:5]:
    print(f"  {f['name']}  {round(f['size']/1048576,2)} MB")
