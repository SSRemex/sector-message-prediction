"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Layers3, Settings2 } from "lucide-react";
import { cn } from "@/lib/api";

const links = [
  { href: "/", label: "板块", icon: Layers3 },
  { href: "/settings", label: "设置", icon: Settings2 },
];

export function NavBar() {
  const pathname = usePathname();
  return (
    <header className="nav-shell sticky top-0 z-40">
      <div className="mx-auto flex h-14 max-w-[1400px] items-center justify-between px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-[0.08em] text-ink">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-accent/30 bg-accent/15 text-accent shadow-[0_0_16px_rgba(29,78,216,0.35)]">
            <Activity size={18} />
          </span>
          <span>
            消息面{" "}
            <span className="font-data text-[10px] font-normal tracking-normal text-muted">
              SECTOR · SIGNAL
            </span>
          </span>
        </Link>
        <nav className="flex items-center gap-1">
          {links.map(({ href, label, icon: Icon }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={cn(
                  "relative flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition",
                  active
                    ? "bg-accent/15 text-accent"
                    : "text-muted hover:bg-white/[0.04] hover:text-ink"
                )}
              >
                <Icon size={15} />
                {label}
                {active && (
                  <span className="absolute inset-x-3 -bottom-0.5 h-px bg-accent shadow-[0_0_8px_var(--accent-glow)]" />
                )}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
