"""P0/P1/P2 news collectors using AkShare."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import akshare as ak
import pandas as pd

from services.network import no_proxy_env
from services.news_collector.base import BaseCollector, RawMessage

logger = logging.getLogger(__name__)


def _ak_call(fn, *args, **kwargs):
    with no_proxy_env():
        return fn(*args, **kwargs)


def _parse_dt(v: Any) -> datetime | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, datetime):
        return v
    s = str(v).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y%m%d",
    ):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return datetime.utcnow()


def _row_text(row: pd.Series, *keys: str) -> str:
    for k in keys:
        if k in row and pd.notna(row[k]):
            return str(row[k])
    return ""


class CLSFlashCollector(BaseCollector):
    name = "stock_info_global_cls"
    tier = "P0"
    interval_minutes = 15
    message_type = "flash"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        df = ak.stock_info_global_cls()
        out: list[RawMessage] = []
        for _, row in df.head(50).iterrows():
            title = _row_text(row, "标题", "内容", "title")
            content = _row_text(row, "内容", "摘要")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=title[:500],
                    content=content[:2000] if content else None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("发布时间") or row.get("时间")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class EMFlashCollector(BaseCollector):
    name = "stock_info_global_em"
    tier = "P0"
    interval_minutes = 15
    message_type = "flash"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        df = ak.stock_info_global_em()
        out: list[RawMessage] = []
        for _, row in df.head(50).iterrows():
            title = _row_text(row, "标题", "内容")
            content = _row_text(row, "摘要", "内容")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=title[:500],
                    content=content[:2000] if content else None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("发布时间") or row.get("时间")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class NoticeCollector(BaseCollector):
    name = "stock_notice_report"
    tier = "P0"
    interval_minutes = 60
    message_type = "announcement"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_notice_report(symbol="全部")
        except TypeError:
            df = ak.stock_notice_report()
        out: list[RawMessage] = []
        for _, row in df.head(80).iterrows():
            title = _row_text(row, "公告标题", "标题")
            code = _row_text(row, "代码", "股票代码")
            name = _row_text(row, "名称", "股票简称")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=f"[{name or code}] {title}"[:500],
                    content=title,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("公告日期") or row.get("日期")),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class EarningsForecastCollector(BaseCollector):
    name = "stock_yjyg_em"
    tier = "P0"
    interval_minutes = 60
    message_type = "earnings"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        # date param often required: use current year report period heuristics
        year = datetime.now().year
        for period in (f"{year}年一季报", f"{year - 1}年年报", f"{year - 1}年三季报"):
            try:
                df = ak.stock_yjyg_em(date=period)
                if df is not None and not df.empty:
                    break
            except Exception:
                df = pd.DataFrame()
        else:
            return []

        out: list[RawMessage] = []
        for _, row in df.head(60).iterrows():
            name = _row_text(row, "股票简称", "名称")
            code = _row_text(row, "股票代码", "代码")
            forecast = _row_text(row, "预告类型", "业绩变动")
            change = _row_text(row, "业绩变动幅度", "预测数值")
            title = f"{name}({code}) 业绩预告：{forecast} {change}".strip()
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:2000],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("公告日期")),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class EarningsExpressCollector(BaseCollector):
    name = "stock_yjkb_em"
    tier = "P0"
    interval_minutes = 60
    message_type = "earnings"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        year = datetime.now().year
        df = pd.DataFrame()
        for period in (f"{year}0331", f"{year - 1}1231", f"{year - 1}0930"):
            try:
                df = ak.stock_yjkb_em(date=period)
                if df is not None and not df.empty:
                    break
            except Exception:
                continue
        if df is None or df.empty:
            return []

        out: list[RawMessage] = []
        for _, row in df.head(40).iterrows():
            name = _row_text(row, "股票简称", "名称")
            code = _row_text(row, "股票代码", "代码")
            yoy = _row_text(row, "净利润-同比增长", "同比增长")
            title = f"{name}({code}) 业绩快报 净利润同比 {yoy}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:2000],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class ResearchReportCollector(BaseCollector):
    name = "stock_research_report_em"
    tier = "P0"
    interval_minutes = 60
    message_type = "research"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        # requires stock code — sample popular names via hot list fallback
        codes = ["600519", "300750", "002594", "601318", "000858"]
        out: list[RawMessage] = []
        for code in codes:
            try:
                df = ak.stock_research_report_em(symbol=code)
            except Exception:
                continue
            for _, row in df.head(5).iterrows():
                title = _row_text(row, "报告名称", "标题") or f"{code} 研报"
                org = _row_text(row, "机构", "评级机构")
                rating = _row_text(row, "东财评级", "评级")
                out.append(
                    RawMessage(
                        title=f"[{org}] {title} 评级:{rating}"[:500],
                        content=_row_text(row, "报告名称"),
                        source=self.name,
                        source_tier=self.tier,
                        published_at=_parse_dt(row.get("日期")),
                        message_type=self.message_type,
                        related_stocks=[code],
                        reliability_weight=self.reliability_weight,
                    )
                )
        return out


class THSFlashCollector(BaseCollector):
    name = "stock_info_global_ths"
    tier = "P1"
    interval_minutes = 15
    message_type = "flash"
    reliability_weight = 0.80

    def fetch(self) -> list[RawMessage]:
        df = ak.stock_info_global_ths()
        return self._from_flash_df(df)

    def _from_flash_df(self, df: pd.DataFrame) -> list[RawMessage]:
        out: list[RawMessage] = []
        for _, row in df.head(40).iterrows():
            title = _row_text(row, "标题", "内容")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=title[:500],
                    content=_row_text(row, "内容", "摘要")[:2000] or None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("发布时间") or row.get("时间")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class SinaFlashCollector(THSFlashCollector):
    name = "stock_info_global_sina"
    reliability_weight = 0.80

    def fetch(self) -> list[RawMessage]:
        df = ak.stock_info_global_sina()
        return self._from_flash_df(df)


class JSNewsCollector(BaseCollector):
    name = "js_news"
    tier = "P1"
    interval_minutes = 30
    message_type = "flash"
    reliability_weight = 0.85

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.js_news(timestamp="最新")
        except Exception:
            try:
                df = ak.news_economic_baidu()
            except Exception:
                return []
            self.name = "news_economic_baidu"
        out: list[RawMessage] = []
        for _, row in df.head(40).iterrows():
            title = _row_text(row, "内容", "标题", "新闻标题")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=title[:500],
                    content=title[:2000],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("时间") or row.get("发布时间")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class CaixinCollector(BaseCollector):
    name = "stock_news_main_cx"
    tier = "P1"
    interval_minutes = 60
    message_type = "news"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_news_main_cx()
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            title = _row_text(row, "标签", "内容", "title")
            content = _row_text(row, "内容", "摘要")
            if not title and not content:
                continue
            out.append(
                RawMessage(
                    title=(title or content)[:500],
                    content=content[:2000] if content else None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("时间") or row.get("日期")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class XueqiuHotCollector(BaseCollector):
    name = "stock_hot_tweet_xq"
    tier = "P1"
    interval_minutes = 60
    message_type = "sentiment"
    reliability_weight = 0.50

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_hot_tweet_xq(symbol="最热门")
        except Exception:
            try:
                df = ak.stock_hot_follow_xq(symbol="本周新增")
                self.name = "stock_hot_follow_xq"
            except Exception:
                return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            name = _row_text(row, "股票简称", "名称", "股票名称")
            code = _row_text(row, "股票代码", "代码")
            metric = _row_text(row, "关注", "讨论数", "热度")
            title = f"雪球热度：{name}({code}) {metric}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class SectorFundFlowCollector(BaseCollector):
    name = "stock_sector_fund_flow_rank"
    tier = "P1"
    interval_minutes = 30
    message_type = "fund_flow"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_sector_fund_flow_rank(indicator="今日", sector_type="行业资金流")
        except Exception:
            try:
                df = ak.stock_sector_fund_flow_rank(indicator="今日", sector_type="概念资金流")
            except Exception:
                return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            name = _row_text(row, "名称", "行业")
            net = _row_text(row, "今日主力净流入-净额", "主力净流入")
            pct = _row_text(row, "今日涨跌幅", "涨跌幅")
            title = f"板块资金流：{name} 主力净流入 {net} 涨跌幅 {pct}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    sector_hints=[name] if name else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class NorthboundCollector(BaseCollector):
    name = "stock_hsgt_board_rank_em"
    tier = "P1"
    interval_minutes = 60
    message_type = "fund_flow"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_hsgt_board_rank_em(symbol="北向资金增持行业板块排行", indicator="今日")
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(20).iterrows():
            name = _row_text(row, "名称", "板块名称")
            val = _row_text(row, "今日增持估计-市值", "增持市值")
            title = f"北向资金：{name} 今日增持估计 {val}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    sector_hints=[name] if name else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class DragonTigerCollector(BaseCollector):
    name = "stock_lhb_jgmmtj_em"
    tier = "P1"
    interval_minutes = 120
    message_type = "event"
    reliability_weight = 0.85

    def fetch(self) -> list[RawMessage]:
        today = datetime.now().strftime("%Y%m%d")
        try:
            df = ak.stock_lhb_jgmmtj_em(start_date=today, end_date=today)
        except Exception:
            try:
                # fallback recent
                df = ak.stock_lhb_detail_em(start_date=today, end_date=today)
            except Exception:
                return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            name = _row_text(row, "名称", "股票名称")
            code = _row_text(row, "代码", "股票代码")
            title = f"龙虎榜：{name}({code}) {_row_text(row, '收盘价', '涨跌幅')}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class CCTVNewsCollector(BaseCollector):
    name = "news_cctv"
    tier = "P2"
    interval_minutes = 360
    message_type = "macro"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        date = datetime.now().strftime("%Y%m%d")
        try:
            df = ak.news_cctv(date=date)
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(20).iterrows():
            title = _row_text(row, "title", "标题")
            content = _row_text(row, "content", "内容")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=f"[新闻联播] {title}"[:500],
                    content=content[:2000] if content else None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(date),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class MacroCPICollector(BaseCollector):
    name = "macro_china_cpi"
    tier = "P2"
    interval_minutes = 720
    message_type = "macro"
    reliability_weight = 0.90

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.macro_china_cpi()
        except Exception:
            return []
        if df is None or df.empty:
            return []
        row = df.iloc[-1]
        title = f"中国CPI最新：{row.to_dict()}"
        return [
            RawMessage(
                title=title[:500],
                content=str(row.to_dict())[:2000],
                source=self.name,
                source_tier=self.tier,
                published_at=datetime.utcnow(),
                message_type=self.message_type,
                reliability_weight=self.reliability_weight,
            )
        ]


class BaiduHotCollector(BaseCollector):
    name = "stock_hot_search_baidu"
    tier = "P2"
    interval_minutes = 60
    message_type = "sentiment"
    reliability_weight = 0.45

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_hot_search_baidu(symbol="A股")
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(20).iterrows():
            name = _row_text(row, "股票名称", "名称")
            code = _row_text(row, "股票代码", "代码")
            title = f"百度热搜：{name}({code})"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1200],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class FutuFlashCollector(BaseCollector):
    name = "stock_info_global_futu"
    tier = "P2"
    interval_minutes = 30
    message_type = "flash"
    reliability_weight = 0.75

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.stock_info_global_futu()
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            title = _row_text(row, "标题", "内容")
            if not title:
                continue
            out.append(
                RawMessage(
                    title=title[:500],
                    content=_row_text(row, "内容")[:2000] or None,
                    source=self.name,
                    source_tier=self.tier,
                    published_at=_parse_dt(row.get("发布时间") or row.get("时间")),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class IndustryCommodityCollector(BaseCollector):
    name = "macro_china_commodity_price_index"
    tier = "P2"
    interval_minutes = 360
    message_type = "industry_data"
    reliability_weight = 0.80

    def fetch(self) -> list[RawMessage]:
        try:
            df = ak.macro_china_commodity_price_index()
        except Exception:
            return []
        if df is None or df.empty:
            return []
        row = df.iloc[-1]
        return [
            RawMessage(
                title=f"大宗商品价格指数最新：{row.to_dict()}"[:500],
                content=str(row.to_dict())[:2000],
                source=self.name,
                source_tier=self.tier,
                published_at=datetime.utcnow(),
                message_type=self.message_type,
                sector_hints=["有色金属", "能源化工"],
                reliability_weight=self.reliability_weight,
            )
        ]


class ConstituentNewsCollector(BaseCollector):
    """Pull East Money news for cached sector constituents."""

    name = "stock_news_em"
    tier = "P0"
    interval_minutes = 45
    message_type = "news"
    reliability_weight = 0.88

    def fetch(self) -> list[RawMessage]:
        from models.database import SessionLocal
        from models import ConstituentCache, SectorCache

        db = SessionLocal()
        out: list[RawMessage] = []
        try:
            rows = db.query(ConstituentCache).limit(12).all()
            pairs: list[tuple[str, str, str]] = []
            for row in rows:
                sector = db.query(SectorCache).filter(SectorCache.code == row.sector_code).first()
                sname = sector.name if sector else row.sector_code
                for item in (row.payload or [])[:5]:
                    code = str(item.get("code") or "")
                    if code:
                        pairs.append((code, sname, row.sector_code))
            # fallback popular names if no constituent cache
            if not pairs:
                for code in ("600519", "300750", "002594", "601318", "000858", "300059"):
                    pairs.append((code, "", ""))

            seen = set()
            for code, sname, scode in pairs[:40]:
                if code in seen:
                    continue
                seen.add(code)
                try:
                    with no_proxy_env():
                        df = ak.stock_news_em(symbol=code)
                except Exception:
                    continue
                for _, row in df.head(6).iterrows():
                    title = _row_text(row, "新闻标题", "标题")
                    if not title:
                        continue
                    content = _row_text(row, "新闻内容", "内容")
                    url = _row_text(row, "新闻链接", "链接") or None
                    out.append(
                        RawMessage(
                            title=f"[{code}] {title}"[:500],
                            content=content[:2000] if content else None,
                            source=self.name,
                            source_tier=self.tier,
                            url=url,
                            published_at=_parse_dt(row.get("发布时间") or row.get("时间")),
                            message_type=self.message_type,
                            related_stocks=[code],
                            sector_hints=[sname] if sname else [],
                            reliability_weight=self.reliability_weight,
                        )
                    )
        finally:
            db.close()
        return out


class IndividualNoticeCollector(BaseCollector):
    name = "stock_individual_notice_report"
    tier = "P1"
    interval_minutes = 60
    message_type = "announcement"
    reliability_weight = 0.95

    def fetch(self) -> list[RawMessage]:
        out: list[RawMessage] = []
        for code in ("600519", "300750", "002594", "601318", "000858"):
            try:
                with no_proxy_env():
                    try:
                        df = ak.stock_individual_notice_report(symbol=code)
                    except TypeError:
                        df = ak.stock_notice_report(symbol=code)
            except Exception:
                continue
            if df is None or getattr(df, "empty", True):
                continue
            for _, row in df.head(8).iterrows():
                title = _row_text(row, "公告标题", "标题", "notice_title")
                if not title:
                    continue
                out.append(
                    RawMessage(
                        title=f"[{code}] {title}"[:500],
                        content=title,
                        source=self.name,
                        source_tier=self.tier,
                        published_at=_parse_dt(row.get("公告日期") or row.get("日期")),
                        message_type=self.message_type,
                        related_stocks=[code],
                        reliability_weight=self.reliability_weight,
                    )
                )
        return out


class RestrictedReleaseCollector(BaseCollector):
    name = "stock_restricted_release_summary_em"
    tier = "P1"
    interval_minutes = 180
    message_type = "event"
    reliability_weight = 0.85

    def fetch(self) -> list[RawMessage]:
        try:
            with no_proxy_env():
                df = ak.stock_restricted_release_summary_em()
        except Exception:
            return []
        out: list[RawMessage] = []
        for _, row in df.head(40).iterrows():
            name = _row_text(row, "股票简称", "名称")
            code = _row_text(row, "股票代码", "代码")
            val = _row_text(row, "解禁市值", "解禁数量")
            title = f"限售解禁：{name}({code}) {val}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class InstitutionSurveyCollector(BaseCollector):
    name = "stock_jgdy_tj_em"
    tier = "P1"
    interval_minutes = 180
    message_type = "event"
    reliability_weight = 0.80

    def fetch(self) -> list[RawMessage]:
        try:
            with no_proxy_env():
                df = ak.stock_jgdy_tj_em()
        except Exception:
            try:
                with no_proxy_env():
                    df = ak.stock_jgdy_tj_em(date="20240101")
            except Exception:
                return []
        out: list[RawMessage] = []
        for _, row in df.head(40).iterrows():
            name = _row_text(row, "股票简称", "名称", "代码")
            code = _row_text(row, "股票代码", "代码")
            cnt = _row_text(row, "接待次数", "调研次数", "机构数量")
            title = f"机构调研：{name}({code}) {cnt}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1500],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    related_stocks=[code] if code else [],
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class WeiboSentimentCollector(BaseCollector):
    name = "stock_js_weibo_report"
    tier = "P2"
    interval_minutes = 120
    message_type = "sentiment"
    reliability_weight = 0.40

    def fetch(self) -> list[RawMessage]:
        try:
            with no_proxy_env():
                df = ak.stock_js_weibo_report(time_period="CNHOUR12")
        except Exception:
            try:
                with no_proxy_env():
                    df = ak.stock_js_weibo_report()
            except Exception:
                return []
        out: list[RawMessage] = []
        for _, row in df.head(30).iterrows():
            name = _row_text(row, "名称", "股票名称", "词")
            title = f"微博舆情：{name} {row.to_dict()}"
            out.append(
                RawMessage(
                    title=title[:500],
                    content=str(row.to_dict())[:1200],
                    source=self.name,
                    source_tier=self.tier,
                    published_at=datetime.utcnow(),
                    message_type=self.message_type,
                    reliability_weight=self.reliability_weight,
                )
            )
        return out


class NewsSentimentIndexCollector(BaseCollector):
    name = "index_news_sentiment_scope"
    tier = "P2"
    interval_minutes = 360
    message_type = "sentiment"
    reliability_weight = 0.75

    def fetch(self) -> list[RawMessage]:
        try:
            with no_proxy_env():
                df = ak.index_news_sentiment_scope()
        except Exception:
            return []
        if df is None or df.empty:
            return []
        row = df.iloc[-1]
        return [
            RawMessage(
                title=f"A股新闻情绪指数：{row.to_dict()}"[:500],
                content=str(row.to_dict())[:2000],
                source=self.name,
                source_tier=self.tier,
                published_at=datetime.utcnow(),
                message_type=self.message_type,
                reliability_weight=self.reliability_weight,
            )
        ]
