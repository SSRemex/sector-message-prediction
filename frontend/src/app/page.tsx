"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Loader2, RefreshCw, Search } from "lucide-react";
import { api, changeColor, cn, fmtPct, type Sector } from "@/lib/api";
import { useToast } from "@/components/Toast";

export default function HomePage() {
  const { push } = useToast();
  const [tab, setTab] = useState<"all" | "concept" | "industry">("all");
  const [keyword, setKeyword] = useState("");
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");

  const load = async (opts?: { refresh?: boolean; silent?: boolean }) => {
    const refresh = opts?.refresh ?? false;
    const silent = opts?.silent ?? false;
    if (refresh) setRefreshing(true);
    else if (!silent) setLoading(true);
    setErr("");
    try {
      const s = await api.sectors({
        board_type: tab === "all" ? undefined : tab,
        refresh,
        limit: 500,
      });
      setSectors(s.items);
      setRefreshing(!!s.refreshing);
      if (refresh && s.refreshing) {
        push("板块行情后台刷新中，稍后再看最新涨跌");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "加载失败，请确认后端已启动");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [tab]);

  useEffect(() => {
    if (!refreshing && sectors.length > 0) return;
    const timer = window.setInterval(() => load({ silent: true }), 4000);
    return () => window.clearInterval(timer);
  }, [refreshing, sectors.length, tab]);

  const filtered = useMemo(() => {
    if (!keyword.trim()) return sectors;
    const q = keyword.trim();
    return sectors.filter((s) => s.name.includes(q) || s.code.includes(q));
  }, [sectors, keyword]);

  return (
    <div className="space-y-5">
      <section className="flex flex-wrap items-end justify-between gap-4 animate-fade-up">
        <div>
          <div className="font-data text-[10px] tracking-[0.2em] text-accent">SECTOR PREDICT</div>
          <h1 className="mt-1 text-2xl font-semibold tracking-wide text-ink">板块预测</h1>
          <p className="mt-1 text-sm text-muted">选择板块 → 查看当前情况 → 启动明日涨跌预测</p>
        </div>
        <button
          onClick={() => load({ refresh: true })}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink hover:bg-white/[0.04] disabled:opacity-50"
        >
          <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
          刷新板块
        </button>
      </section>

      {err && (
        <div className="rounded-xl border border-rise/30 bg-rise/10 px-4 py-3 text-sm text-rise">
          {err}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          {(
            [
              ["all", "全部"],
              ["concept", "概念板块"],
              ["industry", "行业板块"],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={cn(
                "rounded-xl px-3 py-1.5 text-sm",
                tab === k ? "bg-accent text-white" : "bg-white/[0.04] text-muted"
              )}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="relative w-full max-w-xs">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="搜索板块名称 / 代码"
            className="w-full rounded-xl border border-line bg-surface py-2 pl-9 pr-3 text-sm outline-none focus:border-accent"
          />
        </div>
      </div>

      {loading ? (
        <div className="space-y-3">
          <div className="card flex items-center gap-3 border-accent/20 bg-accent/[0.06] p-3 text-xs text-muted">
            <Loader2 size={14} className="animate-spin text-accent" />
            正在加载板块列表…
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {Array.from({ length: 12 }).map((_, i) => (
              <div key={i} className="card p-4">
                <div className="skeleton h-5 w-28" />
                <div className="skeleton mt-3 h-3 w-20" />
              </div>
            ))}
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="card space-y-3 p-8 text-center text-sm text-muted">
          {refreshing && (
            <div className="mx-auto flex max-w-md items-center justify-center gap-2 text-accent">
              <Loader2 size={16} className="animate-spin" />
              <span>正在拉取板块列表，完成后会自动显示…</span>
            </div>
          )}
          <p>
            {sectors.length === 0
              ? "暂无板块缓存。数据拉取完成后会自动刷新，也可点击右上角「刷新板块」重试。"
              : "没有匹配的板块，试试其他关键词或点击「刷新板块」"}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {refreshing && (
            <div className="card flex items-center gap-2 border-accent/20 bg-accent/[0.06] px-3 py-2 text-xs text-muted">
              <Loader2 size={14} className="animate-spin text-accent" />
              板块列表已可用；行情数据后台更新中，涨跌幅稍后显示
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filtered.map((s) => (
              <Link
                key={`${s.board_type}-${s.code}`}
                href={`/sectors/${s.code}`}
                className="card card-glow block p-4 transition hover:border-accent/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-medium text-ink">{s.name}</div>
                    <div className="mt-1 font-data text-[11px] text-muted">
                      {s.board_type === "concept" ? "概念" : "行业"} · {s.code}
                    </div>
                  </div>
                  <div className={`font-data text-lg font-semibold ${changeColor(s.change_pct)}`}>
                    {fmtPct(s.change_pct)}
                  </div>
                </div>
                {s.leading_stock && (
                  <div className="mt-3 text-xs text-muted">领涨：{s.leading_stock}</div>
                )}
                {s.data_source === "names" && (
                  <div className="mt-2 text-[10px] text-muted">行情待更新 · 可先查看消息与预测</div>
                )}
              </Link>
            ))}
          </div>
        </div>
      )}

      {!loading && filtered.length > 0 && (
        <p className="text-center text-xs text-muted">
          共 {filtered.length} 个板块 · 点击进入详情并启动预测
        </p>
      )}
    </div>
  );
}
