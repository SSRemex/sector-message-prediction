"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, TrendingUp, Zap } from "lucide-react";
import { api, changeColor, fmtPct, type Sector } from "@/lib/api";
import { useToast } from "@/components/Toast";

export default function HomePage() {
  const { push } = useToast();
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [market, setMarket] = useState<
    Record<string, { price: number | null; change_pct: number | null }>
  >({});
  const [marketSource, setMarketSource] = useState("live");
  const [health, setHealth] = useState<{ name: string; status: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");

  const load = async (refresh = false) => {
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setErr("");
    try {
      const [s, m, h] = await Promise.all([
        api.sectors({ refresh, limit: 80 }),
        api.marketOverview().catch(() => ({ indices: {}, data_source: "seed" })),
        api.collectorsHealth().catch(() => []),
      ]);
      setSectors(s.items.slice(0, 24));
      setMarket(m.indices || {});
      setMarketSource(m.data_source || "live");
      setHealth(h);
      if (s.refreshing) push("板块行情后台刷新中，稍后再看最新涨跌");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "加载失败，请确认后端已启动");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const ok = health.filter((h) => h.status === "ok").length;
  const degraded = health.filter((h) => h.status === "degraded" || h.status === "error").length;

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">市场总览</h1>
          <p className="mt-1 text-sm text-muted">多源消息面驱动的 A 股板块涨跌预测工作台</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => load(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-surface px-3 py-2 text-sm hover:bg-black/[0.02]"
          >
            <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
            刷新板块
          </button>
          <Link
            href="/sectors"
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3 py-2 text-sm font-medium text-white hover:opacity-90 [&_svg]:text-white"
          >
            <TrendingUp size={14} />
            选择板块预测
          </Link>
        </div>
      </section>

      {err && (
        <div className="rounded-xl border border-rise/30 bg-rise/5 px-4 py-3 text-sm text-rise">
          {err}
        </div>
      )}

      {marketSource === "seed" && (
        <div className="badge-seed">演示数据，实时行情暂不可用</div>
      )}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {loading &&
          Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="card p-4">
              <div className="skeleton h-3 w-16" />
              <div className="skeleton mt-3 h-7 w-24" />
              <div className="skeleton mt-2 h-4 w-14" />
            </div>
          ))}
        {!loading &&
          Object.entries(market).map(([name, v]) => (
            <div key={name} className="card p-4">
              <div className="text-xs text-muted">{name}</div>
              <div className="mt-1 text-xl font-semibold tabular-nums text-ink">
                {v.price?.toFixed(2) ?? "--"}
              </div>
              <div className={`mt-1 text-sm tabular-nums ${changeColor(v.change_pct)}`}>
                {fmtPct(v.change_pct)}
              </div>
            </div>
          ))}
        {!loading && Object.keys(market).length === 0 && (
          <div className="card col-span-full p-4 text-sm text-muted">大盘指数暂不可用</div>
        )}
      </section>

      <section className="card p-4">
        <div className="mb-3 flex items-center gap-2 text-sm text-ink">
          <Zap size={16} className="text-accent" />
          消息渠道健康度
          <span className="ml-auto text-xs text-muted">
            正常 {ok} · 异常 {degraded} · 共 {health.length}
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          {health.length === 0 && <span className="text-xs text-muted">尚未采集，请到设置页运行</span>}
          {health.map((h) => (
            <span
              key={h.name}
              title={h.name}
              className="inline-flex items-center gap-1.5 rounded-full bg-black/[0.03] px-2.5 py-1 text-[11px] text-muted"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  h.status === "ok"
                    ? "bg-fall"
                    : h.status === "degraded" || h.status === "error"
                      ? "bg-amber-400"
                      : "bg-slate-400"
                }`}
              />
              {h.name.replace("stock_", "").slice(0, 22)}
            </span>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-medium text-ink">涨幅居前板块</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {loading &&
            Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="card p-4">
                <div className="skeleton h-5 w-28" />
                <div className="skeleton mt-3 h-3 w-20" />
              </div>
            ))}
          {!loading &&
            sectors.map((s) => (
              <Link
                key={`${s.board_type}-${s.code}`}
                href={`/sectors/${s.code}`}
                className="card block p-4 transition hover:border-accent/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-medium text-ink">{s.name}</div>
                    <div className="mt-1 text-[11px] text-muted">
                      {s.board_type === "concept" ? "概念" : "行业"} · {s.code}
                      {s.data_source === "seed" && (
                        <span className="ml-1 text-amber-600">演示</span>
                      )}
                    </div>
                  </div>
                  <div className={`text-lg font-semibold tabular-nums ${changeColor(s.change_pct)}`}>
                    {fmtPct(s.change_pct)}
                  </div>
                </div>
                {s.leading_stock && (
                  <div className="mt-3 text-xs text-muted">领涨：{s.leading_stock}</div>
                )}
              </Link>
            ))}
        </div>
      </section>
    </div>
  );
}
