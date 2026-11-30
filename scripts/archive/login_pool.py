import io, json, subprocess, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

acc = json.load(open("data/harvest/accounts.json", encoding="utf-8"))
print("账号库总数:", acc["count"])
first = acc["accounts"][0]
host, uid, key = first["host"], first["userId"], first["userKey"]
print(f"第一个: host={host} uid={uid}")

netscape = "\n".join([
    "# Netscape HTTP Cookie File",
    f".{host}\tTRUE\t/\tTRUE\t0\tremix_userid\t{uid}",
    f".{host}\tTRUE\t/\tTRUE\t0\tremix_userkey\t{key}",
]) + "\n"
open(f"data/harvest/cookie-{uid}.txt", "w", encoding="utf-8", newline="\n").write(netscape)
print("cookie 文件已写")

# 拷进容器并登录
subprocess.run(["docker", "cp", f"data/harvest/cookie-{uid}.txt", "ebook-zweb:/tmp/c.txt"], check=True)
cmd = ("HOME=/home/zlib/accounts/86110101-xyz zlib login "
       f"--cookies /tmp/c.txt --domain https://{host}")
r = subprocess.run(["docker", "exec", "ebook-zweb", "sh", "-c", cmd],
                   capture_output=True, text=True)
print("login exit:", r.returncode)
print("stdout:", r.stdout[-500:])
print("stderr:", r.stderr[-500:])

# 验证 session 文件
r2 = subprocess.run(["docker", "exec", "ebook-zweb", "sh", "-c",
                     "ls -la /home/zlib/accounts/86110101-xyz/.config/zlib/ 2>&1"],
                    capture_output=True, text=True)
print("session 目录:", r2.stdout.strip() or r2.stderr.strip())

# 用该账号跑 profile
r3 = subprocess.run(["docker", "exec", "ebook-zweb", "sh", "-c",
                     "HOME=/home/zlib/accounts/86110101-xyz zlib profile --json 2>&1"],
                    capture_output=True, text=True)
print("profile:", (r3.stdout or r3.stderr)[:400])
