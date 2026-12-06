"use client";

import { useState } from "react";
import { createCrmLead, type SystemAccessItem } from "@/lib/api";
import { PIPELINE_STAGES, PRIORITIES } from "@/lib/utils";

const inputCls =
  "w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500";

interface Props {
  open: boolean;
  team: SystemAccessItem[];
  onClose: () => void;
  onCreated: (id: number) => void;
}

const EMPTY = {
  full_name: "",
  phone_number: "",
  email: "",
  company: "",
  source: "",
  tags: "",
  deal: "",
  priority: "normal" as "low" | "normal" | "high",
  lead_status: "new",
  language: "uz",
  assigned_to_id: "",
  note: "",
};

export default function NewLeadModal({ open, team, onClose, onCreated }: Props) {
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const deal = f.deal.trim() ? Number(f.deal.replace(/\s/g, "")) : undefined;
      const res = await createCrmLead({
        full_name: f.full_name.trim(),
        phone_number: f.phone_number || undefined,
        email: f.email || undefined,
        company: f.company || undefined,
        source: f.source || undefined,
        tags: f.tags,
        deal_value: deal !== undefined && !Number.isNaN(deal) ? deal : undefined,
        priority: f.priority,
        lead_status: f.lead_status,
        language: f.language,
        assigned_to_id: f.assigned_to_id ? Number(f.assigned_to_id) : undefined,
        note: f.note || undefined,
      });
      setF(EMPTY);
      onCreated(res.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Xatolik");
    } finally {
      setBusy(false);
    }
  }

  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setF({ ...f, [k]: e.target.value });

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} />
      <form onSubmit={submit} className="relative bg-white rounded-xl shadow-2xl w-full max-w-xl max-h-[90vh] overflow-y-auto p-6 space-y-4">
        <div className="flex justify-between items-center">
          <h2 className="text-lg font-bold text-slate-900">Yangi lead qo&apos;shish</h2>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700">✕</button>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <input required className={inputCls + " sm:col-span-2"} placeholder="To'liq ism *" value={f.full_name} onChange={set("full_name")} />
          <input className={inputCls} placeholder="Telefon (+998...)" value={f.phone_number} onChange={set("phone_number")} />
          <input className={inputCls} type="email" placeholder="Email" value={f.email} onChange={set("email")} />
          <input className={inputCls} placeholder="Kompaniya" value={f.company} onChange={set("company")} />
          <input className={inputCls} placeholder="Manba (reklama, tavsiya...)" value={f.source} onChange={set("source")} />
          <input className={inputCls} placeholder="Teglar: oilaviy, vip" value={f.tags} onChange={set("tags")} />
          <input className={inputCls} inputMode="numeric" placeholder="Bitim summasi (so'm)" value={f.deal} onChange={set("deal")} />
          <select className={inputCls} value={f.lead_status} onChange={set("lead_status")}>
            {PIPELINE_STAGES.map((s) => <option key={s.key} value={s.key}>{s.emoji} {s.label}</option>)}
          </select>
          <select className={inputCls} value={f.priority} onChange={set("priority")}>
            {PRIORITIES.map((p) => <option key={p.key} value={p.key}>Muhimlik: {p.label}</option>)}
          </select>
          <select className={inputCls} value={f.assigned_to_id} onChange={set("assigned_to_id")}>
            <option value="">Mas&apos;ul: tayinlanmagan</option>
            {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <select className={inputCls} value={f.language} onChange={set("language")}>
            <option value="uz">O&apos;zbekcha</option>
            <option value="ru">Ruscha</option>
          </select>
          <textarea className={inputCls + " sm:col-span-2 min-h-20"} placeholder="Izoh (ixtiyoriy)" value={f.note} onChange={set("note")} />
        </div>
        {error && <div className="text-sm text-red-600">{error}</div>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="text-sm px-4 py-2 rounded-lg border border-slate-300 text-slate-600 hover:bg-slate-50">Bekor qilish</button>
          <button disabled={busy || !f.full_name.trim()} className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50">
            {busy ? "Saqlanmoqda..." : "Qo'shish"}
          </button>
        </div>
      </form>
    </div>
  );
}
