"""cloud_client 超时与失败降级的离线单测（不依赖 MySQL / FastAPI / 云函数）。

覆盖 T2.2 完成标准的客户端侧：
- 未配置 URL、超时、网络错误、非 200、坏 JSON、契约错误都抛 CloudUnavailable；
- 超时消息可识别，路由层据此返回 503 且不带统计数字；
- 合法响应原样返回；CLOUD_TIMEOUT_SECONDS 非法/空值回落默认 3 秒。
"""

import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import cloud_client  # noqa: E402


def _ok_response(payload: dict):
    response = MagicMock()
    response.status = 200
    response.read.return_value = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return response


class InvokeSubjectRatioTest(unittest.TestCase):
    def setUp(self):
        self._url_patch = patch.dict(
            os.environ,
            {"CLOUD_FUNCTION_URL": "http://cloud.example/", "CLOUD_MODE": "stub"},
        )
        self._url_patch.start()
        self.addCleanup(self._url_patch.stop)

    def test_missing_url_raises(self):
        with patch.dict(os.environ):
            os.environ.pop("CLOUD_FUNCTION_URL", None)
            with self.assertRaises(cloud_client.CloudUnavailable):
                cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_timeout_wrapped_in_urlerror_raises(self, urlopen_mock):
        urlopen_mock.side_effect = urllib.error.URLError(TimeoutError("timed out"))
        with self.assertRaises(cloud_client.CloudUnavailable) as ctx:
            cloud_client.invoke_subject_ratio(1, [])
        self.assertIn("超时", str(ctx.exception))

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_direct_timeout_error_raises(self, urlopen_mock):
        urlopen_mock.side_effect = TimeoutError("timed out")
        with self.assertRaises(cloud_client.CloudUnavailable):
            cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_http_500_raises(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value.status = 500
        with self.assertRaises(cloud_client.CloudUnavailable):
            cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_bad_json_raises(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value = MagicMock(
            status=200, read=MagicMock(return_value=b"<html>not json</html>")
        )
        with self.assertRaises(cloud_client.CloudUnavailable):
            cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_contract_state_not_ok_raises(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value = _ok_response(
            {"state": "error"}
        )
        with self.assertRaises(cloud_client.CloudUnavailable):
            cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_missing_subjects_raises(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value = _ok_response(
            {"state": "ok", "total_minutes": 50}
        )
        with self.assertRaises(cloud_client.CloudUnavailable):
            cloud_client.invoke_subject_ratio(1, [])

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_success_returns_body(self, urlopen_mock):
        body = {
            "state": "ok",
            "total_minutes": 50,
            "subjects": [
                {"subject_id": 1, "subject_name": "数学",
                 "minutes": 50, "ratio": 100.0}
            ],
        }
        urlopen_mock.return_value.__enter__.return_value = _ok_response(body)
        result = cloud_client.invoke_subject_ratio(
            1, [{"subject_id": 1, "subject_name": "数学", "minutes": 50}]
        )
        self.assertEqual(result["total_minutes"], 50)
        self.assertEqual(result["subjects"][0]["ratio"], 100.0)

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_invalid_timeout_falls_back_to_default(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value = _ok_response(
            {"state": "ok", "subjects": []}
        )
        with patch.dict(os.environ, {"CLOUD_TIMEOUT_SECONDS": "not-a-number"}):
            cloud_client.invoke_subject_ratio(1, [])
        _, kwargs = urlopen_mock.call_args
        self.assertEqual(kwargs["timeout"], 3.0)

    @patch("app.cloud_client.urllib.request.urlopen")
    def test_blank_timeout_falls_back_to_default(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value = _ok_response(
            {"state": "ok", "subjects": []}
        )
        with patch.dict(os.environ, {"CLOUD_TIMEOUT_SECONDS": "  "}):
            cloud_client.invoke_subject_ratio(1, [])
        _, kwargs = urlopen_mock.call_args
        self.assertEqual(kwargs["timeout"], 3.0)


@patch("huaweicloudsdkfunctiongraph.v2.FunctionGraphClient.new_builder")
class SdkClientTimeoutTest(unittest.TestCase):
    """SDK 通道没有 HttpConfig 时用默认 (60, 120)，必须显式压到应用超时。"""

    def setUp(self):
        cloud_client._SDK_CLIENTS.clear()
        self.addCleanup(cloud_client._SDK_CLIENTS.clear)

    def _build(self, builder_mock):
        builder = MagicMock()
        builder_mock.return_value = builder
        builder.with_credentials.return_value = builder
        builder.with_region.return_value = builder
        builder.with_http_config.return_value = builder
        cloud_client._sdk_client("proj", "cn-north-4")
        return builder

    def test_default_timeout_is_applied(self, builder_mock):
        with patch.dict(os.environ, {"HW_AK": "ak", "HW_SK": "sk"}):
            builder = self._build(builder_mock)
        config = builder.with_http_config.call_args[0][0]
        self.assertEqual(
            config.timeout,
            (
                cloud_client.DEFAULT_SDK_CONNECT_TIMEOUT,
                cloud_client.DEFAULT_SDK_READ_TIMEOUT,
            ),
        )
        self.assertLess(config.timeout[1], 120)

    def test_env_overrides_and_invalid_falls_back(self, builder_mock):
        with patch.dict(
            os.environ,
            {
                "HW_AK": "ak",
                "HW_SK": "sk",
                "HW_CONNECT_TIMEOUT_SECONDS": "2",
                "HW_READ_TIMEOUT_SECONDS": "-5",
            },
        ):
            builder = self._build(builder_mock)
        config = builder.with_http_config.call_args[0][0]
        self.assertEqual(config.timeout, (2.0, cloud_client.DEFAULT_SDK_READ_TIMEOUT))


if __name__ == "__main__":
    unittest.main()
