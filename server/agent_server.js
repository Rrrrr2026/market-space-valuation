/**
 * agent_server.js — 研究 Agent 后端代理（参考实现）
 *
 * 作用：前端 POST /api/research { company } → 本服务调用 Anthropic Messages API
 *       (开 web_search 工具) 做联网研究 → 抽取并校验 JSON → 返回给前端填滑块。
 *
 * 为什么需要它：浏览器直接打 api.anthropic.com 会因无凭证 + CORS/CSP 失败
 *              ("Failed to fetch")，且前端不该持有 API key。研究必须放服务端。
 *
 * 跑起来：
 *   cd server && npm install && ANTHROPIC_API_KEY=sk-ant-xxx npm start
 *   然后让前端的 fetch 指向 http://localhost:8787/api/research
 *
 * 依赖：express, cors （见 package.json）。Node 18+ 自带 fetch。
 */

const express = require("express");
const cors = require("cors");

const API_KEY = process.env.ANTHROPIC_API_KEY;
const MODEL = process.env.MODEL || "claude-sonnet-4-6"; // 要更强可换 claude-opus-4-8
const PORT = process.env.PORT || 8787;

if (!API_KEY) {
  console.error("缺少 ANTHROPIC_API_KEY 环境变量");
  process.exit(1);
}

// 12 个参数的范围（用于服务端 clamp 校验，与前端滑块一致）
const RANGES = {
  D:   [100, 60000], pn0: [1, 95], pnN: [2, 100], N: [3, 10],
  sr:  [0.5, 80],    mg:  [0.5, 50], im: [0.5, 45], sp: [0.5, 90],
  pe:  [3, 60],      pr:  [-50, 80], r:  [4, 25],   sw: [0, 45],
};

const SYSTEM_PROMPT = [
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
].join("\n");

/** 从 Anthropic 响应里按 type 过滤 text 块、抽取并解析 JSON */
function extractJSON(data) {
  const text = (data.content || [])
    .filter((b) => b.type === "text")
    .map((b) => b.text)
    .join("\n")
    .replace(/```json/gi, "")
    .replace(/```/g, "");
  const a = text.indexOf("{");
  const b = text.lastIndexOf("}");
  if (a < 0 || b < 0) throw new Error("模型未返回有效 JSON");
  return JSON.parse(text.slice(a, b + 1));
}

/** clamp 每个参数到合法范围，过滤非数字 */
function sanitizeParams(params) {
  const out = {};
  for (const k of Object.keys(RANGES)) {
    const v = Number(params?.[k]);
    if (!Number.isFinite(v)) continue;
    const [lo, hi] = RANGES[k];
    out[k] = Math.min(hi, Math.max(lo, v));
  }
  return out;
}

async function research(company) {
  const res = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-api-key": API_KEY,
      "anthropic-version": "2023-06-01",
    },
    body: JSON.stringify({
      model: MODEL,
      max_tokens: 2000,
      system: SYSTEM_PROMPT,
      messages: [{ role: "user", content: "公司：" + company }],
      // web_search 工具：以官方文档最新 type 版本号为准
      tools: [{ type: "web_search_20250305", name: "web_search" }],
    }),
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error("Anthropic API " + res.status + ": " + body.slice(0, 300));
  }
  const data = await res.json();
  const j = extractJSON(data);
  return {
    company: j.company || company,
    currency: j.currency || "",
    params: sanitizeParams(j.params || {}),
    rationale: j.rationale || {},
    sources: Array.isArray(j.sources) ? j.sources.slice(0, 3) : [],
    fit_warning: j.fit_warning || "",
  };
}

const app = express();
app.use(cors());
app.use(express.json());
app.use(express.static(__dirname + "/..")); // 直接托管 valuation_agent.html

app.post("/api/research", async (req, res) => {
  const company = (req.body?.company || "").toString().trim();
  if (!company) return res.status(400).json({ error: "缺少 company" });
  try {
    const result = await research(company);
    res.json(result);
  } catch (e) {
    console.error(e);
    res.status(502).json({ error: e.message || "研究失败" });
  }
});

app.listen(PORT, () => {
  console.log("Agent 代理已启动: http://localhost:" + PORT);
  console.log("前端请把 fetch 指向 /api/research（详见 SPEC.md 第 6 节）");
});
