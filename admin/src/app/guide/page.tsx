"use client";

import Link from "next/link";
import { PIPELINE_STAGES } from "@/lib/utils";

/**
 * Vaqtinchalik qo'llanma: CRM'ni o'rganish uchun har bir bo'lim nima qilishini tushuntiradi.
 * Jamoa o'rganib bo'lgach, sahifani va sidebar'dagi havolani o'chirish mumkin.
 */

type Section = {
  href: string;
  icon: string;
  title: string;
  what: string;
  how: string[];
};

const DAILY_FLOW = [
  { icon: "☀️", text: "Kunni «Bugun» sahifasidan boshlang: hamma shoshilinch ishlar shu yerda." },
  { icon: "✉️", text: "«Javobsiz xabarlar»ga javob bering (Inbox'da tezkor shablonlardan foydalaning)." },
  { icon: "✅", text: "Muddati kelgan vazifalarni bajaring va «Bajarildi» deb belgilang." },
  { icon: "🗂️", text: "Mijoz bilan gaplashgach, Pipeline'da uning bosqichini o'zgartiring." },
  { icon: "⚖️", text: "Yangi ish ochilsa yoki sud sanasi belgilansa, «Ishlar va muddatlar»ga kiriting." },
];

const SECTIONS: Section[] = [
  {
    href: "/",
    icon: "📊",
    title: "Dashboard",
    what: "Umumiy raqamlar: foydalanuvchilar, murojaatlar, to'lovlar va grafiklar.",
    how: ["Kundalik ish uchun emas — umumiy holatni ko'rish uchun."],
  },
  {
    href: "/today",
    icon: "☀️",
    title: "Bugun",
    what: "Bugun nima qilish kerakligining bitta ro'yxati.",
    how: [
      "Muddati o'tgan va bugungi vazifalar.",
      "Javobsiz xabarlar — mijoz yozgan, hali hech kim javob bermagan chatlar.",
      "Yaqin 7 kundagi sud majlislari va muddatlar.",
      "Ro'yxat bo'sh bo'lsa — hamma ish bajarilgan.",
    ],
  },
  {
    href: "/crm",
    icon: "🗂️",
    title: "CRM Pipeline",
    what: "Har bir mijoz qaysi bosqichda ekanini ustunlar (kanban) ko'rinishida ko'rsatadi.",
    how: [
      "Kartani ochib bosqichni, mas'ul yuristni, muhimlikni o'zgartirasiz.",
      "Kartada izoh qoldirish va vazifa qo'shish mumkin — hammasi mijoz tarixiga yoziladi.",
    ],
  },
  {
    href: "/tasks",
    icon: "✅",
    title: "Vazifalar",
    what: "Kim, nimani, qachongacha qilishi kerak.",
    how: [
      "Har bir vazifa mijozga bog'langan, muddat va mas'ulga ega.",
      "Ba'zi vazifalar avtomatik yaratiladi (pastdagi «Avtomatika» bo'limiga qarang).",
    ],
  },
  {
    href: "/matters",
    icon: "⚖️",
    title: "Ishlar va muddatlar",
    what: "Mijozlarning yuridik ishlari: ish raqami, sud, keyingi sana, mas'ul yurist.",
    how: [
      "Yaqin sanalar tepada. Qizil — sanasi o'tib ketgan, sariq — 7 kun ichida.",
      "Ish tugasa «Yopish» tugmasini bosing — ro'yxatdan chiqadi, lekin o'chmaydi.",
    ],
  },
  {
    href: "/reports",
    icon: "📈",
    title: "CRM Hisobotlar",
    what: "7 yoki 30 kun bo'yicha: nechta murojaat, nechtasi mijozga aylandi, qaysi kanaldan.",
    how: ["Haftada bir marta ko'rib chiqish yetarli."],
  },
  {
    href: "/leads",
    icon: "👥",
    title: "Leadlar (CRM)",
    what: "Barcha mijozlarning jadvali: qidirish, filtrlash, telefon raqamlar.",
    how: ["Aniq bir mijozni topish uchun qulay."],
  },
  {
    href: "/chats",
    icon: "✉️",
    title: "Xabarlar (Inbox)",
    what: "Telegram va Instagram yozishmalari bitta joyda.",
    how: [
      "Yozish oynasi ustidagi tugmalar — tezkor shablonlar. Bossangiz matn oynaga tushadi.",
      "«+ Shablon» — hozir yozgan matningizni yangi shablon qilib saqlaydi.",
      "O'ng tomonda: holat, mas'ul yurist va (Instagram uchun) rol tanlash.",
    ],
  },
  {
    href: "/inquiries",
    icon: "⚖️",
    title: "Tasdiqlash navbati",
    what: "AI javoblari yurist tekshiruvini kutayotgan murojaatlar.",
    how: ["Javobni o'qib, tasdiqlang yoki tahrirlang."],
  },
  {
    href: "/appointments",
    icon: "📅",
    title: "Uchrashuvlar",
    what: "Konsultatsiyalar jadvali.",
    how: ["Mijoz bilan kelishilgan sana va vaqtlar."],
  },
  {
    href: "/transactions",
    icon: "💰",
    title: "To'lovlar",
    what: "Barcha to'lovlar va ularning holati.",
    how: ["To'lovni «Tasdiqlangan» qilsangiz, mijoz avtomatik «Mijoz bo'ldi» bosqichiga o'tadi."],
  },
  {
    href: "/settings",
    icon: "⚙️",
    title: "Sozlamalar",
    what: "Jamoa a'zolari, rollar (admin / yurist), bot sozlamalari.",
    how: ["Yangi yurist qo'shish shu yerda."],
  },
];

const AUTOMATIONS = [
  {
    when: "Mijoz telefon raqamini yuborsa",
    then: "Bosqich «Aloqa o'rnatildi» bo'ladi va 1 soat muddatli «📞 Mijozga qo'ng'iroq qilish» vazifasi yaratiladi.",
  },
  {
    when: "To'lovlar sahifasida to'lov tasdiqlansa",
    then: "Bosqich «Mijoz bo'ldi» bo'ladi va mijoz tarixiga to'lov yoziladi.",
  },
  {
    when: "Shoshilinch (SOS / yuqori xavfli) murojaat kelsa",
    then: "Mijoz «Muhim» deb belgilanadi va 15 daqiqalik «🚨 Shoshilinch murojaat» vazifasi yaratiladi.",
  },
  {
    when: "Avtomatik vazifa yaratilsa",
    then: "U mijozning mas'ul yuristiga biriktiriladi (agar belgilangan bo'lsa).",
  },
];

const GLOSSARY = [
  { term: "Lead", text: "Hali to'lov qilmagan, lekin yozgan potensial mijoz." },
  { term: "Pipeline", text: "Lead'ning birinchi xabardan to'lovgacha bosib o'tadigan bosqichlari." },
  { term: "Mas'ul yurist", text: "Shu mijoz bilan ishlashga javobgar jamoa a'zosi." },
  { term: "Vazifa", text: "Muddati bor aniq ish: qo'ng'iroq qilish, hujjat so'rash va h.k." },
  { term: "Ish", text: "Mijozning yuridik ishi (sud jarayoni, shartnoma va h.k.) va uning sanalari." },
];

export default function GuidePage() {
  return (
    <div className="space-y-8 max-w-5xl">
      <div>
        <div className="mb-2 inline-block rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-800">
          Vaqtinchalik bo&apos;lim — o&apos;rganish uchun
        </div>
        <h1 className="text-2xl font-bold text-slate-900">CRM qo&apos;llanma</h1>
        <p className="text-sm text-slate-500">
          Har bir bo&apos;lim nima qiladi, kundalik ish qanday tartibda bajariladi va nimalar avtomatik bo&apos;ladi.
        </p>
      </div>

      <section className="rounded-2xl border border-indigo-200 bg-indigo-50/60 p-5">
        <h2 className="mb-3 text-lg font-semibold text-slate-900">Kundalik tartib (5 qadam)</h2>
        <ol className="space-y-2">
          {DAILY_FLOW.map((step, i) => (
            <li key={step.text} className="flex gap-3 text-sm text-slate-700">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold text-white">
                {i + 1}
              </span>
              <span>
                {step.icon} {step.text}
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold text-slate-900">Bo&apos;limlar</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {SECTIONS.map((s) => (
            <Link
              key={s.href}
              href={s.href}
              className="block rounded-xl border border-slate-200 bg-white p-4 transition hover:border-indigo-300 hover:shadow-sm"
            >
              <div className="mb-1 flex items-center gap-2">
                <span className="text-xl">{s.icon}</span>
                <span className="font-semibold text-slate-900">{s.title}</span>
                <span className="ml-auto text-xs text-indigo-600">Ochish →</span>
              </div>
              <p className="mb-2 text-sm text-slate-700">{s.what}</p>
              <ul className="list-disc space-y-1 pl-5 text-xs text-slate-500">
                {s.how.map((h) => (
                  <li key={h}>{h}</li>
                ))}
              </ul>
            </Link>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold text-slate-900">Mijoz bosqichlari (Pipeline)</h2>
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          {PIPELINE_STAGES.map((stage, i) => (
            <div
              key={stage.key}
              className={`grid gap-1 p-3 text-sm sm:grid-cols-[220px_1fr_1fr] sm:gap-4 ${i > 0 ? "border-t border-slate-100" : ""}`}
            >
              <div className="font-medium text-slate-900">
                {stage.emoji} {stage.label}
              </div>
              <div className="text-slate-600">{stage.hint}</div>
              <div className="text-slate-500">
                <span className="font-medium text-slate-700">Nima qilish kerak: </span>
                {stage.todo}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold text-slate-900">Avtomatika — tizim o&apos;zi nima qiladi</h2>
        <div className="space-y-2">
          {AUTOMATIONS.map((a) => (
            <div key={a.when} className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3 text-sm">
              <span className="font-semibold text-emerald-800">Agar: </span>
              <span className="text-slate-800">{a.when}</span>
              <span className="mx-2 text-emerald-700">→</span>
              <span className="text-slate-700">{a.then}</span>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold text-slate-900">Atamalar</h2>
        <dl className="grid gap-2 sm:grid-cols-2">
          {GLOSSARY.map((g) => (
            <div key={g.term} className="rounded-xl border border-slate-200 bg-white p-3 text-sm">
              <dt className="font-semibold text-slate-900">{g.term}</dt>
              <dd className="text-slate-600">{g.text}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
