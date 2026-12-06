"use client";

import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import {
  bulkMoveStage,
  downloadLeadsCsv,
  getCrmBoard,
  moveLeadStage,
  type CrmBoardFilters,
  type CrmLead,
} from "@/lib/api";
import {
  PIPELINE_STAGES,
  PLATFORM_LABELS,
  PRIORITIES,
  TEMPERATURE,
  formatCurrency,
  formatDate,
  getStatusColor,
  idleText,
  parseServerDate,
  practiceAreaLabel,
  priorityClass,
  priorityLabel,
  stageLabel,
} from "@/lib/utils";
import { useTeam } from "@/lib/use-team";
import LeadDrawer from "@/components/crm/lead-drawer";
import NewLeadModal from "@/components/crm/new-lead-modal";

type View = "board" | "table";

const selectCls =
  "text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-700 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500";

export default function CrmPage() {
  const team = useTeam();
  const [leads, setLeads] = useState<CrmLead[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<View>("board");
  const [filters, setFilters] = useState<CrmBoardFilters>({});
  const [searchText, setSearchText] = useState("");
  const [openLead, setOpenLead] = useState<number | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [dragId, setDragId] = useState<number | null>(null);
  const [dropStage, setDropStage] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkStage, setBulkStage] = useState("");
  const [error, setError] = useState("");

  const [reloadKey, setReloadKey] = useState(0);
  const load = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    let active = true;
    getCrmBoard(filters)
      .then((data) => {
        if (!active) return;
        setLeads(data);
        setError("");
      })
      .catch((e) => active && setError(e instanceof Error ? e.message : "Yuklashda xatolik"))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [filters, reloadKey]);

  // Debounced search
  useEffect(() => {
    const t = setTimeout(
      () => setFilters((f) => ((f.search || "") === searchText ? f : { ...f, search: searchText || undefined })),
      350
    );
    return () => clearTimeout(t);
  }, [searchText]);

  const columns = useMemo(() => {
    const known = new Set(PIPELINE_STAGES.map((s) => s.key));
    const cols = PIPELINE_STAGES.map((s) => ({ ...s, leads: leads.filter((l) => l.lead_status === s.key) }));
    const others = leads.filter((l) => !known.has(l.lead_status));
    if (others.length)
      cols.push({ key: "__other", label: "Boshqa", emoji: "📁", hint: "Bot tomonidan qo'yilgan boshqa statuslar.", todo: "", leads: others });
    return cols;
  }, [leads]);

  const totals = useMemo(() => {
    const pipeline = leads
      .filter((l) => !["closed_won", "closed_lost"].includes(l.lead_status))
      .reduce((s, l) => s + (l.deal_value || 0), 0);
    const overdueFollow = leads.filter((l) => l.next_follow_up_at && parseServerDate(l.next_follow_up_at) < new Date()).length;
    return {
      count: leads.length,
      pipeline,
      paid: leads.reduce((s, l) => s + l.total_paid, 0),
      overdueFollow,
      openTasks: leads.reduce((s, l) => s + l.open_tasks, 0),
    };
  }, [leads]);

  async function handleDrop(stage: string) {
    const id = dragId;
    setDragId(null);
    setDropStage(null);
    if (id == null || stage === "__other") return;
    const lead = leads.find((l) => l.id === id);
    if (!lead || lead.lead_status === stage) return;
    let reason: string | undefined;
    if (stage === "closed_lost") reason = window.prompt("Yo'qotish sababi (ixtiyoriy):") || undefined;
    const prev = leads;
    setLeads((ls) => ls.map((l) => (l.id === id ? { ...l, lead_status: stage } : l)));
    try {
      await moveLeadStage(id, stage, reason);
    } catch (e) {
      setLeads(prev);
      setError(e instanceof Error ? e.message : "Bosqichni o'zgartirib bo'lmadi");
    }
  }

  async function applyBulk() {
    if (!bulkStage || selected.size === 0) return;
    try {
      await bulkMoveStage(Array.from(selected), bulkStage);
      setSelected(new Set());
      setBulkStage("");
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  function toggle(id: number) {
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">CRM Pipeline</h1>
          <p className="text-sm text-slate-500 mt-1">Sotuv voronkasi, mijoz kartalari va bitimlar</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden">
            {(["board", "table"] as View[]).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                className={`text-sm px-3 py-2 ${view === v ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}
              >
                {v === "board" ? "🗂 Kanban" : "📋 Jadval"}
              </button>
            ))}
          </div>
          <button
            onClick={() => downloadLeadsCsv(filters).catch((e) => setError(e.message))}
            className="text-sm px-3 py-2 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
          >
            ⬇️ CSV eksport
          </button>
          <button onClick={() => setShowNew(true)} className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 font-medium">
            + Yangi lead
          </button>
        </div>
      </div>

      <HowItWorks />

      {/* KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <Kpi label="Leadlar" value={String(totals.count)} />
        <Kpi label="Ochiq bitimlar summasi" value={formatCurrency(totals.pipeline)} />
        <Kpi label="To'langan" value={formatCurrency(totals.paid)} />
        <Kpi label="Ochiq vazifalar" value={String(totals.openTasks)} />
        <Kpi label="Aloqa muddati o'tgan" value={String(totals.overdueFollow)} danger={totals.overdueFollow > 0} />
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row flex-wrap gap-2">
        <input
          className={selectCls + " sm:w-64"}
          placeholder="🔍 Ism, telefon, email, kompaniya..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
        <select className={selectCls} value={filters.platform || ""} onChange={(e) => setFilters({ ...filters, platform: e.target.value || undefined })}>
          <option value="">Barcha kanallar</option>
          {Object.entries(PLATFORM_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select
          className={selectCls}
          value={filters.assigned_to_id ?? ""}
          onChange={(e) => setFilters({ ...filters, assigned_to_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">Barcha xodimlar</option>
          {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
        <select className={selectCls} value={filters.priority || ""} onChange={(e) => setFilters({ ...filters, priority: e.target.value || undefined })}>
          <option value="">Har qanday muhimlik</option>
          {PRIORITIES.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
        </select>
        <input
          className={selectCls + " sm:w-40"}
          placeholder="#teg"
          defaultValue=""
          onKeyDown={(e) => {
            if (e.key === "Enter") setFilters({ ...filters, tag: (e.target as HTMLInputElement).value.replace("#", "") || undefined });
          }}
          onBlur={(e) => setFilters({ ...filters, tag: e.target.value.replace("#", "") || undefined })}
        />
      </div>

      {error && <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{error}</div>}

      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin h-8 w-8 border-4 border-indigo-500 border-t-transparent rounded-full" />
        </div>
      ) : view === "board" ? (
        <div className="flex gap-3 overflow-x-auto pb-4 -mx-1 px-1">
          {columns.map((col) => {
            const sum = col.leads.reduce((s, l) => s + (l.deal_value || 0), 0);
            return (
              <div
                key={col.key}
                onDragOver={(e) => { e.preventDefault(); setDropStage(col.key); }}
                onDragLeave={() => setDropStage((s) => (s === col.key ? null : s))}
                onDrop={() => handleDrop(col.key)}
                className={`w-72 shrink-0 rounded-xl border flex flex-col max-h-[calc(100vh-22rem)] min-h-64 transition ${
                  dropStage === col.key ? "border-indigo-400 bg-indigo-50/60" : "border-slate-200 bg-slate-100/60"
                }`}
              >
                <div className="px-3 py-2.5 border-b border-slate-200">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-700">{col.emoji} {col.label}</span>
                    <span className="text-xs bg-white border border-slate-200 text-slate-600 rounded-full px-2">{col.leads.length}</span>
                  </div>
                  {col.hint && <div className="text-[11px] text-slate-500 mt-0.5 leading-snug">{col.hint}</div>}
                  {sum > 0 && <div className="text-xs text-slate-500 mt-0.5">{formatCurrency(sum)}</div>}
                </div>
                <div className="p-2 space-y-2 overflow-y-auto flex-1">
                  {col.leads.map((l) => (
                    <div
                      key={l.id}
                      draggable
                      onDragStart={() => setDragId(l.id)}
                      onDragEnd={() => { setDragId(null); setDropStage(null); }}
                      onClick={() => setOpenLead(l.id)}
                      className={`bg-white rounded-lg border border-slate-200 border-l-4 p-3 cursor-pointer hover:shadow-md hover:border-indigo-300 transition ${
                        l.health === "danger" ? "border-l-red-500" : l.health === "warning" ? "border-l-amber-400" : "border-l-emerald-400"
                      } ${dragId === l.id ? "opacity-40" : ""}`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-sm font-medium text-slate-900 truncate">
                          {l.temperature && <span title={TEMPERATURE[l.temperature].help}>{TEMPERATURE[l.temperature].icon} </span>}
                          {l.full_name || "Nomsiz"}
                        </div>
                        {l.priority !== "normal" && (
                          <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold shrink-0 ${priorityClass(l.priority)}`}>
                            {priorityLabel(l.priority)}
                          </span>
                        )}
                      </div>
                      {practiceAreaLabel(l.practice_area) && (
                        <div className="text-[11px] text-slate-500 mt-0.5">⚖️ {practiceAreaLabel(l.practice_area)}</div>
                      )}
                      <div className="text-xs text-slate-500 mt-0.5 truncate">
                        {l.phone_number || (l.instagram_username ? `@${l.instagram_username}` : PLATFORM_LABELS[l.platform] || l.platform)}
                      </div>
                      {l.tags.length > 0 && (
                        <div className="flex flex-wrap gap-1 mt-2">
                          {l.tags.slice(0, 3).map((t) => (
                            <span key={t} className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700">#{t}</span>
                          ))}
                        </div>
                      )}
                      <div className="flex items-center justify-between mt-2 text-[11px] text-slate-400">
                        <span>{l.deal_value ? formatCurrency(l.deal_value) : PLATFORM_LABELS[l.platform] || l.platform}</span>
                        <span className="flex gap-2">
                          {l.open_tasks > 0 && <span title="Ochiq vazifalar">✅ {l.open_tasks}</span>}
                          {l.inquiry_count > 0 && <span title="So'rovlar">💬 {l.inquiry_count}</span>}
                        </span>
                      </div>
                      {l.assigned_to_name && <div className="text-[11px] text-slate-500 mt-1">👤 {l.assigned_to_name}</div>}
                      {!["closed_won", "closed_lost"].includes(l.lead_status) && (
                        <div className="mt-2 pt-2 border-t border-slate-100 text-[11px]">
                          {l.next_task ? (
                            <div className={l.next_task.is_overdue ? "text-red-600 font-semibold" : "text-slate-600"}>
                              🧭 {l.next_task.title}
                              {l.next_task.due_at && ` · ${formatDate(l.next_task.due_at)}`}
                            </div>
                          ) : l.needs_next_step ? (
                            <div className="text-amber-700">⚠️ Keyingi qadam belgilanmagan</div>
                          ) : null}
                          {l.health !== "ok" && (
                            <div className={l.health === "danger" ? "text-red-600" : "text-amber-700"}>⏱ {idleText(l.days_idle)}</div>
                          )}
                        </div>
                      )}
                      {l.next_follow_up_at && (
                        <div className={`text-[11px] mt-1 ${parseServerDate(l.next_follow_up_at) < new Date() ? "text-red-600 font-semibold" : "text-slate-500"}`}>
                          ⏰ {formatDate(l.next_follow_up_at)}
                        </div>
                      )}
                    </div>
                  ))}
                  {col.leads.length === 0 && <div className="text-xs text-slate-400 text-center py-6">Bo&apos;sh</div>}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
          {selected.size > 0 && (
            <div className="flex flex-wrap items-center gap-2 px-4 py-2.5 bg-indigo-50 border-b border-indigo-100 text-sm">
              <span className="font-medium text-indigo-800">{selected.size} ta tanlandi</span>
              <select className={selectCls + " py-1"} value={bulkStage} onChange={(e) => setBulkStage(e.target.value)}>
                <option value="">Bosqichga o&apos;tkazish...</option>
                {PIPELINE_STAGES.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
              </select>
              <button disabled={!bulkStage} onClick={applyBulk} className="px-3 py-1 rounded-lg bg-indigo-600 text-white disabled:opacity-50">Qo&apos;llash</button>
              <button onClick={() => setSelected(new Set())} className="px-3 py-1 text-slate-600">Bekor</button>
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs uppercase tracking-wider text-slate-600">
                  <th className="px-3 py-3 w-8">
                    <input
                      type="checkbox"
                      className="accent-indigo-600"
                      checked={leads.length > 0 && selected.size === leads.length}
                      onChange={(e) => setSelected(e.target.checked ? new Set(leads.map((l) => l.id)) : new Set())}
                    />
                  </th>
                  <th className="text-left px-3 py-3">Mijoz</th>
                  <th className="text-left px-3 py-3">Bosqich</th>
                  <th className="text-left px-3 py-3">Muhimlik</th>
                  <th className="text-left px-3 py-3">Bitim</th>
                  <th className="text-left px-3 py-3">To&apos;langan</th>
                  <th className="text-left px-3 py-3">Mas&apos;ul</th>
                  <th className="text-left px-3 py-3">Keyingi aloqa</th>
                  <th className="text-left px-3 py-3">Kanal</th>
                  <th className="text-left px-3 py-3">Sana</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {leads.length === 0 && (
                  <tr><td colSpan={10} className="text-center py-16 text-slate-400">Lead topilmadi</td></tr>
                )}
                {leads.map((l) => (
                  <tr key={l.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpenLead(l.id)}>
                    <td className="px-3 py-3" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" className="accent-indigo-600" checked={selected.has(l.id)} onChange={() => toggle(l.id)} />
                    </td>
                    <td className="px-3 py-3">
                      <div className="font-medium text-slate-900">{l.full_name || "—"}</div>
                      <div className="text-xs text-slate-400">{l.phone_number || l.email || (l.instagram_username ? `@${l.instagram_username}` : `#${l.id}`)}</div>
                    </td>
                    <td className="px-3 py-3">
                      <span className={`text-xs px-2.5 py-1 rounded-full font-semibold whitespace-nowrap ${getStatusColor(l.lead_status)}`}>{stageLabel(l.lead_status)}</span>
                    </td>
                    <td className="px-3 py-3">
                      <span className={`text-[11px] px-2 py-0.5 rounded ${priorityClass(l.priority)}`}>{priorityLabel(l.priority)}</span>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">{l.deal_value ? formatCurrency(l.deal_value) : "—"}</td>
                    <td className="px-3 py-3 whitespace-nowrap">{l.total_paid ? formatCurrency(l.total_paid) : "—"}</td>
                    <td className="px-3 py-3 text-slate-600">{l.assigned_to_name || "—"}</td>
                    <td className={`px-3 py-3 text-xs whitespace-nowrap ${l.next_follow_up_at && parseServerDate(l.next_follow_up_at) < new Date() ? "text-red-600 font-semibold" : "text-slate-500"}`}>
                      {formatDate(l.next_follow_up_at)}
                    </td>
                    <td className="px-3 py-3 text-xs text-slate-600">{PLATFORM_LABELS[l.platform] || l.platform}</td>
                    <td className="px-3 py-3 text-xs text-slate-500 whitespace-nowrap">{formatDate(l.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <LeadDrawer key={openLead ?? "none"} leadId={openLead} team={team} onClose={() => setOpenLead(null)} onChanged={load} />
      <NewLeadModal
        open={showNew}
        team={team}
        onClose={() => setShowNew(false)}
        onCreated={(id) => {
          setShowNew(false);
          load();
          setOpenLead(id);
        }}
      />
    </div>
  );
}

const GUIDE_KEY = "yurist_crm_guide_hidden";
const guideListeners = new Set<() => void>();

function useGuideHidden(): [boolean, (v: boolean) => void] {
  const hidden = useSyncExternalStore(
    (cb) => {
      guideListeners.add(cb);
      return () => guideListeners.delete(cb);
    },
    () => localStorage.getItem(GUIDE_KEY) === "1",
    () => true
  );
  const set = (v: boolean) => {
    if (v) localStorage.setItem(GUIDE_KEY, "1");
    else localStorage.removeItem(GUIDE_KEY);
    guideListeners.forEach((cb) => cb());
  };
  return [hidden, set];
}

function HowItWorks() {
  const [hidden, setHidden] = useGuideHidden();
  if (hidden) {
    return (
      <button onClick={() => setHidden(false)} className="text-xs text-indigo-600 hover:underline">
        ❓ CRM qanday ishlaydi?
      </button>
    );
  }
  const steps = [
    { icon: "1️⃣", title: "Mijoz keladi", text: "Telegram, Instagram yoki qo'lda qo'shilgan har bir murojaat \"Yangi murojaat\" ustuniga tushadi." },
    { icon: "2️⃣", title: "Kartani suring", text: "Mijoz bilan ish oldinga siljisa, kartani keyingi ustunga sudrab o'tkazing." },
    { icon: "3️⃣", title: "Keyingi qadamni belgilang", text: "Kartani oching → \"Keyingi qadam\": nima qilish va qachonligini 2 bosishda tanlang." },
    { icon: "4️⃣", title: "Har kuni \"Bugun\"ni oching", text: "Tizim o'zi kimga qo'ng'iroq qilish, kim unutilganini ko'rsatadi." },
  ];
  return (
    <div className="rounded-xl border border-indigo-100 bg-indigo-50/60 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="font-semibold text-indigo-900 text-sm">👋 CRM 4 qadamda</div>
        <button onClick={() => setHidden(true)} className="text-xs text-indigo-600 hover:underline shrink-0">Yashirish</button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
        {steps.map((s) => (
          <div key={s.title} className="bg-white rounded-lg border border-indigo-100 p-3">
            <div className="text-sm font-medium text-slate-800">{s.icon} {s.title}</div>
            <div className="text-xs text-slate-500 mt-1 leading-relaxed">{s.text}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-3 text-[11px] text-slate-600">
        <span><b className="text-emerald-600">▌</b> yashil chiziq — hammasi joyida</span>
        <span><b className="text-amber-500">▌</b> sariq — 3+ kun jim</span>
        <span><b className="text-red-500">▌</b> qizil — 7+ kun jim, unutilyapti</span>
        <span>🔥 issiq · 🙂 iliq · ❄️ sovuq mijoz</span>
      </div>
    </div>
  );
}

function Kpi({ label, value, danger }: { label: string; value: string; danger?: boolean }) {
  return (
    <div className={`rounded-xl border p-4 bg-white ${danger ? "border-red-200" : "border-slate-200"}`}>
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-lg font-bold mt-1 ${danger ? "text-red-600" : "text-slate-900"}`}>{value}</div>
    </div>
  );
}
