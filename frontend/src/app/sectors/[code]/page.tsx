"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Loader2, Sparkles } from "lucide-react";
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

type LoadStep = {
  key: string;
  label: string;
  status: "pending" | "loading" | "done" | "error";
};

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
  const [loadingSector, setLoadingSector] = useState(true);
  const [loadingHist, setLoadingHist] = useState(true);
  const [loadingMsgs, setLoadingMsgs] = useState(true);
  const [loadingCons, setLoadingCons] = useState(true);
  const [err, setErr] = useState("");
  const [collecting, setCollecting] = useState(false);
  const [refreshingLive, setRefreshingLive] = useState(false);

  const refreshLive = async () => {
    if (!code) return;
    setRefreshingLive(true);
    push("正在拉取真实行情…");
    try {
      await api.sectors({ refresh: true, limit: 5 });
      const [s, h] = await Promise.all([
        api.sector(code),
        api.history(code, days, true),
      ]);
      setSector(s);
      setMatchedCount(s.matched_message_count ?? matchedCount);
      setHistory(h.items);
      setHistMeta({
        data_source: h.data_source,
        is_synthetic: h.is_synthetic_history,
      });
      if (h.is_synthetic_history || s.data_source === "seed") {
        push("东财接口仍不可用，暂用缓存/演示数据。请检查本机网络或代理（MARKET_HTTP_PROXY）", "err");
      } else {
        push("已更新为真实行情");
      }
    } catch (e) {
      push(e instanceof Error ? e.message : "刷新失败", "err");
    } finally {
      setRefreshingLive(false);
    }
  };


  // 1) Sector meta first — paint header ASAP
  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    setLoadingSector(true);
    setErr("");
    setSector(null);
    setMessages([]);
    setConstituents([]);
    setMatchedCount(0);
    api
      .sector(code)
      .then((s) => {
        if (cancelled) return;
        setSector(s);
        setMatchedCount(s.matched_message_count ?? 0);
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : "加载失败");
      })
      .finally(() => {
        if (!cancelled) setLoadingSector(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  // 2) K-line (cache-first on backend)
  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    setLoadingHist(true);
    api
      .history(code, days)
      .then((h) => {
        if (cancelled) return;
        setHistory(h.items);
        setHistMeta({
          data_source: h.data_source,
          is_synthetic: h.is_synthetic_history,
        });
      })
      .catch(console.error)
      .finally(() => {
        if (!cancelled) setLoadingHist(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code, days]);

  // 3) Messages after sector exists (or in parallel with code)
  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    setLoadingMsgs(true);
    api
      .messages(code)
      .then((m) => {
        if (cancelled) return;
        setMessages(m.items);
        setMatchedCount(m.matched_count);
      })
      .catch(console.error)
      .finally(() => {
        if (!cancelled) setLoadingMsgs(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  // 4) Constituents last (slowest network path)
  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    setLoadingCons(true);
    api
      .constituents(code)
      .then((c) => {
        if (!cancelled) setConstituents(c.items);
      })
      .catch(() => {
        if (!cancelled) setConstituents([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingCons(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  const steps: LoadStep[] = useMemo(
    () => [
      {
        key: "sector",
        label: "板块概况",
        status: loadingSector ? "loading" : sector ? "done" : err ? "error" : "pending",
      },
      {
        key: "hist",
        label: "K 线行情",
        status: loadingHist ? "loading" : "done",
      },
      {
        key: "msgs",
        label: "消息面",
        status: loadingMsgs ? "loading" : "done",
      },
      {
        key: "cons",
        label: "成分股",
        status: loadingCons ? "loading" : "done",
      },
    ],
    [loadingSector, loadingHist, loadingMsgs, loadingCons, sector, err]
  );

  const stillLoading = loadingSector || loadingHist || loadingMsgs || loadingCons;
  const guideText = stillLoading
    ? "正在分批加载当前板块情况。可先点「开始预测」，行情与消息后台补齐。"
    : "当前板块数据已就绪。浏览消息面后，启动明日涨跌预测。";

  if (loadingSector && !sector) {
    return (
      <div className="space-y-4">
        <div className="card flex items-center gap-3 p-4 text-sm text-muted">
          <Loader2 size={16} className="animate-spin text-accent" />
          正在加载板块概况…
        </div>
        <div className="card space-y-3 p-4">
          <div className="skeleton h-6 w-40" />
          <div className="skeleton h-4 w-64" />
          <div className="skeleton h-[220px] w-full" />
        </div>
        <LoadGuide steps={steps} tip={guideText} />
      </div>
    );
  }

  if (err || !sector) {
    return (
      <div className="space-y-3">
        <div className="text-sm text-rise">{err || "板块不存在"}</div>
        <Link href="/" className="text-sm text-accent hover:underline">
          返回板块首页
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-4 pb-24">
      {stillLoading && <LoadGuide steps={steps} tip={guideText} />}

      <section className="card space-y-4 p-4 animate-fade-up">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="text-xs text-muted">
              <Link href="/" className="hover:text-accent">
                板块
              </Link>{" "}
              / {sector.board_type === "concept" ? "概念" : "行业"} · {sector.code}
            </div>
            <h1 className="mt-1 flex flex-wrap items-center gap-2 text-2xl font-semibold text-ink">
              {sector.name}
              <span className={`font-data text-xl ${changeColor(sector.change_pct)}`}>
                {fmtPct(sector.change_pct)}
              </span>
              {(sector.data_source === "seed" || histMeta.is_synthetic) && (
                <span className="badge-seed">演示数据 · 点击下方刷新真实行情</span>
              )}
              {sector.data_source !== "seed" && !histMeta.is_synthetic && (
                <span className="rounded-full border border-fall/30 bg-fall/10 px-2 py-0.5 text-[11px] text-fall">
                  真实行情
                </span>
              )}
            </h1>
            <p className="mt-1 text-xs text-muted">
              最新价 {sector.price?.toFixed(2) ?? "--"} · 相关消息{" "}
              {loadingMsgs ? "…" : matchedCount} 条 ·{" "}
              {sector.updated_at ? new Date(sector.updated_at).toLocaleString() : "暂无更新时间"}
            </p>
          </div>
          <button
            type="button"
            disabled={refreshingLive}
            onClick={refreshLive}
            className="rounded-xl border border-line px-3 py-2 text-xs text-muted hover:bg-white/[0.04] disabled:opacity-40"
          >
            {refreshingLive ? "刷新中…" : "刷新真实行情"}
          </button>
        </div>

        {/* Primary CTA — full width, impossible to miss */}
        <Link
          href={`/predict/${sector.code}`}
          className="flex w-full items-center justify-center gap-3 rounded-2xl bg-accent px-6 py-4 text-base font-semibold text-white shadow-[0_0_28px_rgba(29,78,216,0.45)] transition hover:opacity-95"
        >
          <Sparkles size={20} className="text-white" />
          开始预测明日涨跌
          <span className="font-data text-xs font-normal text-white/80">AI · 消息面</span>
        </Link>
        <p className="text-center text-[11px] text-muted">仅供参考，不构成投资建议</p>
      </section>

      {/* Sticky mobile CTA */}
      <div className="fixed bottom-0 left-0 right-0 z-30 border-t border-line bg-[#0a101c]/95 p-3 backdrop-blur md:hidden">
        <Link
          href={`/predict/${sector.code}`}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-accent py-3.5 text-sm font-semibold text-white"
        >
          <Sparkles size={16} />
          开始预测明日涨跌
        </Link>
      </div>

      <section className="card p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-medium text-ink">
            历史行情
            {loadingHist && <Loader2 size={12} className="animate-spin text-accent" />}
          </h2>
          <div className="flex gap-1">
            {[30, 60, 120].map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={cn(
                  "rounded-md px-2 py-0.5 text-xs",
                  days === d ? "bg-accent text-white" : "bg-white/[0.05] text-muted"
                )}
              >
                {d}日
              </button>
            ))}
          </div>
        </div>
        {loadingHist ? (
          <div className="flex h-[380px] flex-col items-center justify-center gap-2">
            <div className="skeleton h-full w-full" />
            <p className="absolute text-xs text-muted">正在加载 K 线（优先缓存）…</p>
          </div>
        ) : history.length > 0 ? (
          <KlineChart data={history} />
        ) : (
          <div className="flex h-[380px] items-center justify-center text-sm text-muted">
            暂无 K 线数据
          </div>
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-12">
        <section className="card p-4 lg:col-span-8">
          <h2 className="mb-2 flex items-center gap-2 text-sm font-medium text-ink">
            消息面{" "}
            <span className="text-xs font-normal text-muted">
              相关 {loadingMsgs ? "…" : matchedCount} 条
            </span>
            {loadingMsgs && <Loader2 size={12} className="animate-spin text-accent" />}
          </h2>
          {loadingMsgs && messages.length === 0 ? (
            <div className="space-y-2 py-2">
              <div className="skeleton h-16 w-full" />
              <div className="skeleton h-16 w-full" />
              <p className="text-center text-xs text-muted">正在拉取相关消息…</p>
            </div>
          ) : (
            <NewsTimeline messages={messages} sectorCode={code} />
          )}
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
                  <span className="text-amber-400">{sector.collector_summary?.bad ?? 0}</span>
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
                  setLoadingMsgs(true);
                  const m = await api.messages(code);
                  setMessages(m.items);
                  setMatchedCount(m.matched_count);
                } catch (e) {
                  push(e instanceof Error ? e.message : "采集失败", "err");
                } finally {
                  setLoadingMsgs(false);
                  setCollecting(false);
                }
              }}
              className="mt-4 w-full rounded-xl border border-line py-2 text-xs text-muted hover:bg-white/[0.04] disabled:opacity-40"
            >
              {collecting ? "采集中…" : "立即采集相关消息 (P0)"}
            </button>
          </div>

          <div className="card p-4">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-medium text-ink">
              成分股 Top
              {loadingCons && <Loader2 size={12} className="animate-spin text-accent" />}
            </h2>
            <div className="space-y-2">
              {loadingCons && constituents.length === 0 && (
                <div className="space-y-2">
                  <div className="skeleton h-4 w-full" />
                  <div className="skeleton h-4 w-4/5" />
                  <p className="text-[11px] text-muted">成分股稍后加载，不影响预测</p>
                </div>
              )}
              {!loadingCons && constituents.length === 0 && (
                <div className="text-xs text-muted">暂无成分股（可稍后刷新）</div>
              )}
              {constituents.map((c) => (
                <div key={c.code} className="flex items-center justify-between text-sm">
                  <span className="text-ink">
                    {c.name} <span className="font-data text-[11px] text-muted">{c.code}</span>
                  </span>
                  <span className={`font-data tabular-nums ${changeColor(c.change_pct)}`}>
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
                  <div key={p.id} className="rounded-lg border border-line bg-white/[0.03] p-2 text-xs">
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

      {!stillLoading && <LoadGuide steps={steps} tip={guideText} compact />}
    </div>
  );
}

function LoadGuide({
  steps,
  tip,
  compact,
}: {
  steps: LoadStep[];
  tip: string;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "card border-accent/20 bg-accent/[0.06] p-3",
        compact && "opacity-80"
      )}
    >
      <p className="text-xs leading-relaxed text-muted">{tip}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {steps.map((s) => (
          <span
            key={s.key}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-data text-[11px]",
              s.status === "done" && "border-fall/30 text-fall",
              s.status === "loading" && "border-accent/40 text-accent",
              s.status === "pending" && "border-line text-muted",
              s.status === "error" && "border-rise/40 text-rise"
            )}
          >
            {s.status === "loading" ? (
              <Loader2 size={10} className="animate-spin" />
            ) : (
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  s.status === "done" && "bg-fall",
                  s.status === "pending" && "bg-slate-500",
                  s.status === "error" && "bg-rise"
                )}
              />
            )}
            {s.label}
          </span>
        ))}
      </div>
    </div>
  );
}
