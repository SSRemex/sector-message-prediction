"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, LayoutDashboard, Settings2, Layers3 } from "lucide-react";
import { cn } from "@/lib/api";

const links = [
  { href: "/", label: "总览", icon: LayoutDashboard },
  { href: "/sectors", label: "板块", icon: Layers3 },
  { href: "/settings", label: "设置", icon: Settings2 },
];

export function NavBar() {
  const pathname = usePathname();
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface/90 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-[1400px] items-center justify-between px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-wide text-ink">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent/10 text-accent">
            <Activity size={18} />
          </span>
          <span>
            消息面 <span className="text-xs font-normal text-muted">A股板块预测</span>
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
                  "flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition",
                  active
                    ? "bg-accent/10 text-accent"
                    : "text-muted hover:bg-black/[0.03] hover:text-ink"
                )}
              >
                <Icon size={15} />
                {label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
