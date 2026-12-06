"use client";

import { useEffect, useState } from "react";
import { createQuickReply, deleteQuickReply, getQuickReplies, type QuickReply } from "@/lib/api";

interface Props {
  /** Current draft, so it can be saved as a new template. */
  draft: string;
  /** Put the template text into the reply box (the lawyer can still edit before sending). */
  onPick: (text: string) => void;
}

/** One-click reply templates shown above the inbox reply box. */
export default function QuickReplies({ draft, onPick }: Props) {
  const [items, setItems] = useState<QuickReply[]>([]);

  useEffect(() => {
    getQuickReplies()
      .then(setItems)
      .catch((error) => console.error("Failed to load quick replies:", error));
  }, []);

  async function saveDraft() {
    const text = draft.trim();
    if (!text) {
      window.alert("Avval xabar matnini yozing, keyin uni shablon sifatida saqlang.");
      return;
    }
    const title = window.prompt("Shablon nomi (masalan: Narxlar):")?.trim();
    if (!title) return;
    try {
      const created = await createQuickReply({ title, text, sort_order: items.length });
      setItems((prev) => [...prev, created]);
    } catch (error) {
      console.error("Failed to save quick reply:", error);
    }
  }

  async function remove(item: QuickReply) {
    if (!window.confirm(`"${item.title}" shablonini o'chirasizmi?`)) return;
    try {
      await deleteQuickReply(item.id);
      setItems((prev) => prev.filter((i) => i.id !== item.id));
    } catch (error) {
      console.error("Failed to delete quick reply:", error);
    }
  }

  return (
    <div className="mb-2 flex gap-1.5 overflow-x-auto pb-1">
      {items.map((item) => (
        <span
          key={item.id}
          className="group flex shrink-0 items-center rounded-full border border-slate-200 bg-slate-50 text-xs text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
        >
          <button type="button" onClick={() => onPick(item.text)} title={item.text} className="py-1 pl-3 pr-1.5">
            {item.title}
          </button>
          <button
            type="button"
            onClick={() => remove(item)}
            aria-label={`${item.title} shablonini o'chirish`}
            className="hidden pr-2 text-slate-400 hover:text-red-500 group-hover:inline"
          >
            ×
          </button>
        </span>
      ))}
      <button
        type="button"
        onClick={saveDraft}
        className="shrink-0 rounded-full border border-dashed border-slate-300 px-3 py-1 text-xs text-slate-500 hover:border-indigo-400 hover:text-indigo-600"
      >
        + Shablon
      </button>
    </div>
  );
}
