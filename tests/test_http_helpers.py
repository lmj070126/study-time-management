"""回归测试共用的 HTTP 小工具（无测试用例，仅供其他测试模块 import）。"""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"


def api(method, path, body=None, token=None, timeout=15):
    """返回 (status, parsed_body)；HTTP 错误码也算正常返回，不抛异常。"""
    url = path if path.startswith("http") else BASE_URL + path
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def login(username, password):
    """成功返回 (token, body)，失败返回 (None, body)。"""
    status, body = api("POST", "/api/auth/login",
                       {"username": username, "password": password})
    if status != 200:
        return None, body
    return body["access_token"], body
