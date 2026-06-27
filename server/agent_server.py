#!/usr/bin/env python3
"""
agent_server.py — 研究 Agent 后端代理（零依赖 Python 版，等价于 agent_server.js）

为什么有这个版本：这台机器没装 Node。本文件只用 Python 标准库
(http.server / urllib / json)，无需 pip install，双击或 `python agent_server.py` 即可跑。

作用：
  - 静态托管项目根目录里的 valuation_agent.html
  - POST /api/research { "company": "拼多多" }
      → 调 Anthropic Messages API(开 web_search 工具)联网研究
      → 抽取并 clamp 出 12 个参数
      → 返回 { company, currency, params, rationale, sources, fit_warning }

API key 来源(每次请求实时读取，改了不用重启)：
  1) 环境变量 ANTHROPIC_API_KEY
  2) 同目录文件 server/anthropic_key.txt（把 key 单独一行写进去即可）
没有 key 时 /api/research 返回明确的 500 错误，但静态页面(计算器)照常可用。

跑起来：
  python agent_server.py
  打开 http://localhost:8787/valuation_agent.html
可选环境变量：MODEL(默认 claude-sonnet-4-6)、PORT(默认 8787)。
"""

import json
import os
import sys
import urllib.request
import urllib.error
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))  # 含 valuation_agent.html 的项目根
MODEL = os.environ.get("MODEL", "claude-sonnet-4-6")     # 要更强可设 claude-opus-4-8
PORT = int(os.environ.get("PORT", "8787"))

# 12 个参数的范围（服务端 clamp，与前端滑块一致）
RANGES = {
    "D": (100, 60000), "pn0": (1, 95), "pnN": (2, 100), "N": (3, 10),
    "sr": (0.5, 80),   "mg": (0.5, 50), "im": (0.5, 45), "sp": (0.5, 90),
    "pe": (3, 60),     "pr": (-50, 80), "r": (4, 25),    "sw": (0, 45),
}

SYSTEM_PROMPT = "\n".join([
    "你是买方股票研究分析师。用户给出一家上市公司，你用 web_search 查找最新数据，",
    "估算「未来态市场空间估值法」所需参数，并【只输出一个 JSON 对象】，",
    "不要任何解释、不要 markdown 代码块。金额单位统一为该公司报告货币的「亿」。",
    "信息不足时用行业常识合理估计并在 rationale 标注「估」。",
    "TAM 口径：用『渗透率×总需求』或『平台/行业货币化收入池』，不要用 GMV 当 D（除非公司收入≈GMV）。",
    "利润腿的 sp（利润市占率）需体现龙头利润份额通常高于收入份额。",
    "若目标公司已成熟、低增长、市场仅给低倍数，或多业务难以用单一 share×margin 概括，",
    "在 fit_warning 里用一句话提醒『该方法可能系统性低估，更适合前瞻PE/含中间FCF的DCF/SOTP』。",
    "",
    "输出字段（params 内均为纯数字）：",
    "company(字符串), currency(如 人民币亿/美元亿),",
    "params:{ D:满渗透潜在市场收入(亿), pn0:当前渗透率%, pnN:N年后渗透率%, N:预测年限(3-10),",
    "  sr:稳态收入市占率%, mg:公司稳态净利率%, im:行业稳态利润率%, sp:稳态利润市占率%,",
    "  pe:终值PE倍数, pr:结构性溢价%(无特别优势填0), r:折现率%(按风险10-14), sw:情景幅度%(默认25) },",
    "rationale:{ 对应关键 param 一句不超过15字的依据 },",
    "sources:[ 最多3条来源标题或网址 ], fit_warning:(选填,一句话).",
])


def get_api_key():
    """优先环境变量，其次 server/anthropic_key.txt。每次请求实时读取。"""
    k = os.environ.get("ANTHROPIC_API_KEY")
    if k and k.strip():
        return k.strip()
    p = os.path.join(SCRIPT_DIR, "anthropic_key.txt")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            v = f.read().strip()
            if v:
                return v
    return None


def extract_json(data):
    """从 Anthropic 响应里按 type 过滤 text 块、抽取并解析 JSON。"""
    text = "\n".join(
        b.get("text", "") for b in (data.get("content") or []) if b.get("type") == "text"
    )
    text = text.replace("```json", "").replace("```", "")
    a = text.find("{")
    b = text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("模型未返回有效 JSON")
    return json.loads(text[a:b + 1])


def sanitize_params(params):
    """clamp 每个参数到合法范围，过滤非数字。"""
    out = {}
    params = params or {}
    for k, (lo, hi) in RANGES.items():
        try:
            v = float(params.get(k))
        except (TypeError, ValueError):
            continue
        if v != v:  # NaN
            continue
        out[k] = min(hi, max(lo, v))
    return out


def research(company):
    key = get_api_key()
    if not key:
        raise RuntimeError(
            "后端未配置 ANTHROPIC_API_KEY：请把你的 Anthropic key 写进 "
            "server/anthropic_key.txt（单独一行），或设环境变量后重开服务。"
        )
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 2000,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": "公司：" + company}],
        # web_search 工具：以官方文档最新 type 版本号为准
        "tools": [{"type": "web_search_20250305", "name": "web_search"}],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        method="POST",
        headers={
            "content-type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError("Anthropic API %s: %s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise RuntimeError("无法连接 Anthropic（联网/代理问题）：%s" % e.reason)

    j = extract_json(data)
    src = j.get("sources")
    return {
        "company": j.get("company") or company,
        "currency": j.get("currency") or "",
        "params": sanitize_params(j.get("params") or {}),
        "rationale": j.get("rationale") or {},
        "sources": src[:3] if isinstance(src, list) else [],
        "fit_warning": j.get("fit_warning") or "",
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def _json(self, code, obj):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path.split("?")[0] != "/api/research":
            self._json(404, {"error": "未知路径"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            req_body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._json(400, {"error": "请求体不是合法 JSON"})
            return
        company = str(req_body.get("company") or "").strip()
        if not company:
            self._json(400, {"error": "缺少 company"})
            return
        try:
            self._json(200, research(company))
        except Exception as e:
            sys.stderr.write("research error: %r\n" % e)
            self._json(502, {"error": str(e) or "研究失败"})

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main():
    has_key = "有" if get_api_key() else "无（研究会返回提示，计算器仍可用）"
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("Agent 代理已启动: http://localhost:%d/valuation_agent.html" % PORT)
    print("模型: %s   API key: %s" % (MODEL, has_key))
    print("按 Ctrl+C 停止。")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")


if __name__ == "__main__":
    main()
