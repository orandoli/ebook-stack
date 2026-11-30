r"""harvest_loop.py —— 容器内定时采集循环。

环境变量：
  HARVEST_HOURS   间隔小时数（默认 6，最小 0.1）
  HARVEST_COUNT   每轮请求次数（默认 20）
  HARVEST_WORKERS 线程数（默认 4）
  HARVEST_ONCE    =1 只跑一次就退出（给外部 cron 用）
"""
import os
import sys
import time
import traceback

import harvest as H

try:
    from app import probe_domain as _probe_domain
except Exception:
    _probe_domain = None


def log(msg):
    print("[harvest " + time.strftime("%H:%M:%S") + "] " + msg, flush=True)


def main():
    hours = float(os.environ.get("HARVEST_HOURS", "6"))
    count = int(os.environ.get("HARVEST_COUNT", "20"))
    workers = int(os.environ.get("HARVEST_WORKERS", "4"))
    once = os.environ.get("HARVEST_ONCE", "") == "1"
    gap = max(360.0, hours * 3600)

    log("配置: 每 %.1f 小时 / %d 次请求 / %d 线程" % (hours, count, workers))
    # 容器刚起来时等一会儿，避免和网关抢启动
    if not once:
        time.sleep(20)

    while True:
        try:
            res = H.harvest(count, workers, probe=_probe_domain)
            info = H.save(res)
            # 关键：不只建池条目，还要 mirrors add + 登录，让条目真的能用
            if os.environ.get("HARVEST_PROVISION", "1") == "1":
                done, failed = H.provision_pool(
                    res, per_host=int(os.environ.get("HARVEST_PER_HOST", "3")))
                fed = [d["id"] for d in done]
                log("完成: 账号 %d 个(命中 %.0f%%)，累计 %d，可用域名 %d 个，入池 %d 个%s"
                    % (res["accountCount"], res["yieldRate"], info["accountsTotal"],
                       len(res["ok"]), len(fed), (" " + ",".join(fed)) if fed else ""))
                if failed:
                    log("未入池: " + "; ".join(
                        "%s(%s)" % (f["host"], f["reason"][:40]) for f in failed))
                # 采完让网关清一遍失效号（异常不影响主循环）
                try:
                    import json as _json
                    import urllib.request as _ur
                    req = _ur.Request(H.GATEWAY + "/api/pool/prune", data=b"{}",
                                      headers=H._auth_headers(),
                                      method="POST")
                    with _ur.urlopen(req, timeout=180) as r:
                        out = _json.loads(r.read().decode())
                    pr = out.get("pruned") or []
                    if pr:
                        log("清理失效号 %d 个: %s，剩余 %d"
                            % (len(pr), "; ".join("%s(%s)" % (x["id"], x["reason"]) for x in pr[:5]),
                               out.get("remaining", 0)))
                    else:
                        log("清理检查完成，无失效号，剩余 %d" % out.get("remaining", 0))
                except Exception as exc:
                    log("清理请求失败（不影响采集）: " + str(exc)[:120])
            else:
                fed = H.feed_pool(res)
                log("完成: 账号 %d 个，可用域名 %d 个，入池 %d 个"
                    % (res["accountCount"], len(res["ok"]), len(fed)))
        except Exception:
            log("失败:\n" + traceback.format_exc()[-1200:])
        if once:
            return 0
        log("下次 %.1f 小时后" % hours)
        time.sleep(gap)


if __name__ == "__main__":
    sys.exit(main())
