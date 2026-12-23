import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCurrency(amount: number | string): string {
  if (typeof amount === "string") {
    const trimmed = amount.trim();
    if (!trimmed) return "—";
    const num = Number(trimmed.replace(/\s+/g, "").replace(",", "."));
    if (isNaN(num)) {
      return trimmed;
    }
    return new Intl.NumberFormat("uz-UZ", {
      style: "decimal",
      maximumFractionDigits: 0,
    }).format(num) + " so'm";
  }
  return new Intl.NumberFormat("uz-UZ", {
    style: "decimal",
    maximumFractionDigits: 0,
  }).format(amount) + " so'm";
}

const UZ_MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"];
const UZ_WEEKDAYS = ["Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"];

/**
 * Parse a server timestamp. The backend stores UTC; SQLite returns it without an offset,
 * which `new Date()` would wrongly read as browser-local time, so treat offset-less values as UTC.
 */
export function parseServerDate(iso: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  const isDateTime = iso.includes("T") || / \d{2}:/.test(iso);
  return new Date(isDateTime && !hasZone ? `${iso.replace(" ", "T")}Z` : iso);
}

/** "6-dekabr 2026, 14:05" — browsers render uz-UZ poorly, so format by hand. */
export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const d = parseServerDate(iso);
  if (isNaN(d.getTime())) return "—";
  const pad = (n: number) => String(n).padStart(2, "0");
  const year = d.getFullYear() === new Date().getFullYear() ? "" : ` ${d.getFullYear()}`;
  return `${d.getDate()}-${UZ_MONTHS[d.getMonth()]}${year}, ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "14:05" for today, "06.12 14:05" for any other day. */
export function formatShortTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = parseServerDate(iso);
  if (isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return d.toDateString() === new Date().toDateString() ? time : `${pad(d.getDate())}.${pad(d.getMonth() + 1)} ${time}`;
}

/** The API returns only days that have data: add the missing days as zeros so charts show the real shape. */
export function fillDays<K extends string>(
  points: ({ date: string } & Record<K, number>)[],
  key: K,
  days: number
): { date: string; [key: string]: string | number }[] {
  const byDate = new Map(points.map((p) => [p.date, p[key]]));
  return Array.from({ length: days }, (_, i) => {
    // the server groups by UTC date
    const date = new Date(Date.now() - (days - 1 - i) * 86_400_000).toISOString().slice(0, 10);
    return { date, [key]: byDate.get(date) ?? 0 };
  });
}

export const PAYMENT_STATUS_LABELS: Record<string, string> = {
  pending: "Kutilmoqda",
  completed: "Tasdiqlangan",
  fulfilled: "Bajarildi",
  failed: "Bekor qilingan",
  refunded: "Qaytarilgan",
};

export const PAYMENT_METHOD_LABELS: Record<string, string> = {
  telegram_stars: "Telegram Stars",
  stars: "Telegram Stars",
  p2p_card: "Karta / chek",
  tolovapi: "Avto to'lov",
  payme: "Payme",
  click: "Click",
};

/** "Yakshanba, 6-dekabr" */
export function formatLongDay(d: Date = new Date()): string {
  return `${UZ_WEEKDAYS[d.getDay()]}, ${d.getDate()}-${UZ_MONTHS[d.getMonth()]}`;
}

export function getStatusColor(status: string): string {
  const colors: Record<string, string> = {
    new: "bg-blue-50 text-blue-700 border border-blue-200",
    verified_lead: "bg-cyan-50 text-cyan-700 border border-cyan-200",
    express_audit: "bg-amber-50 text-amber-700 border border-amber-200",
    proposal_sent: "bg-purple-50 text-purple-700 border border-purple-200",
    appointment_booked: "bg-indigo-50 text-indigo-700 border border-indigo-200",
    closed_won: "bg-emerald-50 text-emerald-700 border border-emerald-200",
    rewarded_referral: "bg-teal-50 text-teal-700 border border-teal-200",
    lawyer: "bg-amber-50 text-amber-700 border border-amber-200",
    pending: "bg-orange-50 text-orange-700 border border-orange-200",
    completed: "bg-emerald-50 text-emerald-700 border border-emerald-200",
    fulfilled: "bg-blue-50 text-blue-700 border border-blue-200",
    failed: "bg-red-50 text-red-700 border border-red-200",
    refunded: "bg-slate-50 text-slate-700 border border-slate-200",
    answered: "bg-emerald-50 text-emerald-700 border border-emerald-200",
    pending_review: "bg-amber-50 text-amber-700 border border-amber-200",
    approved: "bg-emerald-50 text-emerald-700 border border-emerald-200",
    closed_lost: "bg-red-50 text-red-700 border border-red-200",
  };
  return colors[status] || "bg-slate-50 text-slate-700 border border-slate-200";
}

export function getRiskColor(level: string): string {
  const colors: Record<string, string> = {
    low: "bg-emerald-500",
    medium: "bg-amber-500",
    high: "bg-red-500",
    unrated: "bg-slate-400",
  };
  return colors[level] || "bg-slate-400";
}

export const PIPELINE_STAGES = [
  {
    key: "new",
    label: "Yangi murojaat",
    emoji: "🆕",
    hint: "Mijoz endigina yozdi.",
    todo: "Tezroq bog'laning — birinchi soat eng muhim.",
  },
  {
    key: "verified_lead",
    label: "Aloqa o'rnatildi",
    emoji: "✅",
    hint: "Mijoz bilan gaplashildi, raqami bor.",
    todo: "Muammosini aniqlang va hujjatlarini so'rang.",
  },
  {
    key: "express_audit",
    label: "Muammo o'rganilmoqda",
    emoji: "🔍",
    hint: "Vaziyat va hujjatlar tahlil qilinmoqda.",
    todo: "Tahlilni tugatib, mijozga yechim va narxni ayting.",
  },
  {
    key: "proposal_sent",
    label: "Taklif yuborildi",
    emoji: "📨",
    hint: "Xizmat va narx taklif qilindi.",
    todo: "Javob kelmasa, 2 kundan keyin eslating.",
  },
  {
    key: "appointment_booked",
    label: "Uchrashuv belgilandi",
    emoji: "📅",
    hint: "Konsultatsiya sanasi kelishildi.",
    todo: "Uchrashuvdan bir kun oldin eslatma yuboring.",
  },
  {
    key: "closed_won",
    label: "Mijoz bo'ldi",
    emoji: "🏆",
    hint: "To'lov qildi yoki shartnoma tuzildi.",
    todo: "Ishni boshlang va mijozni xabardor qilib turing.",
  },
  {
    key: "closed_lost",
    label: "Yo'qotildi",
    emoji: "❌",
    hint: "Rad etdi yoki javob bermay qo'ydi.",
    todo: "Sababini yozib qo'ying — keyingi safar foydali bo'ladi.",
  },
];

export function stageInfo(key: string) {
  return PIPELINE_STAGES.find((s) => s.key === key);
}

export const TEMPERATURE: Record<string, { label: string; icon: string; cls: string; help: string }> = {
  hot: { label: "Issiq", icon: "🔥", cls: "bg-orange-50 text-orange-700 border border-orange-200", help: "Mijoz faol va bitimga yaqin — birinchi navbatda shu bilan ishlang." },
  warm: { label: "Iliq", icon: "🙂", cls: "bg-amber-50 text-amber-700 border border-amber-200", help: "Qiziqish bor, lekin e'tibor kerak." },
  cold: { label: "Sovuq", icon: "❄️", cls: "bg-sky-50 text-sky-700 border border-sky-200", help: "Ko'pdan beri jim yoki ma'lumot kam." },
};

/** Human friendly "how long ago" in Uzbek. */
export function idleText(days: number | null | undefined): string {
  if (days == null) return "";
  if (days <= 0) return "bugun faol";
  if (days === 1) return "kecha faol";
  return `${days} kundan beri jim`;
}

/** Quick due-date presets for the "next step" picker (Pipedrive style). */
export const DUE_PRESETS: { key: string; label: string; at: () => Date }[] = [
  { key: "today", label: "Bugun", at: () => withTime(new Date(), 18) },
  { key: "tomorrow", label: "Ertaga", at: () => withTime(addDays(new Date(), 1), 10) },
  { key: "3d", label: "3 kundan keyin", at: () => withTime(addDays(new Date(), 3), 10) },
  { key: "1w", label: "1 haftadan keyin", at: () => withTime(addDays(new Date(), 7), 10) },
];

export const STEP_TYPES = [
  { key: "call", label: "Qo'ng'iroq qilish", icon: "📞" },
  { key: "message", label: "Xabar yozish", icon: "💬" },
  { key: "meeting", label: "Uchrashuv", icon: "🤝" },
  { key: "docs", label: "Hujjat so'rash", icon: "📄" },
];

function addDays(d: Date, n: number): Date {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
}

function withTime(d: Date, hour: number): Date {
  const x = new Date(d);
  x.setHours(hour, 0, 0, 0);
  if (x < new Date()) x.setTime(Date.now() + 60 * 60 * 1000);
  return x;
}

export function practiceAreaLabel(key: string | null | undefined): string | null {
  if (!key) return null;
  const map: Record<string, string> = {
    fuqarolik: "Fuqarolik",
    oila: "Oilaviy",
    jinoyat: "Jinoyat",
    mehnat: "Mehnat",
    uy_joy: "Uy-joy",
    biznes: "Biznes",
    umumiy: "Umumiy",
    family: "Oilaviy",
    labor: "Mehnat",
    criminal: "Jinoyat",
    civil: "Fuqarolik",
    business: "Biznes",
    property: "Mulk",
    real_estate: "Ko'chmas mulk",
    tax: "Soliq",
    administrative: "Ma'muriy",
    inheritance: "Meros",
    migration: "Migratsiya",
    consumer: "Iste'molchi",
    general: "Umumiy",
  };
  return map[key.toLowerCase()] || key;
}

const OTHER_STATUS_LABELS: Record<string, string> = {
  rewarded_referral: "Referal mukofotlangan",
  in_progress: "Jarayonda",
  contacted: "Bog'lanildi",
  lawyer: "Yurist",
  paid: "To'lagan",
  need_call: "Telefon qilish kerak",
  service_purchased: "Xizmat sotib olgan",
  completed: "Tugallandi",
  lost: "Yo'qotildi",
};

export function stageLabel(key: string): string {
  return PIPELINE_STAGES.find((s) => s.key === key)?.label || OTHER_STATUS_LABELS[key] || key;
}

export const PRIORITIES = [
  { key: "high", label: "Yuqori", cls: "bg-red-50 text-red-700 border border-red-200" },
  { key: "normal", label: "O'rta", cls: "bg-slate-50 text-slate-600 border border-slate-200" },
  { key: "low", label: "Past", cls: "bg-emerald-50 text-emerald-700 border border-emerald-200" },
] as const;

export function priorityClass(key: string): string {
  return PRIORITIES.find((p) => p.key === key)?.cls || PRIORITIES[1].cls;
}

export function priorityLabel(key: string): string {
  return PRIORITIES.find((p) => p.key === key)?.label || key;
}

export const PLATFORM_LABELS: Record<string, string> = {
  telegram: "Telegram",
  instagram: "Instagram",
  manual: "Qo'lda",
  both: "TG + IG",
};

export const NOTE_TYPES: Record<string, { label: string; icon: string }> = {
  note: { label: "Izoh", icon: "📝" },
  call: { label: "Qo'ng'iroq", icon: "📞" },
  meeting: { label: "Uchrashuv", icon: "🤝" },
  email: { label: "Xat", icon: "✉️" },
  stage_change: { label: "Bosqich", icon: "🔄" },
  system: { label: "Tizim", icon: "⚙️" },
};

/** Convert ISO string to value for <input type="datetime-local"> (local time). */
export function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = parseServerDate(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Convert <input type="datetime-local"> value back to ISO (UTC). */
export function fromLocalInput(value: string): string | null {
  return value ? new Date(value).toISOString() : null;
}
