"use client";

import { createContext, useCallback, useContext, useState } from "react";

type ToastItem = { id: number; message: string; type?: "ok" | "err" };

const ToastCtx = createContext<{ push: (message: string, type?: "ok" | "err") => void } | null>(
  null
);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((message: string, type: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, message, type }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), 3200);
  }, []);

  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-80 flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            className={`rounded-xl border px-3 py-2 text-sm shadow-lg ${
              t.type === "err"
                ? "border-rise/30 bg-surface text-rise"
                : "border-line bg-surface text-ink"
            }`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastCtx);
  if (!ctx) {
    return { push: (_message?: string, _type?: "ok" | "err") => undefined };
  }
  return ctx;
}
