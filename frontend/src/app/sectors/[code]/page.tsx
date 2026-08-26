"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Sparkles } from "lucide-react";
import { NewsTimeline } from "@/components/news/NewsTimeline";
import { useToast } from "@/components/Toast";
import {
  api,
  changeColor,
  cn,
  fmtPct,
  type HistoryBar,
  type MessageItem,
  type Sector,
} from "@/lib/api";

const KlineChart = dynamic(
  () => import("@/components/charts/KlineChart").then((m) => m.KlineChart),
  { ssr: false, loading: () => <div className="skeleton h-[380px] w-full" /> }
);

export default function SectorDetailPage() {
  const params = useParams();
  const code = String(params.code || "");
  const { push } = useToast();
  const [sector, setSector] = useState<Sector | null>(null);
  const [history, setHistory] = useState<HistoryBar[]>([]);
  const [histMeta, setHistMeta] = useState({ data_source: "cache", is_synthetic: false });
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [matchedCount, setMatchedCount] = useState(0);
  const [constituents, setConstituents] = useState<
    { code: string; name: string; change_pct: number | null }[]
  >([]);
  const [days, setDays] = useState(120);
  const [loadingMeta, setLoadingMeta] = useState(true);
  const [loadingHist, setLoadingHist] = useState(true);
  const [err, setErr] = useState("");
  const [collecting, setCollecting] = useState(false);

  useEffect(() => {
    if (!code) return;
    setLoadingMeta(true);
    Promise.all([
      api.sector(code),
      api.messages(code),
      api.constituents(code).catch(() => ({ items: [], data_source: "cache" })),
    ])
      .then(([s, m, c]) => {
        setSector(s);
        setMessages(m.items);
        setMatchedCount(m.matched_count);
        setConstituents(c.items);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : "加载失败"))
      .finally(() => setLoadingMeta(false));
  }, [code]);

  useEffect(() => {
    if (!code) return;
    setLoadingHist(true);
    api
      .history(code, days)
      .then((h) => {
        setHistory(h.items);
        setHistMeta({
          data_source: h.data_source,
          is_synthetic: h.is_synthetic_history,
        });
      })
      .catch(console.error)
      .finally(() => setLoadingHist(false));
  }, [code, days]);

  if (loadingMeta && !sector) {
    return (
      <div className="space-y-4">
        <div className="skeleton h-8 w-48" />
        <div className="card p-4">
          <div className="skeleton h-[380px] w-full" />
        </div>
      </div>
    );
  }
  if (err || !sector) {
    return <div className="text-sm text-rise">{err || "板块不存在"}</div>;
  }

  return (
    <div className="space-y-4">
      {/* Top bar: quote + CTA */}
      <section className="card flex flex-wrap items-center justify-between gap-4 p-4">
        <div>
          <div className="text-xs text-muted">
            <Link href="/sectors" className="hover:text-accent">
              板块
            </Link>{" "}
            / {sector.board_type === "concept" ? "概念" : "行业"} · {sector.code}
          </div>
          <h1 className="mt-1 flex flex-wrap items-center gap-2 text-2xl font-semibold text-ink">
            {sector.name}
            <span className={`text-xl tabular-nums ${changeColor(sector.change_pct)}`}>
              {fmtPct(sector.change_pct)}
            </span>
            {(sector.data_source === "seed" || histMeta.is_synthetic) && (
              <span className="badge-seed">演示数据，实时行情暂不可用</span>
            )}
          </h1>
          <p className="mt-1 text-xs text-muted">
            最新价 {sector.price?.toFixed(2) ?? "--"} · 相关消息 {matchedCount} 条 ·{" "}
            {sector.updated_at ? new Date(sector.updated_at).toLocaleString() : "暂无更新时间"}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <Link
            href={`/predict/${sector.code}`}
            className="inline-flex items-center gap-2 rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-white shadow-sm hover:opacity-90"
          >
            <Sparkles size={16} />
            开始预测明日涨跌
          </Link>
          <span className="text-[11px] text-muted">仅供参考，不构成投资建议</span>
        </div>
      </section>

      {/* Full-width K-line */}
      <section className="card p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-medium text-ink">历史行情</h2>
          <div className="flex gap-1">
            {[30, 60, 120].map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={cn(
                  "rounded-md px-2 py-0.5 text-xs",
                  days === d ? "bg-accent text-white" : "bg-black/[0.04] text-muted"
                )}
              >
                {d}日
              </button>
            ))}
          </div>
        </div>
        {loadingHist ? (
          <div className="skeleton h-[380px] w-full" />
        ) : history.length > 0 ? (
          <KlineChart data={history} />
        ) : (
          <div className="flex h-[380px] items-center justify-center text-sm text-muted">
            暂无 K 线数据
          </div>
        )}
      </section>

      {/* Bottom: news | metrics */}
      <div className="grid gap-4 lg:grid-cols-12">
        <section className="card p-4 lg:col-span-8">
          <h2 className="mb-2 text-sm font-medium text-ink">
            消息面 <span className="text-xs font-normal text-muted">相关 {matchedCount} 条</span>
          </h2>
          <NewsTimeline messages={messages} sectorCode={code} />
        </section>

        <section className="space-y-3 lg:col-span-4">
          <div className="card p-4">
            <h2 className="mb-3 text-sm font-medium text-ink">指标与渠道</h2>
            <dl className="space-y-3 text-sm">
              <div className="flex justify-between">
                <dt className="text-muted">换手率</dt>
                <dd className="tabular-nums">
                  {sector.turnover != null ? `${sector.turnover.toFixed(2)}%` : "--"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">领涨股</dt>
                <dd>{sector.leading_stock || "--"}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted">渠道健康</dt>
                <dd className="text-xs">
                  <span className="text-fall">{sector.collector_summary?.ok ?? 0}</span>
                  {" / "}
                  <span className="text-amber-600">{sector.collector_summary?.bad ?? 0}</span>
                  {" / "}
                  {sector.collector_summary?.total ?? 0}
                </dd>
              </div>
            </dl>
            <button
              disabled={collecting}
              onClick={async () => {
                setCollecting(true);
                try {
                  const r = await api.runCollectors("P0");
                  push(
                    `采集完成：成功 ${r.summary.ok}/${r.summary.total}，入库 ${r.summary.inserted}`
                  );
                  const m = await api.messages(code);
                  setMessages(m.items);
                  setMatchedCount(m.matched_count);
                } catch (e) {
                  push(e instanceof Error ? e.message : "采集失败", "err");
                } finally {
                  setCollecting(false);
                }
              }}
              className="mt-4 w-full rounded-xl border border-line py-2 text-xs text-muted hover:bg-black/[0.02] disabled:opacity-40"
            >
              {collecting ? "采集中…" : "立即采集相关消息 (P0)"}
            </button>
          </div>

          <div className="card p-4">
            <h2 className="mb-3 text-sm font-medium text-ink">成分股 Top</h2>
            <div className="space-y-2">
              {constituents.length === 0 && <div className="text-xs text-muted">暂无成分股</div>}
              {constituents.map((c) => (
                <div key={c.code} className="flex items-center justify-between text-sm">
                  <span className="text-ink">
                    {c.name} <span className="text-[11px] text-muted">{c.code}</span>
                  </span>
                  <span className={`tabular-nums ${changeColor(c.change_pct)}`}>
                    {fmtPct(c.change_pct)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {(sector.recent_predictions?.length ?? 0) > 0 && (
            <div className="card p-4">
              <h2 className="mb-3 text-sm font-medium text-ink">最近预测</h2>
              <div className="space-y-2">
                {sector.recent_predictions!.map((p) => (
                  <div key={p.id} className="rounded-lg bg-black/[0.02] p-2 text-xs">
                    <div className="flex justify-between">
                      <span className={p.prediction === "up" ? "text-rise" : "text-fall"}>
                        {p.prediction === "up" ? "看涨" : "看跌"}{" "}
                        {p.probability_up != null
                          ? `${(p.probability_up * 100).toFixed(0)}%`
                          : ""}
                      </span>
                      <span className="text-muted">
                        {p.created_at ? new Date(p.created_at).toLocaleString() : ""}
                      </span>
                    </div>
                    {p.agent_summary && (
                      <p className="mt-1 line-clamp-2 text-muted">{p.agent_summary}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
