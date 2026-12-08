"use client";

import { useCallback, useEffect, useState } from "react";
import {
  getLawyerRequestStats,
  getLawyerRequests,
  updateLawyerRequest,
  type LawyerRequest,
  type LawyerRequestStats,
  type LawyerRequestStatus,
} from "@/lib/api";
import { formatDate } from "@/lib/utils";

const STATUS_META: Record<LawyerRequestStatus, { label: string; cls: string }> = {
  new: { label: "Yangi", cls: "bg-indigo-50 text-indigo-700" },
  accepted: { label: "Qabul qilingan", cls: "bg-emerald-50 text-emerald-700" },
  called: { label: "Bog'lanildi", cls: "bg-sky-50 text-sky-700" },
  rejected: { label: "Rad etilgan", cls: "bg-red-50 text-red-700" },
  closed: { label: "Yopilgan", cls: "bg-slate-100 text-slate-600" },
};
const STATUS_ORDER: LawyerRequestStatus[] = ["new", "accepted", "called", "rejected", "closed"];

/** Next actions offered for each status. */
const ACTIONS: Record<LawyerRequestStatus, LawyerRequestStatus[]> = {
  new: ["accepted", "called", "rejected"],
  accepted: ["called", "closed"],
  called: ["closed"],
  rejected: ["new"],
  closed: ["new"],
};
const ACTION_LABEL: Record<LawyerRequestStatus, string> = {
  new: "Qayta ochish",
  accepted: "Qabul qilish",
  called: "Bog'lanildi",
  rejected: "Rad etish",
  closed: "Yopish",
};

function formatMinutes(min: number | null): string {
  if (min === null) return "—";
  if (min < 60) return `${Math.round(min)} daq`;
  const h = min / 60;
  return h < 24 ? `${h.toFixed(1)} soat` : `${(h / 24).toFixed(1)} kun`;
}

export default function LawyerRequestsPage() {
  const [filter, setFilter] = useState<LawyerRequestStatus | "all">("new");
  const [items, setItems] = useState<LawyerRequest[]>([]);
  const [stats, setStats] = useState<LawyerRequestStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const fetchAll = useCallback(
    () =>
      Promise.all([
        getLawyerRequests(filter === "all" ? {} : { status: filter }),
        getLawyerRequestStats(),
      ]),
    [filter]
  );

  async function load() {
    const [list, s] = await fetchAll();
    setItems(list);
    setStats(s);
  }

  useEffect(() => {
    let active = true;
    fetchAll()
      .then(([list, s]) => {
        if (!active) return;
        setItems(list);
        setStats(s);
      })
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [fetchAll]);

  async function changeStatus(r: LawyerRequest, status: LawyerRequestStatus, notify: boolean) {
    if (status === "rejected" && !window.confirm(`№${r.id} murojaatni rad etasizmi?`)) return;
    try {
      setError("");
      const updated = await updateLawyerRequest(r.id, { status, notify_client: notify });
      setNotice(
        `№${r.id}: ${STATUS_META[status].label}` +
          (notify ? (updated.client_notified ? " — mijozga xabar yuborildi" : " — mijozga xabar yuborilmadi") : "")
      );
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  async function saveNote(r: LawyerRequest, note: string) {
    try {
      setError("");
      await updateLawyerRequest(r.id, { lawyer_note: note || null });
      setNotice(`№${r.id}: izoh saqlandi`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  const total = stats ? STATUS_ORDER.reduce((sum, s) => sum + stats.counts[s], 0) : 0;

  return (
    <div className="space-y-5 max-w-5xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Huquqshunosga murojaatlar</h1>
        <p className="text-sm text-slate-500">
          Botdagi «👤 Huquqshunosga murojaat» orqali kelgan so‘rovlar. Holatni o‘zgartirsangiz, mijozga botda xabar boradi.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Yangi" value={stats ? String(stats.counts.new) : "—"} accent={!!stats && stats.counts.new > 0} />
        <Stat label="Ishda" value={stats ? String(stats.counts.accepted + stats.counts.called) : "—"} />
        <Stat label="Jami" value={stats ? String(total) : "—"} />
        <Stat label="O‘rtacha javob vaqti" value={formatMinutes(stats?.avg_response_minutes ?? null)} />
      </div>

      <div className="flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-white p-1 w-fit">
        {(["all", ...STATUS_ORDER] as const).map((s) => (
          <button
            key={s}
            onClick={() => {
              setLoading(true);
              setFilter(s);
            }}
            className={`rounded-md px-3 py-1.5 text-sm ${
              filter === s ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-50"
            }`}
          >
            {s === "all" ? "Barchasi" : STATUS_META[s].label}
            {stats && s !== "all" && <span className="ml-1 opacity-70">{stats.counts[s]}</span>}
          </button>
        ))}
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-600">{error}</div>}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</div>
      )}

      <div className="space-y-3">
        {loading ? (
          <div className="rounded-xl border border-slate-200 bg-white px-5 py-6 text-sm text-slate-400">Yuklanmoqda...</div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-slate-200 bg-white px-5 py-6 text-sm text-slate-400">
            Bu bo‘limda murojaat yo‘q.
          </div>
        ) : (
          items.map((r) => <RequestCard key={r.id} r={r} onStatus={changeStatus} onNote={saveNote} />)
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-xl font-semibold ${accent ? "text-indigo-600" : "text-slate-900"}`}>{value}</div>
    </div>
  );
}

function RequestCard({
  r,
  onStatus,
  onNote,
}: {
  r: LawyerRequest;
  onStatus: (r: LawyerRequest, s: LawyerRequestStatus, notify: boolean) => void;
  onNote: (r: LawyerRequest, note: string) => void;
}) {
  const [expanded, setExpanded] = useState(r.status === "new");
  const [note, setNote] = useState(r.lawyer_note ?? "");
  const [notify, setNotify] = useState(true);
  const meta = STATUS_META[r.status];
  const longSummary = r.summary.length > 220;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-slate-900">
            №{r.id} · {r.client_name || "Mijoz"}
            <span className={`ml-2 rounded-full px-2 py-0.5 text-xs font-medium ${meta.cls}`}>{meta.label}</span>
          </div>
          <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-slate-500">
            {r.client_phone && (
              <a href={`tel:${r.client_phone.replace(/\s/g, "")}`} className="text-indigo-600 hover:underline">
                📱 {r.client_phone}
              </a>
            )}
            {r.client_telegram_id && (
              <a href={`tg://user?id=${r.client_telegram_id}`} className="text-indigo-600 hover:underline">
                ✈️ Telegram
              </a>
            )}
            <span>📍 {r.region}</span>
            <span>🕘 {r.contact_time}</span>
            {r.attachments_count > 0 && <span>📎 {r.attachments_count} ta ilova (botda)</span>}
          </div>
        </div>
        <div className="text-right text-xs text-slate-400">
          <div>{formatDate(r.created_at)}</div>
          {r.handled_by && <div>{r.handled_by}</div>}
        </div>
      </div>

      <p className="mt-3 whitespace-pre-wrap text-sm text-slate-700">
        {expanded || !longSummary ? r.summary : `${r.summary.slice(0, 220)}…`}
      </p>
      {longSummary && (
        <button onClick={() => setExpanded(!expanded)} className="mt-1 text-xs text-indigo-600 hover:underline">
          {expanded ? "Qisqartirish" : "To‘liq o‘qish"}
        </button>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
        {ACTIONS[r.status].map((s) => (
          <button
            key={s}
            onClick={() => onStatus(r, s, notify)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              s === "rejected"
                ? "text-red-600 hover:bg-red-50"
                : s === "accepted"
                  ? "bg-indigo-600 text-white hover:bg-indigo-700"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            {ACTION_LABEL[s]}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-1.5 text-xs text-slate-500">
          <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} />
          Mijozga botda xabar yuborish
        </label>
      </div>

      <div className="mt-3 flex gap-2">
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={2}
          placeholder="Ichki izoh (mijozga ko‘rinmaydi)"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <button
          onClick={() => onNote(r, note.trim())}
          disabled={note.trim() === (r.lawyer_note ?? "")}
          className="self-start rounded-lg bg-slate-100 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-200 disabled:opacity-40"
        >
          Saqlash
        </button>
      </div>
    </div>
  );
}
