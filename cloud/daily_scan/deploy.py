# -*- coding: utf-8 -*-
"""把函数② daily_scan 部署到华为云 FunctionGraph，并建每日定时触发器（T3.1）。

凭证只从环境变量读取，不落盘、不进仓库：
    HW_AK           访问密钥 ID
    HW_SK           访问密钥
    HW_REGION       区域，默认 cn-north-4
    HW_PROJECT_ID   可选，缺省时按区域向 IAM 查询

用法：
    python cloud/daily_scan/deploy.py --dry-run     # 只校验打包与本地判定，不联网
    python cloud/daily_scan/deploy.py               # 真实创建/更新函数 + 建触发器
    python cloud/daily_scan/deploy.py --skip-trigger  # 只发代码，不动触发器

行为：
    函数不存在 → 创建（Python 3.9、128 MB、超时 15 秒）
    函数已存在 → 只更新代码（同一份 zip 重发会得到 409 FSS.0409，视为"无需更新"）
    触发器不存在或写法不一致 → 建/重建；写法正确则保留

两个必须记住的坑（详见 docs/cloud-daily-scan.md）：
    1. event_type_code 必须写 "TIMER"（全大写）。写 "Timer" 时触发器创建成功、
       状态 ACTIVE、参数读回正常，但调度器从不触发，监控里连调用尝试都没有。
    2. 已创建的 TIMER 触发器不能改 schedule（FSS.1153），换节奏只能删除重建。
"""

import argparse
import base64
import io
import json
import os
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_NAME = "study-time-daily-scan"
DEFAULT_REGION = "cn-north-4"
HANDLER = "index.handler"
RUNTIME = "Python3.9"
MEMORY = 128
TIMEOUT = 15

TRIGGER_NAME = "daily-scan-0100"
# 每天北京时间 01:00。显式 CRON_TZ 钉住时区，不依赖区域默认时区。
CRON = "CRON_TZ=Asia/Shanghai 0 0 1 * * *"
EVENT_TYPE_CODE = "TIMER"
USER_EVENT = json.dumps({"task": "streak_scan", "source": "timer"}, ensure_ascii=False)


def clear_proxy():
    """华为云是境内服务，必须清空代理，否则连接会被劫持或超时。"""
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                "ALL_PROXY", "all_proxy"):
        os.environ.pop(key, None)
    os.environ.setdefault("NO_PROXY", "*")


def build_zip() -> bytes:
    """FunctionGraph 要求入口文件在压缩包顶层。"""
    source = HERE / "index.py"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(source, arcname="index.py")
    return buffer.getvalue()


def smoke() -> None:
    sys.path.insert(0, str(HERE))
    import index as function_module

    good = function_module.handler({
        "trigger_type": "TIMER",
        "time": "2026-12-04T01:00:00+08:00",
        "records": [{"student_key": "s01", "recorded_dates": [
            "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01",
            "2026-12-02", "2026-12-03", "2026-12-04"]}],
    })
    if good["state"] != "ok" or good["summary"]["to_award"] != 1:
        raise SystemExit(f"本地冒烟失败：{good['summary']}")

    broken = function_module.handler({
        "trigger_type": "TIMER",
        "as_of": "2026-12-04",
        "records": [{"student_key": "s02", "recorded_dates": [
            "2026-11-28", "2026-11-29", "2026-11-30",
            "2026-12-02", "2026-12-03", "2026-12-04"]}],
    })
    if broken["summary"]["to_award"] != 0:
        raise SystemExit(f"断签用例失败：{broken['summary']}")

    print("本地冒烟通过：连续 7 日颁发 1 人；断签一天后不颁发")


def load_project_id(region: str) -> str:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkiam.v3 import IamClient, KeystoneListProjectsRequest

    project_id = os.getenv("HW_PROJECT_ID")
    if project_id:
        return project_id
    credentials = BasicCredentials(os.environ["HW_AK"], os.environ["HW_SK"])
    client = IamClient.new_builder().with_credentials(credentials) \
        .with_endpoint("https://iam.myhuaweicloud.com").build()
    projects = client.keystone_list_projects(
        KeystoneListProjectsRequest(name=region)).projects
    if not projects:
        raise SystemExit(f"IAM 中找不到区域 {region} 对应的项目")
    return projects[0].id


def make_client(region: str, project_id: str):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkfunctiongraph.v2 import FunctionGraphClient
    from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import (
        FunctionGraphRegion,
    )

    credentials = BasicCredentials(
        os.environ["HW_AK"], os.environ["HW_SK"], project_id)
    return FunctionGraphClient.new_builder().with_credentials(credentials) \
        .with_region(FunctionGraphRegion.value_of(region)).build()


def find_function(client, name: str):
    from huaweicloudsdkfunctiongraph.v2 import ListFunctionsRequest

    for item in client.list_functions(ListFunctionsRequest()).functions or []:
        if item.func_name == name:
            return item
    return None


def create_function(client, name: str, zip_bytes: bytes):
    from huaweicloudsdkfunctiongraph.v2 import (
        CreateFunctionRequest,
        CreateFunctionRequestBody,
        FuncCode,
    )

    body = CreateFunctionRequestBody(
        func_name=name,
        package="default",
        runtime=RUNTIME,
        timeout=TIMEOUT,
        handler=HANDLER,
        memory_size=MEMORY,
        code_type="zip",
        code_filename="index.zip",
        func_code=FuncCode(file=base64.b64encode(zip_bytes).decode("ascii")),
        description="智学时光：每日定时触发，连续 7 日学习扫描与勋章判定（T3.1）",
    )
    return client.create_function(CreateFunctionRequest(body=body))


def update_code(client, urn: str, zip_bytes: bytes):
    from huaweicloudsdkfunctiongraph.v2 import (
        FuncCode,
        UpdateFunctionCodeRequest,
        UpdateFunctionCodeRequestBody,
    )

    body = UpdateFunctionCodeRequestBody(
        code_type="zip",
        code_filename="index.zip",
        func_code=FuncCode(file=base64.b64encode(zip_bytes).decode("ascii")),
    )
    return client.update_function_code(
        UpdateFunctionCodeRequest(function_urn=urn, body=body))


def list_triggers(client, urn: str) -> list:
    from huaweicloudsdkfunctiongraph.v2 import ListFunctionTriggersRequest

    response = client.list_function_triggers(
        ListFunctionTriggersRequest(function_urn=urn))
    return getattr(response, "body", None) or []


def ensure_timer_trigger(client, urn: str):
    """确保存在一个按 CRON 每日触发的 TIMER 触发器，写法不一致则删除重建。"""
    from huaweicloudsdkfunctiongraph.v2 import (
        CreateFunctionTriggerRequest,
        CreateFunctionTriggerRequestBody,
        DeleteFunctionTriggerRequest,
        TriggerEventDataRequestBody,
    )

    for trigger in list_triggers(client, urn):
        if trigger.trigger_type_code.upper() != "TIMER":
            continue
        schedule = getattr(trigger.event_data, "schedule", None)
        if schedule == CRON and trigger.trigger_status == "ACTIVE":
            print(f"定时触发器已存在且写法正确：{trigger.trigger_id}")
            return trigger, False
        print(f"定时触发器写法不一致（{schedule}），删除后重建")
        client.delete_function_trigger(DeleteFunctionTriggerRequest(
            function_urn=urn, trigger_id=trigger.trigger_id,
            trigger_type_code="TIMER"))

    body = CreateFunctionTriggerRequestBody(
        trigger_type_code="TIMER",
        trigger_status="ACTIVE",
        event_type_code=EVENT_TYPE_CODE,
        event_data=TriggerEventDataRequestBody(
            name=TRIGGER_NAME,
            schedule_type="Cron",
            schedule=CRON,
            user_event=USER_EVENT,
        ),
    )
    try:
        created = client.create_function_trigger(
            CreateFunctionTriggerRequest(function_urn=urn, body=body))
        print(f"定时触发器已创建：{created.trigger_id}")
        return created, True
    except Exception:  # noqa: BLE001
        # 接口偶尔返回错误但触发器已经建成，一律以列出结果为准
        for trigger in list_triggers(client, urn):
            if (getattr(trigger.event_data, "name", "") or "") == TRIGGER_NAME:
                print(f"定时触发器已创建（接口报错但已存在）：{trigger.trigger_id}")
                return trigger, True
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="部署 daily_scan 到 FunctionGraph")
    parser.add_argument("--name", default=os.getenv("HW_FUNCTION_NAME", DEFAULT_NAME))
    parser.add_argument("--region", default=os.getenv("HW_REGION", DEFAULT_REGION))
    parser.add_argument("--dry-run", action="store_true",
                        help="只校验打包与入口，不访问云端")
    parser.add_argument("--skip-trigger", action="store_true",
                        help="只发代码，不创建/修正定时触发器")
    args = parser.parse_args()

    clear_proxy()
    zip_bytes = build_zip()
    print(f"打包完成：index.py → {len(zip_bytes)} 字节 zip")
    smoke()

    if args.dry_run:
        print("dry-run 结束：未访问云端")
        return 0

    for key in ("HW_AK", "HW_SK"):
        if not os.getenv(key):
            raise SystemExit(f"缺少环境变量 {key}；真实部署需要华为云访问密钥")

    project_id = load_project_id(args.region)
    client = make_client(args.region, project_id)
    existing = find_function(client, args.name)

    if existing:
        print(f"函数已存在，更新代码：{existing.func_urn}")
        try:
            update_code(client, existing.func_urn, zip_bytes)
            action = "updated"
        except Exception as exc:  # noqa: BLE001
            if "FSS.0409" in str(exc):
                print("代码与云端一致，跳过更新（FSS.0409）")
                action = "unchanged"
            else:
                raise
        urn = existing.func_urn
    else:
        print(f"创建新函数：{args.name}（{args.region}）")
        created = create_function(client, args.name, zip_bytes)
        urn, action = created.func_urn, "created"

    record = {
        "function_name": args.name,
        "region": args.region,
        "project_id": project_id,
        "function_urn": urn,
        "runtime": RUNTIME,
        "memory_mb": MEMORY,
        "timeout_s": TIMEOUT,
        "action": action,
    }

    if not args.skip_trigger:
        trigger, created_now = ensure_timer_trigger(client, urn)
        record["timer_trigger"] = {
            "trigger_id": trigger.trigger_id,
            "status": trigger.trigger_status,
            "trigger_type_code": trigger.trigger_type_code,
            "event_type_code": EVENT_TYPE_CODE,
            "schedule_type": "Cron",
            "schedule": CRON,
            "user_event": USER_EVENT,
            "created_this_run": created_now,
        }

    (HERE / ".deployed.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"完成：{action}")
    print(f"URN：{urn}")
    if "timer_trigger" in record:
        info = record["timer_trigger"]
        print(f"触发器：{info['trigger_id']}（{info['schedule']}）")
    print("下一步：python cloud/daily_scan/verify_cloud.py（契约与一致性自检）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
