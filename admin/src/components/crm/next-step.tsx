"use client";

import { useState } from "react";
import { createCrmTask } from "@/lib/api";
import { DUE_PRESETS, STEP_TYPES } from "@/lib/utils";

interface Props {
  leadId: number;
  assignedToId?: number | null;
  compact?: boolean;
  onCreated?: () => void;
}

/**
 * "Next step" picker: choose WHAT (call, message, meeting, docs) and WHEN
 * (today, tomorrow, in 3 days, in a week) — two clicks, no date typing.
 */
export default function NextStep({ leadId, assignedToId, compact, onCreated }: Props) {
  const [type, setType] = useState(STEP_TYPES[0].key);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");

  async function create(presetKey: string) {
    const preset = DUE_PRESETS.find((p) => p.key === presetKey);
    const step = STEP_TYPES.find((s) => s.key === type);
    if (!preset || !step) return;
    setBusy(true);
    setError("");
    try {
      await createCrmTask({
        title: note.trim() ? `${step.label}: ${note.trim()}` : step.label,
        user_id: leadId,
        due_at: preset.at().toISOString(),
        assigned_to_id: assignedToId ?? null,
      });
      setNote("");
      setDone(`✓ ${step.label} — ${preset.label.toLowerCase()}`);
      onCreated?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {STEP_TYPES.map((s) => (
          <button
            key={s.key}
            type="button"
            onClick={() => setType(s.key)}
            className={`text-xs px-2.5 py-1.5 rounded-lg border transition ${
              type === s.key ? "bg-indigo-600 border-indigo-600 text-white" : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
            }`}
          >
            {s.icon} {s.label}
          </button>
        ))}
      </div>
      {!compact && (
        <input
          className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
          placeholder="Qo'shimcha izoh (ixtiyoriy): masalan, shartnoma loyihasi haqida"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-slate-500 mr-1">Qachon?</span>
        {DUE_PRESETS.map((p) => (
          <button
            key={p.key}
            type="button"
            disabled={busy}
            onClick={() => create(p.key)}
            className="text-xs px-2.5 py-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
          >
            {p.label}
          </button>
        ))}
      </div>
      {done && <div className="text-xs text-emerald-700">{done}</div>}
      {error && <div className="text-xs text-red-600">{error}</div>}
    </div>
  );
}
