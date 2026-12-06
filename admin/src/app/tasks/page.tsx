"use client";

import { useCallback, useEffect, useState } from "react";
import {
  createCrmTask,
  deleteCrmTask,
  getCrmBoard,
  getCrmTasks,
  updateCrmTask,
  type CrmLead,
  type CrmTask,
} from "@/lib/api";
import { PRIORITIES, formatDate, fromLocalInput, priorityClass, priorityLabel } from "@/lib/utils";
import { useTeam } from "@/lib/use-team";
import LeadDrawer from "@/components/crm/lead-drawer";

type Scope = "open" | "overdue" | "today" | "upcoming" | "done" | "all";

const SCOPES: { key: Scope; label: string }[] = [
  { key: "open", label: "Ochiq" },
  { key: "overdue", label: "Muddati o'tgan" },
  { key: "today", label: "Bugun" },
  { key: "upcoming", label: "Kelgusi" },
  { key: "done", label: "Bajarilgan" },
  { key: "all", label: "Barchasi" },
];

const inputCls =
  "w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500";

export default function TasksPage() {
  const team = useTeam();
  const [tasks, setTasks] = useState<CrmTask[]>([]);
  const [leads, setLeads] = useState<CrmLead[]>([]);
  const [scope, setScope] = useState<Scope>("open");
  const [assignee, setAssignee] = useState<number | "">("");
  const [loading, setLoading] = useState(true);
  const [openLead, setOpenLead] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ title: "", description: "", due: "", priority: "normal", user_id: "", assigned_to_id: "" });

  const [reloadKey, setReloadKey] = useState(0);
  const load = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    let active = true;
    const params: { task_status?: string; due?: string; assigned_to_id?: number | "" } = { assigned_to_id: assignee };
    if (scope === "open" || scope === "done") params.task_status = scope;
    else if (scope !== "all") params.due = scope;
    getCrmTasks(params)
      .then((data) => {
        if (!active) return;
        setTasks(data);
        setError("");
      })
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [scope, assignee, reloadKey]);
  useEffect(() => { getCrmBoard({}).then(setLeads).catch(() => setLeads([])); }, []);

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.title.trim()) return;
    await act(async () => {
      await createCrmTask({
        title: form.title.trim(),
        description: form.description || undefined,
        due_at: fromLocalInput(form.due),
        priority: form.priority,
        user_id: form.user_id ? Number(form.user_id) : null,
        assigned_to_id: form.assigned_to_id ? Number(form.assigned_to_id) : null,
      });
      setForm({ title: "", description: "", due: "", priority: "normal", user_id: "", assigned_to_id: "" });
    });
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Vazifalar</h1>
        <p className="text-sm text-slate-500 mt-1">Qayta aloqa, eslatmalar va yuristlar topshiriqlari</p>
      </div>

      <form onSubmit={submit} className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-3 xl:grid-cols-6 gap-2">
        <input className={inputCls + " md:col-span-3 xl:col-span-2"} placeholder="Vazifa nomi *" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        <input className={inputCls} type="datetime-local" value={form.due} onChange={(e) => setForm({ ...form, due: e.target.value })} />
        <select className={inputCls} value={form.user_id} onChange={(e) => setForm({ ...form, user_id: e.target.value })}>
          <option value="">Lead (ixtiyoriy)</option>
          {leads.map((l) => <option key={l.id} value={l.id}>{l.full_name || `#${l.id}`}{l.phone_number ? ` · ${l.phone_number}` : ""}</option>)}
        </select>
        <select className={inputCls} value={form.assigned_to_id} onChange={(e) => setForm({ ...form, assigned_to_id: e.target.value })}>
          <option value="">Mas&apos;ul (ixtiyoriy)</option>
          {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
        <div className="flex gap-2">
          <select className={inputCls} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
            {PRIORITIES.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
          <button disabled={!form.title.trim()} className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50 whitespace-nowrap">+ Qo&apos;shish</button>
        </div>
        <input className={inputCls + " md:col-span-3 xl:col-span-6"} placeholder="Tavsif (ixtiyoriy)" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
      </form>

      <div className="flex flex-col sm:flex-row gap-2 sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-1">
          {SCOPES.map((s) => (
            <button
              key={s.key}
              onClick={() => setScope(s.key)}
              className={`text-sm px-3 py-1.5 rounded-lg ${scope === s.key ? "bg-indigo-600 text-white" : "bg-white border border-slate-200 text-slate-600 hover:bg-slate-50"}`}
            >
              {s.label}
            </button>
          ))}
        </div>
        <select
          className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-700"
          value={assignee}
          onChange={(e) => setAssignee(e.target.value ? Number(e.target.value) : "")}
        >
          <option value="">Barcha xodimlar</option>
          {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
      </div>

      {error && <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{error}</div>}

      <div className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100">
        {loading ? (
          <div className="flex justify-center py-16">
            <div className="animate-spin h-6 w-6 border-4 border-indigo-500 border-t-transparent rounded-full" />
          </div>
        ) : tasks.length === 0 ? (
          <div className="text-center py-16 text-slate-400">Vazifalar yo&apos;q 🎉</div>
        ) : (
          tasks.map((t) => (
            <div key={t.id} className="flex items-start gap-3 px-4 py-3 hover:bg-slate-50">
              <input
                type="checkbox"
                className="mt-1 h-4 w-4 accent-indigo-600"
                checked={t.status === "done"}
                onChange={() => act(() => updateCrmTask(t.id, { status: t.status === "done" ? "open" : "done" }))}
              />
              <div className="flex-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`text-sm font-medium ${t.status === "done" ? "line-through text-slate-400" : "text-slate-900"}`}>{t.title}</span>
                  <span className={`text-[10px] px-1.5 py-0.5 rounded ${priorityClass(t.priority)}`}>{priorityLabel(t.priority)}</span>
                  {t.is_overdue && <span className="text-[10px] px-1.5 py-0.5 rounded bg-red-600 text-white">Muddati o&apos;tgan</span>}
                </div>
                {t.description && <div className="text-xs text-slate-500 mt-0.5">{t.description}</div>}
                <div className="text-xs text-slate-400 mt-1 flex flex-wrap gap-x-3">
                  <span>⏰ {t.due_at ? formatDate(t.due_at) : "Muddatsiz"}</span>
                  {t.assigned_to_name && <span>👤 {t.assigned_to_name}</span>}
                  {t.user_id && (
                    <button onClick={() => setOpenLead(t.user_id)} className="text-indigo-600 hover:underline">
                      🧾 {t.lead_name || `Lead #${t.user_id}`}
                    </button>
                  )}
                  {t.completed_at && <span>✔ {formatDate(t.completed_at)}</span>}
                </div>
              </div>
              <button
                onClick={() => window.confirm("Vazifani o'chirasizmi?") && act(() => deleteCrmTask(t.id))}
                className="text-xs text-slate-400 hover:text-red-600"
                aria-label="O'chirish"
              >
                ✕
              </button>
            </div>
          ))
        )}
      </div>

      <LeadDrawer key={openLead ?? "none"} leadId={openLead} team={team} onClose={() => setOpenLead(null)} onChanged={load} />
    </div>
  );
}
