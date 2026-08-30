"use client";

import { useMemo, useState } from "react";
import { formatDistanceToNow } from "date-fns";
import { zhCN } from "date-fns/locale";
import type { MessageItem } from "@/lib/api";
import { cn } from "@/lib/api";

const TABS = [
  { key: "all", label: "全部" },
  { key: "matched", label: "相关" },
  { key: "context", label: "市场背景" },
  { key: "flash", label: "快讯" },
  { key: "announcement", label: "公告" },
  { key: "earnings", label: "业绩" },
  { key: "research", label: "研报" },
  { key: "fund_flow", label: "资金" },
  { key: "sentiment", label: "情绪" },
  { key: "macro", label: "宏观" },
];

export function NewsTimeline({
  messages,
  sectorCode,
}: {
  messages: MessageItem[];
  sectorCode?: string;
}) {
  const [tab, setTab] = useState("all");
  const filtered = useMemo(() => {
    let list = messages;
    if (tab === "matched" && sectorCode) {
      list = messages.filter((m) => (m.sector_codes || []).includes(sectorCode));
    } else if (tab === "context" && sectorCode) {
      list = messages.filter((m) => !(m.sector_codes || []).includes(sectorCode));
    } else if (tab === "announcement") {
      list = messages.filter(
        (m) => m.message_type === "announcement" || m.message_type === "earnings"
      );
    } else if (tab !== "all" && tab !== "matched" && tab !== "context") {
      list = messages.filter((m) => m.message_type === tab);
    }
    return list;
  }, [messages, tab, sectorCode]);

  return (
    <div className="flex h-full flex-col">
      <div className="mb-3 flex flex-wrap gap-1">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "rounded-full px-2.5 py-1 text-xs transition",
              tab === t.key
                ? "bg-accent text-white"
                : "bg-white/[0.04] text-muted hover:bg-white/[0.08]"
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="scrollbar-thin flex-1 space-y-2 overflow-y-auto pr-1" style={{ maxHeight: 480 }}>
        {filtered.length === 0 && (
          <div className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-muted">
            暂无板块相关消息，可在设置页触发采集
          </div>
        )}
        {filtered.map((m) => {
          const s = m.sentiment_score ?? 0;
          const sentiment = s > 0.15 ? "利好" : s < -0.15 ? "利空" : "中性";
          const color =
            s > 0.15
              ? "border-rise/30 bg-rise/10 text-rise"
              : s < -0.15
                ? "border-fall/30 bg-fall/10 text-fall"
                : "border-line bg-white/[0.03] text-muted";
          const time = m.published_at
            ? formatDistanceToNow(new Date(m.published_at), { addSuffix: true, locale: zhCN })
            : "";
          const matched = sectorCode ? (m.sector_codes || []).includes(sectorCode) : true;
          return (
            <article
              key={m.id}
              className="rounded-xl border border-line bg-surface/80 p-3 transition hover:border-accent/40"
            >
              <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                <span className={cn("rounded-md border px-1.5 py-0.5", color)}>{sentiment}</span>
                <span className="rounded-md bg-white/[0.05] px-1.5 py-0.5 font-data">{m.message_type}</span>
                {!matched && (
                  <span className="rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-amber-400">
                    背景
                  </span>
                )}
                <span>{m.source}</span>
                <span className="ml-auto">{time}</span>
              </div>
              <h4 className="text-sm leading-snug text-ink">{m.title}</h4>
              {m.content && m.content !== m.title && (
                <p className="mt-1 line-clamp-2 text-xs text-muted">{m.content}</p>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
