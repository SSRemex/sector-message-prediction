# 消息面 · A 股板块消息面预测

> 用公开消息面 + 量化公式 + AI Agent，给「板块」做明日涨跌概率判断。

**消息面**是一个本地运行的 A 股**板块级**分析工作台：多源采集新闻/公告/资金/情绪，预测时自动联网搜索补充，八维公式打分，再与 OpenAI 兼容大模型流式融合，输出**看涨/看跌结论、概率与分段详解**。

---

## 界面预览

### 板块首页

选择概念 / 行业板块，搜索或刷新列表，进入详情后启动预测。

### 预测流程

五步流水线：P0 消息采集 → 联网搜索 → 信号汇总 → 八维量化 → 大模型分析，SSE 实时展示进度。

![预测流程](docs/screenshots/02-predict.png)

![](E:\AI项目\sector-message-prediction\docs\screenshots\03-predict.png)

---

## 亮点

- **板块优先**：概念 / 行业板块列表、K 线、成分股与相关消息时间线
- **25 路消息渠道**：快讯、公告、研报、成分股新闻、解禁、调研、微博舆情等
- **预测前自动采集**：点击预测 → P0 消息采集 → 免费联网搜索 → 量化 → AI 分析
- **公式 + Agent**：量化评分作约束，Agent 写结论与详解；概率按约 `0.45 / 0.55` 加权融合
- **开源友好**：不含 API Key、不含本地数据库，克隆即用

---

## 技术栈

| 层 | 技术 |
|----|------|
| 前端 | Next.js 15 · React 19 · Tailwind CSS 4 · ECharts |
| 后端 | FastAPI · SQLite · AkShare · DuckDuckGo 搜索 · SSE 流式 Agent |
| AI | 任意 OpenAI 兼容 API（设置页配置 Key，联网搜索无需 Key） |

```text
采集器 → 板块匹配 → [预测时] 联网搜索 → 八维评分 → Agent 详解 → 概率融合
```

---

## 快速启动

### 1. 后端

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

生产 / 长时间运行建议**不要**加 `--reload`（Windows 下易意外重启）。若 8000 端口被系统保留，改用 `18080`。

### 2. 前端

```bash
cd frontend
cp .env.example .env.local   # 按需修改 API 地址
npm install
npm run dev
```

访问：http://localhost:3000

### 3. 首次使用

1. 确认风险提示弹窗
2. **设置**页填写 OpenAI 兼容的 API Base URL / API Key / Model Name
3. 首页点击 **刷新板块**（首次直连拉取可能需要 1–2 分钟）
4. 进入板块 → **开始预测明日涨跌**（自动 P0 采集 + 联网搜索 + AI 分析）

### 4. 清空本地历史数据

```bash
cd backend
python scripts/reset_data.py          # 保留 LLM 设置
python scripts/reset_data.py --full   # 全部清空
```

若使用非默认端口，请同步 `frontend/.env.local` 中的 `NEXT_PUBLIC_API_BASE`。

API 文档：http://127.0.0.1:8000/docs（或对应端口）

### 5. 端到端自检（可选）

```bash
cd backend
# 配置 LLM（Key 从环境变量读取，不会写入 git）
set SILICONFLOW_API_KEY=你的key
python scripts/configure_llm.py
python scripts/smoke_test.py
```

---

## 环境变量

复制 [`frontend/.env.example`](frontend/.env.example) 为 `frontend/.env.local`：

```
NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api
```

---

## 说明

- **板块行情**：AkShare 东财/同花顺直连，**不使用任何代理**。东财不可用时自动回退同花顺。
- **联网搜索**：预测时使用 DuckDuckGo 免费搜索，**无需额外 API Key**。
- **LLM**：仅大模型预测需要你在设置页配置 Key；Key 仅存本地 SQLite。
- 本仓库不包含 `app.db`、`.env.local` 或任何密钥文件。

---

## 风险声明

本系统基于公开数据与 AI 分析生成结果，**不构成投资建议**。股市有风险，投资需谨慎。
