"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { getCrmToday, updateCrmTask, type CrmTask, type CrmToday, type CrmTodayLead } from "@/lib/api";
import { useTeam } from "@/lib/use-team";
import {
  DUE_PRESETS,
  PLATFORM_LABELS,
  TEMPERATURE,
  formatCurrency,
  formatDate,
  formatLongDay,
  idleText,
  practiceAreaLabel,
  stageInfo,
  stageLabel,
} from "@/lib/utils";
import LeadDrawer from "@/components/crm/lead-drawer";

function greeting(): string {
  const h = new Date().getHours();
  if (h < 12) return "Xayrli tong";
  if (h < 18) return "Xayrli kun";
  return "Xayrli kech";
}

export default function TodayPage() {
  const team = useTeam();
  const [data, setData] = useState<CrmToday | null>(null);
  const [error, setError] = useState("");
  const [openLead, setOpenLead] = useState<number | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    let active = true;
    getCrmToday()
      .then((d) => active && setData(d))
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"));
    return () => {
      active = false;
    };
  }, [reloadKey]);

  async function taskAction(task: CrmTask, action: "done" | "tomorrow") {
    try {
      if (action === "done") await updateCrmTask(task.id, { status: "done" });
      else {
        const tomorrow = DUE_PRESETS.find((p) => p.key === "tomorrow")!;
        await updateCrmTask(task.id, { due_at: tomorrow.at().toISOString() });
      }
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  if (!data) {
    return (
      <div className="flex items-center justify-center h-64">
        {error ? <span className="text-red-600 text-sm">{error}</span> : <div className="animate-spin h-8 w-8 border-4 border-indigo-500 border-t-transparent rounded-full" />}
      </div>
    );
  }

  const c = data.counts;
  const allClear = c.total_actions === 0;

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Hero */}
      <div className="rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white p-6 shadow-sm">
        <div className="text-sm opacity-80">{formatLongDay()}</div>
        <h1 className="text-2xl font-bold mt-1">{greeting()}! 👋</h1>
        <p className="mt-2 text-indigo-50 text-sm sm:text-base">
          {allClear
            ? "Bugun shoshilinch ish yo'q. Issiq mijozlar bilan gaplashib olish uchun ajoyib vaqt."
            : `Bugun ${c.total_actions} ta ish sizni kutmoqda. Eng muhimlari tepada turibdi — yuqoridan pastga qarab bajaring.`}
        </p>
        <div className="mt-4 grid grid-cols-2 sm:grid-cols-4 gap-2">
          <HeroStat label="Muddati o'tgan" value={c.overdue_tasks} alert />
          <HeroStat label="Bugungi vazifa" value={c.today_tasks + c.follow_ups} />
          <HeroStat label="Yangi murojaat" value={c.new_leads} />
          <HeroStat label="Unutilganlar" value={c.forgotten} alert />
        </div>
      </div>

      {error && <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{error}</div>}

      <Section
        icon="🚨"
        title="Muddati o'tgan vazifalar"
        help="Bajarilishi kerak edi, lekin hali qilinmagan. Birinchi navbatda shularni bajaring yoki ertaga ko'chiring."
        count={c.overdue_tasks}
        tone="red"
      >
        {data.overdue_tasks.map((t) => (
          <TaskRow key={t.id} task={t} onOpen={setOpenLead} onAction={taskAction} />
        ))}
      </Section>

      <Section
        icon="💬"
        title="Javobsiz xabarlar"
        help="Mijoz yozgan, lekin hali hech kim (bot ham, yurist ham) javob bermagan chatlar. Inbox'da oching va javob yozing."
        count={c.unanswered ?? 0}
        tone="red"
      >
        {(data.unanswered ?? []).map((chat) => (
          <Link
            key={chat.id}
            href={`/chats?userId=${chat.id}`}
            className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50"
          >
            <div className="min-w-0">
              <div className="text-sm font-medium text-slate-900 truncate">
                {chat.full_name || (chat.instagram_username ? `@${chat.instagram_username}` : "Mijoz")}
                <span className="ml-2 text-xs font-normal text-slate-400">{PLATFORM_LABELS[chat.platform] || chat.platform}</span>
              </div>
              <div className="text-xs text-slate-500 truncate">“{chat.last_message}”</div>
            </div>
            <span className="shrink-0 text-xs text-slate-400">{formatDate(chat.last_time)}</span>
          </Link>
        ))}
      </Section>

      <Section
        icon="⚖️"
        title="Yaqin sud majlislari va muddatlar"
        help="Keyingi 7 kun ichidagi (va o'tib ketgan) sanalar. Hujjatlarni oldindan tayyorlang."
        count={c.deadlines ?? 0}
        tone="amber"
      >
        {(data.deadlines ?? []).map((m) => (
          <Link key={m.id} href="/matters" className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50">
            <div className="min-w-0">
              <div className="truncate text-sm font-medium text-slate-900">{m.title}</div>
              <div className="truncate text-xs text-slate-500">
                👤 {m.lead_name || "Mijoz"}
                {m.court && ` · 🏛 ${m.court}`}
              </div>
            </div>
            <span className={`shrink-0 text-xs ${m.is_overdue ? "font-semibold text-red-600" : "text-amber-700"}`}>
              {m.next_date_label || "Sana"}: {formatDate(m.next_date)}
            </span>
          </Link>
        ))}
      </Section>

      <Section icon="📅" title="Bugun qilinadigan ishlar" help="Bugunga rejalashtirilgan vazifalar va qayta aloqa sanasi bugun bo'lgan mijozlar." count={c.today_tasks + c.follow_ups}>
        {data.today_tasks.map((t) => (
          <TaskRow key={t.id} task={t} onOpen={setOpenLead} onAction={taskAction} />
        ))}
        {data.follow_ups.map((l) => (
          <LeadRow key={`f${l.id}`} lead={l} why={`Qayta bog'lanish vaqti: ${formatDate(l.next_follow_up_at)}`} onOpen={setOpenLead} />
        ))}
      </Section>

      <Section
        icon="🆕"
        title="Yangi murojaatlar"
        help="So'nggi 7 kunda yozgan, lekin hali hech kim ishlamagan mijozlar. Tez javob — sotuvning yarmi."
        count={c.new_leads}
      >
        {data.new_leads.map((l) => (
          <LeadRow key={l.id} lead={l} why="Hali bog'lanilmagan — qo'ng'iroq qiling yoki yozing" onOpen={setOpenLead} />
        ))}
      </Section>

      <Section
        icon="😴"
        title="Unutilib ketayotgan mijozlar"
        help="7 kundan ortiq hech qanday harakat bo'lmagan. Bitta xabar mijozni qaytarishi mumkin."
        count={c.forgotten}
        tone="amber"
      >
        {data.forgotten.map((l) => (
          <LeadRow key={l.id} lead={l} why={idleText(l.days_idle)} onOpen={setOpenLead} />
        ))}
      </Section>

      <Section
        icon="🧭"
        title="Keyingi qadami yo'q mijozlar"
        help="Bu mijozlar uchun hech qanday reja yo'q. Har bir mijozga 'keyingi qadam' belgilang — shunda hech kim unutilmaydi."
        count={c.no_next_step}
      >
        {data.no_next_step.map((l) => (
          <LeadRow key={l.id} lead={l} why="Reja yo'q — keyingi qadamni belgilang" onOpen={setOpenLead} />
        ))}
      </Section>

      <Section icon="🔥" title="Eng issiq mijozlar" help="Faol, muhim va bitimga yaqin mijozlar. Ularni qo'ldan boy bermang." count={c.hot}>
        {data.hot.map((l) => (
          <LeadRow key={l.id} lead={l} why={stageInfo(l.lead_status)?.todo || ""} onOpen={setOpenLead} />
        ))}
      </Section>

      <LeadDrawer key={openLead ?? "none"} leadId={openLead} team={team} onClose={() => setOpenLead(null)} onChanged={reload} />
    </div>
  );
}

function HeroStat({ label, value, alert }: { label: string; value: number; alert?: boolean }) {
  return (
    <div className={`rounded-xl px-3 py-2 ${alert && value > 0 ? "bg-white text-red-600" : "bg-white/15"}`}>
      <div className="text-xl font-bold">{value}</div>
      <div className={`text-xs ${alert && value > 0 ? "text-red-500" : "text-indigo-100"}`}>{label}</div>
    </div>
  );
}

function Section({
  icon,
  title,
  help,
  count,
  tone,
  children,
}: {
  icon: string;
  title: string;
  help: string;
  count: number;
  tone?: "red" | "amber";
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(true);
  const border = tone === "red" && count > 0 ? "border-red-200" : tone === "amber" && count > 0 ? "border-amber-200" : "border-slate-200";
  return (
    <section className={`bg-white rounded-xl border ${border}`}>
      <button onClick={() => setOpen((o) => !o)} className="w-full flex items-start gap-3 px-5 py-4 text-left">
        <span className="text-xl">{icon}</span>
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <h2 className="font-semibold text-slate-900">{title}</h2>
            <span className={`text-xs px-2 rounded-full ${count > 0 ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-500"}`}>{count}</span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">{help}</p>
        </div>
        <span className="text-slate-400 text-sm">{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div className="border-t border-slate-100 divide-y divide-slate-100">
          {count === 0 ? <div className="px-5 py-4 text-sm text-slate-400">Hammasi joyida ✨</div> : children}
        </div>
      )}
    </section>
  );
}

function TaskRow({
  task,
  onOpen,
  onAction,
}: {
  task: CrmTask;
  onOpen: (id: number) => void;
  onAction: (t: CrmTask, a: "done" | "tomorrow") => void;
}) {
  return (
    <div className="px-5 py-3 flex flex-col sm:flex-row sm:items-center gap-2">
      <div className="flex-1 min-w-0">
        <div className="text-sm font-medium text-slate-900">{task.title}</div>
        <div className="text-xs text-slate-500 mt-0.5 flex flex-wrap gap-x-3">
          <span className={task.is_overdue ? "text-red-600 font-semibold" : ""}>⏰ {formatDate(task.due_at)}</span>
          {task.user_id && (
            <button onClick={() => onOpen(task.user_id!)} className="text-indigo-600 hover:underline">
              👤 {task.lead_name || `Lead #${task.user_id}`}
            </button>
          )}
          {task.assigned_to_name && <span>Mas&apos;ul: {task.assigned_to_name}</span>}
        </div>
      </div>
      <div className="flex gap-2 shrink-0">
        <button onClick={() => onAction(task, "done")} className="text-xs px-3 py-1.5 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700">
          ✓ Bajarildi
        </button>
        <button onClick={() => onAction(task, "tomorrow")} className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-600 hover:bg-slate-50">
          Ertaga
        </button>
      </div>
    </div>
  );
}

function LeadRow({ lead, why, onOpen }: { lead: CrmTodayLead; why: string; onOpen: (id: number) => void }) {
  const temp = lead.temperature ? TEMPERATURE[lead.temperature] : null;
  const area = practiceAreaLabel(lead.practice_area);
  return (
    <div className="px-5 py-3 flex flex-col sm:flex-row sm:items-center gap-2">
      <div className="flex-1 min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => onOpen(lead.id)} className="text-sm font-medium text-slate-900 hover:text-indigo-600">
            {lead.full_name || "Nomsiz mijoz"}
          </button>
          {temp && <span className={`text-[11px] px-1.5 py-0.5 rounded ${temp.cls}`} title={temp.help}>{temp.icon} {temp.label}</span>}
          {area && <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">⚖️ {area}</span>}
          <span className="text-[11px] text-slate-400">{stageLabel(lead.lead_status)}</span>
        </div>
        <div className="text-xs text-slate-500 mt-0.5">
          {why}
          {lead.deal_value ? ` · ${formatCurrency(lead.deal_value)}` : ""}
          {" · "}
          {lead.phone_number || (lead.instagram_username ? `@${lead.instagram_username}` : PLATFORM_LABELS[lead.platform] || lead.platform)}
        </div>
      </div>
      <div className="flex gap-2 shrink-0">
        {lead.phone_number && (
          <a href={`tel:${lead.phone_number}`} className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">
            📞 Qo&apos;ng&apos;iroq
          </a>
        )}
        <Link href={`/chats?userId=${lead.id}`} className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">
          💬 Yozish
        </Link>
        <button onClick={() => onOpen(lead.id)} className="text-xs px-3 py-1.5 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700">
          Ochish
        </button>
      </div>
    </div>
  );
}
