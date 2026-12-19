"""Cloud function clients.

两种接入方式，由 `CLOUD_MODE` 决定：

- `stub`：HTTP POST 到本地替身（`CLOUD_FUNCTION_URL` / `CLOUD_DAILY_SCAN_URL`），
  开发与自动化测试用，`cloud/*/mode.txt` 可以控制 ok/slow/error/badjson；
- `sdk`：用华为云 SDK 同步调用真实 FunctionGraph（`HW_FUNCTION_URN` /
  `HW_DAILY_SCAN_URN` + AK/SK），演示与验收用，不需要 APIG 触发器或公网地址；
- `auto`（默认）：配置了 URN 就走 sdk，否则走 HTTP。

两个函数都遵守同一条纪律：调用失败必须显式抛出 CloudUnavailable，由路由层
转成"暂不可用"，绝不允许在这里悄悄改用本地结果顶替 —— 那样页面会显示一份
来源不明的数字。
"""

import json
import os
import socket
import urllib.error
import urllib.request

DEFAULT_REGION = "cn-north-4"

# SDK 默认超时是 (60s 连接, 120s 读取)，接口会被拖住两分钟；
# 这两个是后端调用的兜底，可用环境变量覆盖。
DEFAULT_SDK_CONNECT_TIMEOUT = 5.0
DEFAULT_SDK_READ_TIMEOUT = 30.0

# FunctionGraph 客户端按 (project_id, region) 缓存：BasicCredentials 会缓存
# IAM token，复用同一个 client 可以避免每次请求都重新鉴权。
_SDK_CLIENTS: dict[tuple[str, str], object] = {}


class CloudUnavailable(RuntimeError):
    """云函数不可用：超时、网络错误、非 200 或返回体不合契约。"""


def _is_timeout(exc: BaseException) -> bool:
    """socket.timeout 在现代 Python 里就是 TimeoutError 的别名，统一判断。"""
    return isinstance(exc, (socket.timeout, TimeoutError))


def _positive_float(raw: str | None, default: float) -> float:
    """读取数值型配置；缺失、空白、非法或非正数一律回落默认值。

    直接 float(os.getenv(...)) 在配置写错时会抛 ValueError 变成 500，
    而不是走「暂不可用」的降级分支。
    """
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _mode() -> str:
    return os.getenv("CLOUD_MODE", "auto").strip().lower() or "auto"


def _sdk_client(project_id: str, region: str):
    key = (project_id, region)
    cached = _SDK_CLIENTS.get(key)
    if cached is not None:
        return cached

    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.http.http_config import HttpConfig
    from huaweicloudsdkfunctiongraph.v2 import FunctionGraphClient
    from huaweicloudsdkfunctiongraph.v2.region.functiongraph_region import (
        FunctionGraphRegion,
    )

    ak = os.getenv("HW_AK")
    sk = os.getenv("HW_SK")
    if not ak or not sk:
        raise CloudUnavailable("真云调用需要配置 HW_AK / HW_SK")

    # 不配 HttpConfig 时 SDK 用默认 (60, 120)，真实网络异常会把后端拖住两分钟
    http_config = HttpConfig.get_default_config()
    http_config.timeout = (
        _positive_float(os.getenv("HW_CONNECT_TIMEOUT_SECONDS"), DEFAULT_SDK_CONNECT_TIMEOUT),
        _positive_float(os.getenv("HW_READ_TIMEOUT_SECONDS"), DEFAULT_SDK_READ_TIMEOUT),
    )

    client = (
        FunctionGraphClient.new_builder()
        .with_credentials(BasicCredentials(ak, sk, project_id))
        .with_region(FunctionGraphRegion.value_of(region))
        .with_http_config(http_config)
        .build()
    )
    _SDK_CLIENTS[key] = client
    return client


def _invoke_sdk(urn: str, payload: dict) -> dict:
    """用 SDK 同步调用 FunctionGraph；函数输出就是响应体，从 raw_content 解析。"""
    project_id = os.getenv("HW_PROJECT_ID")
    region = os.getenv("HW_REGION", DEFAULT_REGION)
    if not project_id:
        raise CloudUnavailable("真云调用需要配置 HW_PROJECT_ID")

    try:
        from huaweicloudsdkfunctiongraph.v2 import InvokeFunctionRequest

        client = _sdk_client(project_id, region)
        response = client.invoke_function(
            InvokeFunctionRequest(function_urn=urn, body=payload)
        )
        raw = response.raw_content
        return json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except CloudUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - SDK 异常种类多，统一归为不可用
        raise CloudUnavailable(f"SDK 调用失败：{exc}") from exc


def _invoke_http(url: str, payload: dict, timeout: float) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # HTTPError 是 URLError 的子类，必须先接住，否则非 200 会被当成网络错误。
        raise CloudUnavailable(f"云函数返回 HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if _is_timeout(reason) or _is_timeout(exc):
            raise CloudUnavailable(f"云函数响应超时（{timeout:g}s）") from exc
        raise CloudUnavailable(f"云函数网络错误：{reason}") from exc
    except (socket.timeout, TimeoutError, OSError) as exc:
        # 连接已建立、读响应体阶段超时时不会包成 URLError，这里是最后一道。
        if _is_timeout(exc):
            raise CloudUnavailable(f"云函数响应超时（{timeout:g}s）") from exc
        raise CloudUnavailable(f"云函数网络错误：{exc}") from exc

    if status != 200:
        raise CloudUnavailable(f"云函数返回 HTTP {status}")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CloudUnavailable("云函数返回体不是合法 JSON") from exc


def _invoke(
    payload: dict,
    *,
    url_env: str,
    urn_env: str,
    timeout_env: str,
    default_timeout: float,
) -> dict:
    """按 CLOUD_MODE 选择 SDK 或 HTTP；任何配置缺失都显式报错，不静默降级。"""
    mode = _mode()
    urn = os.getenv(urn_env)

    if mode == "sdk" or (mode == "auto" and urn):
        if not urn:
            raise CloudUnavailable(f"{urn_env} 未配置")
        return _invoke_sdk(urn, payload)

    url = os.getenv(url_env)
    if not url:
        raise CloudUnavailable(f"{url_env} 未配置")
    timeout = _positive_float(os.getenv(timeout_env), default_timeout)
    return _invoke_http(url, payload, timeout)


def invoke_subject_ratio(student_id: int, records: list[dict]) -> dict:
    body = _invoke(
        {"student_id": student_id, "records": records},
        url_env="CLOUD_FUNCTION_URL",
        urn_env="HW_FUNCTION_URN",
        timeout_env="CLOUD_TIMEOUT_SECONDS",
        default_timeout=3.0,
    )

    if not isinstance(body, dict) or body.get("state") != "ok":
        raise CloudUnavailable("云函数返回体不符合接口契约")

    subjects = body.get("subjects")
    if not isinstance(subjects, list):
        raise CloudUnavailable("云函数返回体缺少 subjects")
    return body


def invoke_daily_scan(
    *,
    records: list[dict],
    awarded_start_dates: dict[str, list[str]],
    as_of: str,
    required_days: int,
    trigger: str,
) -> dict:
    """调用函数②：连续 7 日扫描判定（T3.1）。

    云端只做判定、不碰数据库：落库与幂等由后端用它返回的 scan_id 与 decisions
    完成，所以云端失败时同样不允许本地算一份顶替。
    """
    payload = {
        "as_of": as_of,
        "required_days": required_days,
        "trigger": trigger,
        "source": trigger,
        "trigger_type": "TIMER" if trigger == "timer" else None,
        "records": records,
        "awarded_start_dates": awarded_start_dates,
    }
    body = _invoke(
        payload,
        url_env="CLOUD_DAILY_SCAN_URL",
        urn_env="HW_DAILY_SCAN_URN",
        timeout_env="CLOUD_DAILY_SCAN_TIMEOUT_SECONDS",
        default_timeout=5.0,
    )

    if not isinstance(body, dict) or body.get("state") != "ok":
        raise CloudUnavailable("云函数返回体不符合接口契约")

    for key in ("scan_id", "digest", "core"):
        if key not in body:
            raise CloudUnavailable(f"云函数返回体缺少 {key}")
    if not isinstance(body["core"].get("decisions"), list):
        raise CloudUnavailable("云函数返回体缺少 decisions")
    return body
