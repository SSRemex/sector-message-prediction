# 消息面 · A 股板块消息面预测

> Vibecoding 作品展示 · 用公开消息面 + 量化公式 + AI Agent，给「板块」做明日涨跌概率判断。

**消息面**是一个本地运行的 A 股**板块级**（非个股）分析工作台：多源采集新闻/公告/资金/情绪，八维公式打分，再与 OpenAI 兼容大模型流式融合，输出**看涨/看跌结论、概率与分段详解**。界面采用**深色数据舱 / 终端 HUD**风格，适合展示截图。

---

## 亮点

- **板块优先**：概念 / 行业板块列表、K 线、成分股与相关消息时间线
- **25 路消息渠道**：快讯、公告、研报、成分股新闻、解禁、调研、微博舆情、情绪指数等分层采集
- **公式 + Agent**：量化评分作约束，Agent 写结论与详解；概率按约 `0.45 / 0.55` 加权融合
- **说清楚为什么**：预测页优先展示结论条、分段详解、多空逻辑与关键证据
- **深色科技 UI**：网格氛围、等宽行情数字、克制蓝光与终端流；品牌深蓝，涨红跌绿仅用于行情/结论
- **本地可演示**：东财接口不可用时自动回退种子板块与合成行情，界面仍可完整体验

---

## 产品截图

### 市场总览

![市场总览](docs/screenshots/01-home.png)

### 板块详情 · K 线与消息面

![板块详情](docs/screenshots/02-sector-detail.png)

### 明日涨跌预测 · 结论与详解

![预测页](docs/screenshots/03-predict.png)

---

## 技术栈

| 层 | 技术 |
|----|------|
| 前端 | Next.js 15 · React 19 · Tailwind CSS 4 · ECharts · Framer Motion |
| 后端 | FastAPI · SQLite · AkShare · SSE 流式 Agent |
| AI | 任意 OpenAI 兼容 API（自行配置 Base URL / Key / Model） |

```text
采集器 → 板块匹配 → 八维评分 → Agent JSON 详解 → 概率融合 → 预测页展示
```

---

## 快速启动

### 1. 后端

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

API 文档：http://127.0.0.1:8000/docs

### 2. 前端

```bash
cd frontend
npm install
npm run dev
```

访问：http://localhost:3000

### 3. 首次使用

1. 确认风险提示  
2. **设置**页填写 OpenAI 兼容的 API Base URL / API Key / Model Name  
3. 建议先点 **运行 P0** 采集消息  
4. 在 **板块** 中选板块 → **开始预测明日涨跌**

可选前端环境变量 `frontend/.env.local`：

```
NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api
```

---

## 说明

- 数据主要来自 AkShare（免费）。网络/代理导致东财板块接口失败时，会使用内置种子板块与合成 K 线（界面标「演示数据」）。
- 若本机代理异常，启动后端时可清除 `HTTP_PROXY` / `HTTPS_PROXY`。
- 本仓库不包含 API Key 与本地数据库；密钥仅保存在本机设置中。

---

## 风险声明

本系统基于公开数据与 AI 分析生成结果，**不构成投资建议**。股市有风险，投资需谨慎。

---

## License

MIT（展示与学习用途）
