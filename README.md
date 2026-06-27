# 市场空间估值器 · 研究 Agent

一个「未来态市场空间估值法」交互计算器 + 一个会**联网研究公司、自动填参数**的 AI Agent。

- **前端**：纯静态 `valuation_agent.html`。滑块即时计算、收入腿/利润腿双重校验、情景球场图、自下而上↔直接 TAM 双口径。浏览器打开即用。
- **后端**：一个本地代理 `POST /api/research`。前端把公司名发给它，后端持你的 Anthropic API key、调 Claude + `web_search` 联网研究，抽取并校验出 12 个参数返回，前端自动填进滑块并展示依据/来源。
  - 提供两种**等价实现**：**Python 零依赖版**（推荐，免安装）和 **Node / Express 版**。

> ⚠️ 计算器本身**无需联网、无需 key**——直接用浏览器打开 `valuation_agent.html` 即可手动估值。
> 只有「研究并填充」这个 AI 功能需要后端 + **你自己的 Anthropic API key**（按用量计费）。

## 快速开始

### 方式一：Python（零依赖，推荐，无需 Node）
需要 Python 3.8+。
```bash
cd server
python agent_server.py
# 打开 http://localhost:8787/valuation_agent.html
```
设置你的 Anthropic key（二选一，研究功能才需要）：
- **环境变量**：`export ANTHROPIC_API_KEY=sk-ant-xxxx`
  （Windows PowerShell：`$env:ANTHROPIC_API_KEY="sk-ant-xxxx"`）
- **或**新建 `server/anthropic_key.txt`，把 key 单独写一行（已被 `.gitignore` 排除，不会进仓库）。
  Python 版每次请求实时读取该文件，改了**无需重启**。

### 方式二：Node / Express
需要 Node 18+。
```bash
cd server
npm install
# macOS / Linux:
ANTHROPIC_API_KEY=sk-ant-xxxx npm start
# Windows PowerShell:
$env:ANTHROPIC_API_KEY="sk-ant-xxxx"; npm start
# 打开 http://localhost:8787/valuation_agent.html
```

可选环境变量：`MODEL`（默认 `claude-sonnet-4-6`，可设 `claude-opus-4-8`）、`PORT`（默认 `8787`）。

## 怎么用
1. 启动后端，打开 http://localhost:8787/valuation_agent.html
2. 输入公司名（如「拼多多 / 宁德时代 / NVIDIA」）→ 点 **研究并填充**
3. Agent 联网研究约 20–40 秒，自动填好 12 个参数滑块，并给出依据与来源
4. 所有滑块仍可手动微调；右侧实时给出收入腿/利润腿估值与情景区间

## 获取 Anthropic API key
在 https://console.anthropic.com 申请，绑卡后按用量计费。key 只存在你本地（环境变量或 `anthropic_key.txt`），**不会进入仓库**。

## 项目结构
```
valuation_agent.html      前端（计算逻辑 + 研究按钮，唯一的网络调用指向 /api/research）
server/
  agent_server.py         Python 零依赖后端（/api/research，推荐）
  agent_server.js         Node / Express 后端（等价实现）
  package.json            Node 依赖
```

## 估值方法要点
- **双腿校验**：收入腿 `TAM×收入份额×净利率` vs 利润腿 `利润池×利润份额`；两腿差异% 是自洽性探针。
- **TAM 两种口径**：自下而上 `渗透率×总需求`，或直接输入 TAM，切换无损。
- **情景出区间**：同时摆动市占率与终值倍数（两个最大摆动项）得熊/牛。
- **结构性溢价**作用于终值倍数，默认 0，作为「先跑基准、再加成」的独立杠杆。
- **方法边界**：未来态终值法在第 N 年一次性兑现价值，对成熟/高盈利/低倍数公司会**系统性低估**；后端的 `fit_warning` 字段就是为此提醒。

## 安全
- API key **仅在后端使用**，永不下发浏览器；服务默认只绑 `127.0.0.1`（仅本机可访问）。
- `.gitignore` 已排除 `anthropic_key.txt` / `.env` / `node_modules` 等，避免泄露。
- 如需对外暴露，请自行加反向代理、鉴权与速率限制。
