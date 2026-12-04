"""本地替身：模拟 FunctionGraph 的 HTTP 触发端点，仅用于开发期联调与降级验证。

用法:
    python cloud/subject_ratio/local_stub.py --port 9101

模式由同目录下 mode.txt 的内容决定（每次请求实时读取，无需重启）：
    ok      正常返回计算结果
    slow    延迟 6 秒后返回，用于触发后端超时
    error   返回 500，模拟云端异常
    badjson 返回非 JSON 内容，模拟响应不可解析

注意：这不是云函数本体，只负责让后端在本地就能跑通"成功/超时/报错"三条分支。
"""

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import index as function_module

MODE_FILE = Path(__file__).with_name("mode.txt")


def current_mode() -> str:
    if not MODE_FILE.exists():
        return "ok"
    return MODE_FILE.read_text(encoding="utf-8").strip() or "ok"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        mode = current_mode()
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")

        if mode == "slow":
            time.sleep(6)
        if mode == "error":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"internal error")
            return
        if mode == "badjson":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"<html>not json</html>")
            return

        result = function_module.handler(payload, None)
        body = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("[stub] " + fmt % args, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9101)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[stub] listening on 127.0.0.1:{args.port}, mode={current_mode()}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
