"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertTriangle, ChevronDown, ChevronUp, Loader2 } from "lucide-react";
import {
  PredictionPipeline,
  applyStepUpdate,
  createInitialSteps,
  type PipelineStep,
} from "@/components/predict/PredictionPipeline";
import { api, cn, type ScoreResult } from "@/lib/api";

const GaugeChart = dynamic(
  () => import("@/components/charts/PredictionCharts").then((m) => m.GaugeChart),
  { ssr: false }
);
const RadarChart = dynamic(
  () => import("@/components/charts/PredictionCharts").then((m) => m.RadarChart),
  { ssr: false }
);
const WaterfallChart = dynamic(
  () => import("@/components/charts/PredictionCharts").then((m) => m.WaterfallChart),
  { ssr: false }
);

type AgentPayload = {
  headline?: string;
  analysis_detail?: string;
  bull_case?: string;
  bear_case?: string;
  key_evidence?: string[];
  key_points?: string[];
  risks?: string[];
  cross_validation?: string;
  quant_adoption?: string;
  confidence?: string;
  direction?: string;
};

export default function PredictPage() {
  const params = useParams();
  const code = String(params.code || "");
  const [steps, setSteps] = useState<PipelineStep[]>(createInitialSteps);
  const [tokens, setTokens] = useState("");
  const [result, setResult] = useState<ScoreResult | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [showStream, setShowStream] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const userCancelledRef = useRef(false);
  const streamRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (streamRef.current) {
      streamRef.current.scrollTop = streamRef.current.scrollHeight;
    }
  }, [tokens]);

  const start = useCallback(async () => {
    if (!code) return;
    abortRef.current?.abort();
    userCancelledRef.current = false;
    const ac = new AbortController();
    abortRef.current = ac;

    setRunning(true);
    setError("");
    setTokens("");
    setResult(null);
    setSteps(createInitialSteps());
    setShowStream(false);

    try {
      const res = await fetch(api.predictUrl(code), { signal: ac.signal });
      if (!res.ok || !res.body) throw new Error(await res.text());
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";
        for (const part of parts) {
          const line = part.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          try {
            const payload = JSON.parse(line.slice(6));
            if (payload.type === "step") {
              setSteps((prev) =>
                applyStepUpdate(prev, {
                  id: payload.id,
                  status: payload.status,
                  message: payload.message,
                  detail: payload.detail,
                })
              );
            }
            if (payload.type === "token") {
              setShowStream(true);
              setTokens((t) => t + payload.content);
            }
            if (payload.type === "result") setResult(payload.data);
            if (payload.type === "error") setError(payload.message);
          } catch {
            /* ignore */
          }
        }
      }
    } catch (e) {
      if ((e as Error).name === "AbortError") {
        if (userCancelledRef.current) {
          setError("已取消预测");
        }
      } else {
        setError(e instanceof Error ? e.message : "预测失败");
      }
    } finally {
      setRunning(false);
    }
  }, [code]);

  useEffect(() => {
    start();
    return () => {
      abortRef.current?.abort();
    };
  }, [start]);

  const agent = (result?.agent || {}) as AgentPayload;
  const headline = result?.headline || agent.headline || "";
  const detail = result?.analysis_detail || agent.analysis_detail || "";
  const bull = result?.bull_case || agent.bull_case || "";
  const bear = result?.bear_case || agent.bear_case || "";
  const evidence = result?.key_evidence?.length
    ? result.key_evidence
    : agent.key_evidence || [];
  const isUp = result?.prediction === "up";

  return (
    <div className="space-y-4 pb-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs text-muted">
            <Link href={`/sectors/${code}`} className="hover:text-accent">
              返回板块
            </Link>
          </div>
          <div className="font-data text-[10px] tracking-[0.2em] text-accent">PREDICTION · SIGNAL</div>
          <h1 className="mt-1 text-2xl font-semibold tracking-wide text-ink">
            {result?.sector_name || code} · 明日涨跌预测
          </h1>
        </div>
        <div className="flex gap-2">
          {running && (
            <button
              onClick={() => {
                userCancelledRef.current = true;
                abortRef.current?.abort();
              }}
              className="rounded-xl border border-line bg-surface px-3 py-2 text-sm text-muted"
            >
              取消
            </button>
          )}
          <button
            onClick={start}
            disabled={running}
            className="rounded-xl border border-line bg-surface px-3 py-2 text-sm disabled:opacity-40"
          >
            重新预测
          </button>
        </div>
      </div>

      <PredictionPipeline steps={steps} running={running} />

      {error && (
        <div className="rounded-xl border border-rise/30 bg-rise/5 px-4 py-3 text-sm text-rise">
          {error}
          {(error.includes("Key") || error.includes("API")) && (
            <div className="mt-2 text-xs">
              请检查{" "}
              <Link href="/settings" className="underline">
                设置页
              </Link>
              中的 API Key 与模型名称
            </div>
          )}
        </div>
      )}

      {result && (
        <section
          className={cn(
            "card overflow-hidden border-2 p-5 animate-fade-up",
            isUp ? "border-rise/40 bg-rise/[0.04]" : "border-fall/40 bg-fall/[0.04]"
          )}
        >
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <div className={cn("text-sm font-medium", isUp ? "text-rise" : "text-fall")}>
                结论 · {isUp ? "看涨" : "看跌"} · 置信度 {result.confidence}
                {result.data_quality === "weak" && (
                  <span className="ml-2 text-amber-400">（相关消息偏少）</span>
                )}
              </div>
              <div className={cn("font-data mt-1 text-5xl font-bold tracking-tight", isUp ? "text-rise" : "text-fall")}>
                {(result.probability_up * 100).toFixed(1)}%
                <span className="ml-2 text-base font-normal tracking-normal text-muted">看涨概率</span>
              </div>
              {headline && <p className="mt-2 max-w-3xl text-base text-ink">{headline}</p>}
              <p className="font-data mt-2 text-xs text-muted">
                公式 {(result.probability_formula != null ? result.probability_formula * 100 : result.probability_up * 100).toFixed(1)}%
                {result.probability_agent != null &&
                  ` · Agent ${(result.probability_agent * 100).toFixed(1)}% · BLEND`}
              </p>
            </div>
            <div className="w-44 shrink-0">
              <GaugeChart probabilityUp={result.probability_up} prediction={result.prediction} />
            </div>
          </div>
        </section>
      )}

      {!result && running && (
        <section className="card flex items-center justify-center gap-2 p-6 text-sm text-muted">
          <Loader2 size={16} className="animate-spin text-accent" />
          正在执行预测流程，请稍候…
        </section>
      )}

      {(detail || bull || bear) && (
        <section className="card p-5">
          <h2 className="text-sm font-semibold text-ink">详解</h2>
          {detail && <div className="prose-analysis mt-3">{detail}</div>}
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {bull && (
              <div className="rounded-xl border border-rise/20 bg-rise/[0.03] p-3 text-sm">
                <div className="mb-1 text-xs font-medium text-rise">看涨逻辑</div>
                <p className="text-ink">{bull}</p>
              </div>
            )}
            {bear && (
              <div className="rounded-xl border border-fall/20 bg-fall/[0.03] p-3 text-sm">
                <div className="mb-1 text-xs font-medium text-fall">看跌逻辑</div>
                <p className="text-ink">{bear}</p>
              </div>
            )}
          </div>
          {agent.quant_adoption && (
            <p className="mt-3 text-xs text-muted">量化采纳说明：{agent.quant_adoption}</p>
          )}
          {agent.cross_validation && (
            <p className="mt-1 text-xs text-muted">交叉验证：{agent.cross_validation}</p>
          )}
        </section>
      )}

      {(evidence.length || agent.key_points?.length || agent.risks?.length) && (
        <section className="grid gap-4 md:grid-cols-3">
          <div className="card p-4">
            <h3 className="text-sm font-medium text-ink">关键证据</h3>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted">
              {evidence.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
              {!evidence.length &&
                (agent.key_points || []).map((p, i) => <li key={i}>{p}</li>)}
            </ul>
          </div>
          <div className="card p-4 md:col-span-1">
            <h3 className="text-sm font-medium text-ink">要点</h3>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted">
              {(agent.key_points || []).map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </div>
          <div className="card p-4">
            <h3 className="flex items-center gap-1.5 text-sm font-medium text-amber-400">
              <AlertTriangle size={14} /> 风险
            </h3>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted">
              {(agent.risks || []).map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {result?.breakdown && (
        <section className="grid gap-4 lg:grid-cols-2">
          <div className="card p-3">
            <h2 className="mb-1 px-1 text-sm font-medium text-ink">维度雷达</h2>
            <RadarChart breakdown={result.breakdown} />
          </div>
          <div className="card p-3">
            <h2 className="mb-1 px-1 text-sm font-medium text-ink">贡献瀑布</h2>
            <WaterfallChart breakdown={result.breakdown} />
          </div>
        </section>
      )}

      {result?.breakdown && (
        <section className="card p-4">
          <h2 className="mb-3 text-sm font-medium text-ink">维度明细</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {Object.entries(result.breakdown).map(([k, v]) => (
              <div key={k} className="rounded-xl border border-line bg-white/[0.03] p-3 text-sm">
                <div className="flex justify-between font-data text-xs text-muted">
                  <span>{k}</span>
                  <span>w={(v.weight ?? 0).toFixed(2)}</span>
                </div>
                <div
                  className={`font-data mt-1 text-lg font-semibold ${
                    (v.score ?? 0) >= 0 ? "text-rise" : "text-fall"
                  }`}
                >
                  {(v.score ?? 0).toFixed(3)}
                </div>
                <div className="mt-1 text-xs text-muted">{v.detail}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="card overflow-hidden">
        <button
          onClick={() => setShowStream((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-3 text-sm text-ink hover:bg-white/[0.03]"
        >
          <span className="font-data text-xs tracking-wider text-muted">查看分析过程（原始输出）</span>
          {showStream ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        {showStream && (
          <div
            ref={streamRef}
            className="terminal-panel scrollbar-thin max-h-64 overflow-y-auto border-t border-line p-3 text-xs leading-relaxed whitespace-pre-wrap"
          >
            {tokens || "> awaiting tokens…"}
          </div>
        )}
      </section>

      <p className="text-center text-xs text-amber-200/80">
        {result?.disclaimer ||
          "本系统基于公开数据和 AI 分析生成预测，不代表真实市场走势。股市有风险，投资需谨慎。"}
      </p>
    </div>
  );
}
