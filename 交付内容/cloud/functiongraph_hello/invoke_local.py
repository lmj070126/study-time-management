
import json
import time
from getpass import getpass

from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkfunctiongraph.v2 import (
    FunctionGraphClient,
    InvokeFunctionRequest,
)
from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import FunctionGraphRegion

urn = input("请输入完整函数URN: ").strip()
parts = urn.split(":")

if len(parts) < 8 or parts[:2] != ["urn", "fss"]:
    raise SystemExit("函数URN格式错误")

region = parts[2]
project_id = parts[3]

ak = getpass("请输入AK（不显示）: ").strip()
sk = getpass("请输入SK（不显示）: ").strip()

if not ak or not sk:
    raise SystemExit("AK或SK为空，请重新输入")

credentials = BasicCredentials(ak, sk, project_id)

client = (
    FunctionGraphClient.new_builder()
    .with_credentials(credentials)
    .with_region(FunctionGraphRegion.value_of(region))
    .build()
)

request = InvokeFunctionRequest()
request.function_urn = urn
request.x_cff_request_version = "v1"
request.body = {"name": "study-time-management"}

start = time.perf_counter()
response = client.invoke_function(request)
elapsed = (time.perf_counter() - start) * 1000

result = response.result
if isinstance(result, str):
    result = json.loads(result)

print("调用状态:", response.status)
print("本地往返耗时:", round(elapsed, 2), "ms")
print("云函数返回:", json.dumps(result, ensure_ascii=False, indent=2))

if response.status != 200 or result.get("status") != "ok":
    raise SystemExit("云函数调用未通过验收")

print("PASS: 本地调用华为云成功")
