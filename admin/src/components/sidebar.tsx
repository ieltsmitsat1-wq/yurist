"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { removeToken } from "@/lib/api";
import ThemeToggle from "./theme-toggle";

const NAV_GROUPS = [
  {
    title: "Har kungi ish",
    items: [
      { href: "/", label: "Dashboard", icon: "📊" },
      { href: "/lawyer-requests", label: "Murojaatlar", icon: "👤" },
      { href: "/chats", label: "Xabarlar", icon: "✉️" },
      { href: "/inquiries", label: "Tasdiqlash navbati", icon: "⚖️" },
      { href: "/transactions", label: "To'lovlar", icon: "💰" },
    ],
  },
  {
    title: "Bot tarkibi",
    items: [
      { href: "/services", label: "Xizmatlar", icon: "📋" },
      { href: "/templates", label: "Ariza namunalari", icon: "📄" },
      { href: "/codes", label: "Kodekslar", icon: "📚" },
      { href: "/helplines", label: "Ishonch telefonlari", icon: "📞" },
      { href: "/daily-questions", label: "Kunlik savollar", icon: "🎯" },
      { href: "/quiz", label: "Huquqiy testlar", icon: "🎓" },
      { href: "/channels", label: "Majburiy obuna", icon: "📢" },
      { href: "/referrals", label: "Referral", icon: "🔗" },
    ],
  },
];

const SETTINGS_ITEM = { href: "/settings", label: "Sozlamalar", icon: "⚙️" };

export default function Sidebar({ onClose }: { onClose?: () => void }) {
  const pathname = usePathname();
  const router = useRouter();

  const handleLogout = () => {
    removeToken();
    if (onClose) onClose();
    router.replace("/login");
  };

  const renderLink = (item: { href: string; label: string; icon: string }) => {
    const isActive = pathname === item.href;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={onClose}
        aria-current={isActive ? "page" : undefined}
        className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${
          isActive
            ? "bg-indigo-50 text-indigo-700"
            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
        }`}
      >
        <span className="w-5 text-center text-base" aria-hidden="true">{item.icon}</span>
        <span className="truncate">{item.label}</span>
      </Link>
    );
  };

  return (
    <aside className="w-full bg-white border-r border-slate-200 flex flex-col shrink-0 h-full overflow-hidden">
      <div className="h-16 shrink-0 flex items-center justify-between px-5 border-b border-slate-200">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 bg-indigo-600 rounded-lg flex items-center justify-center">
            <span className="text-white text-sm font-bold">⚖️</span>
          </div>
          <span className="text-lg font-bold text-slate-900">Yurist</span>
        </div>
        {onClose && (
          <button onClick={onClose} aria-label="Menyuni yopish" className="lg:hidden p-1 text-slate-400 hover:text-slate-600">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        )}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="space-y-0.5">
            <div className="px-3 pb-1 text-xs font-semibold text-slate-500">{group.title}</div>
            {group.items.map(renderLink)}
          </div>
        ))}
      </nav>

      <div className="shrink-0 space-y-0.5 border-t border-slate-200 p-3">
        <ThemeToggle />
        {renderLink(SETTINGS_ITEM)}
        <button
          onClick={handleLogout}
          className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium text-red-600 hover:bg-red-50 hover:text-red-700 text-left cursor-pointer"
        >
          <span className="w-5 text-center text-base" aria-hidden="true">🚪</span>
          Chiqish
        </button>
      </div>
    </aside>
  );
}
