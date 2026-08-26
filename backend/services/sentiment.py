"""Rule-based sentiment analysis."""
from __future__ import annotations

import re

EARNINGS_BULLISH = ["预增", "扭亏", "超预期", "同比增长", "大幅增长", "业绩大增", "翻倍"]
EARNINGS_BEARISH = ["预减", "首亏", "低于预期", "大幅下滑", "亏损", "同比下降", "预亏"]

POLICY_BULLISH = ["支持", "鼓励", "补贴", "降准", "降息", "放宽", "利好", "扶持", "批复"]
POLICY_BEARISH = ["监管", "限制", "整顿", "处罚", "禁令", "查处", "叫停", "收紧"]

BULLISH = [
    "利好", "上涨", "突破", "订单", "中标", "签约", "合作", "扩张", "创新高",
    "增持", "回购", "获批", "量产", "爆发", "景气", "回暖", "超预期",
]
BEARISH = [
    "利空", "下跌", "减持", "亏损", "退市", "暴跌", "风险", "下滑", "承压",
    "违约", "造假", "诉讼", "停产", "裁员", "爆仓", "不及预期",
]

IMPACT_HIGH = ["政策", "重大", "重磅", "突发", "央行", "国务院", "证监会", "业绩预告", "重组"]
IMPACT_LOW = ["提示", "日常", "例行", "微调"]


def analyze_sentiment(title: str, content: str | None = None, message_type: str = "news") -> dict:
    text = f"{title} {content or ''}"
    bullish = list(BULLISH)
    bearish = list(BEARISH)

    if message_type in ("earnings", "announcement"):
        bullish = EARNINGS_BULLISH + bullish
        bearish = EARNINGS_BEARISH + bearish
    if message_type in ("macro", "flash", "news"):
        bullish = POLICY_BULLISH + bullish
        bearish = POLICY_BEARISH + bearish

    b_hits = sum(1 for w in bullish if w in text)
    s_hits = sum(1 for w in bearish if w in text)
    total = b_hits + s_hits
    if total == 0:
        score = 0.0
    else:
        score = (b_hits - s_hits) / total
        score = max(-1.0, min(1.0, score))

    if any(w in text for w in IMPACT_HIGH):
        impact = "high"
    elif any(w in text for w in IMPACT_LOW):
        impact = "low"
    else:
        impact = "medium"

    # amplify earnings extremes
    if message_type == "earnings" and abs(score) > 0.3:
        impact = "high"

    return {
        "sentiment_score": round(score, 4),
        "impact_level": impact,
        "bullish_hits": b_hits,
        "bearish_hits": s_hits,
    }


def extract_stock_codes(text: str) -> list[str]:
    return list(set(re.findall(r"\b(?:60|00|30|68)\d{4}\b", text)))
