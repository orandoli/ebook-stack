import io, json, subprocess, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

def dz(cmd):
    return subprocess.run(["docker", "exec", "ebook-zweb", "sh", "-c", cmd],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")

print("=== zlib search --json 真实输出 ===")
r = dz("HOME=/home/zlib/accounts/86110101-xyz zlib search '三体' --json --count 3")
print("exit:", r.returncode)
print("stdout 前 2000 字符:")
print(r.stdout[:2000])
print("stderr:", r.stderr[:400])
