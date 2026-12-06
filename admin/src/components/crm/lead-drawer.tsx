"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  addLeadNote,
  createCrmTask,
  deleteCrmTask,
  deleteLeadNote,
  getLeadCard,
  moveLeadStage,
  updateCrmProfile,
  updateCrmTask,
  type CrmLeadCard,
  type CrmProfileUpdate,
  type SystemAccessItem,
} from "@/lib/api";
import {
  NOTE_TYPES,
  PIPELINE_STAGES,
  PLATFORM_LABELS,
  PRIORITIES,
  TEMPERATURE,
  formatCurrency,
  formatDate,
  fromLocalInput,
  getStatusColor,
  idleText,
  practiceAreaLabel,
  priorityClass,
  priorityLabel,
  stageInfo,
  stageLabel,
  toLocalInput,
} from "@/lib/utils";
import NextStep from "./next-step";

type Tab = "timeline" | "tasks" | "inquiries" | "payments";

const inputCls =
  "w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500";

interface Props {
  leadId: number | null;
  team: SystemAccessItem[];
  onClose: () => void;
  onChanged?: () => void;
}

export default function LeadDrawer({ leadId, team, onClose, onChanged }: Props) {
  const [card, setCard] = useState<CrmLeadCard | null>(null);
  const [tab, setTab] = useState<Tab>("timeline");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<CrmProfileUpdate & { tagsText?: string; dealText?: string; followText?: string }>({});
  const [noteText, setNoteText] = useState("");
  const [noteType, setNoteType] = useState("note");
  const [taskTitle, setTaskTitle] = useState("");
  const [taskDue, setTaskDue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // State resets when the parent remounts the drawer with key={leadId}.
  const load = useCallback(async () => {
    if (leadId == null) return;
    try {
      setCard(await getLeadCard(leadId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }, [leadId]);

  useEffect(() => {
    if (leadId == null) return;
    let active = true;
    getLeadCard(leadId)
      .then((c) => active && setCard(c))
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"));
    return () => {
      active = false;
    };
  }, [leadId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (leadId == null) return null;

  async function run(action: () => Promise<unknown>, reload = true) {
    setBusy(true);
    setError("");
    try {
      await action();
      if (reload) await load();
      onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    } finally {
      setBusy(false);
    }
  }

  function startEdit() {
    if (!card) return;
    setForm({
      full_name: card.full_name || "",
      phone_number: card.phone_number || "",
      email: card.profile.email || "",
      company: card.profile.company || "",
      source: card.profile.source || "",
      tagsText: card.profile.tags.join(", "),
      dealText: card.profile.deal_value != null ? String(card.profile.deal_value) : "",
      priority: card.profile.priority,
      assigned_to_id: card.profile.assigned_to_id,
      followText: toLocalInput(card.profile.next_follow_up_at),
    });
    setEditing(true);
  }

  async function saveProfile() {
    if (!card) return;
    const clear: string[] = [];
    const deal = form.dealText?.trim() ? Number(form.dealText.replace(/\s/g, "")) : null;
    if (deal === null) clear.push("deal_value");
    if (!form.followText) clear.push("next_follow_up_at");
    if (form.assigned_to_id == null) clear.push("assigned_to_id");
    const payload: CrmProfileUpdate = {
      full_name: form.full_name,
      phone_number: form.phone_number,
      email: form.email,
      company: form.company,
      source: form.source,
      tags: form.tagsText || "",
      priority: form.priority,
      clear_fields: clear,
    };
    if (deal !== null && !Number.isNaN(deal)) payload.deal_value = deal;
    if (form.assigned_to_id != null) payload.assigned_to_id = form.assigned_to_id;
    if (form.followText) payload.next_follow_up_at = fromLocalInput(form.followText);
    await run(async () => {
      setCard(await updateCrmProfile(card.id, payload));
      setEditing(false);
    }, false);
  }

  async function changeStage(stage: string) {
    if (!card) return;
    let reason: string | undefined;
    if (stage === "closed_lost") {
      reason = window.prompt("Yo'qotish sababi (ixtiyoriy):") || undefined;
    }
    await run(() => moveLeadStage(card.id, stage, reason));
  }

  const p = card?.profile;

  return (
    <div className="fixed inset-0 z-[60] flex justify-end">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} />
      <aside className="relative w-full max-w-2xl h-full bg-white shadow-2xl flex flex-col">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-start justify-between gap-4">
          {card ? (
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-lg font-bold text-slate-900 truncate">{card.full_name || "Nomsiz lead"}</h2>
                <span className="text-xs font-mono text-slate-400">#{card.id}</span>
                <span className={`text-[11px] px-2 py-0.5 rounded-full font-semibold ${priorityClass(card.profile.priority)}`}>
                  {priorityLabel(card.profile.priority)}
                </span>
              </div>
              <div className="text-sm text-slate-500 mt-1 flex flex-wrap gap-x-3">
                <span>{card.phone_number || "Telefon yo'q"}</span>
                <span>{PLATFORM_LABELS[card.platform] || card.platform}</span>
                {card.instagram_username && <span>@{card.instagram_username}</span>}
                <span className="uppercase">{card.language}</span>
              </div>
            </div>
          ) : (
            <div className="h-10" />
          )}
          <button onClick={onClose} className="p-2 rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Yopish">
            ✕
          </button>
        </div>

        {!card ? (
          <div className="flex-1 flex items-center justify-center text-slate-400">
            {error || <div className="animate-spin h-7 w-7 border-4 border-indigo-500 border-t-transparent rounded-full" />}
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto">
            {/* Stage & quick actions */}
            <div className="px-6 py-4 border-b border-slate-100 space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {PIPELINE_STAGES.map((s) => (
                  <button
                    key={s.key}
                    disabled={busy}
                    onClick={() => changeStage(s.key)}
                    className={`text-xs px-2.5 py-1 rounded-full font-medium transition ${
                      card.lead_status === s.key
                        ? getStatusColor(s.key) + " ring-2 ring-offset-1 ring-indigo-300"
                        : "bg-slate-100 text-slate-500 hover:bg-slate-200"
                    }`}
                  >
                    {s.emoji} {s.label}
                  </button>
                ))}
              </div>
              {stageInfo(card.lead_status) && (
                <div className="rounded-lg bg-indigo-50 border border-indigo-100 px-3 py-2 text-xs text-indigo-900">
                  <div><b>{stageInfo(card.lead_status)!.emoji} Hozir:</b> {stageInfo(card.lead_status)!.hint}</div>
                  <div className="mt-0.5"><b>👉 Nima qilish kerak:</b> {stageInfo(card.lead_status)!.todo}</div>
                </div>
              )}
              {!["closed_won", "closed_lost"].includes(card.lead_status) && (
                <div className="flex gap-2">
                  <button
                    disabled={busy}
                    onClick={() => changeStage("closed_won")}
                    className="flex-1 text-sm px-3 py-2 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700 disabled:opacity-50"
                  >
                    🏆 Mijoz bo&apos;ldi
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => changeStage("closed_lost")}
                    className="flex-1 text-sm px-3 py-2 rounded-lg bg-white border border-red-200 text-red-600 font-semibold hover:bg-red-50 disabled:opacity-50"
                  >
                    ❌ Yo&apos;qotildi
                  </button>
                </div>
              )}
              {!PIPELINE_STAGES.some((s) => s.key === card.lead_status) && (
                <div className="text-xs text-slate-500">
                  Joriy status: <span className={`px-2 py-0.5 rounded-full ${getStatusColor(card.lead_status)}`}>{card.lead_status}</span>
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Link href={`/chats?userId=${card.id}`} className="text-xs px-3 py-1.5 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700">
                  💬 Chatni ochish
                </Link>
                {card.phone_number && (
                  <a href={`tel:${card.phone_number}`} className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">
                    📞 Qo&apos;ng&apos;iroq
                  </a>
                )}
                {card.instagram_username && (
                  <a
                    href={`https://instagram.com/${card.instagram_username}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50"
                  >
                    📷 Instagram
                  </a>
                )}
                <button onClick={startEdit} className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">
                  ✏️ Tahrirlash
                </button>
              </div>
              {error && <div className="text-xs text-red-600">{error}</div>}
            </div>

            {/* Health & next step (activity-based selling) */}
            <div className="px-6 py-4 border-b border-slate-100 space-y-3">
              <div className="flex flex-wrap gap-2 text-xs">
                {card.insights.temperature && (
                  <span
                    className={`px-2 py-1 rounded-lg ${TEMPERATURE[card.insights.temperature].cls}`}
                    title={card.insights.score_reasons.join(" · ") || TEMPERATURE[card.insights.temperature].help}
                  >
                    {TEMPERATURE[card.insights.temperature].icon} {TEMPERATURE[card.insights.temperature].label} mijoz
                  </span>
                )}
                {card.insights.days_idle != null && (
                  <span
                    className={`px-2 py-1 rounded-lg ${
                      card.insights.health === "danger"
                        ? "bg-red-50 text-red-700 border border-red-200"
                        : card.insights.health === "warning"
                          ? "bg-amber-50 text-amber-700 border border-amber-200"
                          : "bg-slate-50 text-slate-600 border border-slate-200"
                    }`}
                  >
                    ⏱ {idleText(card.insights.days_idle)}
                  </span>
                )}
                {practiceAreaLabel(card.insights.practice_area) && (
                  <span className="px-2 py-1 rounded-lg bg-slate-50 text-slate-600 border border-slate-200">
                    ⚖️ {practiceAreaLabel(card.insights.practice_area)}
                  </span>
                )}
              </div>
              {card.insights.temperature && card.insights.score_reasons.length > 0 && (
                <div className="text-[11px] text-slate-500">Nega: {card.insights.score_reasons.join(" · ")}</div>
              )}
              {!["closed_won", "closed_lost"].includes(card.lead_status) && (
                <div className={`rounded-lg border p-3 ${card.insights.next_task ? "border-slate-200" : "border-amber-300 bg-amber-50/50"}`}>
                  <div className="text-sm font-semibold text-slate-800 mb-1">🧭 Keyingi qadam</div>
                  {card.insights.next_task ? (
                    <div className={`text-sm mb-2 ${card.insights.next_task.is_overdue ? "text-red-600" : "text-slate-700"}`}>
                      {card.insights.next_task.title}
                      {card.insights.next_task.due_at && ` — ${formatDate(card.insights.next_task.due_at)}`}
                      {card.insights.next_task.is_overdue && " (muddati o'tgan!)"}
                    </div>
                  ) : (
                    <div className="text-xs text-amber-800 mb-2">
                      Bu mijoz uchun reja yo&apos;q. Nima qilishni va qachonligini tanlang — tizim o&apos;zi eslatadi.
                    </div>
                  )}
                  <NextStep leadId={card.id} assignedToId={card.profile.assigned_to_id} onCreated={() => { load(); onChanged?.(); }} />
                </div>
              )}
            </div>

            {/* Profile */}
            <div className="px-6 py-4 border-b border-slate-100">
              {editing ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Field label="Ism"><input className={inputCls} value={form.full_name || ""} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
                  <Field label="Telefon"><input className={inputCls} value={form.phone_number || ""} onChange={(e) => setForm({ ...form, phone_number: e.target.value })} /></Field>
                  <Field label="Email"><input className={inputCls} type="email" value={form.email || ""} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
                  <Field label="Kompaniya"><input className={inputCls} value={form.company || ""} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
                  <Field label="Manba"><input className={inputCls} placeholder="instagram, reklama, tavsiya..." value={form.source || ""} onChange={(e) => setForm({ ...form, source: e.target.value })} /></Field>
                  <Field label="Bitim summasi (so'm)"><input className={inputCls} inputMode="numeric" value={form.dealText || ""} onChange={(e) => setForm({ ...form, dealText: e.target.value })} /></Field>
                  <Field label="Teglar (vergul bilan)"><input className={inputCls} value={form.tagsText || ""} onChange={(e) => setForm({ ...form, tagsText: e.target.value })} /></Field>
                  <Field label="Muhimlik">
                    <select className={inputCls} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as CrmProfileUpdate["priority"] })}>
                      {PRIORITIES.map((pr) => <option key={pr.key} value={pr.key}>{pr.label}</option>)}
                    </select>
                  </Field>
                  <Field label="Mas'ul xodim">
                    <select
                      className={inputCls}
                      value={form.assigned_to_id ?? ""}
                      onChange={(e) => setForm({ ...form, assigned_to_id: e.target.value ? Number(e.target.value) : null })}
                    >
                      <option value="">— Tayinlanmagan —</option>
                      {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </select>
                  </Field>
                  <Field label="Keyingi aloqa"><input className={inputCls} type="datetime-local" value={form.followText || ""} onChange={(e) => setForm({ ...form, followText: e.target.value })} /></Field>
                  <div className="sm:col-span-2 flex justify-end gap-2 pt-1">
                    <button onClick={() => setEditing(false)} className="text-sm px-4 py-2 rounded-lg border border-slate-300 text-slate-600 hover:bg-slate-50">Bekor qilish</button>
                    <button disabled={busy} onClick={saveProfile} className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50">Saqlash</button>
                  </div>
                </div>
              ) : (
                <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-3 text-sm">
                  <Info label="Bitim summasi" value={p?.deal_value != null ? formatCurrency(p.deal_value) : "—"} />
                  <Info label="To'langan" value={formatCurrency(card.total_paid)} />
                  <Info label="Mas'ul" value={p?.assigned_to_name || "—"} />
                  <Info label="Email" value={p?.email || "—"} />
                  <Info label="Kompaniya" value={p?.company || "—"} />
                  <Info label="Manba" value={p?.source || card.platform} />
                  <Info label="Keyingi aloqa" value={formatDate(p?.next_follow_up_at || null)} />
                  <Info label="Yaratilgan" value={formatDate(card.created_at)} />
                  <Info label="Referallar" value={String(card.referral_count)} />
                  {p?.lost_reason && <Info label="Yo'qotish sababi" value={p.lost_reason} />}
                  <div className="col-span-2 sm:col-span-3">
                    <dt className="text-xs text-slate-400 mb-1">Teglar</dt>
                    <dd className="flex flex-wrap gap-1">
                      {p?.tags.length ? p.tags.map((t) => (
                        <span key={t} className="text-[11px] px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700">#{t}</span>
                      )) : <span className="text-slate-400">—</span>}
                    </dd>
                  </div>
                </dl>
              )}
            </div>

            {/* Tabs */}
            <div className="px-6 pt-3 flex gap-1 border-b border-slate-100 sticky top-0 bg-white z-10">
              {([
                ["timeline", `Faoliyat (${card.notes.length})`],
                ["tasks", `Vazifalar (${card.tasks.filter((t) => t.status === "open").length})`],
                ["inquiries", `So'rovlar (${card.inquiries.length})`],
                ["payments", `To'lovlar (${card.transactions.length})`],
              ] as [Tab, string][]).map(([key, label]) => (
                <button
                  key={key}
                  onClick={() => setTab(key)}
                  className={`text-sm px-3 py-2 -mb-px border-b-2 ${tab === key ? "border-indigo-600 text-indigo-700 font-semibold" : "border-transparent text-slate-500 hover:text-slate-800"}`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="px-6 py-4">
              {tab === "timeline" && (
                <div className="space-y-4">
                  <div className="space-y-2">
                    <textarea
                      className={inputCls + " min-h-20"}
                      placeholder="Izoh, qo'ng'iroq natijasi yoki uchrashuv xulosasi..."
                      value={noteText}
                      onChange={(e) => setNoteText(e.target.value)}
                    />
                    <div className="flex gap-2 justify-end">
                      <select className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" value={noteType} onChange={(e) => setNoteType(e.target.value)}>
                        {["note", "call", "meeting", "email"].map((k) => <option key={k} value={k}>{NOTE_TYPES[k].icon} {NOTE_TYPES[k].label}</option>)}
                      </select>
                      <button
                        disabled={busy || !noteText.trim()}
                        onClick={() => run(async () => { await addLeadNote(card.id, noteText.trim(), noteType); setNoteText(""); })}
                        className="text-sm px-4 py-1.5 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        Qo&apos;shish
                      </button>
                    </div>
                  </div>
                  <ol className="relative border-l border-slate-200 ml-2 space-y-4">
                    {card.notes.length === 0 && <li className="ml-4 text-sm text-slate-400">Hali faoliyat yo&apos;q</li>}
                    {card.notes.map((n) => (
                      <li key={n.id} className="ml-4 group">
                        <span className="absolute -left-2.5 w-5 h-5 rounded-full bg-white border border-slate-200 flex items-center justify-center text-[10px]">
                          {NOTE_TYPES[n.note_type]?.icon || "•"}
                        </span>
                        <div className="text-xs text-slate-400 flex gap-2 items-center">
                          <span>{formatDate(n.created_at)}</span>
                          {n.author && <span>· {n.author}</span>}
                          <span>· {NOTE_TYPES[n.note_type]?.label || n.note_type}</span>
                          {["note", "call", "meeting", "email"].includes(n.note_type) && (
                            <button
                              onClick={() => window.confirm("Izohni o'chirasizmi?") && run(() => deleteLeadNote(n.id))}
                              className="opacity-0 group-hover:opacity-100 text-red-500 hover:text-red-700"
                            >
                              o&apos;chirish
                            </button>
                          )}
                        </div>
                        <div className="text-sm text-slate-800 whitespace-pre-wrap mt-0.5">
                          {n.note_type === "stage_change"
                            ? n.text.split(" → ").map(stageLabel).join(" → ")
                            : n.text}
                        </div>
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              {tab === "tasks" && (
                <div className="space-y-3">
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input className={inputCls} placeholder="Yangi vazifa..." value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
                    <input className={inputCls + " sm:w-56"} type="datetime-local" value={taskDue} onChange={(e) => setTaskDue(e.target.value)} />
                    <button
                      disabled={busy || !taskTitle.trim()}
                      onClick={() => run(async () => {
                        await createCrmTask({ title: taskTitle.trim(), user_id: card.id, due_at: fromLocalInput(taskDue), assigned_to_id: card.profile.assigned_to_id });
                        setTaskTitle("");
                        setTaskDue("");
                      })}
                      className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50 whitespace-nowrap"
                    >
                      + Vazifa
                    </button>
                  </div>
                  {card.tasks.length === 0 && <div className="text-sm text-slate-400">Vazifalar yo&apos;q</div>}
                  {card.tasks.map((t) => (
                    <div key={t.id} className="flex items-start gap-3 p-3 rounded-lg border border-slate-200">
                      <input
                        type="checkbox"
                        className="mt-1 h-4 w-4 accent-indigo-600"
                        checked={t.status === "done"}
                        onChange={() => run(() => updateCrmTask(t.id, { status: t.status === "done" ? "open" : "done" }))}
                      />
                      <div className="flex-1 min-w-0">
                        <div className={`text-sm font-medium ${t.status === "done" ? "line-through text-slate-400" : "text-slate-800"}`}>{t.title}</div>
                        <div className={`text-xs mt-0.5 ${t.is_overdue ? "text-red-600 font-semibold" : "text-slate-400"}`}>
                          {t.due_at ? formatDate(t.due_at) : "Muddatsiz"}
                          {t.is_overdue && " · muddati o'tgan"}
                          {t.assigned_to_name && ` · ${t.assigned_to_name}`}
                        </div>
                      </div>
                      <button onClick={() => window.confirm("Vazifani o'chirasizmi?") && run(() => deleteCrmTask(t.id))} className="text-xs text-slate-400 hover:text-red-600">✕</button>
                    </div>
                  ))}
                </div>
              )}

              {tab === "inquiries" && (
                <div className="space-y-2">
                  {card.inquiries.length === 0 && <div className="text-sm text-slate-400">So&apos;rovlar yo&apos;q</div>}
                  {card.inquiries.map((i) => (
                    <div key={i.id} className="p-3 rounded-lg border border-slate-200">
                      <div className="flex justify-between text-xs text-slate-400">
                        <span>#{i.id} · {i.channel || "telegram"}{i.detected_category ? ` · ${i.detected_category}` : ""}</span>
                        <span>{formatDate(i.created_at)}</span>
                      </div>
                      <div className="text-sm text-slate-800 mt-1 line-clamp-3">{i.question_text || "—"}</div>
                      <div className="flex gap-2 mt-2">
                        <span className={`text-[11px] px-2 py-0.5 rounded-full ${getStatusColor(i.status)}`}>{i.status}</span>
                        {i.risk_level && <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">risk: {i.risk_level}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {tab === "payments" && (
                <div className="space-y-4">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-xs text-slate-400 text-left">
                        <th className="py-1">#</th><th>Summa</th><th>Usul</th><th>Status</th><th>Sana</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {card.transactions.length === 0 && <tr><td colSpan={5} className="py-3 text-slate-400">To&apos;lovlar yo&apos;q</td></tr>}
                      {card.transactions.map((t) => (
                        <tr key={t.id}>
                          <td className="py-2 font-mono text-xs text-slate-400">{t.id}</td>
                          <td className="font-medium">{formatCurrency(t.amount)}</td>
                          <td className="text-slate-600">{t.payment_method}</td>
                          <td><span className={`text-[11px] px-2 py-0.5 rounded-full ${getStatusColor(t.payment_status)}`}>{t.payment_status}</span></td>
                          <td className="text-xs text-slate-500">{formatDate(t.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {card.appointments.length > 0 && (
                    <div>
                      <h4 className="text-xs font-semibold text-slate-500 uppercase mb-2">Uchrashuvlar</h4>
                      {card.appointments.map((a) => (
                        <div key={a.id} className="text-sm flex justify-between py-1.5 border-b border-slate-100">
                          <span>{formatDate(a.scheduled_at)} · {a.appointment_type}</span>
                          <span className={`text-[11px] px-2 py-0.5 rounded-full ${getStatusColor(a.status)}`}>{a.status}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="text-xs text-slate-500 mb-1 block">{label}</span>
      {children}
    </label>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-400">{label}</dt>
      <dd className="text-slate-800 font-medium truncate" title={value}>{value}</dd>
    </div>
  );
}
