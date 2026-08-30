const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000/api";

function friendlyFetchError(e: unknown): Error {
  const msg = e instanceof Error ? e.message : String(e);
  if (msg === "Failed to fetch" || msg.includes("NetworkError") || msg.includes("fetch")) {
    return new Error(
      `无法连接后端（${API_BASE}）。请确认已启动 uvicorn :8000，且浏览器能访问该地址。`
    );
  }
  return e instanceof Error ? e : new Error(msg);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
      cache: "no-store",
    });
  } catch (e) {
    throw friendlyFetchError(e);
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || res.statusText);
  }
  return res.json() as Promise<T>;
}

export type Sector = {
  code: string;
  name: string;
  board_type: string;
  change_pct: number | null;
  price: number | null;
  amount: number | null;
  turnover: number | null;
  leading_stock: string | null;
  updated_at?: string | null;
  data_source?: "live" | "cache" | "seed";
  matched_message_count?: number;
  collector_summary?: { ok: number; bad: number; total: number };
  recent_predictions?: Array<{
    id: number;
    prediction: string | null;
    probability_up: number | null;
    confidence: string | null;
    created_at: string | null;
    agent_summary: string | null;
  }>;
};

export type HistoryBar = {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  amount: number | null;
  change_pct: number | null;
};

export type HistoryResponse = {
  items: HistoryBar[];
  data_source: string;
  is_synthetic_history: boolean;
};

export type MessageItem = {
  id: number;
  title: string;
  content: string | null;
  source: string;
  source_tier: string;
  url: string | null;
  published_at: string | null;
  message_type: string;
  sector_codes: string[];
  relevance_score: number;
  sentiment_score: number;
  impact_level: string;
  reliability_weight: number;
  related_stocks: string[];
  matched?: boolean;
};

export type ScoreResult = {
  sector_code: string;
  sector_name: string;
  prediction: "up" | "down";
  probability_up: number;
  probability_down: number;
  probability_formula?: number;
  probability_agent?: number | null;
  confidence: string;
  final_score: number;
  breakdown: Record<
    string,
    { score: number; weight?: number; detail?: string; count?: number }
  >;
  agent?: Record<string, unknown>;
  headline?: string;
  analysis_detail?: string;
  bull_case?: string;
  bear_case?: string;
  key_evidence?: string[];
  disclaimer?: string;
  generated_at?: string;
  data_source?: string;
  is_synthetic_history?: boolean;
  data_quality?: string;
};

export type CollectorHealth = {
  name: string;
  tier: string;
  interval_minutes: number | null;
  status: string;
  enabled: boolean;
  items_fetched: number;
  latency_ms: number;
  consecutive_failures: number;
  last_run_at: string | null;
  error_message: string | null;
};

export const api = {
  health: () => request<{ status: string; sectors_refreshing?: boolean }>("/health"),
  marketOverview: () =>
    request<{
      indices: Record<string, { price: number | null; change_pct: number | null }>;
      data_source: string;
    }>("/market/overview"),
  sectors: async (params?: {
    board_type?: string;
    keyword?: string;
    refresh?: boolean;
    limit?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.board_type) q.set("board_type", params.board_type);
    if (params?.keyword) q.set("keyword", params.keyword);
    if (params?.refresh) q.set("refresh", "true");
    if (params?.limit) q.set("limit", String(params.limit));
    const res = await request<{ items: Sector[]; refreshing?: boolean }>(`/sectors?${q}`);
    // backward compat if array returned
    if (Array.isArray(res as unknown)) {
      return { items: res as unknown as Sector[], refreshing: false };
    }
    return res;
  },
  sector: (code: string) => request<Sector>(`/sectors/${code}`),
  history: (code: string, days = 120, refresh = false) =>
    request<HistoryResponse>(
      `/sectors/${code}/history?days=${days}${refresh ? "&refresh=true" : ""}`
    ),
  constituents: (code: string) =>
    request<{
      items: { code: string; name: string; change_pct: number | null; price: number | null }[];
      data_source: string;
    }>(`/sectors/${code}/constituents`),
  messages: (code: string, message_type?: string) => {
    const q = new URLSearchParams();
    if (message_type) q.set("message_type", message_type);
    return request<{ items: MessageItem[]; matched_count: number; context_count: number }>(
      `/sectors/${code}/messages?${q}`
    );
  },
  score: (code: string) => request<ScoreResult>(`/sectors/${code}/score`),
  predictions: (code: string) =>
    request<
      Array<{
        id: number;
        prediction: string | null;
        probability_up: number | null;
        confidence: string | null;
        created_at: string | null;
        agent_summary: string | null;
      }>
    >(`/sectors/${code}/predictions`),
  getSettings: () =>
    request<{
      api_protocol?: string;
      provider_id?: string;
      api_base_url: string;
      model_name: string;
      temperature: number;
      has_api_key: boolean;
      api_key_masked: string;
      presets?: Array<{
        id: string;
        label: string;
        protocol?: string;
        api_base_url: string;
        model_name: string;
      }>;
    }>("/settings/llm"),
  saveSettings: (body: {
    api_protocol?: string;
    provider_id?: string;
    api_base_url?: string;
    api_key?: string;
    model_name?: string;
    temperature?: number;
  }) =>
    request<{ ok: boolean }>("/settings/llm", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  testLlm: () =>
    request<{
      ok: boolean;
      api_protocol?: string;
      api_base_url?: string;
      model_name?: string;
      reply?: string;
      error?: string;
      hint?: string;
    }>("/settings/llm/test", { method: "POST" }),
  collectorsHealth: () => request<CollectorHealth[]>("/collectors/health"),
  runCollectors: (tiers = "P0") =>
    request<{
      results: unknown[];
      summary: { ok: number; total: number; inserted: number; rematched: number };
    }>(`/collectors/run?tiers=${encodeURIComponent(tiers)}`, {
      method: "POST",
    }),
  toggleCollector: (name: string, enabled: boolean) =>
    request(`/collectors/${encodeURIComponent(name)}/toggle`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  riskAck: () => request<{ acknowledged: boolean }>("/risk/ack"),
  postRiskAck: () =>
    request("/risk/ack", {
      method: "POST",
      body: JSON.stringify({ acknowledged: true }),
    }),
  predictUrl: (code: string) => `${API_BASE}/predict/${code}`,
};

export function cn(...xs: Array<string | false | null | undefined>) {
  return xs.filter(Boolean).join(" ");
}

export function fmtPct(v: number | null | undefined) {
  if (v === null || v === undefined || Number.isNaN(v)) return "--";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(2)}%`;
}

export function changeColor(v: number | null | undefined) {
  if (v === null || v === undefined || v === 0) return "text-muted";
  return v > 0 ? "text-rise" : "text-fall";
}
