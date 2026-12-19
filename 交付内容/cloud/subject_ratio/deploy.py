"""把 subject_ratio 云函数部署到华为云 FunctionGraph。

凭证只从环境变量读取，不落盘、不进仓库：
    HW_AK       访问密钥 ID
    HW_SK       访问密钥
    HW_REGION   区域，默认 cn-north-4
    HW_PROJECT_ID  可选，缺省时按区域向 IAM 查询

用法：
    python cloud/subject_ratio/deploy.py --dry-run     # 不需要凭证，只校验打包
    python cloud/subject_ratio/deploy.py               # 真实创建/更新函数
    python cloud/subject_ratio/deploy.py --name study-time-subject-ratio

行为：
    函数不存在 → 创建（Python 3.9、128MB、超时 10 秒）
    函数已存在 → 只更新代码，不动配置

部署成功后把函数 URN 写到同目录 .deployed.json（已在 .gitignore 中），
供 verify_cloud.py 直接读取。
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
REPO = HERE.parents[1]
DEFAULT_NAME = "study-time-subject-ratio"
DEFAULT_REGION = "cn-north-4"
HANDLER = "index.handler"
RUNTIME = "Python3.9"
MEMORY = 128
TIMEOUT = 10


def build_zip() -> bytes:
    """把 index.py 打到 zip 根目录，FunctionGraph 要求入口文件在压缩包顶层。"""
    source = HERE / "index.py"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(source, arcname="index.py")
    return buffer.getvalue()


def sdk_http_config():
    """华为云 SDK 显式超时：SDK 默认 (60s 连接, 120s 读取) 对部署/自检过长。

    连接超时 HW_CONNECT_TIMEOUT（默认 5s）、读取超时 HW_READ_TIMEOUT（默认 30s），
    避免网络异常时脚本长时间无响应；超时由 SDK 抛异常，脚本以非零码退出。
    """
    from huaweicloudsdkcore.http.http_config import HttpConfig

    config = HttpConfig.get_default_config()
    config.timeout = (
        float(os.getenv("HW_CONNECT_TIMEOUT", "5")),
        float(os.getenv("HW_READ_TIMEOUT", "30")),
    )
    return config


def load_project_id(region: str) -> str:
    project_id = os.getenv("HW_PROJECT_ID")
    if project_id:
        return project_id
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkiam.v3 import IamClient, KeystoneListProjectsRequest

    credentials = BasicCredentials(os.environ["HW_AK"], os.environ["HW_SK"])
    client = IamClient.new_builder().with_credentials(credentials) \
        .with_endpoint("https://iam.myhuaweicloud.com") \
        .with_http_config(sdk_http_config()).build()
    projects = client.keystone_list_projects(KeystoneListProjectsRequest(name=region)).projects
    if not projects:
        raise SystemExit(f"IAM 中找不到区域 {region} 对应的项目，请显式设置 HW_PROJECT_ID")
    return projects[0].id


def make_client(region: str, project_id: str):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkfunctiongraph.v2 import FunctionGraphClient
    from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import FunctionGraphRegion

    credentials = BasicCredentials(
        os.environ["HW_AK"], os.environ["HW_SK"], project_id
    )
    return FunctionGraphClient.new_builder().with_credentials(credentials) \
        .with_region(FunctionGraphRegion.value_of(region)) \
        .with_http_config(sdk_http_config()).build()


def find_function(client, name: str):
    from huaweicloudsdkfunctiongraph.v2 import ListFunctionsRequest

    response = client.list_functions(ListFunctionsRequest())
    for item in response.functions or []:
        if item.func_name == name:
            return item
    return None


def create(client, name: str, zip_bytes: bytes):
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
        description="智学时光：单学生一周科目时长占比（T2.2）",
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
    return client.update_function_code(UpdateFunctionCodeRequest(
        function_urn=urn, body=body))


def main() -> int:
    parser = argparse.ArgumentParser(description="部署 subject_ratio 到 FunctionGraph")
    parser.add_argument("--name", default=os.getenv("HW_FUNCTION_NAME", DEFAULT_NAME))
    parser.add_argument("--region", default=os.getenv("HW_REGION", DEFAULT_REGION))
    parser.add_argument("--dry-run", action="store_true",
                        help="只校验打包与入口，不访问云端")
    args = parser.parse_args()

    zip_bytes = build_zip()
    print(f"打包完成：index.py → {len(zip_bytes)} 字节 zip")

    # 本地先跑一遍，避免把语法错误的代码推上云
    sys.path.insert(0, str(HERE))
    import index as cloud_function

    sample = cloud_function.handler(
        {"student_id": 1, "records": [
            {"subject_id": 1, "subject_name": "数学", "minutes": 25},
            {"subject_id": 1, "subject_name": "数学", "minutes": 25}]}, None)
    if sample["total_minutes"] != 50 or sample["subjects"][0]["ratio"] != 100.0:
        raise SystemExit(f"本地冒烟失败：{sample}")
    print("本地冒烟通过：25+25 → 50 分钟 / 100%")

    if args.dry_run:
        print("dry-run 结束：未访问云端。真实部署请去掉 --dry-run 并配置 HW_AK/HW_SK")
        return 0

    for key in ("HW_AK", "HW_SK"):
        if not os.getenv(key):
            raise SystemExit(f"缺少环境变量 {key}；真实部署需要华为云访问密钥")

    project_id = load_project_id(args.region)
    client = make_client(args.region, project_id)
    existing = find_function(client, args.name)

    if existing:
        print(f"函数已存在，更新代码：{existing.func_urn}")
        update_code(client, existing.func_urn, zip_bytes)
        urn = existing.func_urn
        action = "updated"
    else:
        print(f"创建新函数：{args.name}（{args.region}）")
        created = create(client, args.name, zip_bytes)
        urn = created.func_urn
        action = "created"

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
    (HERE / ".deployed.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"完成：{action}")
    print(f"URN：{urn}")
    print("下一步：python cloud/subject_ratio/verify_cloud.py（契约、一致性、时延）")
    print("若页面要走 HTTP：在控制台为该函数创建 APIG 触发器，"
          "把地址写入 backend/.env 的 CLOUD_FUNCTION_URL")
    return 0


if __name__ == "__main__":
    sys.exit(main())
