import json, urllib.request
def post(path, payload):
    req = urllib.request.Request("http://127.0.0.1:8091" + path,
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, json.loads(r.read().decode())

st, res = post("/api/search", {"query": "三体", "ext": ["epub"], "count": 5})
print("POST /api/search ->", st, "ok=", res.get("ok"), "条数=", len(res.get("results", [])))
for b in res.get("results", [])[:6]:
    print("   ", b["id"], "|", b["title"], "|", b["author"], "|", b["extension"], "|", round(b["filesize"]/1048576, 2), "MB")

st, d = post("/api/download", {"id": "115066162:e9f13b"})
print("POST /api/download ->", st, d)

st, jobs = 0, None
with urllib.request.urlopen("http://127.0.0.1:8091/api/jobs", timeout=20) as r:
    jobs = json.loads(r.read().decode())
print("GET /api/jobs ->", [(j["status"], j["ref"]) for j in jobs["jobs"]])

with urllib.request.urlopen("http://127.0.0.1:8091/", timeout=20) as r:
    html = r.read().decode()
print("GET / ->", len(html), "bytes, 标题出现:", "Z-Library 网关" in html, "| 含搜索框:", 'id="q"' in html)
