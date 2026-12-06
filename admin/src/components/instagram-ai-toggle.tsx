"use client";

import { useEffect, useState } from "react";
import { getInstagramPause, setInstagramPause } from "@/lib/api";

/** Lets a lawyer pause or resume the AI auto-replies for one Instagram conversation. */
export default function InstagramAiToggle({ instagramId }: { instagramId: string }) {
  const [paused, setPaused] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getInstagramPause(instagramId)
      .then((res) => {
        if (!cancelled) setPaused(res.paused);
      })
      .catch(() => {
        if (!cancelled) setPaused(null);
      });
    return () => {
      cancelled = true;
    };
  }, [instagramId]);

  async function toggle() {
    const next = !paused;
    setBusy(true);
    setError(null);
    try {
      const res = await setInstagramPause(instagramId, next, 60);
      setPaused(res.paused);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Xatolik");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={() => void toggle()}
        disabled={busy || paused === null}
        title={paused ? "AI avtomatik javoblarini qayta yoqish" : "AI javoblarini 60 daqiqaga to'xtatish (siz javob berasiz)"}
        className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:opacity-50 ${
          paused
            ? "border-amber-300 bg-amber-50 text-amber-700 hover:bg-amber-100"
            : "border-emerald-300 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
        }`}
      >
        <span className={`h-1.5 w-1.5 rounded-full ${paused ? "bg-amber-500" : "bg-emerald-500 animate-pulse"}`} />
        {paused === null ? "AI holati..." : paused ? "AI pauzada · Yoqish" : "AI faol · Pauza"}
      </button>
      {error && <span className="text-[10px] text-red-600">{error}</span>}
    </div>
  );
}
