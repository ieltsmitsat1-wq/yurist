"use client";

import { useEffect, useState } from "react";
import {
  getLawDigestConfig,
  getLawDigests,
  previewLawDigest,
  updateLawDigestConfig,
  type LawDigest,
  type LawDigestConfig,
} from "@/lib/api";

const WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"];

const STATUS_LABEL: Record<LawDigest["status"], string> = {
  sending: "Yuborilmoqda",
  sent: "Yuborildi",
  empty: "Yangi hujjat yo'q, yuborilmadi",
};

/** Telegram HTML (b, i, a) shown as plain text: tags dropped, entities decoded, nothing injected. */
function telegramHtmlToText(text: string): string {
  return text
    .replace(/<[^>]+>/g, "")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;|&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("uz-UZ", { timeZone: "Asia/Tashkent" });
}

const pad = (n: number) => String(n).padStart(2, "0");

/** Settings section: the weekly Lex.uz law-news digest sent to every bot user. */
export default function LawDigestSettings() {
  const [config, setConfig] = useState<LawDigestConfig | null>(null);
  const [digests, setDigests] = useState<LawDigest[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [preview, setPreview] = useState<{ lang: string; count: number; text: string } | null>(null);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLawDigestConfig(), getLawDigests()])
      .then(([cfg, list]) => {
        if (cancelled) return;
        setConfig(cfg);
        setDigests(list || []);
      })
      .catch((error) => {
        console.error("Failed to load law digest settings:", error);
        if (!cancelled) setMessage({ type: "error", text: "Sozlamalar serverdan yuklanmadi. Sahifani yangilang." });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function save(changes: Partial<LawDigestConfig>, successText: string) {
    setSaving(true);
    setMessage(null);
    try {
      const updated = await updateLawDigestConfig(changes);
      setConfig(updated);
      setMessage({ type: "success", text: successText });
    } catch (error) {
      console.error("Failed to save law digest settings:", error);
      setMessage({ type: "error", text: "Saqlab bo'lmadi. Qayta urinib ko'ring." });
    } finally {
      setSaving(false);
    }
  }

  async function showPreview(lang: "uz" | "ru") {
    setPreviewing(true);
    setMessage(null);
    try {
      const res = await previewLawDigest(lang);
      setPreview({ lang, count: res.item_count, text: telegramHtmlToText(res.text) });
    } catch (error) {
      console.error("Failed to build law digest preview:", error);
      setMessage({ type: "error", text: "Lex.uz lentasini hozir o'qib bo'lmadi. Keyinroq urinib ko'ring." });
    } finally {
      setPreviewing(false);
    }
  }

  if (loading) {
    return <div className="p-8 text-center text-sm text-slate-400">Yuklanmoqda...</div>;
  }
  if (!config) {
    return <div className="p-8 text-center text-sm text-red-600">{message?.text}</div>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
          <span>📜</span> Haftalik qonun yangiliklari
        </h2>
        <p className="text-xs text-slate-500 mt-0.5">
          Bot haftada bir marta Lex.uz rasmiy lentasidan o&apos;tgan 7 kunda e&apos;lon qilingan yangi va o&apos;zgartirilgan
          hujjatlar ro&apos;yxatini foydalanish shartlariga rozi bo&apos;lgan barcha foydalanuvchilarga yuboradi. Hujjat nomlari
          Lex.uz&apos;dagidek beriladi, AI hech narsa yozmaydi. Foydalanuvchi xabar ostidagi tugma yoki /bildirishnomalar orqali
          o&apos;chira oladi. Telegram cheklovi sababli soniyasiga ~20 ta xabar yuboriladi.
        </p>
      </div>

      {message && (
        <div
          className={`p-4 rounded-xl text-sm font-semibold border ${
            message.type === "success"
              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
              : "bg-red-50 text-red-800 border-red-200"
          }`}
        >
          {message.text}
        </div>
      )}

      <div className="bg-white rounded-xl shadow-sm border border-slate-200 divide-y divide-slate-100">
        <div className="flex items-center justify-between gap-4 px-5 py-4">
          <div>
            <p className="text-sm font-semibold text-slate-900">Avtomatik yuborish</p>
            <p className="text-[11px] text-slate-400">
              {config.enabled ? "Yoqilgan" : "O'chirilgan: hech kimga yuborilmaydi"} · o&apos;chirib qo&apos;yganlar:{" "}
              {config.opted_out_users}
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={config.enabled}
            aria-label={`Qonun yangiliklari: ${config.enabled ? "yoqilgan" : "o'chirilgan"}`}
            disabled={saving}
            onClick={() =>
              save(
                { enabled: !config.enabled },
                config.enabled ? "Haftalik xabarnoma o'chirildi." : "Haftalik xabarnoma yoqildi."
              )
            }
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:cursor-wait disabled:opacity-60 ${
              config.enabled ? "bg-emerald-500" : "bg-slate-300"
            }`}
          >
            <span
              className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${
                config.enabled ? "translate-x-5" : "translate-x-0.5"
              }`}
            />
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 px-5 py-4">
          <label className="text-xs font-semibold text-slate-600">
            Kun
            <select
              value={config.weekday}
              disabled={saving}
              onChange={(e) => save({ weekday: Number(e.target.value) }, "Yuborish kuni saqlandi.")}
              className="mt-1 w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
            >
              {WEEKDAYS.map((name, i) => (
                <option key={name} value={i}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-semibold text-slate-600">
            Vaqt (Toshkent)
            <input
              type="time"
              value={`${pad(config.hour)}:${pad(config.minute)}`}
              disabled={saving}
              onChange={(e) => {
                const [h, m] = e.target.value.split(":").map(Number);
                if (Number.isFinite(h) && Number.isFinite(m)) save({ hour: h, minute: m }, "Yuborish vaqti saqlandi.");
              }}
              className="mt-1 w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
            />
          </label>
          <label className="text-xs font-semibold text-slate-600">
            Xabardagi hujjatlar soni (ko&apos;pi)
            <input
              type="number"
              min={3}
              max={20}
              value={config.max_items}
              disabled={saving}
              onChange={(e) => {
                const n = Number(e.target.value);
                if (n >= 3 && n <= 20) save({ max_items: n }, "Hujjatlar soni saqlandi.");
              }}
              className="mt-1 w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 px-5 py-4">
          <span className="text-xs text-slate-500 mr-2">Namuna (hech kimga yuborilmaydi):</span>
          <button
            type="button"
            disabled={previewing}
            onClick={() => showPreview("uz")}
            className="px-4 py-2 rounded-xl text-sm font-semibold border border-slate-200 hover:bg-slate-50 disabled:opacity-50"
          >
            O&apos;zbekcha
          </button>
          <button
            type="button"
            disabled={previewing}
            onClick={() => showPreview("ru")}
            className="px-4 py-2 rounded-xl text-sm font-semibold border border-slate-200 hover:bg-slate-50 disabled:opacity-50"
          >
            Ruscha
          </button>
          <span className="text-[11px] text-slate-400">
            Botda ham ko&apos;rish mumkin: jamoa a&apos;zolari /qonunyangiliklari buyrug&apos;ini yozsa, namuna faqat o&apos;ziga keladi.
          </span>
        </div>

        {preview && (
          <div className="px-5 py-4">
            <p className="text-xs text-slate-500 mb-2">
              {preview.lang === "ru" ? "Ruscha" : "O'zbekcha"} namuna · oxirgi 7 kunda {preview.count} ta hujjat
            </p>
            <pre className="whitespace-pre-wrap text-sm text-slate-800 bg-slate-50 border border-slate-200 rounded-xl p-4 font-sans">
              {preview.text}
            </pre>
          </div>
        )}
      </div>

      <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-500">
          Yuborilganlar tarixi
        </div>
        {digests.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-400">Hali hech narsa yuborilmagan.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500">
                <tr className="text-left">
                  <th className="px-5 py-2">Hafta</th>
                  <th className="px-3 py-2">Til</th>
                  <th className="px-3 py-2">Hujjatlar</th>
                  <th className="px-3 py-2">Holat</th>
                  <th className="px-3 py-2">Yetkazildi</th>
                  <th className="px-3 py-2">Bloklagan</th>
                  <th className="px-3 py-2">Xato</th>
                  <th className="px-3 py-2">Tugadi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {digests.map((d) => (
                  <tr key={d.id}>
                    <td className="px-5 py-2 font-semibold">{d.week_key}</td>
                    <td className="px-3 py-2 uppercase">{d.language}</td>
                    <td className="px-3 py-2">{d.item_count}</td>
                    <td className="px-3 py-2">{STATUS_LABEL[d.status] ?? d.status}</td>
                    <td className="px-3 py-2">{d.sent_count}</td>
                    <td className="px-3 py-2">{d.blocked_count}</td>
                    <td className="px-3 py-2">{d.failed_count}</td>
                    <td className="px-3 py-2 text-xs text-slate-500">{formatDate(d.finished_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
