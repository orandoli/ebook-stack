"""Thin CLI wrapper around SyncService so scripts/harvest.ps1 continues working."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
from pathlib import Path

_ZWEB_DIR = Path(__file__).resolve().parent
if str(_ZWEB_DIR) not in sys.path:
    sys.path.insert(0, str(_ZWEB_DIR))

from adapters.zlib_cli import ZlibCliAdapter
from core.config import Settings
from db.connection import Database
from db.migrate_json import migrate_legacy_json
from db.schema import initialize_schema
from services.pool_service import PoolService
from services.probe_service import ProbeService
from services.proxy_service import ProxyService
from services.sync_service import SyncService


async def _run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    db = Database(settings.db_file)
    try:
        initialize_schema(db)
        migrate_legacy_json(db, settings)
        cli = ZlibCliAdapter(settings)
        proxy = ProxyService(settings, db, cli)
        probe = ProbeService()
        pool = PoolService(settings, db, proxy)
        sync = SyncService(settings, db, probe, pool=pool, proxy=proxy)

        out = await sync.run_harvest_once(count=args.count, workers=args.workers)
        res = out["result"]
        info = out["store"]
        fed = out["fed"]

        if args.feed_pool and not args.provision:
            ok_hosts = {d.removeprefix("https://").removeprefix("http://") for d in res.get("ok", [])}
            for host in res.get("entries", {}):
                if host in ok_hosts:
                    aid = host.replace(".", "-")[:30]
                    pool.add_account(aid, domain="https://" + host, label="harvest:" + host, enabled=True)
                    if aid not in fed:
                        fed.append(aid)

        if args.json:
            print(json.dumps({"result": res, "store": info, "fed": fed}, ensure_ascii=False, indent=2))
            return 0

        print("=" * 64)
        print(f"采集完成：{res['durationSec']}s（{res['asked']} 次 / {res['workers']} 线程）")
        print(
            f"账号 {res['accountCount']} 个，命中率 {res['yieldRate']}%，"
            f"累计 {info['accountsTotal']}（新增 {info['accountsAdded']}）"
        )
        for host, e in res["entries"].items():
            print(f"入口 {host}  本次账号 {len(e['accounts'])}")
            print(f"  官方域名 {', '.join(e.get('officialDomains') or []) or '(无)'}")
        print("域名体检:")
        for c in res["checked"]:
            print(f"  {'✓' if c.get('ok') else '✗'} {c['domain']:<42} {c.get('verdict')}")
        print(f"可用 {len(res['ok'])} 个：{', '.join(res['ok']) or '(无)'}")
        if fed:
            print(f"已灌入账号池：{', '.join(fed)}")
        return 0
    finally:
        db.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Z-Library 入口与账号采集")
    ap.add_argument("-n", "--count", type=int, default=20)
    ap.add_argument("-w", "--workers", type=int, default=4)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--feed-pool", action="store_true", help="只建池条目（有域名无 session）")
    ap.add_argument("--provision", action="store_true", help="建池条目 + mirrors add + cookie 登录")
    ap.add_argument("--per-host", type=int, default=3, help="每个入口最多试几个账号登录（默认 3）")
    args = ap.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.exit(main())
