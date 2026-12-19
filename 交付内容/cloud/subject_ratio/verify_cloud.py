"""部署后自检：契约、本地一致性、时延。

三种目标：
    --stub              打到本地替身（默认 http://127.0.0.1:9101/），不需要云端凭证
    --urn <函数URN>     用 SDK 同步调用真实 FunctionGraph
    （都不给）          读取 deploy.py 生成的 .deployed.json 里的 URN

检查内容：
    1. 三组输入（25+25、数学60+英语40、空周）的返回值是否符合契约；
    2. 云端返回的分钟与占比，是否与本地 subject_totals 同规则计算结果一致；
    3. 每次调用的往返时延，给出最小/中位/最大。

任何一项不符就返回非零退出码，便于接进 CI 或验收脚本。
"""

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(HERE))

from app.analytics_metrics import subject_totals  # noqa: E402

CASES = [
    ("两段数学 25+25", [
        {"subject_id": 1, "subject_name": "数学", "minutes": 25},
        {"subject_id": 1, "subject_name": "数学", "minutes": 25},
    ]),
    ("数学60 + 英语40", [
        {"subject_id": 1, "subject_name": "数学", "minutes": 60},
        {"subject_id": 2, "subject_name": "英语", "minutes": 40},
    ]),
    ("空周", []),
]


def invoke_http(url: str, payload: dict, timeout: float = 10.0):
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def invoke_sdk(urn: str, payload: dict, region: str, project_id: str):
    """同步调用云端函数。

    FunctionGraph 同步调用时，函数输出本身就是响应体，SDK 会把它往
    InvokeFunctionResponse 模型里塞，字段名对不上的部分只能从
    raw_content 里取，所以这里统一读 raw_content 再解析。
    函数返回体用 state 而不是 status，原因见 index.py 的说明。
    """
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.http.http_config import HttpConfig
    from huaweicloudsdkfunctiongraph.v2 import FunctionGraphClient, InvokeFunctionRequest
    from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import FunctionGraphRegion

    credentials = BasicCredentials(
        os.environ["HW_AK"], os.environ["HW_SK"], project_id)
    # 显式超时：SDK 默认 (60s 连接, 120s 读取) 对自检脚本过长；
    # 连接 5s、读取 30s，可用 HW_CONNECT_TIMEOUT / HW_READ_TIMEOUT 覆盖。
    http_config = HttpConfig.get_default_config()
    http_config.timeout = (
        float(os.getenv("HW_CONNECT_TIMEOUT", "5")),
        float(os.getenv("HW_READ_TIMEOUT", "30")),
    )
    client = FunctionGraphClient.new_builder().with_credentials(credentials) \
        .with_region(FunctionGraphRegion.value_of(region)) \
        .with_http_config(http_config).build()

    response = client.invoke_function(
        InvokeFunctionRequest(function_urn=urn, body=payload))
    raw = response.raw_content
    return json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)


def local_expectation(records):
    rows = [{"subject_id": r["subject_id"], "subject_name": r["subject_name"],
             "minutes": r["minutes"]} for r in records]
    return subject_totals(rows)


def compare(name, cloud, expected):
    problems = []
    cloud_total = int(cloud.get("total_minutes", -1))
    local_total = sum(item["minutes"] for item in expected)
    if cloud_total != local_total:
        problems.append(f"总分钟 云端 {cloud_total} ≠ 本地 {local_total}")

    cloud_map = {int(i["subject_id"]): (int(i["minutes"]), float(i["ratio"]))
                 for i in cloud.get("subjects", [])}
    local_map = {int(i["subject_id"]): (int(i["minutes"]), float(i["ratio"]))
                 for i in expected}
    if cloud_map != local_map:
        problems.append(f"科目明细不一致 云端 {cloud_map} ≠ 本地 {local_map}")
    if len(cloud.get("subjects", [])) != len(expected):
        problems.append("科目条目数不一致")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="subject_ratio 部署后自检")
    parser.add_argument("--stub", action="store_true", help="打到本地替身")
    parser.add_argument("--url", default="http://127.0.0.1:9101/")
    parser.add_argument("--urn")
    parser.add_argument("--region", default=os.getenv("HW_REGION", "cn-north-4"))
    parser.add_argument("--project-id", default=os.getenv("HW_PROJECT_ID"))
    parser.add_argument("--runs", type=int, default=3, help="时延采样次数")
    args = parser.parse_args()

    urn = args.urn
    if not args.stub and not urn:
        deployed = HERE / ".deployed.json"
        if not deployed.exists():
            raise SystemExit("没有 --stub 也没有 --urn，且找不到 .deployed.json；"
                             "先跑 deploy.py 或用 --stub 验证本地契约")
        meta = json.loads(deployed.read_text(encoding="utf-8"))
        urn = meta["function_urn"]
        args.region = meta.get("region", args.region)
        args.project_id = meta.get("project_id", args.project_id)

    if not args.stub and not (os.getenv("HW_AK") and os.getenv("HW_SK")):
        raise SystemExit("SDK 调用需要 HW_AK / HW_SK")

    latentcies = []
    failures = []
    for index, (name, records) in enumerate(CASES, start=1):
        payload = {"student_id": 1000 + index, "records": records}
        started = time.perf_counter()
        if args.stub:
            cloud = invoke_http(args.url, payload)
        else:
            cloud = invoke_sdk(urn, payload, args.region, args.project_id)
        elapsed = (time.perf_counter() - started) * 1000
        latentcies.append(elapsed)

        expected = local_expectation(records)
        problems = compare(name, cloud, expected)
        if cloud.get("state") != "ok":
            problems.append(f"state={cloud.get('state')}")

        state = "PASS" if not problems else "FAIL"
        summary = ", ".join(f"{i['subject_name']} {i['minutes']}分钟 {i['ratio']}%"
                            for i in cloud.get("subjects", [])) or "空列表"
        print(f"[{state}] {name}: 总 {cloud.get('total_minutes')} 分钟 | {summary} "
              f"| {elapsed:.0f} ms")
        failures.extend(f"{name}: {p}" for p in problems)

    for _ in range(max(0, args.runs - 1)):
        started = time.perf_counter()
        if args.stub:
            invoke_http(args.url, {"student_id": 1, "records": []})
        else:
            invoke_sdk(urn, {"student_id": 1, "records": []},
                       args.region, args.project_id)
        latentcies.append((time.perf_counter() - started) * 1000)

    print(f"\n时延（{len(latentcies)} 次）：最小 {min(latentcies):.0f} ms / "
          f"中位 {statistics.median(latentcies):.0f} ms / 最大 {max(latentcies):.0f} ms")

    if failures:
        print("\n失败项：")
        for item in failures:
            print(" -", item)
        return 1
    print("\n全部通过：契约、与本地一致性、时延均已记录")
    return 0


if __name__ == "__main__":
    sys.exit(main())
