"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { removeToken } from "@/lib/api";
import ThemeToggle from "./theme-toggle";
import {
  BookOpen, CalendarDays, ClipboardCheck, CreditCard, FileText, GraduationCap, House, Inbox, LogOut,
  Megaphone, MessageCircle, Phone, Scale, Settings, Tags, UserPlus, X, type LucideIcon,
} from "lucide-react";

const NAV_GROUPS = [
  {
    title: "Har kungi ish",
    items: [
      { href: "/", label: "Bosh sahifa", icon: House },
      { href: "/lawyer-requests", label: "Murojaatlar", icon: Inbox },
      { href: "/chats", label: "Xabarlar", icon: MessageCircle },
      { href: "/inquiries", label: "Tasdiqlash navbati", icon: ClipboardCheck },
      { href: "/transactions", label: "To'lovlar", icon: CreditCard },
    ],
  },
  {
    title: "Bot tarkibi",
    items: [
      { href: "/services", label: "Xizmatlar", icon: Tags },
      { href: "/templates", label: "Ariza namunalari", icon: FileText },
      { href: "/codes", label: "Kodekslar", icon: BookOpen },
      { href: "/helplines", label: "Ishonch telefonlari", icon: Phone },
      { href: "/daily-questions", label: "Kunlik savollar", icon: CalendarDays },
      { href: "/quiz", label: "Huquqiy testlar", icon: GraduationCap },
      { href: "/channels", label: "Majburiy obuna", icon: Megaphone },
      { href: "/referrals", label: "Referral", icon: UserPlus },
    ],
  },
];

const SETTINGS_ITEM = { href: "/settings", label: "Sozlamalar", icon: Settings };

export default function Sidebar({ onClose }: { onClose?: () => void }) {
  const pathname = usePathname();
  const router = useRouter();

  const handleLogout = () => {
    removeToken();
    if (onClose) onClose();
    router.replace("/login");
  };

  const renderLink = ({ icon: Icon, ...item }: { href: string; label: string; icon: LucideIcon }) => {
    const isActive = pathname === item.href;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={onClose}
        aria-current={isActive ? "page" : undefined}
        className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${
          isActive
            ? "bg-(--side-active-bg) text-(--side-active-fg)"
            : "text-(--side-fg) hover:bg-(--side-active-bg)"
        }`}
      >
        <Icon className="h-[18px] w-[18px] shrink-0 opacity-80" strokeWidth={1.75} aria-hidden="true" />
        <span className="truncate">{item.label}</span>
      </Link>
    );
  };

  return (
    <aside className="w-full bg-(--side-bg) border-r border-(--side-line) flex flex-col shrink-0 h-full overflow-hidden">
      <div className="h-16 shrink-0 flex items-center justify-between px-6">
        <div className="flex items-center gap-2.5">
          <Scale className="h-6 w-6 text-(--side-active-fg)" strokeWidth={1.75} aria-hidden="true" />
          <span className="text-lg font-semibold text-(--side-active-fg)">Yurist</span>
        </div>
        {onClose && (
          <button onClick={onClose} aria-label="Menyuni yopish" className="lg:hidden p-1 text-(--side-fg)">
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="space-y-0.5">
            <div className="px-3 pb-1 text-xs font-medium text-(--side-muted)">{group.title}</div>
            {group.items.map(renderLink)}
          </div>
        ))}
      </nav>

      <div className="shrink-0 space-y-0.5 border-t border-(--side-line) p-3">
        <ThemeToggle />
        {renderLink(SETTINGS_ITEM)}
        <button
          onClick={handleLogout}
          className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium text-(--side-fg) hover:bg-(--side-active-bg) text-left cursor-pointer"
        >
          <LogOut className="h-[18px] w-[18px] shrink-0 opacity-80" strokeWidth={1.75} aria-hidden="true" />
          Chiqish
        </button>
      </div>
    </aside>
  );
}
