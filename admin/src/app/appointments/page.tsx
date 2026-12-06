"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { getAppointments, updateAppointmentStatus, type Appointment } from "@/lib/api";
import { formatDate } from "@/lib/utils";

const STATUS_META: Record<string, { label: string; cls: string }> = {
  pending_payment: { label: "To'lov kutilmoqda", cls: "border-amber-200 bg-amber-50 text-amber-700" },
  confirmed: { label: "Tasdiqlangan", cls: "border-indigo-200 bg-indigo-50 text-indigo-700" },
  completed: { label: "Bo'lib o'tdi", cls: "border-emerald-200 bg-emerald-50 text-emerald-700" },
  cancelled: { label: "Bekor qilingan", cls: "border-slate-200 bg-slate-100 text-slate-500" },
};

const TABS: { value: string; label: string }[] = [
  { value: "", label: "Barchasi" },
  { value: "confirmed", label: "Tasdiqlangan" },
  { value: "pending_payment", label: "To'lov kutilmoqda" },
  { value: "completed", label: "Bo'lib o'tgan" },
  { value: "cancelled", label: "Bekor qilingan" },
];

export default function AppointmentsPage() {
  const router = useRouter();
  const [items, setItems] = useState<Appointment[]>([]);
  const [tab, setTab] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(await getAppointments());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Yuklashda xatolik");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const counts = useMemo(() => {
    const c: Record<string, number> = { "": items.length };
    items.forEach((a) => {
      c[a.status] = (c[a.status] || 0) + 1;
    });
    return c;
  }, [items]);

  const visible = tab ? items.filter((a) => a.status === tab) : items;

  async function changeStatus(id: number, status: string) {
    setBusyId(id);
    setError(null);
    try {
      await updateAppointmentStatus(id, status);
      setItems((prev) => prev.map((a) => (a.id === id ? { ...a, status } : a)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Holatni o'zgartirib bo'lmadi");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-950">Uchrashuvlar</h1>
          <p className="mt-1 text-sm text-slate-500">Ofis va onlayn konsultatsiyalar jadvali</p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          ↻ Yangilash
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {(["confirmed", "pending_payment", "completed", "cancelled"] as const).map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setTab(s)}
            className={`rounded-xl border bg-white p-4 text-left transition-shadow hover:shadow-md ${
              tab === s ? "border-indigo-300 ring-2 ring-indigo-100" : "border-slate-200"
            }`}
          >
            <div className="text-2xl font-bold text-slate-900">{counts[s] || 0}</div>
            <div className="mt-1 text-xs font-medium text-slate-500">{STATUS_META[s].label}</div>
          </button>
        ))}
      </div>

      <div className="flex gap-1 overflow-x-auto rounded-lg border border-slate-200 bg-white p-1">
        {TABS.map((t) => (
          <button
            key={t.value || "all"}
            type="button"
            onClick={() => setTab(t.value)}
            className={`whitespace-nowrap rounded-md px-3 py-2 text-xs font-semibold ${
              tab === t.value ? "bg-indigo-50 text-indigo-700" : "text-slate-500 hover:bg-slate-50 hover:text-slate-800"
            }`}
          >
            {t.label} <span className="ml-1 text-slate-400">{counts[t.value] || 0}</span>
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white py-16 text-center">
          <div className="mx-auto mb-2 h-6 w-6 animate-spin rounded-full border-2 border-indigo-500 border-t-transparent" />
          <p className="text-sm text-slate-400">Uchrashuvlar yuklanmoqda...</p>
        </div>
      ) : visible.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white py-16 text-center">
          <div className="mb-2 text-3xl">📅</div>
          <p className="text-sm text-slate-500">Bu bo&apos;limda uchrashuvlar yo&apos;q</p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Mijoz</th>
                <th className="hidden px-4 py-3 md:table-cell">Turi</th>
                <th className="hidden px-4 py-3 md:table-cell">Xizmat</th>
                <th className="px-4 py-3">Vaqt</th>
                <th className="px-4 py-3">Holat</th>
                <th className="px-4 py-3 text-right">Amallar</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visible.map((a) => {
                const meta = STATUS_META[a.status] || { label: a.status, cls: "border-slate-200 bg-slate-50 text-slate-600" };
                const busy = busyId === a.id;
                return (
                  <tr key={a.id} className="hover:bg-slate-50/60">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{a.client_name || `Mijoz #${a.user_id}`}</div>
                      <div className="text-xs text-slate-500">
                        {a.phone_number || "Telefon yo'q"}
                        {a.platform === "instagram" && (
                          <span className="ml-2 rounded bg-pink-50 px-1.5 py-0.5 text-[9px] font-semibold text-pink-700">Instagram</span>
                        )}
                      </div>
                    </td>
                    <td className="hidden px-4 py-3 md:table-cell">
                      {a.appointment_type === "offline" ? "🏢 Ofisda" : "💻 Onlayn"}
                    </td>
                    <td className="hidden px-4 py-3 text-slate-600 md:table-cell">{a.service_title || "Konsultatsiya"}</td>
                    <td className="px-4 py-3 text-slate-600">{formatDate(a.scheduled_at)}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${meta.cls}`}>{meta.label}</span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => router.push(`/chats?userId=${a.user_id}`)}
                          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          Chat
                        </button>
                        {(a.status === "confirmed" || a.status === "pending_payment") && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void changeStatus(a.id, "completed")}
                            className="rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                          >
                            Bo&apos;lib o&apos;tdi
                          </button>
                        )}
                        {a.status !== "cancelled" && a.status !== "completed" && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void changeStatus(a.id, "cancelled")}
                            className="rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
                          >
                            Bekor qilish
                          </button>
                        )}
                        {(a.status === "cancelled" || a.status === "completed") && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void changeStatus(a.id, "confirmed")}
                            className="rounded-lg border border-indigo-200 px-2.5 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
                          >
                            Qayta tiklash
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
