"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { api, changeColor, cn, fmtPct, type Sector } from "@/lib/api";

export default function SectorsPage() {
  const [tab, setTab] = useState<"all" | "concept" | "industry">("all");
  const [keyword, setKeyword] = useState("");
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api
      .sectors({
        board_type: tab === "all" ? undefined : tab,
        limit: 400,
      })
      .then((r) => setSectors(r.items))
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [tab]);

  const filtered = useMemo(() => {
    if (!keyword.trim()) return sectors;
    return sectors.filter(
      (s) => s.name.includes(keyword.trim()) || s.code.includes(keyword.trim())
    );
  }, [sectors, keyword]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-ink">板块浏览</h1>
          <p className="mt-1 text-sm text-muted">选择板块查看行情、消息面并启动预测</p>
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
              tab === k ? "bg-accent text-white" : "bg-black/[0.04] text-muted"
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="card p-4">
              <div className="skeleton h-5 w-28" />
              <div className="skeleton mt-3 h-3 w-20" />
            </div>
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="card p-8 text-center text-sm text-muted">没有匹配的板块，试试其他关键词</div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {filtered.map((s) => (
            <Link
              key={`${s.board_type}-${s.code}`}
              href={`/sectors/${s.code}`}
              className="card block p-4 transition hover:border-accent/40"
            >
              <div className="flex items-start justify-between">
                <div>
                  <div className="font-medium text-ink">{s.name}</div>
                  <div className="mt-1 text-[11px] text-muted">
                    {s.board_type === "concept" ? "概念" : "行业"} · {s.code}
                    {s.data_source === "seed" && (
                      <span className="ml-1 text-amber-600">演示</span>
                    )}
                  </div>
                </div>
                <div className={`text-base font-semibold tabular-nums ${changeColor(s.change_pct)}`}>
                  {fmtPct(s.change_pct)}
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
