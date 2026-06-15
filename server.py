#!/usr/bin/env python3
"""
游戏加速节点智能推荐 - 后端服务
纯 Python 标准库，无需 pip install 任何包
启动: python3 server.py
访问: http://localhost:8080
"""

import json
import os
import urllib.request
import urllib.error
from http.server import HTTPServer, BaseHTTPRequestHandler


# ==============================
#  配置：DeepSeek API Key（只在后端，不暴露给前端）
# ==============================
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "YOUR_KEY_HERE")
DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"

PORT = 8080

# 静态文件目录 = 当前脚本所在目录
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class RequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        """处理 GET：返回 index.html 或 404"""
        if self.path == "/" or self.path == "/index.html":
            self.serve_file("index.html", "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        """处理 POST：/api/recommend 转发到 DeepSeek"""
        if self.path == "/api/recommend":
            self.handle_recommend()
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        """CORS 预检请求"""
        self.set_cors_headers()
        self.send_response(204)
        self.end_headers()

    # ---------- helpers ----------

    def serve_file(self, filename, content_type):
        path = os.path.join(BASE_DIR, filename)
        if not os.path.isfile(path):
            self.send_error(404, "File not found")
            return
        with open(path, "r", encoding="utf-8") as f:
            body = f.read().encode("utf-8")
        self.send_response(200)
        self.set_cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def handle_recommend(self):
        # 读取前端发来的请求体
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            self.send_json(400, {"error": "请求体不是合法 JSON"})
            return

        game = data.get("game", "").strip()
        region = data.get("region", "").strip()
        isp = data.get("isp", "").strip()
        nodes = data.get("nodes", [])

        if not game or not region or not isp:
            self.send_json(400, {"error": "请填写游戏名称、地区和运营商"})
            return

        # 调用 DeepSeek API
        try:
            ai_result = self.call_deepseek(game, region, isp, nodes)
            self.send_json(200, {"success": True, "data": ai_result})
        except Exception as e:
            self.send_json(500, {"error": f"AI 接口调用失败: {str(e)}"})

    def call_deepseek(self, game, region, isp, nodes):
        """转发到 DeepSeek API"""
        nodes_text = json.dumps(nodes, ensure_ascii=False, indent=2)

        system_prompt = (
            "你是一个专业的游戏加速器节点推荐引擎。"
            "你拥有一份加速节点规则库（JSON格式），需要根据用户的游戏、地区和运营商，"
            "从规则库中智能匹配并推荐最优加速节点。\n\n"
            "请严格按以下规则推荐：\n"
            "1. 优先推荐与用户同区域或邻近区域的节点（地理越近越好）\n"
            "2. 节点必须支持用户使用的运营商\n"
            "3. 优先推荐推荐游戏列表中包含用户所玩游戏的节点\n"
            "4. 综合评分：延迟（越低越好）+ 丢包率（越低越好）+ 带宽（越高越好）\n"
            "5. 始终推荐 1~2 个最优节点，并给出清晰理由\n\n"
            "请只返回如下 JSON 格式，不要输出其他内容：\n"
            '{\n'
            '  "recommendations": [\n'
            '    {\n'
            '      "nodeId": "节点ID",\n'
            '      "nodeName": "节点名称",\n'
            '      "score": 综合评分(百分制),\n'
            '      "reason": "推荐理由（一句话，包含延迟、丢包率等关键数据）"\n'
            '    }\n'
            '  ],\n'
            '  "summary": "整体分析总结（50字以内）"\n'
            '}'
        )

        user_prompt = (
            f"用户信息:\n"
            f"- 游戏: {game}\n"
            f"- 地区: {region}\n"
            f"- 运营商: {isp}\n\n"
            f"加速节点规则库:\n{nodes_text}\n\n"
            f"请根据以上规则库和用户信息，推荐最优加速节点。"
        )

        payload = json.dumps({
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.3,
            "max_tokens": 1024
        }).encode("utf-8")

        req = urllib.request.Request(
            DEEPSEEK_API_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}"
            }
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"DeepSeek 返回错误 ({e.code}): {err_body}")

        content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not content:
            raise RuntimeError("DeepSeek 返回内容为空")

        # DeepSeek 可能把 JSON 包在 ``` 代码块里
        content = content.strip()
        if content.startswith("```"):
            content = content.lstrip("`").lstrip("json\n").lstrip("json").rstrip("`").strip()

        return json.loads(content)

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.set_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, format, *args):
        # 简洁日志
        print(f"[{self.log_date_time_string()}] {args[0]}")


def main():
    print("=" * 55)
    print("  🎮 游戏加速节点智能推荐 - 后端服务")
    print("=" * 55)
    print(f"  本地访问: http://localhost:{PORT}")
    print(f"  按 Ctrl+C 停止服务")
    print("=" * 55)

    server = HTTPServer(("0.0.0.0", PORT), RequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
        server.server_close()


if __name__ == "__main__":
    main()
