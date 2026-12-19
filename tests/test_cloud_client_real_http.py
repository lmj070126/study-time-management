"""cloud_client 的**真实 HTTP** 超时/失败测试（T2.2）。

与 test_cloud_client_timeout.py 的区别：那边 mock 掉 urlopen，只能证明分支写得对；
这里起一个真实 HTTP 服务，走完整的 urllib 链路，证明真实环境下：

- 真实慢响应会在配置的超时时间附近中断，异常消息带"超时"和配置值；
- 真实 500 被识别为 HTTP 错误，而不是被误报成"网络错误"；
- 返回 HTML 时给出"不是合法 JSON"，而不是裸露 JSONDecodeError 文本。

不依赖 MySQL / 云函数 / 环境变量，可离线运行。
"""

import os
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import cloud_client  # noqa: E402

SLOW_DELAY_SECONDS = 3.0
CLIENT_TIMEOUT_SECONDS = 0.8


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # 静音，避免污染测试输出
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length:
            self.rfile.read(length)

        if self.path == "/slow":
            time.sleep(SLOW_DELAY_SECONDS)
            self._reply(200, b'{"state": "ok", "subjects": []}')
        elif self.path == "/err":
            self._reply(500, b"Internal Server Error")
        elif self.path == "/bad":
            self._reply(200, b"<html>not json</html>")
        else:
            self._reply(200, b'{"state": "ok", "total_minutes": 0, "subjects": []}')

    def _reply(self, status: int, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class RealHttpCloudClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _invoke(self, path: str):
        env = {
            "CLOUD_FUNCTION_URL": f"http://127.0.0.1:{self.port}{path}",
            "CLOUD_TIMEOUT_SECONDS": str(CLIENT_TIMEOUT_SECONDS),
            "CLOUD_MODE": "stub",
        }
        with patch.dict(os.environ, env):
            return cloud_client.invoke_subject_ratio(1, [])

    def test_real_slow_response_reports_timeout(self):
        """真实慢响应：在超时附近中断，消息含"超时"与配置值。"""
        started = time.monotonic()
        with self.assertRaises(cloud_client.CloudUnavailable) as ctx:
            self._invoke("/slow")
        elapsed = time.monotonic() - started

        message = str(ctx.exception)
        self.assertIn("超时", message, f"超时消息缺少「超时」标识：{message}")
        self.assertIn(f"{CLIENT_TIMEOUT_SECONDS:g}s", message, message)
        self.assertLess(
            elapsed, SLOW_DELAY_SECONDS,
            f"客户端应在 {CLIENT_TIMEOUT_SECONDS}s 附近放弃，实际 {elapsed:.2f}s"
        )

    def test_real_http_500_is_reported_as_http_error(self):
        """真实 500：识别为 HTTP 错误，而不是"网络错误"。"""
        with self.assertRaises(cloud_client.CloudUnavailable) as ctx:
            self._invoke("/err")
        message = str(ctx.exception)
        self.assertIn("HTTP 500", message, message)
        self.assertNotIn("网络错误", message, message)

    def test_real_html_body_is_reported_as_bad_json(self):
        """返回 HTML：给出可读的"不是合法 JSON"。"""
        with self.assertRaises(cloud_client.CloudUnavailable) as ctx:
            self._invoke("/bad")
        self.assertIn("JSON", str(ctx.exception))

    def test_real_ok_response_returns_body(self):
        result = self._invoke("/ok")
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["subjects"], [])


if __name__ == "__main__":
    unittest.main()
