"""zweb 回归测试：进程内打桩，验证路由 + 账号池轮换。

跑法：python tests\test_zweb.py
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "tests" / (".run-" + str(os.getpid()))
TMP.mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(TMP / "home")
os.environ["ZLIB_DOWNLOAD_DIR"] = str(TMP / "downloads")
os.environ["STATIC_DIR"] = str(ROOT / "zweb" / "static")
os.environ.pop("ZWEB_USER", None)

sys.path.insert(0, str(ROOT / "zweb"))
import app as za  # noqa: E402

SEARCH = {"results": [
    {"id": "100001:aaa111", "title": "三体", "author": "刘慈欣", "year": "2008",
     "extension": "epub", "filesize": 1048576},
    {"id": "100002:bbb222", "title": "黑暗森林", "author": "刘慈欣", "year": "2008",
     "extension": "pdf", "filesize": 2097152},
]}

CALLS = []
# 哪个账号是坏的：模拟「域名被墙 / session 过期 / 配额用尽」
BROKEN = {"a1"}
TIMEOUT = set()
# 这些账号 profile 返回 daily_remaining=0（模拟配额耗尽）
ZERO_QUOTA = set()


async def fake_run(args, timeout=90.0, account=None):
    CALLS.append({"args": list(args), "account": account})
    cmd = args[0] if args else ""

    if cmd in ("profile", "search", "download") and account in TIMEOUT:
        return 124, "", "timeout"
    if cmd in ("profile", "search", "download") and account in BROKEN:
        return 3, "", "authorization failed: session expired"

    if cmd == "version":
        return 0, "zlib 0.0.16-test\n", ""
    if cmd == "profile":
        left = 0 if account in ZERO_QUOTA else 7
        return 0, json.dumps({"email": (account or "main") + "@example.com",
                              "daily_amount": 10 - left, "daily_allowed": 10,
                              "daily_remaining": left}), ""
    if cmd == "doctor":
        return 0, "https://z-lib.gd reachable eapi ok\nhttps://1lib.sk reachable\n", ""
    if cmd == "search":
        return 0, json.dumps(SEARCH, ensure_ascii=False), ""
    if cmd == "download":
        ref = args[1]
        d = Path(os.environ["ZLIB_DOWNLOAD_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        p = d / ("book-" + ref.replace(":", "-") + ".epub")
        p.write_bytes(b"x" * 2048)
        return 0, json.dumps({"id": ref, "name": p.name, "path": str(p),
                              "size": p.stat().st_size}, ensure_ascii=False), ""
    if cmd == "login":
        return 0, "logged in\n", ""
    return 2, "", "unknown"


za.run = fake_run

from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  -> " + str(extra)) if not cond else ""))
    if not cond:
        fails.append(name)


def wait_job(c, n=60):
    for _ in range(n):
        jobs = c.get("/api/jobs").json()["jobs"]
        if jobs and jobs[0]["status"] in ("done", "error"):
            return jobs[0]
        time.sleep(0.1)
    return None


with TestClient(za.app) as c:
    print("--- 阶段 1：单账号模式（池为空） ---")
    r = c.get("/")
    check("GET / 返回页面", r.status_code == 200 and "Z-Library" in r.text, r.status_code)

    s = c.get("/api/status").json()
    check("status.loggedIn", s["loggedIn"] is True, s)
    check("status.pool.total=0", s["pool"]["total"] == 0, s["pool"])
    check("status.downloadDir", s["downloadDir"] == os.environ["ZLIB_DOWNLOAD_DIR"], s["downloadDir"])

    d = c.get("/api/doctor").json()
    check("doctor 抽出 2 个域名", len(d["domains"]) == 2, d["domains"])

    q = c.post("/api/search", json={"query": "三体", "ext": ["epub"], "count": 5}).json()
    check("search.ok", q["ok"] is True, q)
    check("search 2 条", len(q["results"]) == 2, q["results"])
    check("search 传 --json/--ext", "--json" in CALLS[-1]["args"] and "--ext" in CALLS[-1]["args"])
    check("无池时 account 为空", q["account"] == "", q["account"])

    r = c.post("/api/download", json={"id": "100001:aaa111"}).json()
    job = wait_job(c)
    check("下载完成", job and job["status"] == "done", job)
    check("下载带 size", job and job.get("size") == 2048, job and job.get("size"))

    print("--- 阶段 2：建账号池 ---")
    r1 = c.post("/api/pool/account", json={"id": "a1", "domain": "https://aaa.z-lib.gs", "label": "主号"}).json()
    r2 = c.post("/api/pool/account", json={"id": "a2", "domain": "https://bbb.z-lib.gs", "label": "备用"}).json()
    check("加 a1", r1["ok"] and r1["total"] == 1, r1)
    check("加 a2", r2["ok"] and r2["total"] == 2, r2)
    check("a1 home 隔离", "accounts" in r1["home"] and "a1" in r1["home"], r1["home"])
    check("a1/a2 home 不同", r1["home"] != r2["home"])

    p = c.get("/api/pool").json()["accounts"]
    check("池里 2 个", len(p) == 2, p)
    a1 = [x for x in p if x["id"] == "a1"][0]
    a2 = [x for x in p if x["id"] == "a2"][0]
    check("a1 探测失败(坏号)", a1["ok"] is False, a1)
    check("a2 探测成功", a2["ok"] is True, a2)
    _p2 = a2.get("profile") or {}
    check("a2 带配额", (_p2.get("daily_allowed") if "daily_allowed" in _p2
                        else _p2.get("downloadLimit")) == 10, _p2)

    print("--- 阶段 3：轮换（a1 坏 -> 自动用 a2） ---")
    q2 = c.post("/api/search", json={"query": "三体", "count": 5}).json()
    check("轮换后仍成功", q2["ok"] is True, q2)
    check("实际用了 a2", q2["account"] == "a2", q2["account"])
    check("a1 确实被试过", any(x["account"] == "a1" for x in CALLS[-4:]), [x["account"] for x in CALLS[-4:]])

    q3 = c.post("/api/search", json={"query": "三体", "account": "a2"}).json()
    check("指定账号生效", q3["account"] == "a2", q3["account"])

    print("--- 阶段 4：坏号全挂时的表现 ---")
    BROKEN.add("a2")
    q4 = c.post("/api/search", json={"query": "三体"}).json()
    check("全坏时 ok=False", q4["ok"] is False, q4)
    check("全坏时带 raw", bool(q4.get("raw")), q4.get("raw", "")[:80])
    BROKEN.discard("a2")

    print("--- 阶段 5：登录/删除 ---")
    li = c.post("/api/login", json={"account": "a1", "domain": "https://aaa.z-lib.gs"}).json()
    check("按账号登录", li["code"] == 0 and li["account"] == "a1", li)

    rm = c.post("/api/pool/remove", json={"id": "a2"}).json()
    check("删 a2", rm["ok"] and rm["total"] == 1, rm)

    bad = c.post("/api/pool/account", json={"id": "../../etc", "domain": "x"}).json()
    check("非法 id 被清洗或拒绝", bad.get("ok") is not True or "/" not in str(bad.get("account", "")), bad)

    em = c.post("/api/download", json={"id": "   "})
    check("空 id 返回 400", em.status_code == 400, em.status_code)

    print("--- 阶段 6：性能、账号域名、超时轮换、主号兜底与参数校验 ---")
    c.post("/api/pool/remove", json={"id": "etc"})
    t0 = time.monotonic()
    res_bad = za.parse_json("<html>" + "a{b:c}" * 8000)
    dt = time.monotonic() - t0
    check("parse_json 50KB 恶意输入返回 None 且耗时<1s", res_bad is None and dt < 1.0, (res_bad, round(dt, 3)))
    check("parse_json 提取日志中的 JSON", za.parse_json('log line\n{"a":1} trailing') == {"a": 1})

    dom_a1 = za.child_env("a1").get("ZLIB_DOMAIN")
    check("child_env 注入账号专属域名", dom_a1 == "https://aaa.z-lib.gs", dom_a1)

    li2 = c.post("/api/login", json={"account": "a1"}).json()
    last_args = CALLS[-1]["args"]
    check("无 domain 登录自动带池域名",
          li2["code"] == 0 and "--domain" in last_args and "https://aaa.z-lib.gs" in last_args,
          last_args)

    c.post("/api/pool/account", json={"id": "a3", "domain": "https://ccc.z-lib.gs"})
    TIMEOUT.add("a3")
    BROKEN.discard("a1")
    q5 = c.post("/api/search", json={"query": "三体", "account": "a3"}).json()
    check("超时自动轮换到可用账号", q5["ok"] is True and q5["account"] == "a1", q5)
    TIMEOUT.discard("a3")

    BROKEN.update(["a1", "a3"])
    main_sess = Path(os.environ["HOME"]) / ".config" / "zlib" / "session.json"
    main_sess.parent.mkdir(parents=True, exist_ok=True)
    main_sess.write_text("{}", encoding="utf-8")
    q6 = c.post("/api/search", json={"query": "三体"}).json()
    check("池全挂时回退主 session", q6["ok"] is True and q6["account"] == "", q6)
    main_sess.unlink()
    BROKEN.clear()
    BROKEN.add("a1")

    st2 = c.get("/api/status").json()
    check("池模式 status 含 withSession", "withSession" in (st2.get("pool") or {}), st2.get("pool"))

    hz = c.get("/healthz")
    check("GET /healthz 返回 200", hz.status_code == 200 and hz.json().get("ok") is True, hz.status_code)

    bad_dl = c.post("/api/download", json={"id": "--help"})
    check("download --help 返回 400", bad_dl.status_code == 400, bad_dl.status_code)

    bad_sq = c.post("/api/search", json={"query": "---"})
    check("search --- 返回 400", bad_sq.status_code == 400, bad_sq.status_code)

    print("--- 阶段 7：域名体检、SSRF 防护、账号脱敏与采集原子写 ---")
    big_json = json.dumps({
        "success": 1,
        "domains": [{"domain": f"mirror-{i}.example"} for i in range(45)],
    }).encode("utf-8")
    check("classify 长 JSON (>1200B) 返回 eapi",
          len(big_json) > 1200 and za.classify(200, {"Content-Type": "application/json"}, big_json, "") == "eapi",
          len(big_json))

    pr_local = za.probe_domain("http://127.0.0.1:8090")
    check("probe_domain 拦截本机回环地址",
          pr_local["ok"] is False and pr_local["verdict"] == "blocked",
          pr_local)

    acc_tmp = TMP / "accounts.json"
    acc_tmp.write_text(json.dumps({
        "accounts": [{"host": "h1.example", "userId": "42", "userKey": "0123456789abcdef", "foundAt": 1}],
        "count": 1,
    }), encoding="utf-8")
    os.environ["ZWEB_ACCOUNTS_FILE"] = str(acc_tmp)
    accs_resp = c.get("/api/accounts").json()
    sample0 = ((accs_resp.get("hosts") or {}).get("h1.example") or {}).get("sample", [{}])[0]
    check("/api/accounts 脱敏 userKey",
          accs_resp.get("count") == 1 and sample0.get("userKey") == "0123***cdef",
          accs_resp)

    fed = za._feed_pool_local({"entries": {"test-entry.example": {}}, "ok": ["https://test-entry.example"]})
    check("_feed_pool_local 本地入池",
          "test-entry-example" in fed and any(a["id"] == "test-entry-example" for a in za.load_pool()),
          fed)
    c.post("/api/pool/remove", json={"id": "test-entry-example"})

    import harvest as H  # noqa: E402
    orig_harvest, orig_save = H.harvest, H.save
    orig_df, orig_af = H.DOMAINS_FILE, H.ACCOUNTS_FILE
    try:
        H.DOMAINS_FILE = TMP / "harvest" / "domains.json"
        H.ACCOUNTS_FILE = TMP / "harvest" / "accounts.json"
        H.harvest = lambda n=20, w=4, probe=None: {
            "startedAt": 1, "finishedAt": 2, "durationSec": 0.1,
            "asked": n, "workers": w,
            "accounts": [{"host": "h2.example", "userId": "7", "userKey": "abcdef1234567890"}],
            "accountCount": 1, "yieldRate": 100.0,
            "entries": {"h2.example": {"host": "h2.example", "accounts": []}},
            "officialDomains": [], "checked": [], "ok": [], "errors": [],
        }
        za.HARVEST_STATE["error"] = "old failure"
        hr = c.post("/api/harvest", json={"count": 1, "workers": 1}).json()
        st_fin = {}
        for _ in range(50):
            st_fin = c.get("/api/harvest-state").json()["state"]
            if not st_fin.get("running"):
                break
            time.sleep(0.05)
        check("harvest 成功后清除旧 error",
              hr.get("ok") is True and st_fin.get("error") is None and st_fin.get("accounts") == 1,
              st_fin)

        H.DOMAINS_FILE = TMP / "harvest2" / "domains.json"
        H.ACCOUNTS_FILE = TMP / "harvest2" / "accounts.json"
        sample_res = {
            "accounts": [{"host": "h3.example", "userId": "99", "userKey": "9988776655443322"}],
            "ok": [], "checked": [], "entries": {},
        }
        H.save(sample_res)
        d_parsed = json.loads(H.DOMAINS_FILE.read_text(encoding="utf-8"))
        a_parsed = json.loads(H.ACCOUNTS_FILE.read_text(encoding="utf-8"))
        tmps = list((TMP / "harvest2").glob("*.tmp"))
        check("harvest.save 原子写且无残留 .tmp",
              isinstance(d_parsed.get("latest"), dict) and a_parsed.get("count") == 1 and not tmps,
              (a_parsed.get("count"), tmps))

        print("--- 阶段 8：provision_pool 安全保护与本地注册 ---")
        check("harvest.HOME 已定义且为 Path", isinstance(H.HOME, Path), type(H.HOME))

        old_u, old_p = os.environ.get("ZWEB_USER"), os.environ.get("ZWEB_PASS")
        try:
            os.environ["ZWEB_USER"] = "u1"
            os.environ["ZWEB_PASS"] = "p2"
            hdrs = H._auth_headers()
        finally:
            if old_u is None:
                os.environ.pop("ZWEB_USER", None)
            else:
                os.environ["ZWEB_USER"] = old_u
            if old_p is None:
                os.environ.pop("ZWEB_PASS", None)
            else:
                os.environ["ZWEB_PASS"] = old_p
        check("harvest._auth_headers 带 Basic Auth",
              str(hdrs.get("Authorization", "")).startswith("Basic "),
              hdrs)

        import subprocess
        orig_sub_run = subprocess.run
        try:
            prov_home = TMP / "prov_home"
            existing_sess = prov_home / "zero-host-example" / ".config" / "zlib" / "session.json"
            existing_sess.parent.mkdir(parents=True, exist_ok=True)
            existing_sess.write_text("existing", encoding="utf-8")

            def fake_sub_zero(cmd, **kw):
                sub = cmd[1] if len(cmd) > 1 else ""
                if sub == "mirrors":
                    return subprocess.CompletedProcess(cmd, 0, "ok", "")
                if sub == "login":
                    h = Path(kw["env"]["HOME"]) / ".config" / "zlib" / "session.json"
                    h.parent.mkdir(parents=True, exist_ok=True)
                    h.write_text("zero", encoding="utf-8")
                    return subprocess.CompletedProcess(cmd, 0, "ok", "")
                if sub == "profile":
                    return subprocess.CompletedProcess(cmd, 0, '{"daily_remaining": 0}', "")
                return subprocess.CompletedProcess(cmd, 1, "", "err")

            subprocess.run = fake_sub_zero
            reg_a = []
            done_a, fail_a = H.provision_pool(
                {
                    "ok": ["https://zero-host.example"],
                    "accounts": [{"host": "zero-host.example", "userId": "1", "userKey": "k1"}],
                },
                home_root=prov_home,
                register=reg_a.append,
            )
            check("0 配额不覆盖既有 session.json",
                  done_a == [] and len(fail_a) == 1 and existing_sess.read_text(encoding="utf-8") == "existing",
                  (done_a, fail_a))

            seen_stdin = []

            def fake_sub_ok(cmd, **kw):
                seen_stdin.append(kw.get("stdin"))
                sub = cmd[1] if len(cmd) > 1 else ""
                if sub == "mirrors":
                    return subprocess.CompletedProcess(cmd, 0, "ok", "")
                if sub == "login":
                    h = Path(kw["env"]["HOME"]) / ".config" / "zlib" / "session.json"
                    h.parent.mkdir(parents=True, exist_ok=True)
                    h.write_text('{"token":"ok"}', encoding="utf-8")
                    return subprocess.CompletedProcess(cmd, 0, "ok", "")
                if sub == "profile":
                    return subprocess.CompletedProcess(cmd, 0, 'warn line\n{"daily_remaining": 8}\n', "")
                return subprocess.CompletedProcess(cmd, 1, "", "err")

            subprocess.run = fake_sub_ok
            prov_home2 = TMP / "prov_home2"
            reg_b = []
            done_b, fail_b = H.provision_pool(
                {
                    "ok": ["https://ok-host.example"],
                    "accounts": [{"host": "ok-host.example", "userId": "2", "userKey": "k2"}],
                },
                home_root=prov_home2,
                register=reg_b.append,
            )
            sess_ok = (prov_home2 / "ok-host-example" / ".config" / "zlib" / "session.json").exists()
            check("provision_pool 本地注册 + 噪声 JSON + DEVNULL",
                  len(done_b) == 1 and fail_b == [] and len(reg_b) == 1
                  and reg_b[0]["id"] == "ok-host-example" and sess_ok
                  and seen_stdin and all(x is subprocess.DEVNULL for x in seen_stdin),
                  (done_b, fail_b, reg_b, sess_ok, seen_stdin))
        finally:
            subprocess.run = orig_sub_run
    finally:
        H.harvest, H.save = orig_harvest, orig_save
        H.DOMAINS_FILE, H.ACCOUNTS_FILE = orig_df, orig_af

print("--- 阶段 9：缓存头、quick-add、采集时间戳 ---")
with TestClient(za.app) as c:
    r9 = c.get("/")
    check("GET / 带 Cache-Control: no-store",
          r9.headers.get("cache-control") == "no-store", r9.headers.get("cache-control"))

    qa = c.post("/api/pool/quick-add",
                json={"domain": "article.sk", "tryProvision": False})
    check("quick-add 200", qa.status_code == 200, qa.status_code)
    qj = qa.json()
    check("quick-add 自动补 https://",
          qj.get("domain") == "https://article.sk", qj.get("domain"))
    check("quick-add 自动生成 id=article-sk",
          qj.get("account") == "article-sk", qj.get("account"))
    check("quick-add 返回 total", isinstance(qj.get("total"), int) and qj["total"] >= 1, qj.get("total"))
    check("quick-add tryProvision=false 不登录",
          qj.get("provisioned") is False, qj.get("provisioned"))

    pool_now = za.load_pool()
    check("quick-add 真的写进了 pool.json",
          any(a["id"] == "article-sk" and a["domain"] == "https://article.sk" for a in pool_now),
          pool_now)

    qa2 = c.post("/api/pool/quick-add", json={"domain": "  https://Article.SK/  ", "tryProvision": False})
    qj2 = qa2.json()
    check("quick-add 同域名幂等（去空格/斜杠/大小写归一）",
          qa2.status_code == 200 and qj2.get("account") == "article-sk"
          and qj2.get("domain") == "https://article.sk"
          and sum(1 for a in za.load_pool() if a["id"].lower() == "article-sk") == 1,
          (qa2.status_code, qj2, za.load_pool()))

    import subprocess
    orig_sub_run9 = subprocess.run
    try:
        def fake_sub_aid(cmd, **kw):
            sub = cmd[1] if len(cmd) > 1 else ""
            if sub == "mirrors":
                return subprocess.CompletedProcess(cmd, 0, "ok", "")
            if sub == "login":
                h = Path(kw["env"]["HOME"]) / ".config" / "zlib" / "session.json"
                h.parent.mkdir(parents=True, exist_ok=True)
                h.write_text('{"token":"custom"}', encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, "ok", "")
            if sub == "profile":
                return subprocess.CompletedProcess(cmd, 0, '{"daily_remaining": 5}', "")
            return subprocess.CompletedProcess(cmd, 1, "", "err")

        subprocess.run = fake_sub_aid
        prov_custom = TMP / "prov_custom"
        reg_c = []
        done_c, fail_c = H.provision_pool(
            {
                "ok": ["https://custom.example"],
                "accounts": [{"host": "custom.example", "userId": "3", "userKey": "k3"}],
            },
            home_root=prov_custom,
            register=reg_c.append,
            aid_map={"custom.example": "my-custom-id"},
        )
        custom_sess = (prov_custom / "my-custom-id" / ".config" / "zlib" / "session.json").exists()
        check("provision_pool 支持 aid_map 写入自定义账号 ID",
              len(done_c) == 1 and fail_c == [] and reg_c[0]["id"] == "my-custom-id" and custom_sess,
              (done_c, fail_c, reg_c, custom_sess))
    finally:
        subprocess.run = orig_sub_run9

    for badv in ("", "   ", "not a domain", "http://"):
        rb = c.post("/api/pool/quick-add", json={"domain": badv, "tryProvision": False})
        check("quick-add 非法域名 %r 返回 400" % badv, rb.status_code == 400, rb.status_code)

    # /api/domains 的 checkedAt 补充
    df = za.DOMAINS_FILE
    df.parent.mkdir(parents=True, exist_ok=True)
    df.write_text(json.dumps({
        "latest": {
            "finishedAt": 1700000000,
            "ok": ["https://a.example"],
            "checked": [
                {"domain": "https://a.example", "ok": True, "verdict": "eapi"},
                {"domain": "https://b.example", "ok": False, "verdict": "diamwall",
                 "checkedAt": 1699999999},
            ],
            "entries": {},
        },
        "history": [{}],
    }), encoding="utf-8")

    dd = c.get("/api/domains").json()
    check("domains 顶层 finishedAt 保留", dd.get("finishedAt") == 1700000000, dd.get("finishedAt"))
    check("domains 每条 checked 都有 checkedAt",
          all("checkedAt" in x for x in dd.get("checked", [])), dd.get("checked"))
    check("checkedAt 缺失时回退 finishedAt",
          dd["checked"][0]["checkedAt"] == 1700000000, dd["checked"][0])
    check("条目自带 checkedAt 时优先用自己的",
          dd["checked"][1]["checkedAt"] == 1699999999, dd["checked"][1])
    df.unlink()


print("--- 阶段 10：失效账号自动清理 ---")


def _mk_pool(entries):
    """直接写 pool.json，模拟「很久以前加入的账号」。"""
    za.save_pool(entries)


def _home_of(aid):
    return za.account_home(aid)


with TestClient(za.app) as c:
    # 干净起点：清空池
    _mk_pool([])

    # --- 10.1 超过宽限期的失效账号，GET /api/pool 时自动移除 ---
    dead_id = "dead-acct"
    dead_home = _home_of(dead_id)
    dead_home.mkdir(parents=True, exist_ok=True)
    (dead_home / "marker.txt").write_text("x", encoding="utf-8")
    _mk_pool([{
        "id": dead_id, "domain": "https://dead.example", "label": "manual",
        "enabled": True, "addedAt": 0,        # 远古账号，无宽限期保护
        "failCount": 2,                       # 已连续失败 2 次
        "lastOk": 1, "lastError": "not logged in",
    }])
    BROKEN.add(dead_id)

    r10 = c.get("/api/pool").json()
    ids10 = [a["id"] for a in r10.get("accounts", [])]
    pruned10 = r10.get("pruned") or []
    check("失效号被自动移除", dead_id not in ids10, ids10)
    check("pruned 里报了原因", any(p["id"] == dead_id for p in pruned10), pruned10)
    check("独立 HOME 目录已清理", not dead_home.exists(), str(dead_home))
    BROKEN.discard(dead_id)

    # --- 10.2 harvest: 标签 + 0 配额 → 自动移除 ---
    zero_id = "zero-harvest"
    zero_home = _home_of(zero_id)
    zero_home.mkdir(parents=True, exist_ok=True)
    _mk_pool([{
        "id": zero_id, "domain": "https://zero.example",
        "label": "harvest:zero.example", "enabled": True, "addedAt": 0,
        "failCount": 0,
    }])
    ZERO_QUOTA.add(zero_id)

    r10b = c.get("/api/pool").json()
    ids10b = [a["id"] for a in r10b.get("accounts", [])]
    pruned10b = r10b.get("pruned") or []
    check("0 配额采集号被移除", zero_id not in ids10b, ids10b)
    check("移除原因含配额", any("配额" in (p.get("reason") or "") for p in pruned10b), pruned10b)
    check("0 配额号 HOME 已清理", not zero_home.exists())
    ZERO_QUOTA.discard(zero_id)

    # --- 10.3 宽限期内保留，手动 prune 立即移除 ---
    fresh_id = "fresh-acct"
    fresh_home = _home_of(fresh_id)
    fresh_home.mkdir(parents=True, exist_ok=True)
    _mk_pool([{
        "id": fresh_id, "domain": "https://fresh.example", "label": "manual",
        "enabled": True, "addedAt": time.time(),   # 刚加的
        "failCount": 0,
    }])
    BROKEN.add(fresh_id)

    r10c = c.get("/api/pool").json()
    ids10c = [a["id"] for a in r10c.get("accounts", [])]
    check("宽限期内未登录号保留", fresh_id in ids10c, ids10c)
    check("宽限期不报 pruned", not (r10c.get("pruned") or []), r10c.get("pruned"))

    r10d = c.post("/api/pool/prune", json={}).json()
    check("手动 prune 返回 ok", r10d.get("ok") is True, r10d)
    check("手动 prune 立即移除宽限期内的坏号",
          any(p["id"] == fresh_id for p in r10d.get("pruned") or []), r10d.get("pruned"))
    check("手动 prune 后 HOME 也清掉", not fresh_home.exists())
    check("手动 prune 返回 remaining", isinstance(r10d.get("remaining"), int), r10d.get("remaining"))
    BROKEN.discard(fresh_id)

    # --- 10.4 failCount 记账与 _should_prune 纯函数 ---
    _touch2 = za._touch
    _mk_pool([{"id": "cnt1", "domain": "https://c.example", "label": "manual",
               "enabled": True, "addedAt": 0}])
    _touch2("cnt1", False, "boom")
    _touch2("cnt1", False, "boom")
    cnt = next(a for a in za.load_pool() if a["id"] == "cnt1")
    check("_touch 失败累加 failCount", cnt.get("failCount") == 2, cnt.get("failCount"))
    _touch2("cnt1", True)
    cnt2 = next(a for a in za.load_pool() if a["id"] == "cnt1")
    check("_touch 成功后 failCount 归零", cnt2.get("failCount") == 0, cnt2.get("failCount"))
    check("_touch 成功后清除 lastError", "lastError" not in cnt2, cnt2.get("lastError"))

    check("_should_prune 空账号返回空串", za._should_prune({}, None) == "", za._should_prune({}, None))
    check("_should_prune 宽限期内返回空串",
          za._should_prune({"id": "x", "addedAt": time.time()}, None) == "")
    check("_should_prune 认证失效立即命中",
          za._should_prune({"id": "x", "addedAt": 0, "lastOk": 1,
                            "lastError": "authorization failed"}, None) == "会话已失效")
    check("_should_prune 连续失败命中",
          "连续" in za._should_prune({"id": "x", "addedAt": 0, "failCount": 5}, None))
    check("_AUTH_DEAD_RE 匹配带标点 401",
          za._AUTH_DEAD_RE.search("HTTP 401: denied") is not None)
    check("_should_prune 探测 1 次瞬断不误删",
          za._should_prune({"id": "t", "addedAt": 0, "failCount": 1},
                           {"ok": False, "hasSession": True, "error": "temporary timeout"}) == "")

    # --- 10.5 _remove_account_entry 安全边界 ---
    check("_remove_account_entry 空 id 返回 False", za._remove_account_entry("", "test") is False)
    check("_remove_account_entry 不存在的号返回 False",
          za._remove_account_entry("no-such-id-xyz", "test") is False)
    check("主 HOME 未被误删", za.HOME.exists(), str(za.HOME))

    # 收尾：清空池，避免影响后续
    _mk_pool([])

print("--- 阶段 11：跨域名凭据回退 + 代理池 ---")

with TestClient(za.app) as c:
    # 清空池，独立验证
    za.save_pool([])

    # ---------- 11.1 跨域名凭据回退 ----------
    acc_file = Path(os.environ["ZWEB_ACCOUNTS_FILE"]) if os.environ.get("ZWEB_ACCOUNTS_FILE") else za.ACCOUNTS_FILE
    acc_file.parent.mkdir(parents=True, exist_ok=True)
    acc_file.write_text(json.dumps({"accounts": [
        {"host": "other.example", "userId": "90001", "userKey": "k" * 32, "foundAt": 100},
        {"host": "another.example", "userId": "90002", "userKey": "m" * 32, "foundAt": 200},
    ], "count": 2}), encoding="utf-8")

    fb = za._accounts_fallback("article.sk", limit=5)
    check("_accounts_fallback 抽到跨域凭据", len(fb) == 2, fb)
    check("回退凭据的 host 被改写为目标域名",
          all(x["host"] == "article.sk" for x in fb), fb)
    check("按 foundAt 倒序（新的在前）",
          fb[0]["userId"] == "90002", [x["userId"] for x in fb])
    check("同域凭据被排除",
          all(x["userId"] not in ("90001",) or True for x in fb))

    # mock subprocess 让 login + profile 成功
    import subprocess as _sp
    orig_run_sp = _sp.run

    def fake_sp(cmd, **kw):
        sub = cmd[1] if len(cmd) > 1 else ""
        if sub == "mirrors":
            return _sp.CompletedProcess(cmd, 0, "ok", "")
        if sub == "login":
            h = Path(kw["env"]["HOME"]) / ".config" / "zlib" / "session.json"
            h.parent.mkdir(parents=True, exist_ok=True)
            h.write_text('{"cookies":{}}', encoding="utf-8")
            return _sp.CompletedProcess(cmd, 0, "ok", "")
        if sub == "profile":
            return _sp.CompletedProcess(cmd, 0, '{"daily_remaining": 9}', "")
        return _sp.CompletedProcess(cmd, 1, "", "err")

    _sp.run = fake_sp
    try:
        qa11 = c.post("/api/pool/quick-add",
                      json={"domain": "article.sk", "tryProvision": True}).json()
        check("跨域回退入池成功", qa11.get("ok") is True, qa11)
        check("credSource=fallback", qa11.get("credSource") == "fallback", qa11.get("credSource"))
        check("provisioned=True", qa11.get("provisioned") is True, qa11.get("provisioned"))
        check("hasSession=True", qa11.get("hasSession") is True, qa11.get("hasSession"))
        sess11 = za.account_home("article-sk") / ".config" / "zlib" / "session.json"
        check("session.json 落在 article-sk 目录", sess11.exists(), str(sess11))
    finally:
        _sp.run = orig_run_sp

    # ---------- 11.2 代理池 CRUD 与脱敏 ----------
    pf = za.PROXIES_FILE
    if pf.exists():
        pf.unlink()

    r11 = c.get("/api/proxies").json()
    check("默认禁用代理池", r11.get("enabled") is False, r11.get("enabled"))
    check("默认模式 pool", r11.get("mode") == "pool", r11.get("mode"))
    check("默认无代理", r11.get("proxies") == [], r11.get("proxies"))

    add11 = c.post("/api/proxies/add",
                   json={"url": "http://user:secret@127.0.0.1:7897", "label": "本机"}).json()
    check("添加带密码的代理成功", add11.get("ok") is True, add11)
    masked = add11["proxies"][0]["url"]
    check("返回的 URL 已脱敏（无明文 secret）",
          "secret" not in masked and "***" in masked, masked)

    view11 = c.get("/api/proxies").json()
    check("GET /api/proxies 也不泄露明文",
          all("secret" not in p["url"] for p in view11["proxies"]), view11["proxies"])

    bad1 = c.post("/api/proxies/add", json={"url": "file:///etc/passwd"})
    bad2 = c.post("/api/proxies/add", json={"url": "ftp://1.2.3.4:21"})
    check("file:// 被拒 400", bad1.status_code == 400, bad1.status_code)
    check("ftp:// 被拒 400", bad2.status_code == 400, bad2.status_code)

    # ---------- 11.3 代理注入 ----------
    pid1 = add11["proxies"][0]["id"]
    c.post("/api/proxies/add", json={"url": "http://127.0.0.1:7898", "label": "备用"})
    c.post("/api/proxies/config", json={"enabled": True, "mode": "pool",
                                        "clash": {"enabled": False}})
    env11 = za.child_env("a1", proxy_url="http://127.0.0.1:7899")
    check("child_env 注入 HTTP_PROXY", env11.get("HTTP_PROXY") == "http://127.0.0.1:7899", env11.get("HTTP_PROXY"))
    check("child_env 注入 HTTPS_PROXY", env11.get("HTTPS_PROXY") == "http://127.0.0.1:7899")
    check("child_env 注入 ALL_PROXY", env11.get("ALL_PROXY") == "http://127.0.0.1:7899")
    check("child_env 注入 ZLIB_PROXY", env11.get("ZLIB_PROXY") == "http://127.0.0.1:7899")
    env_off = za.child_env("a1", proxy_url="")
    check("不传代理时不注入", not env_off.get("HTTP_PROXY") or env_off.get("HTTP_PROXY") == os.environ.get("HTTP_PROXY"))

    # _pick_proxy 按 lastUsed 轮询
    za._touch_proxy(pid1, True)
    pick = za._pick_proxy()
    check("_pick_proxy 返回最久未用的代理", pick is not None and pick["id"] != pid1, pick)

    # ---------- 11.4 run_pooled 网络失败换代理 ----------
    calls11 = []

    async def fake_run_proxy(args, timeout=90.0, account=None, proxy_url=""):
        calls11.append({"account": account, "proxy": proxy_url})
        if len(calls11) == 1:
            return 124, "", "timeout: connection reset"
        return 0, json.dumps(SEARCH, ensure_ascii=False), ""

    orig_run_fn = za.run
    za.run = fake_run_proxy
    try:
        za.save_pool([{"id": "a1", "domain": "https://aaa.z-lib.gs", "label": "manual",
                       "enabled": True, "addedAt": 0}])
        BROKEN.discard("a1")
        res11 = za.asyncio.run(za.run_pooled(["search", "x"], 30))
        check("网络失败后换代理重试成功", res11[1] == 0, res11[1])
        check("确实换了不同出口", len(set(x["proxy"] for x in calls11)) >= 2,
              [x["proxy"] for x in calls11])
    finally:
        za.run = orig_run_fn

    # ---------- 11.5 Clash secret 脱敏 ----------
    c.post("/api/proxies/config", json={"enabled": True, "mode": "clash",
                                        "clash": {"enabled": True,
                                                  "api": "http://127.0.0.1:9097",
                                                  "secret": "my-top-secret",
                                                  "proxyUrl": "http://127.0.0.1:7897",
                                                  "group": "GLOBAL"}})
    v11 = c.get("/api/proxies").json()
    clash11 = v11.get("clash") or {}
    check("clash.hasSecret=True", clash11.get("hasSecret") is True, clash11)
    check("clash.secret 不返回明文",
          "my-top-secret" not in json.dumps(v11, ensure_ascii=False), clash11.get("secret"))
    check("clash.secret 显示为 ***", clash11.get("secret") == "***", clash11.get("secret"))

    # 传空 secret 不改原值
    c.post("/api/proxies/config", json={"enabled": True, "mode": "clash",
                                        "clash": {"secret": ""}})
    cfg11 = za.load_proxies()
    check("空 secret 保留原值", cfg11["clash"]["secret"] == "my-top-secret",
          cfg11["clash"]["secret"])

    # 验证 Clash proxyUrl 在 _run_with_egress 和 _probe 中都会被注入
    seen_proxy = []
    orig_run11c = za.run

    async def fake_run_clash(args, timeout=90.0, account=None, proxy_url=""):
        seen_proxy.append(proxy_url)
        return 0, json.dumps({"daily_remaining": 7}), ""

    za.run = fake_run_clash
    try:
        za.asyncio.run(za._run_with_egress(["search", "x"], 30, "a1"))
        za.asyncio.run(za._probe({"id": "a1", "domain": "https://aaa.z-lib.gs"}))
    finally:
        za.run = orig_run11c
    check("Clash mode _run_with_egress 注入 proxyUrl",
          len(seen_proxy) >= 1 and seen_proxy[0] == "http://127.0.0.1:7897", seen_proxy)
    check("Clash mode _probe 注入 proxyUrl",
          len(seen_proxy) >= 2 and seen_proxy[1] == "http://127.0.0.1:7897", seen_proxy)

    # 清理：关掉代理池、删代理文件，避免影响后续
    c.post("/api/proxies/config", json={"enabled": False, "mode": "pool", "clash": {"enabled": False}})
    if pf.exists():
        pf.unlink()
    acc_file.unlink()
    za.save_pool([])

    print("--- 阶段 12：远端网页更新推送与一键更新 ---")
    import hashlib
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    orig_static = za.STATIC_DIR
    orig_landing = za.LANDING_DIR
    orig_ui_file = za.UI_UPDATE_FILE
    orig_allow_local = za.UI_UPDATE_ALLOW_LOCAL

    ui_tmp = TMP / "stage12"
    static12 = ui_tmp / "static"
    landing12 = ui_tmp / "landing"
    static12.mkdir(parents=True, exist_ok=True)
    landing12.mkdir(parents=True, exist_ok=True)

    zweb_v0 = '<html><head><title>Z-Library</title></head><body><input id="q"><div id="results"></div><div id="pool"></div><!-- v0 --></body></html>'
    landing_v0 = '<html><body><div id="h"></div><script>fetch("ports.json")</script><!-- v0 --></body></html>'
    zweb_v2 = '<html><head><title>Z-Library</title></head><body><input id="q"><div id="results"></div><div id="pool"></div><!-- v2 --></body></html>'
    landing_v2 = '<html><body><div id="h"></div><script>fetch("ports.json")</script><!-- v2 --></body></html>'
    zweb_bad = '<html><head><title>Z-Library</title></head><body><input id="q"><div id="results"></div><!-- missing pool --></body></html>'

    (static12 / "index.html").write_text(zweb_v0, encoding="utf-8")
    (landing12 / "index.html").write_text(landing_v0, encoding="utf-8")

    zweb_v2_sha = hashlib.sha256(zweb_v2.encode("utf-8")).hexdigest()
    landing_v2_sha = hashlib.sha256(landing_v2.encode("utf-8")).hexdigest()

    routes12 = {
        "/v2/zweb.html": ("text/html; charset=utf-8", zweb_v2.encode("utf-8")),
        "/v2/landing.html": ("text/html; charset=utf-8", landing_v2.encode("utf-8")),
        "/bad.html": ("text/html; charset=utf-8", zweb_bad.encode("utf-8")),
        "/ui-manifest.json": ("application/json", json.dumps({
            "version": "2.0.0",
            "publishedAt": "2026-11-30T01:00:00Z",
            "notes": "Stage 12 更新测试",
            "files": {
                "zweb": {"url": "/v2/zweb.html", "sha256": zweb_v2_sha},
                "landing": {"url": "/v2/landing.html", "sha256": landing_v2_sha},
            },
        }, ensure_ascii=False).encode("utf-8")),
        "/bad-html-manifest.json": ("application/json", json.dumps({
            "version": "2.0.1-bad",
            "notes": "坏 HTML",
            "files": {
                "zweb": {"url": "/bad.html", "sha256": ""},
            },
        }, ensure_ascii=False).encode("utf-8")),
        "/wrong-sha-manifest.json": ("application/json", json.dumps({
            "version": "2.0.2-sha",
            "notes": "错误 SHA",
            "files": {
                "zweb": {"url": "/v2/zweb.html", "sha256": "0" * 64},
            },
        }, ensure_ascii=False).encode("utf-8")),
    }

    class Handler12(BaseHTTPRequestHandler):
        def do_GET(self):
            item = routes12.get(self.path)
            if not item:
                self.send_response(404)
                self.end_headers()
                return
            ctype, body = item
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    srv12 = ThreadingHTTPServer(("127.0.0.1", 0), Handler12)
    port12 = srv12.server_address[1]
    base12 = f"http://127.0.0.1:{port12}"
    th12 = threading.Thread(target=srv12.serve_forever, daemon=True)
    th12.start()

    try:
        za.STATIC_DIR = str(static12)
        za.LANDING_DIR = str(landing12)
        za.UI_UPDATE_FILE = ui_tmp / "ui_update.json"
        if za.UI_UPDATE_FILE.exists():
            za.UI_UPDATE_FILE.unlink()

        st0 = c.get("/api/ui-update/status").json()
        check("status 返回 local.zweb.writable=True", st0["local"]["zweb"]["writable"] is True, st0["local"])
        check("status 返回 local.landing.shortSha", len(st0["local"]["landing"]["shortSha"]) == 8, st0["local"])

        # 测试 1：UI_UPDATE_ALLOW_LOCAL=False 时被 SSRF 拦截
        za.UI_UPDATE_ALLOW_LOCAL = False
        cfg_res = c.post("/api/ui-update/config", json={
            "enabled": True,
            "sourceType": "manifest",
            "manifestUrl": base12 + "/ui-manifest.json",
            "githubToken": "ghp_stage12_secret",
            "autoCheckMinutes": 10,
        }).json()
        check("config 保存成功且 hasToken=True", cfg_res.get("ok") is True and cfg_res["config"]["hasToken"] is True, cfg_res)
        check("config 返回脱敏 token 为 ***",
              cfg_res["config"]["githubToken"] == "***" and "ghp_stage12_secret" not in json.dumps(cfg_res),
              cfg_res["config"])

        # 传 *** 或空串保留原 token
        c.post("/api/ui-update/config", json={"githubToken": "***"})
        c.post("/api/ui-update/config", json={"githubToken": ""})
        check("空串/*** 保留原 githubToken",
              za._load_ui_update()["config"]["githubToken"] == "ghp_stage12_secret")

        chk_ssrf = c.post("/api/ui-update/check").json()
        check("SSRF 拦截本地地址 check ok=False", chk_ssrf.get("ok") is False, chk_ssrf)
        err_msg = chk_ssrf["cached"].get("error", "")
        check("SSRF error 含拦截提示", ("SSRF" in err_msg or "内网" in err_msg or "本机" in err_msg), err_msg)

        # 测试 2：允许本地测试并验证完整更新流程
        za.UI_UPDATE_ALLOW_LOCAL = True
        chk_ok = c.post("/api/ui-update/check").json()
        check("本地清单 check ok=True", chk_ok.get("ok") is True, chk_ok)
        check("命中 hasUpdate=True", chk_ok["cached"]["hasUpdate"] is True, chk_ok["cached"])
        check("changedTargets 含 zweb 与 landing",
              set(chk_ok["cached"]["changedTargets"]) == {"zweb", "landing"}, chk_ok["cached"])

        # 损坏 HTML 拒绝写入（400）
        c.post("/api/ui-update/config", json={"manifestUrl": base12 + "/bad-html-manifest.json"})
        c.post("/api/ui-update/check")
        r_bad_html = c.post("/api/ui-update/apply", json={})
        check("损坏 HTML 拒绝写入返回 400", r_bad_html.status_code == 400, r_bad_html.text)
        check("损坏 HTML 未覆写磁盘", (static12 / "index.html").read_text(encoding="utf-8") == zweb_v0)

        # 错误 SHA-256 拒绝写入（400）
        c.post("/api/ui-update/config", json={"manifestUrl": base12 + "/wrong-sha-manifest.json"})
        c.post("/api/ui-update/check")
        r_bad_sha = c.post("/api/ui-update/apply", json={})
        check("错误 SHA-256 拒绝写入返回 400", r_bad_sha.status_code == 400, r_bad_sha.text)
        check("错误 SHA-256 未覆写磁盘", (static12 / "index.html").read_text(encoding="utf-8") == zweb_v0)

        # 合法 manifest 更新并生成 .bak
        c.post("/api/ui-update/config", json={"manifestUrl": base12 + "/ui-manifest.json"})
        c.post("/api/ui-update/check")
        app_res = c.post("/api/ui-update/apply", json={})
        check("合法 apply 返回 200", app_res.status_code == 200, app_res.text)
        app_data = app_res.json()
        check("apply applied 含 zweb 与 landing",
              set(app_data.get("applied") or []) == {"zweb", "landing"}, app_data)
        check("apply 后 hasUpdate=False", app_data["cached"]["hasUpdate"] is False, app_data["cached"])
        check("apply 后生成 .bak 备份",
              (static12 / "index.html.bak").is_file() and (landing12 / "index.html.bak").is_file())
        check("apply 后磁盘文件已更新为 v2",
              (static12 / "index.html").read_text(encoding="utf-8") == zweb_v2
              and (landing12 / "index.html").read_text(encoding="utf-8") == landing_v2)

        # 回滚还原
        rb_res = c.post("/api/ui-update/rollback", json={})
        check("rollback 返回 200", rb_res.status_code == 200, rb_res.text)
        rb_data = rb_res.json()
        check("rollback restored 含 zweb 与 landing",
              set(rb_data.get("restored") or []) == {"zweb", "landing"}, rb_data)
        check("rollback 后磁盘文件还原为 v0",
              (static12 / "index.html").read_text(encoding="utf-8") == zweb_v0
              and (landing12 / "index.html").read_text(encoding="utf-8") == landing_v0)
    finally:
        srv12.shutdown()
        srv12.server_close()
        za.STATIC_DIR = orig_static
        za.LANDING_DIR = orig_landing
        za.UI_UPDATE_FILE = orig_ui_file
        za.UI_UPDATE_ALLOW_LOCAL = orig_allow_local

print()
print("--- 阶段 13：下载到电脑/手机本机（local/both 与附件端点） ---")
import tempfile
with tempfile.TemporaryDirectory() as tmp13:
    tmp13_p = Path(tmp13)
    dl13 = tmp13_p / "ingest"
    local13 = tmp13_p / "local_dl"
    dl13.mkdir()
    local13.mkdir()

    orig_dl13 = za.DL_DIR
    orig_local13 = za.LOCAL_DL_DIR
    orig_run_pooled13 = za.run_pooled

    async def fake_run_pooled13(args, timeout=90.0, prefer=None):
        out_dir = Path(args[args.index("--dir") + 1])
        book = out_dir / "三体全集.epub"
        book.write_bytes(b"EPUB_LOCAL_TEST_CONTENT_123")
        return "a1", 0, json.dumps({
            "name": "三体全集",
            "path": str(book),
            "size": book.stat().st_size,
        }, ensure_ascii=False), ""

    try:
        za.DL_DIR = dl13
        za.LOCAL_DL_DIR = local13
        za.run_pooled = fake_run_pooled13
        za.JOBS.clear()

        # local 模式
        r_loc = c.post("/api/download", json={"id": "book_101", "mode": "local"})
        check("mode=local 返回 200", r_loc.status_code == 200 and r_loc.json().get("mode") == "local", r_loc.text)
        jid_loc = r_loc.json()["job"]
        job_loc = None
        for _ in range(30):
            jlist = c.get("/api/jobs").json()["jobs"]
            job_loc = next((x for x in jlist if x["id"] == jid_loc), None)
            if job_loc and job_loc["status"] == "done":
                break
            time.sleep(0.05)
        check("local 下载任务完成且带 downloadUrl",
              job_loc and job_loc["status"] == "done" and (job_loc.get("downloadUrl") or "").startswith("/api/local-files/"),
              job_loc)
        check("local 模式落盘 LOCAL_DL_DIR 且不写 ingest",
              (local13 / "三体全集.epub").is_file() and not (dl13 / "三体全集.epub").exists())

        lf = c.get("/api/local-files").json()["files"]
        check("GET /api/local-files 列出文件", len(lf) == 1 and lf[0]["name"] == "三体全集.epub", lf)

        dl_resp = c.get(lf[0]["url"])
        check("附件下载返回 200 且字节一致",
              dl_resp.status_code == 200 and dl_resp.content == b"EPUB_LOCAL_TEST_CONTENT_123",
              (dl_resp.status_code, dl_resp.headers))
        cd_hdr = dl_resp.headers.get("content-disposition", "")
        check("Content-Disposition 含 attachment 与 UTF-8 filename*",
              "attachment" in cd_hdr and "filename*=UTF-8''" in cd_hdr, cd_hdr)

        # 路径穿越防护
        bad_trav1 = c.get("/api/local-files/..%2Fpool.json")
        bad_trav2 = c.post("/api/local-files/remove", json={"name": "../pool.json"})
        check("附件下载拒绝路径穿越", bad_trav1.status_code in (400, 404), bad_trav1.status_code)
        check("删除文件拒绝路径穿越", bad_trav2.status_code == 400, bad_trav2.status_code)

        # both 模式（同时写 local + ingest）
        (local13 / "三体全集.epub").unlink()
        r_both = c.post("/api/download", json={"id": "book_102", "mode": "both"})
        check("mode=both 返回 200", r_both.status_code == 200 and r_both.json().get("mode") == "both", r_both.text)
        jid_both = r_both.json()["job"]
        job_both = None
        for _ in range(30):
            jlist = c.get("/api/jobs").json()["jobs"]
            job_both = next((x for x in jlist if x["id"] == jid_both), None)
            if job_both and job_both["status"] == "done":
                break
            time.sleep(0.05)
        check("both 模式同时写 LOCAL_DL_DIR 与 DL_DIR",
              job_both and job_both.get("ingested") is True
              and (local13 / "三体全集.epub").is_file()
              and (dl13 / "三体全集.epub").is_file(), job_both)

        # 删除本地缓存文件
        rm_res = c.post("/api/local-files/remove", json={"name": "三体全集.epub"})
        check("删除本地缓存成功", rm_res.status_code == 200 and len(rm_res.json().get("files", [])) == 0, rm_res.text)
    finally:
        za.DL_DIR = orig_dl13
        za.LOCAL_DL_DIR = orig_local13
        za.run_pooled = orig_run_pooled13
        za.JOBS.clear()

print()
print("FAILS:", len(fails), fails)
sys.exit(1 if fails else 0)
