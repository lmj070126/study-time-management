# -*- coding: utf-8 -*-
"""函数② 云端自检：契约、定时/手工一致、重复触发稳定、同一轮只颁一次、断签不颁。

用法：
    python cloud/daily_scan/verify_cloud.py --stub --runs 3    # 用本地替身（默认 9102）
    python cloud/daily_scan/verify_cloud.py --runs 3           # 用 .deployed.json 里的真云函数
    python cloud/daily_scan/verify_cloud.py --urn urn:fss:...  # 显式指定函数

退出码 0 表示全部 PASS，非 0 表示有 FAIL。
"""

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEPLOYED = HERE / ".deployed.json"

RECORDS = [
    {"student_key": "s01", "recorded_dates": [
        "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01",
        "2026-12-02", "2026-12-03", "2026-12-04"]},
    {"student_key": "s02", "recorded_dates": [
        "2026-11-28", "2026-11-29", "2026-11-30",
        "2026-12-02", "2026-12-03", "2026-12-04"]},
    {"student_key": "s03", "recorded_dates": [
        "2026-12-02", "2026-12-03", "2026-12-04"]},
]

TIMER_EVENT = {
    "version": "v2.0",
    "time": "2026-12-04T01:00:00+08:00",
    "trigger_type": "TIMER",
    "trigger_name": "daily-scan-0100",
    "user_event": "{\"task\": \"streak_scan\", \"source\": \"timer\"}",
    "as_of": "2026-12-04",
}
MANUAL_EVENT = {"source": "manual", "as_of": "2026-12-04"}


def clear_proxy():
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ.pop(key, None)
    os.environ.setdefault("NO_PROXY", "*")


def invoke_http(url: str, payload: dict, timeout: float = 15.0):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def invoke_sdk(urn: str, payload: dict, region: str, project_id: str):
    """同步调用云端函数。

    FunctionGraph 同步调用时函数输出本身就是响应体，SDK 会把它往
    InvokeFunctionResponse 模型里塞，字段名对不上的部分只能从 raw_content 取。
    """
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkfunctiongraph.v2 import (
        FunctionGraphClient,
        InvokeFunctionRequest,
    )
    from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import (
        FunctionGraphRegion,
    )

    credentials = BasicCredentials(
        os.environ["HW_AK"], os.environ["HW_SK"], project_id)
    client = FunctionGraphClient.new_builder().with_credentials(credentials) \
        .with_region(FunctionGraphRegion.value_of(region)).build()
    response = client.invoke_function(
        InvokeFunctionRequest(function_urn=urn, body=payload))
    raw = response.raw_content
    return json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)


def run_once(invoke, payload, label):
    started = time.time()
    body = invoke(payload)
    elapsed = int(round((time.time() - started) * 1000))
    summary = body["summary"]
    print(f"  [{label}] {body['scan_id']} digest={body['digest'][:16]} "
          f"学生={summary['students']} 应颁={summary['to_award']} "
          f"跳过={summary['skipped_existing']} 往返={elapsed}ms")
    return body


def check(body: dict, condition: bool, message: str, failures: list) -> None:
    if condition:
        print(f"  PASS  {message}")
    else:
        print(f"  FAIL  {message}")
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="daily_scan 云端自检")
    parser.add_argument("--stub", action="store_true", help="用本地替身")
    parser.add_argument("--url", help="触发地址（APIG 或替身）")
    parser.add_argument("--urn", help="函数 URN（SDK 直连）")
    parser.add_argument("--region", default=os.getenv("HW_REGION", "cn-north-4"))
    parser.add_argument("--project-id", default=os.getenv("HW_PROJECT_ID"))
    parser.add_argument("--runs", type=int, default=3, help="基本用例重复次数")
    args = parser.parse_args()

    clear_proxy()

    if args.stub or args.url:
        url = args.url or "http://127.0.0.1:9102/"
        print(f"目标：本地替身 {url}")
        invoke = lambda payload: invoke_http(url, payload)  # noqa: E731
    else:
        urn = args.urn
        region = args.region
        project_id = args.project_id
        if not urn:
            if not DEPLOYED.exists():
                raise SystemExit("没有 --stub / --url / --urn，也找不到 .deployed.json")
            meta = json.loads(DEPLOYED.read_text(encoding="utf-8"))
            urn = meta["function_urn"]
            region = meta.get("region", region)
            project_id = meta.get("project_id") or project_id
        if not project_id:
            raise SystemExit("SDK 直连需要 HW_PROJECT_ID 或 .deployed.json 中的 project_id")
        print(f"目标：真实云端 {urn}")
        invoke = lambda payload: invoke_sdk(urn, payload, region, project_id)  # noqa: E731

    failures = []
    timings = []

    print("\n1. 空扫描：定时事件 vs 手工事件")
    timer_empty = run_once(invoke, dict(TIMER_EVENT), "timer/empty")
    manual_empty = run_once(invoke, dict(MANUAL_EVENT), "manual/empty")
    check(timer_empty, timer_empty["scan_id"] == manual_empty["scan_id"],
          "两种触发的扫描号一致", failures)
    check(timer_empty, timer_empty["digest"] == manual_empty["digest"],
          "两种触发的 digest 一致", failures)

    print("\n2. 同一批记录：定时触发 vs 手工触发")
    timer_data = run_once(invoke, dict(TIMER_EVENT, records=RECORDS), "timer/records")
    manual_data = run_once(invoke, dict(MANUAL_EVENT, records=RECORDS), "manual/records")
    check(timer_data, timer_data["digest"] == manual_data["digest"],
          "两种触发在同一数据下 digest 相同", failures)
    check(timer_data, timer_data["summary"]["to_award"] == 1,
          "连续 7 日只应颁 1 人", failures)
    check(timer_data, [d["student_key"] for d in timer_data["core"]["decisions"]] ==
          sorted(d["student_key"] for d in timer_data["core"]["decisions"]),
          "判定顺序稳定（按学生键排序）", failures)

    print("\n3. 断签与重复触发")
    decisions = {d["student_key"]: d for d in timer_data["core"]["decisions"]}
    check(timer_data, decisions["s02"]["streak_days"] == 3,
          "12-01 断签后连续天数重新计数为 3", failures)
    check(timer_data, decisions["s02"]["action"] == "none",
          "断签学生不颁发", failures)
    repeat = run_once(invoke, dict(MANUAL_EVENT, records=RECORDS), "manual/records#2")
    check(repeat, repeat["digest"] == timer_data["digest"],
          "重复触发 digest 不变（幂等可核对）", failures)

    print("\n4. 同一轮只颁一次：传回已颁起点")
    already = dict(MANUAL_EVENT, records=RECORDS,
                   awarded_start_dates={"s01": [decisions["s01"]["streak_start_date"]]})
    second = run_once(invoke, already, "manual/already-awarded")
    by_key = {d["student_key"]: d for d in second["core"]["decisions"]}
    check(second, by_key["s01"]["action"] == "skip_existing",
          "已颁过的连续起点返回 skip_existing", failures)
    check(second, second["summary"]["to_award"] == 0,
          "应颁人数降为 0，不再产生第二条", failures)

    print("\n5. 时延抽样")
    for index in range(max(args.runs, 1)):
        started = time.time()
        invoke(dict(MANUAL_EVENT, records=RECORDS))
        timings.append(int(round((time.time() - started) * 1000)))
    timings.sort()
    print(f"  {len(timings)} 次：最小 {timings[0]}ms / 中位 {timings[len(timings)//2]}ms / "
          f"最大 {timings[-1]}ms")

    print("\n" + ("全部通过：契约、一致性、幂等、断签、时延均已记录"
                  if not failures else f"有 {len(failures)} 项失败"))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
