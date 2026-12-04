"""Cloud function client for the subject-ratio aggregation.

调用失败必须显式抛出 CloudUnavailable，由路由层转成"统计暂不可用"，
绝不允许在这里悄悄改用本地结果顶替 —— 那样页面会显示一份来源不明的数字。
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

    if not isinstance(body, dict) or body.get("status") != "ok":
        raise CloudUnavailable("云函数返回体不符合接口契约")

    subjects = body.get("subjects")
    if not isinstance(subjects, list):
        raise CloudUnavailable("云函数返回体缺少 subjects")
    return body
