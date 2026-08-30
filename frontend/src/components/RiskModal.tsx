"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

type Step = "risk" | "llm" | null;

export function RiskModal() {
  const router = useRouter();
  const [step, setStep] = useState<Step>(null);
  const [checked, setChecked] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const risk = await api.riskAck();
        const settings = await api.getSettings().catch(() => ({ has_api_key: false }));
        if (!risk.acknowledged) {
          setStep("risk");
        } else if (!settings.has_api_key) {
          setStep("llm");
        }
      } catch {
        setStep("risk");
      }
    })();
  }, []);

  if (!step) return null;

  if (step === "llm") {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-sm">
        <div className="card max-w-lg p-6">
          <h2 className="text-xl font-semibold text-ink">请先配置大模型</h2>
          <p className="mt-3 text-sm leading-relaxed text-muted">
            板块涨跌预测依赖大模型。请选择服务商（OpenAI 或 Anthropic 协议），填写 API Key 与模型名称后再开始预测。
          </p>
          <div className="mt-5 flex gap-2">
            <button
              onClick={() => {
                setStep(null);
                router.push("/settings");
              }}
              className="flex-1 rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-white"
            >
              去设置
            </button>
            <button
              onClick={() => setStep(null)}
              className="rounded-xl border border-line px-4 py-2.5 text-sm text-muted hover:bg-white/[0.04]"
            >
              稍后再说
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-sm">
      <div className="card max-w-lg p-6">
        <h2 className="text-xl font-semibold text-ink">风险提示确认书</h2>
        <p className="mt-3 text-sm leading-relaxed text-muted">
          本系统基于公开市场数据与人工智能模型生成板块涨跌分析，结果仅供研究参考，
          <strong className="text-rise"> 不构成任何投资建议或收益承诺</strong>。
          股市有风险，投资需谨慎。请勿将预测结果作为唯一决策依据。使用本系统即表示您理解并自行承担投资风险。
        </p>
        <label className="mt-4 flex items-start gap-2 text-sm text-muted">
          <input
            type="checkbox"
            className="mt-1"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
          />
          我已阅读并理解上述风险提示
        </label>
        <button
          disabled={!checked || saving}
          onClick={async () => {
            setSaving(true);
            try {
              await api.postRiskAck();
              const settings = await api.getSettings().catch(() => ({ has_api_key: false }));
              setStep(settings.has_api_key ? null : "llm");
            } finally {
              setSaving(false);
            }
          }}
          className="mt-5 w-full rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
        >
          {saving ? "提交中…" : "确认并继续"}
        </button>
      </div>
    </div>
  );
}
