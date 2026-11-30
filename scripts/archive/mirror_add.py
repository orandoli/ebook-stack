import io, json, subprocess, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)

def dz(cmd):
    """在容器里以某账号 HOME 执行。"""
    return run(["docker", "exec", "ebook-zweb", "sh", "-c", cmd])

acc = json.load(open("data/harvest/accounts.json", encoding="utf-8"))
first = acc["accounts"][0]
host, uid, key = first["host"], first["userId"], first["userKey"]
print(f"目标: {host} uid={uid}")

print("\n=== 1. zlib mirrors add ===")
r = dz(f"HOME=/home/zlib/accounts/86110101-xyz zlib mirrors add {host} --yes")
print("exit:", r.returncode)
print("out:", (r.stdout or "")[-800:])
print("err:", (r.stderr or "")[-800:])

print("\n=== 2. mirrors list ===")
r2 = dz("HOME=/home/zlib/accounts/86110101-xyz zlib mirrors list --json")
print("exit:", r2.returncode)
print((r2.stdout or r2.stderr)[:600])

print("\n=== 3. 再登录 ===")
r3 = dz(f"HOME=/home/zlib/accounts/86110101-xyz zlib login --cookies /tmp/c.txt --domain https://{host}")
print("exit:", r3.returncode)
print("out:", (r3.stdout or "")[-600:])
print("err:", (r3.stderr or "")[-600:])

print("\n=== 4. profile ===")
r4 = dz("HOME=/home/zlib/accounts/86110101-xyz zlib profile --json")
print("exit:", r4.returncode)
print((r4.stdout or r4.stderr)[:500])
