# -*- coding: utf-8 -*-
"""触发一次连续 7 日扫描（T3.1 的运维/演示入口）。

后端把"取数 + 调云函数② + 落库"放在 /api/internal/badges/scan 一个入口里，
本脚本只负责按调度身份调用它，因此定时与手工走的是同一条链路：
    python scripts/run_daily_scan.py --trigger timer
    python scripts/run_daily_scan.py --trigger manual --dry-run

令牌从环境变量 SCHEDULE_TOKEN 读取；也可用 --token 传入（不推荐，会留在命令历史里）。

真云验证：脚本默认把 curl 结果按预算字段打印，便于和
cloud/daily_scan/verify_cloud.py 的输出并排对照。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")
MIN_TOKEN_LENGTH = 16


def load_schedule_token() -> str | None:
    """取调度令牌：环境变量优先，其次读 backend/.env（给 Windows 计划任务用）。"""
    token = os.getenv("SCHEDULE_TOKEN")
    if token:
        return token.strip()
    env_file = ROOT / "backend" / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("SCHEDULE_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def call(base: str, body: dict, token: str, timeout: float) -> tuple[int, dict]:
    request = urllib.request.Request(
        base.rstrip("/") + "/api/internal/badges/scan",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Schedule-Token": token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def main() -> int:
    parser = argparse.ArgumentParser(description="触发一次连续 7 日扫描")
    parser.add_argument("--base", default=DEFAULT_BASE, help="后端地址")
    parser.add_argument("--trigger", choices=("timer", "manual"), default="manual")
    parser.add_argument("--as-of", help="业务日 YYYY-MM-DD，缺省为今天（UTC+8）")
    parser.add_argument("--dry-run", action="store_true", help="只判定不落库")
    parser.add_argument("--token", help="调度令牌，缺省读 SCHEDULE_TOKEN")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    token = args.token or load_schedule_token()
    if not token or len(token) < MIN_TOKEN_LENGTH:
        print("缺少 SCHEDULE_TOKEN（或长度不足 16），请先在后端 .env 与当前环境里配置",
              file=sys.stderr)
        return 2

    body = {"trigger": args.trigger, "dry_run": args.dry_run}
    if args.as_of:
        body["as_of"] = args.as_of

    status, payload = call(args.base, body, token, args.timeout)
    if status != 200:
        print(f"失败：HTTP {status} {payload}", file=sys.stderr)
        return 1

    summary = payload["summary"]
    print(f"扫描号 {payload['scan_id']}  digest {payload['digest'][:16]}  "
          f"触发源 {payload['trigger']}  业务日 {payload['as_of']}")
    print(f"窗口 {payload['window']['start_date']} ~ {payload['window']['end_date']}"
          f"（{payload['window']['days']} 天，{payload['window']['timezone']}）")
    print(f"学生 {summary['students']}  达标 {summary['eligible']}  "
          f"新增 {summary['inserted']}  跳过 {summary['skipped_existing']}  "
          f"云函数耗时 {payload.get('cloud_elapsed_ms')} ms")
    if args.dry_run:
        print("dry-run：未写入数据库")
    return 0


if __name__ == "__main__":
    sys.exit(main())
