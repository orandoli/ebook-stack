import io, json, subprocess, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)

acc = json.load(open("data/harvest/accounts.json", encoding="utf-8"))
first = acc["accounts"][0]
host, uid, key = first["host"], first["userId"], first["userKey"]
print(f"账号: {host} uid={uid}")

run(["docker", "cp", f"data/harvest/cookie-{uid}.txt", "ebook-zweb:/tmp/c.txt"])
r = run(["docker", "exec", "ebook-zweb", "sh", "-c",
         f"HOME=/home/zlib/accounts/86110101-xyz zlib login --cookies /tmp/c.txt --domain https://{host}"])
print("exit:", r.returncode)
print("out:", (r.stdout or "")[-600:])
print("err:", (r.stderr or "")[-600:])

r2 = run(["docker", "exec", "ebook-zweb", "sh", "-c",
          "ls -la /home/zlib/accounts/86110101-xyz/.config/zlib/ 2>&1"])
print("\nsession 目录:\n", r2.stdout.strip())

r3 = run(["docker", "exec", "ebook-zweb", "sh", "-c",
          "HOME=/home/zlib/accounts/86110101-xyz zlib profile --json 2>&1"])
print("\nprofile:", (r3.stdout or r3.stderr)[:500])
