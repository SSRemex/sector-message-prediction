"use client";

import { CheckCircle2, Circle, Loader2, AlertCircle } from "lucide-react";
import { cn } from "@/lib/api";

export type PipelineStepStatus = "pending" | "running" | "done" | "error";

export type PipelineStep = {
  id: string;
  label: string;
  status: PipelineStepStatus;
  detail?: string;
};

const DEFAULT_STEPS: Omit<PipelineStep, "status" | "detail">[] = [
  { id: "collect", label: "P0 消息采集" },
  { id: "search", label: "联网搜索新闻" },
  { id: "aggregate", label: "汇总消息与信号" },
  { id: "score", label: "八维量化评分" },
  { id: "llm", label: "大模型深度分析" },
];

type Props = {
  steps: PipelineStep[];
  running?: boolean;
};

function StepIcon({ status }: { status: PipelineStepStatus }) {
  if (status === "running") {
    return <Loader2 size={18} className="animate-spin text-accent" />;
  }
  if (status === "done") {
    return <CheckCircle2 size={18} className="text-emerald-400" />;
  }
  if (status === "error") {
    return <AlertCircle size={18} className="text-amber-400" />;
  }
  return <Circle size={18} className="text-muted/50" />;
}

export function createInitialSteps(): PipelineStep[] {
  return DEFAULT_STEPS.map((s) => ({ ...s, status: "pending" as const }));
}

export function PredictionPipeline({ steps, running }: Props) {
  return (
    <section className="card p-5">
      <h2 className="text-sm font-semibold text-ink">预测流程</h2>
      <p className="mt-1 text-xs text-muted">
        自动采集消息 → 联网搜索 → 量化评分 → AI 分析
      </p>
      <ol className="mt-4 space-y-0">
        {steps.map((step, idx) => {
          const isLast = idx === steps.length - 1;
          return (
            <li key={step.id} className="flex gap-3">
              <div className="flex flex-col items-center">
                <StepIcon status={step.status} />
                {!isLast && (
                  <div
                    className={cn(
                      "my-1 w-px flex-1 min-h-[28px]",
                      step.status === "done" ? "bg-emerald-500/40" : "bg-line"
                    )}
                  />
                )}
              </div>
              <div className={cn("pb-4 flex-1", isLast && "pb-0")}>
                <div
                  className={cn(
                    "text-sm font-medium",
                    step.status === "running" && "text-accent",
                    step.status === "done" && "text-ink",
                    step.status === "error" && "text-amber-300",
                    step.status === "pending" && "text-muted"
                  )}
                >
                  {step.label}
                  {step.status === "running" && running && (
                    <span className="ml-2 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                  )}
                </div>
                {step.detail && (
                  <p className="mt-0.5 text-xs text-muted">{step.detail}</p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function applyStepUpdate(
  steps: PipelineStep[],
  update: { id: string; status: PipelineStepStatus; message?: string; detail?: string | null }
): PipelineStep[] {
  return steps.map((s) => {
    if (s.id !== update.id) return s;
    return {
      ...s,
      status: update.status,
      label: update.message || s.label,
      detail: update.detail ?? s.detail,
    };
  });
}
