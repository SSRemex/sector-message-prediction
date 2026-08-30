"use client";

import { useEffect, useMemo, useState } from "react";
import { api, type CollectorHealth } from "@/lib/api";
import { useToast } from "@/components/Toast";

type Preset = {
  id: string;
  label: string;
  protocol: "openai" | "anthropic" | string;
  api_base_url: string;
  model_name: string;
};

const FALLBACK_PRESETS: Preset[] = [
  {
    id: "siliconflow",
    label: "硅基流动",
    protocol: "openai",
    api_base_url: "https://api.siliconflow.cn/v1",
    model_name: "deepseek-ai/DeepSeek-V3",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    protocol: "openai",
    api_base_url: "https://api.deepseek.com/v1",
    model_name: "deepseek-chat",
  },
  {
    id: "openai",
    label: "OpenAI",
    protocol: "openai",
    api_base_url: "https://api.openai.com/v1",
    model_name: "gpt-4o-mini",
  },
  {
    id: "anthropic",
    label: "Anthropic Claude",
    protocol: "anthropic",
    api_base_url: "https://api.anthropic.com",
    model_name: "claude-sonnet-4-20250514",
  },
  {
    id: "custom_openai",
    label: "自定义 · OpenAI 协议",
    protocol: "openai",
    api_base_url: "",
    model_name: "",
  },
  {
    id: "custom_anthropic",
    label: "自定义 · Anthropic 协议",
    protocol: "anthropic",
    api_base_url: "",
    model_name: "",
  },
];

export default function SettingsPage() {
  const { push } = useToast();
  const [providerId, setProviderId] = useState("siliconflow");
  const [protocol, setProtocol] = useState<"openai" | "anthropic">("openai");
  const [apiBase, setApiBase] = useState("https://api.siliconflow.cn/v1");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("deepseek-ai/DeepSeek-V3");
  const [temperature, setTemperature] = useState(0.3);
  const [hasKey, setHasKey] = useState(false);
  const [masked, setMasked] = useState("");
  const [presets, setPresets] = useState<Preset[]>(FALLBACK_PRESETS);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [health, setHealth] = useState<CollectorHealth[]>([]);
  const [collecting, setCollecting] = useState(false);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);

  const currentPreset = useMemo(
    () => presets.find((p) => p.id === providerId),
    [presets, providerId]
  );
  const needsCustomBase =
    providerId.startsWith("custom_") || showAdvanced || !(currentPreset?.api_base_url);

  const load = async () => {
    try {
      const s = await api.getSettings();
      if (s.presets?.length) setPresets(s.presets as Preset[]);
      setProviderId(s.provider_id || "siliconflow");
      setProtocol((s.api_protocol as "openai" | "anthropic") || "openai");
      setApiBase(s.api_base_url || "");
      setModel(s.model_name || "");
      setTemperature(s.temperature ?? 0.3);
      setHasKey(s.has_api_key);
      setMasked(s.api_key_masked || "");
      if (s.provider_id?.startsWith("custom_")) setShowAdvanced(true);
      const h = await api.collectorsHealth();
      setHealth(h);
    } catch (e) {
      push(e instanceof Error ? e.message : "加载设置失败", "err");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const selectProvider = (id: string) => {
    const p = presets.find((x) => x.id === id);
    if (!p) return;
    setProviderId(p.id);
    setProtocol((p.protocol as "openai" | "anthropic") || "openai");
    if (p.api_base_url) setApiBase(p.api_base_url);
    if (p.model_name) setModel(p.model_name);
    if (p.id.startsWith("custom_")) setShowAdvanced(true);
  };

  const payload = () => ({
    provider_id: providerId,
    api_protocol: protocol,
    api_base_url: apiBase,
    model_name: model,
    temperature,
    ...(apiKey ? { api_key: apiKey } : {}),
  });

  const save = async () => {
    setSaving(true);
    try {
      await api.saveSettings(payload());
      setApiKey("");
      push("配置已保存");
      await load();
    } catch (e) {
      push(e instanceof Error ? e.message : "保存失败", "err");
    } finally {
      setSaving(false);
    }
  };

  const test = async () => {
    setTesting(true);
    try {
      await api.saveSettings(payload());
      if (apiKey) setApiKey("");
      const r = await api.testLlm();
      if (r.ok) {
        push(`连接成功（${r.api_protocol || protocol}）：${r.model_name}${r.reply ? ` · ${r.reply}` : ""}`);
      } else {
        push([r.error, r.hint].filter(Boolean).join(" — ") || "连接失败", "err");
      }
      await load();
    } catch (e) {
      push(e instanceof Error ? e.message : "测试失败", "err");
    } finally {
      setTesting(false);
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
          选服务商后只需填 API Key 与模型名；支持 OpenAI / Anthropic 两种调用协议
        </p>
      </div>

      <section className="card space-y-4 p-5">
        <h2 className="text-sm font-medium text-ink">大模型配置</h2>

        <label className="block text-sm">
          <span className="text-muted">服务商</span>
          <select
            value={providerId}
            onChange={(e) => selectProvider(e.target.value)}
            className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 outline-none focus:border-accent"
          >
            {presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}（{p.protocol === "anthropic" ? "Anthropic" : "OpenAI"}）
              </option>
            ))}
          </select>
        </label>

        <div className="font-data rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[11px] text-muted">
          协议：{protocol === "anthropic" ? "Anthropic Messages" : "OpenAI Chat Completions"}
          {currentPreset?.api_base_url ? ` · ${currentPreset.api_base_url}` : " · 请在下方填写 Base URL"}
        </div>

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
          <span className="text-muted">模型名称</span>
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 outline-none focus:border-accent"
            placeholder={
              protocol === "anthropic"
                ? "claude-sonnet-4-20250514"
                : "deepseek-ai/DeepSeek-V3"
            }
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
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="text-xs text-accent hover:underline"
        >
          {showAdvanced ? "收起高级选项" : "高级：自定义 Base URL / 协议"}
        </button>

        {needsCustomBase && (
          <div className="space-y-3 rounded-xl border border-line bg-white/[0.02] p-3">
            <label className="block text-sm">
              <span className="text-muted">调用协议</span>
              <div className="mt-2 flex gap-2">
                {(["openai", "anthropic"] as const).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setProtocol(p)}
                    className={`rounded-lg px-3 py-1.5 text-xs ${
                      protocol === p
                        ? "bg-accent text-white"
                        : "border border-line text-muted hover:bg-white/[0.04]"
                    }`}
                  >
                    {p === "openai" ? "OpenAI" : "Anthropic"}
                  </button>
                ))}
              </div>
            </label>
            <label className="block text-sm">
              <span className="text-muted">API Base URL</span>
              <input
                value={apiBase}
                onChange={(e) => setApiBase(e.target.value)}
                className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 font-data text-xs outline-none focus:border-accent"
                placeholder={
                  protocol === "anthropic"
                    ? "https://api.anthropic.com"
                    : "https://api.siliconflow.cn/v1"
                }
              />
            </label>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            onClick={save}
            disabled={saving}
            className="btn-primary rounded-xl px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
          >
            {saving ? "保存中…" : "保存配置"}
          </button>
          <button
            onClick={test}
            disabled={testing}
            className="rounded-xl border border-line px-4 py-2 text-sm text-ink hover:bg-white/[0.04] disabled:opacity-40"
          >
            {testing ? "测试中…" : "测试连接"}
          </button>
        </div>
      </section>

      <section className="card space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">消息采集渠道</h2>
          <div className="flex gap-2">
            <button
              disabled={collecting}
              onClick={() => runCollect("P0")}
              className="rounded-lg border border-line bg-white/[0.04] px-3 py-1.5 text-xs disabled:opacity-40"
            >
              运行 P0
            </button>
            <button
              disabled={collecting}
              onClick={() => runCollect("P0,P1")}
              className="rounded-lg border border-line bg-white/[0.04] px-3 py-1.5 text-xs disabled:opacity-40"
            >
              运行 P0+P1
            </button>
            <button
              disabled={collecting}
              onClick={() => runCollect("P0,P1,P2")}
              className="btn-primary rounded-lg px-3 py-1.5 text-xs text-white disabled:opacity-40"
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
                  h.enabled ? "bg-fall/10 text-fall" : "bg-white/[0.04] text-muted"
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
