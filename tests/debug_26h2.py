import io, json, subprocess, sys, tempfile, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

acc = json.load(open("data/harvest/accounts.json", encoding="utf-8"))
host = "26h2.tech"
cands = [a for a in acc["accounts"] if a["host"] == host]
print(f"{host} 的账号数: {len(cands)}")
for a in cands[:3]:
    print(f"  uid={a['userId']} key={a['userKey'][:16]}...")

if cands:
    a = cands[0]
    netscape = "\n".join([
        "# Netscape HTTP Cookie File",
        f".{host}\tTRUE\t/\tTRUE\t0\tremix_userid\t{a['userId']}",
        f".{host}\tTRUE\t/\tTRUE\t0\tremix_userkey\t{a['userKey']}",
    ]) + "\n"
    path = "data/harvest/c.txt"
    open(path, "w", encoding="utf-8", newline="\n").write(netscape)
    subprocess.run(["docker", "cp", path, "ebook-zweb:/tmp/c2.txt"])

    def dz(cmd):
        return subprocess.run(["docker", "exec", "ebook-zweb", "sh", "-c", cmd],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    print("\n=== mirrors add ===")
    r = dz(f"HOME=/home/zlib/accounts/26h2-tech zlib mirrors add {host} --yes")
    print("exit:", r.returncode, "|", (r.stdout or r.stderr)[:300])

    print("\n=== login ===")
    r2 = dz(f"HOME=/home/zlib/accounts/26h2-tech zlib login --cookies /tmp/c2.txt --domain https://{host}")
    print("exit:", r2.returncode, "|", (r2.stdout or r2.stderr)[:400])

    print("\n=== profile ===")
    r3 = dz("HOME=/home/zlib/accounts/26h2-tech zlib profile --json")
    print("exit:", r3.returncode, "|", (r3.stdout or r3.stderr)[:300])
