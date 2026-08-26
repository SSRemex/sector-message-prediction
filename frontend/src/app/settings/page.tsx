"use client";

import { useEffect, useState } from "react";
import { api, type CollectorHealth } from "@/lib/api";
import { useToast } from "@/components/Toast";

export default function SettingsPage() {
  const { push } = useToast();
  const [apiBase, setApiBase] = useState("https://api.deepseek.com/v1");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("deepseek-chat");
  const [temperature, setTemperature] = useState(0.3);
  const [hasKey, setHasKey] = useState(false);
  const [masked, setMasked] = useState("");
  const [health, setHealth] = useState<CollectorHealth[]>([]);
  const [collecting, setCollecting] = useState(false);

  const load = async () => {
    try {
      const s = await api.getSettings();
      setApiBase(s.api_base_url || "");
      setModel(s.model_name || "");
      setTemperature(s.temperature ?? 0.3);
      setHasKey(s.has_api_key);
      setMasked(s.api_key_masked || "");
      const h = await api.collectorsHealth();
      setHealth(h);
    } catch (e) {
      push(e instanceof Error ? e.message : "加载设置失败", "err");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const save = async () => {
    try {
      await api.saveSettings({
        api_base_url: apiBase,
        model_name: model,
        temperature,
        ...(apiKey ? { api_key: apiKey } : {}),
      });
      setApiKey("");
      push("配置已保存");
      await load();
    } catch (e) {
      push(e instanceof Error ? e.message : "保存失败", "err");
    }
  };

  const runCollect = async (tiers: string) => {
    setCollecting(true);
    push(`正在采集 ${tiers}…`);
    try {
      const r = await api.runCollectors(tiers);
      push(
        `采集完成：成功 ${r.summary.ok}/${r.summary.total}，入库 ${r.summary.inserted}，重匹配 ${r.summary.rematched}`
      );
      await load();
    } catch (e) {
      push(e instanceof Error ? e.message : "采集失败", "err");
    } finally {
      setCollecting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-ink">设置</h1>
        <p className="mt-1 text-sm text-muted">
          配置 OpenAI 兼容 API（地址 / Key / 模型名均可自定义）
        </p>
      </div>

      <section className="card space-y-4 p-5">
        <h2 className="text-sm font-medium text-ink">大模型配置</h2>
        <label className="block text-sm">
          <span className="text-muted">API Base URL</span>
          <input
            value={apiBase}
            onChange={(e) => setApiBase(e.target.value)}
            className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 outline-none focus:border-accent"
            placeholder="https://api.deepseek.com/v1"
          />
        </label>
        <label className="block text-sm">
          <span className="text-muted">
            API Key {hasKey && <span className="text-xs text-fall">(已配置 {masked})</span>}
          </span>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 outline-none focus:border-accent"
            placeholder={hasKey ? "留空则保持原 Key" : "sk-..."}
          />
        </label>
        <label className="block text-sm">
          <span className="text-muted">Model Name</span>
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 outline-none focus:border-accent"
            placeholder="deepseek-chat / gpt-4o-mini / ..."
          />
        </label>
        <label className="block text-sm">
          <span className="text-muted">Temperature ({temperature})</span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={temperature}
            onChange={(e) => setTemperature(Number(e.target.value))}
            className="mt-2 w-full accent-[var(--accent)]"
          />
        </label>
        <button
          onClick={save}
          className="rounded-xl bg-accent px-4 py-2 text-sm font-medium text-white"
        >
          保存配置
        </button>
      </section>

      <section className="card space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">消息采集渠道</h2>
          <div className="flex gap-2">
            <button
              disabled={collecting}
              onClick={() => runCollect("P0")}
              className="rounded-lg bg-black/[0.04] px-3 py-1.5 text-xs disabled:opacity-40"
            >
              运行 P0
            </button>
            <button
              disabled={collecting}
              onClick={() => runCollect("P0,P1")}
              className="rounded-lg bg-black/[0.04] px-3 py-1.5 text-xs disabled:opacity-40"
            >
              运行 P0+P1
            </button>
            <button
              disabled={collecting}
              onClick={() => runCollect("P0,P1,P2")}
              className="rounded-lg bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-40"
            >
              全量采集
            </button>
          </div>
        </div>
        <div className="space-y-2">
          {health.map((h) => (
            <div
              key={h.name}
              className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-3 py-2 text-sm"
            >
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  h.status === "ok"
                    ? "bg-fall"
                    : h.status === "degraded" || h.status === "error"
                      ? "bg-amber-400"
                      : "bg-slate-400"
                }`}
              />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-ink">{h.name}</div>
                <div className="text-[11px] text-muted">
                  {h.tier} · {h.status} · 最近 {h.items_fetched} 条 · {h.latency_ms}ms
                  {h.error_message ? ` · ${h.error_message.slice(0, 60)}` : ""}
                </div>
              </div>
              <button
                onClick={async () => {
                  await api.toggleCollector(h.name, !h.enabled);
                  await load();
                }}
                className={`rounded-lg px-2.5 py-1 text-xs ${
                  h.enabled ? "bg-fall/10 text-fall" : "bg-black/[0.04] text-muted"
                }`}
              >
                {h.enabled ? "已启用" : "已关闭"}
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
