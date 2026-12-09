"use client";

import { useEffect, useState } from "react";
import { getBotMenuSections, updateBotMenuSections, type BotMenuSection } from "@/lib/api";

/** Settings section: switch the bot's main-menu sections on/off for clients. */
export default function BotMenuSettings() {
  const [sections, setSections] = useState<BotMenuSection[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    getBotMenuSections()
      .then((data) => {
        if (!cancelled) setSections(data || []);
      })
      .catch((error) => {
        console.error("Failed to load bot menu sections:", error);
        if (!cancelled) setLoadError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function toggle(section: BotMenuSection) {
    setSavingKey(section.key);
    setMessage(null);
    try {
      const updated = await updateBotMenuSections({ [section.key]: !section.enabled });
      setSections(updated);
      setMessage({
        type: "success",
        text: `«${section.title_uz}» ${section.enabled ? "mijozlardan yashirildi" : "mijozlarga ochildi"}.`,
      });
    } catch (error) {
      console.error("Failed to update bot menu section:", error);
      setMessage({ type: "error", text: "Saqlab bo'lmadi. Qayta urinib ko'ring." });
    } finally {
      setSavingKey(null);
    }
  }

  const openCount = sections.filter((s) => s.enabled).length;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
          <span>🤖</span> Bot menyulari
        </h2>
        <p className="text-xs text-slate-500 mt-0.5">
          O&apos;chirilgan bo&apos;lim mijozlar menyusidan va buyruqlar ro&apos;yxatidan yashiriladi, ochishga urinsa
          «tez orada ishga tushadi» degan javob oladi. Yurist va adminlar barcha bo&apos;limlarni ko&apos;rishda davom
          etadi.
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

      <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Yuklanmoqda...</div>
        ) : loadError ? (
          <div className="p-8 text-center text-sm text-red-600">
            Bo&apos;limlar serverdan yuklanmadi. Sahifani yangilang.
          </div>
        ) : (
          <>
            <div className="px-5 py-3 border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-500">
              Mijozlarga ochiq: {openCount} / {sections.length}
            </div>
            <ul className="divide-y divide-slate-100">
              {sections.map((section) => (
                <li key={section.key} className="flex items-center justify-between gap-4 px-5 py-3.5">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-900">{section.title_uz}</p>
                    <p className="mt-0.5 truncate text-[11px] text-slate-400">
                      {section.title_ru}
                      {section.commands.length > 0 && ` · ${section.commands.join(", ")}`}
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={section.enabled}
                    aria-label={`${section.title_uz}: ${section.enabled ? "mijozlarga ochiq" : "yashirilgan"}`}
                    disabled={savingKey !== null}
                    onClick={() => toggle(section)}
                    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:cursor-wait disabled:opacity-60 ${
                      section.enabled ? "bg-emerald-500" : "bg-slate-300"
                    }`}
                  >
                    <span
                      className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${
                        section.enabled ? "translate-x-5" : "translate-x-0.5"
                      }`}
                    />
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
