"""Cloud function clients.

两个云函数都遵守同一条纪律：调用失败必须显式抛出 CloudUnavailable，由路由层
转成"暂不可用"，绝不允许在这里悄悄改用本地结果顶替 —— 那样页面会显示一份
来源不明的数字。
"""

import json
import os
import urllib.error
import urllib.request


class CloudUnavailable(RuntimeError):
    """云函数不可用：超时、网络错误、非 200 或返回体不合契约。"""


def invoke_subject_ratio(student_id: int, records: list[dict]) -> dict:
    url = os.getenv("CLOUD_FUNCTION_URL")
    if not url:
        raise CloudUnavailable("CLOUD_FUNCTION_URL 未配置")

    timeout = float(os.getenv("CLOUD_TIMEOUT_SECONDS", "3"))
    payload = json.dumps(
        {"student_id": student_id, "records": records}, ensure_ascii=False
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise CloudUnavailable(f"云函数返回 HTTP {response.status}")
            body = json.loads(response.read().decode("utf-8"))
    except CloudUnavailable:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CloudUnavailable(str(exc)) from exc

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
    url = os.getenv("CLOUD_DAILY_SCAN_URL")
    if not url:
        raise CloudUnavailable("CLOUD_DAILY_SCAN_URL 未配置")

    timeout = float(os.getenv("CLOUD_DAILY_SCAN_TIMEOUT_SECONDS", "5"))
    payload = json.dumps(
        {
            "as_of": as_of,
            "required_days": required_days,
            "trigger": trigger,
            "source": trigger,
            "trigger_type": "TIMER" if trigger == "timer" else None,
            "records": records,
            "awarded_start_dates": awarded_start_dates,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise CloudUnavailable(f"云函数返回 HTTP {response.status}")
            body = json.loads(response.read().decode("utf-8"))
    except CloudUnavailable:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CloudUnavailable(str(exc)) from exc

    if not isinstance(body, dict) or body.get("state") != "ok":
        raise CloudUnavailable("云函数返回体不符合接口契约")

    for key in ("scan_id", "digest", "core"):
        if key not in body:
            raise CloudUnavailable(f"云函数返回体缺少 {key}")
    if not isinstance(body["core"].get("decisions"), list):
        raise CloudUnavailable("云函数返回体缺少 decisions")
    return body
