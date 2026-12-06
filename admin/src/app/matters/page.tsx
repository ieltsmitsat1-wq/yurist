"use client";

import { useEffect, useState } from "react";
import {
  createCrmMatter,
  deleteCrmMatter,
  getCrmBoard,
  getCrmMatters,
  updateCrmMatter,
  type CrmLead,
  type CrmMatter,
  type CrmMatterInput,
} from "@/lib/api";
import { useTeam } from "@/lib/use-team";
import { formatDate } from "@/lib/utils";

const EMPTY: CrmMatterInput = {
  user_id: 0,
  title: "",
  case_number: null,
  court: null,
  status: "open",
  next_date: null,
  next_date_label: "Sud majlisi",
  notes: null,
  assigned_to_id: null,
};

/** ISO -> value for <input type="datetime-local"> in local time. */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function MattersPage() {
  const team = useTeam();
  const [items, setItems] = useState<CrmMatter[]>([]);
  const [filter, setFilter] = useState<"open" | "closed">("open");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<{ id: number | null; form: CrmMatterInput; leadName: string } | null>(null);

  useEffect(() => {
    let active = true;
    getCrmMatters({ status: filter })
      .then((data) => active && setItems(data))
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [filter]);

  async function reload() {
    setItems(await getCrmMatters({ status: filter }));
  }

  async function save() {
    if (!editing) return;
    const { id, form } = editing;
    if (!form.user_id || !form.title.trim()) {
      setError("Mijozni tanlang va ish nomini yozing.");
      return;
    }
    try {
      setError("");
      if (id) await updateCrmMatter(id, form);
      else await createCrmMatter(form);
      setEditing(null);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  async function remove(m: CrmMatter) {
    if (!window.confirm(`"${m.title}" ishini o'chirasizmi?`)) return;
    await deleteCrmMatter(m.id);
    await reload();
  }

  async function toggleStatus(m: CrmMatter) {
    const { id, lead_name, assigned_to_name, is_overdue, is_soon, ...rest } = m;
    void lead_name; void assigned_to_name; void is_overdue; void is_soon;
    await updateCrmMatter(id, { ...rest, status: m.status === "open" ? "closed" : "open" });
    await reload();
  }

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Ishlar va muddatlar</h1>
          <p className="text-sm text-slate-500">Har bir mijozning ishi, sud majlisi va muhim sanalari. Yaqin sanalar tepada.</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border border-slate-200">
            {(["open", "closed"] as const).map((s) => (
              <button
                key={s}
                onClick={() => setFilter(s)}
                className={`px-3 py-2 text-sm ${filter === s ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}
              >
                {s === "open" ? "Ochiq" : "Yopilgan"}
              </button>
            ))}
          </div>
          <button
            onClick={() => setEditing({ id: null, form: { ...EMPTY }, leadName: "" })}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            + Yangi ish
          </button>
        </div>
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-600">{error}</div>}

      <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
        {loading ? (
          <div className="px-5 py-6 text-sm text-slate-400">Yuklanmoqda...</div>
        ) : items.length === 0 ? (
          <div className="px-5 py-6 text-sm text-slate-400">Hozircha ish yo‘q. “+ Yangi ish” tugmasini bosing.</div>
        ) : (
          items.map((m) => (
            <div key={m.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold text-slate-900">
                  {m.title}
                  {m.case_number && <span className="ml-2 font-mono text-xs font-normal text-slate-400">№ {m.case_number}</span>}
                </div>
                <div className="truncate text-xs text-slate-500">
                  👤 {m.lead_name || "Mijoz"}
                  {m.court && ` · 🏛 ${m.court}`}
                  {m.assigned_to_name && ` · Mas’ul: ${m.assigned_to_name}`}
                </div>
              </div>
              <div
                className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                  m.is_overdue
                    ? "bg-red-50 text-red-700"
                    : m.is_soon
                      ? "bg-amber-50 text-amber-700"
                      : "bg-slate-100 text-slate-600"
                }`}
              >
                {m.next_date ? `${m.next_date_label || "Sana"}: ${formatDate(m.next_date)}` : "Sana belgilanmagan"}
              </div>
              <div className="flex gap-1 text-xs">
                <button
                  onClick={() => setEditing({ id: m.id, form: { ...m }, leadName: m.lead_name || "" })}
                  className="rounded-md px-2 py-1 text-indigo-600 hover:bg-indigo-50"
                >
                  Tahrirlash
                </button>
                <button onClick={() => toggleStatus(m)} className="rounded-md px-2 py-1 text-slate-600 hover:bg-slate-100">
                  {m.status === "open" ? "Yopish" : "Qayta ochish"}
                </button>
                <button onClick={() => remove(m)} className="rounded-md px-2 py-1 text-red-500 hover:bg-red-50">
                  O‘chirish
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {editing && (
        <MatterForm
          state={editing}
          team={team.map((t) => ({ id: t.id, name: t.name }))}
          onChange={setEditing}
          onCancel={() => setEditing(null)}
          onSave={save}
        />
      )}
    </div>
  );
}

function MatterForm({
  state,
  team,
  onChange,
  onCancel,
  onSave,
}: {
  state: { id: number | null; form: CrmMatterInput; leadName: string };
  team: { id: number; name: string }[];
  onChange: (s: { id: number | null; form: CrmMatterInput; leadName: string }) => void;
  onCancel: () => void;
  onSave: () => void;
}) {
  const { form } = state;
  const [query, setQuery] = useState(state.leadName);
  const [results, setResults] = useState<CrmLead[]>([]);
  const set = (patch: Partial<CrmMatterInput>) => onChange({ ...state, form: { ...form, ...patch } });

  useEffect(() => {
    if (!query.trim() || query === state.leadName) return;
    const timer = window.setTimeout(() => {
      getCrmBoard({ search: query.trim() })
        .then((leads) => setResults(leads.slice(0, 8)))
        .catch(() => setResults([]));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, state.leadName]);

  const input = "h-9 w-full rounded-lg border border-slate-300 px-3 text-sm";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onCancel}>
      <div className="w-full max-w-lg space-y-3 rounded-2xl bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold text-slate-900">{state.id ? "Ishni tahrirlash" : "Yangi ish"}</h2>

        <label className="relative block text-xs text-slate-500">
          Mijoz *
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ism yoki telefon bo‘yicha qidiring..."
            className={input}
          />
          {results.length > 0 && (
            <div className="absolute z-10 mt-1 w-full overflow-hidden rounded-lg border border-slate-200 bg-white shadow">
              {results.map((lead) => (
                <button
                  key={lead.id}
                  type="button"
                  onClick={() => {
                    const name = lead.full_name || lead.phone_number || `#${lead.id}`;
                    setResults([]);
                    setQuery(name);
                    onChange({ ...state, leadName: name, form: { ...form, user_id: lead.id } });
                  }}
                  className="block w-full px-3 py-2 text-left text-sm hover:bg-slate-50"
                >
                  {lead.full_name || "Mijoz"} <span className="text-xs text-slate-400">{lead.phone_number}</span>
                </button>
              ))}
            </div>
          )}
        </label>

        <label className="block text-xs text-slate-500">
          Ish nomi *
          <input value={form.title} onChange={(e) => set({ title: e.target.value })} placeholder="Masalan: Aliment undirish" className={input} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs text-slate-500">
            Ish raqami
            <input value={form.case_number ?? ""} onChange={(e) => set({ case_number: e.target.value || null })} className={input} />
          </label>
          <label className="block text-xs text-slate-500">
            Sud / organ
            <input value={form.court ?? ""} onChange={(e) => set({ court: e.target.value || null })} className={input} />
          </label>
          <label className="block text-xs text-slate-500">
            Sana nomi
            <input
              value={form.next_date_label ?? ""}
              onChange={(e) => set({ next_date_label: e.target.value || null })}
              placeholder="Sud majlisi"
              className={input}
            />
          </label>
          <label className="block text-xs text-slate-500">
            Sana va vaqt
            <input
              type="datetime-local"
              value={toLocalInput(form.next_date)}
              onChange={(e) => set({ next_date: e.target.value ? new Date(e.target.value).toISOString() : null })}
              className={input}
            />
          </label>
        </div>
        <label className="block text-xs text-slate-500">
          Mas’ul
          <select
            value={form.assigned_to_id ?? ""}
            onChange={(e) => set({ assigned_to_id: e.target.value ? Number(e.target.value) : null })}
            className={`${input} bg-white`}
          >
            <option value="">— Biriktirilmagan —</option>
            {team.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-xs text-slate-500">
          Izoh
          <textarea
            value={form.notes ?? ""}
            onChange={(e) => set({ notes: e.target.value || null })}
            rows={3}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <div className="flex justify-end gap-2 pt-1">
          <button onClick={onCancel} className="rounded-lg px-4 py-2 text-sm text-slate-600 hover:bg-slate-100">
            Bekor qilish
          </button>
          <button onClick={onSave} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700">
            Saqlash
          </button>
        </div>
      </div>
    </div>
  );
}
