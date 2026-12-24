"use client";

import { Pencil, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import {
  createDailyQuestion,
  deleteDailyQuestion,
  getDailyQuestions,
  updateDailyQuestion,
  type DailyQuestion,
  type DailyQuestionInput,
  type QuizOption,
} from "@/lib/api";

const OPTIONS: QuizOption[] = ["A", "B", "C", "D"];
const OPTION_KEYS = {
  A: "option_a",
  B: "option_b",
  C: "option_c",
  D: "option_d",
} as const satisfies Record<QuizOption, keyof DailyQuestionInput>;

const EMPTY: DailyQuestionInput = {
  law_title: "",
  question: "",
  option_a: "",
  option_b: "",
  option_c: "",
  option_d: "",
  correct_option: "A",
  explanation: "",
  source: "",
  lex_url: "",
  is_active: true,
};

const FIELD_LABELS: Record<string, string> = {
  law_title: "Kodeks / qonun",
  question: "Savol",
  option_a: "A variant",
  option_b: "B variant",
  option_c: "C variant",
  option_d: "D variant",
  explanation: "Izoh",
  source: "Manba",
  lex_url: "Lex.uz havolasi",
};

const inputCls =
  "w-full border border-slate-300 rounded-xl px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 placeholder:text-slate-400";
const labelCls = "block text-[13px] font-semibold text-slate-700 mb-1.5 uppercase tracking-wide";

/** Turn a FastAPI validation error (JSON array) into a short readable message. */
function readableError(err: unknown): string {
  const message = err instanceof Error ? err.message : String(err);
  try {
    const items = JSON.parse(message) as { loc?: (string | number)[]; msg?: string }[];
    if (Array.isArray(items)) {
      return items
        .map((i) => `${FIELD_LABELS[String(i.loc?.at(-1))] ?? i.loc?.at(-1)}: ${i.msg}`)
        .join("; ");
    }
  } catch {
    // not JSON: fall through
  }
  return message;
}

function toInput(q: DailyQuestion): DailyQuestionInput {
  return {
    law_title: q.law_title,
    question: q.question,
    option_a: q.option_a,
    option_b: q.option_b,
    option_c: q.option_c,
    option_d: q.option_d,
    correct_option: q.correct_option,
    explanation: q.explanation,
    source: q.source,
    lex_url: q.lex_url,
    is_active: q.is_active,
  };
}

function correctRate(q: DailyQuestion): string {
  if (q.answers_total === 0) return "—";
  return `${Math.round((q.answers_correct / q.answers_total) * 100)}%`;
}

export default function DailyQuestionsPage() {
  const [items, setItems] = useState<DailyQuestion[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState<number | null>(null);
  const [form, setForm] = useState<DailyQuestionInput>(EMPTY);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function load() {
    try {
      setItems(await getDailyQuestions());
    } catch (err) {
      setError(readableError(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    getDailyQuestions()
      .then((data) => {
        if (!cancelled) setItems(data);
      })
      .catch((err) => {
        if (!cancelled) setError(readableError(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function resetForm() {
    setForm(EMPTY);
    setEditId(null);
    setShowForm(false);
    setError("");
  }

  function startEdit(q: DailyQuestion) {
    setForm({ ...toInput(q), lex_url: q.lex_url ?? "" });
    setEditId(q.id);
    setShowForm(true);
    setError("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    const data: DailyQuestionInput = { ...form, lex_url: form.lex_url?.trim() || null };
    try {
      if (editId) await updateDailyQuestion(editId, data);
      else await createDailyQuestion(data);
      resetForm();
      load();
    } catch (err) {
      setError(readableError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: number) {
    if (!confirm("Savolni o'chirishni tasdiqlaysizmi? Unga berilgan javoblar statistikasi ham o'chadi.")) return;
    try {
      await deleteDailyQuestion(id);
      load();
    } catch (err) {
      setError(readableError(err));
    }
  }

  async function toggleActive(q: DailyQuestion) {
    try {
      await updateDailyQuestion(q.id, { ...toInput(q), is_active: !q.is_active });
      load();
    } catch (err) {
      setError(readableError(err));
    }
  }

  const activeCount = items.filter((q) => q.is_active).length;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Kunlik savollar</h1>
          <p className="text-sm text-slate-500 mt-1">
            Bot har kuni 10:00 da navbatma-navbat yuboradi: juft kunlari kunlik savol, toq kunlari «Bilasizmi?».
            Faol savollar: {activeCount}
          </p>
        </div>
        <button
          onClick={() => {
            resetForm();
            setShowForm(true);
          }}
          className="px-5 py-2.5 bg-indigo-600 text-white text-sm font-semibold rounded-xl hover:bg-indigo-700 transition-colors shadow-sm flex items-center gap-2 shrink-0"
        >
          <span>+</span> Yangi savol
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl px-4 py-3">{error}</div>
      )}

      {showForm && (
        <form onSubmit={handleSubmit} className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
          <div className="flex items-center gap-3 mb-5 pb-4 border-b border-slate-100">
            <div className="w-8 h-8 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center font-bold text-lg">
              {editId ? <Pencil aria-hidden className="h-4 w-4" /> : <Plus aria-hidden className="h-4 w-4" />}
            </div>
            <div>
              <h3 className="text-lg font-bold text-slate-800">
                {editId ? "Savolni tahrirlash" : "Yangi savol qo'shish"}
              </h3>
              <p className="text-xs text-slate-500">
                Har bir savol aniq modda va lex.uz havolasiga tayansin: foydalanuvchi javobdan keyin izoh va manbani
                ko&apos;radi.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div>
              <label htmlFor="dq-law" className={labelCls}>Kodeks / qonun</label>
              <input
                id="dq-law"
                value={form.law_title}
                onChange={(e) => setForm({ ...form, law_title: e.target.value })}
                className={inputCls}
                placeholder="Masalan: Mehnat kodeksi"
                required
              />
            </div>
            <div>
              <label htmlFor="dq-source" className={labelCls}>Manba (modda)</label>
              <input
                id="dq-source"
                value={form.source}
                onChange={(e) => setForm({ ...form, source: e.target.value })}
                className={inputCls}
                placeholder="Masalan: Mehnat kodeksi, 145-modda"
                required
                minLength={3}
              />
            </div>
            <div className="md:col-span-2">
              <label htmlFor="dq-question" className={labelCls}>Savol</label>
              <textarea
                id="dq-question"
                value={form.question}
                onChange={(e) => setForm({ ...form, question: e.target.value })}
                className={inputCls}
                rows={2}
                required
                minLength={5}
              />
            </div>

            {OPTIONS.map((opt) => (
              <div key={opt}>
                <label htmlFor={`dq-option-${opt}`} className={labelCls}>
                  {opt} variant
                  {form.correct_option === opt && <span className="ml-2 text-emerald-600 normal-case">to&apos;g&apos;ri</span>}
                </label>
                <input
                  id={`dq-option-${opt}`}
                  value={form[OPTION_KEYS[opt]]}
                  onChange={(e) => setForm({ ...form, [OPTION_KEYS[opt]]: e.target.value })}
                  className={`${inputCls} ${form.correct_option === opt ? "border-emerald-400 bg-emerald-50/40" : ""}`}
                  required
                />
              </div>
            ))}

            <div className="md:col-span-2">
              <span id="dq-correct" className={labelCls}>To&apos;g&apos;ri javob</span>
              <div className="flex gap-2" role="group" aria-labelledby="dq-correct">
                {OPTIONS.map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    aria-pressed={form.correct_option === opt}
                    onClick={() => setForm({ ...form, correct_option: opt })}
                    className={`w-12 h-10 rounded-xl text-sm font-bold border transition-colors ${
                      form.correct_option === opt
                        ? "bg-emerald-600 border-emerald-600 text-white"
                        : "bg-white border-slate-300 text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {opt}
                  </button>
                ))}
              </div>
            </div>

            <div className="md:col-span-2">
              <label htmlFor="dq-explanation" className={labelCls}>Izoh (javobdan keyin ko&apos;rsatiladi)</label>
              <textarea
                id="dq-explanation"
                value={form.explanation}
                onChange={(e) => setForm({ ...form, explanation: e.target.value })}
                className={inputCls}
                rows={3}
                placeholder="Moddada nima deyilganini qisqacha yozing"
                required
                minLength={5}
              />
            </div>
            <div className="md:col-span-2">
              <label htmlFor="dq-lex" className={labelCls}>Lex.uz havolasi</label>
              <input
                id="dq-lex"
                type="url"
                value={form.lex_url ?? ""}
                onChange={(e) => setForm({ ...form, lex_url: e.target.value })}
                className={inputCls}
                placeholder="https://lex.uz/docs/..."
                pattern="https://(www\.)?lex\.uz/.*"
                title="Havola https://lex.uz/ bilan boshlanishi kerak"
              />
            </div>
            <div className="md:col-span-2 flex items-center gap-2">
              <input
                type="checkbox"
                id="is_active"
                checked={form.is_active}
                onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
                className="w-4 h-4 text-indigo-600 border-slate-300 rounded focus:ring-indigo-500"
              />
              <label htmlFor="is_active" className="text-sm font-medium text-slate-700 cursor-pointer">
                Faol: kunlik navbatga qo&apos;shiladi
              </label>
            </div>
          </div>

          <div className="flex gap-3 mt-6 pt-5 border-t border-slate-100">
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2.5 bg-indigo-600 text-white text-sm font-semibold rounded-xl hover:bg-indigo-700 transition-colors disabled:opacity-60"
            >
              {saving ? "Saqlanmoqda..." : editId ? "Saqlash" : "Qo'shish"}
            </button>
            <button
              type="button"
              onClick={resetForm}
              className="px-5 py-2.5 bg-white border border-slate-300 text-slate-700 text-sm font-semibold rounded-xl hover:bg-slate-50 transition-colors"
            >
              Bekor qilish
            </button>
          </div>
        </form>
      )}

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200">
                <th className="text-left px-5 py-3.5 font-semibold text-slate-600 text-xs uppercase tracking-wider">Savol</th>
                <th className="text-left px-5 py-3.5 font-semibold text-slate-600 text-xs uppercase tracking-wider">Manba</th>
                <th className="text-left px-5 py-3.5 font-semibold text-slate-600 text-xs uppercase tracking-wider">Javoblar</th>
                <th className="text-left px-5 py-3.5 font-semibold text-slate-600 text-xs uppercase tracking-wider">Holati</th>
                <th className="px-5 py-3.5 font-semibold text-slate-600 text-xs uppercase tracking-wider text-right">Amallar</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={5} className="text-center py-16 text-slate-400">
                    Yuklanmoqda...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={5} className="text-center py-16 text-slate-400 font-medium">
                    Hozircha savollar yo&apos;q. Savol bo&apos;lmasa, bot har kuni faqat «Bilasizmi?» yuboradi.
                  </td>
                </tr>
              ) : (
                items.map((q) => (
                  <tr key={q.id} className="hover:bg-slate-50 transition-colors align-top">
                    <td className="px-5 py-4 max-w-md">
                      <div className="text-[11px] font-semibold text-indigo-600 uppercase tracking-wide">{q.law_title}</div>
                      <div className="font-medium text-slate-900 mt-0.5">{q.question}</div>
                      <div className="text-xs text-slate-500 mt-1">
                        To&apos;g&apos;ri: <b>{q.correct_option})</b> {q[OPTION_KEYS[q.correct_option]]}
                      </div>
                    </td>
                    <td className="px-5 py-4 text-slate-600">
                      <div>{q.source}</div>
                      {q.lex_url && (
                        <a
                          href={q.lex_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-xs text-indigo-600 hover:underline"
                        >
                          lex.uz ↗
                        </a>
                      )}
                    </td>
                    <td className="px-5 py-4 whitespace-nowrap">
                      <div className="font-semibold text-slate-900">{q.answers_total}</div>
                      <div className="text-xs text-slate-500">to&apos;g&apos;ri: {correctRate(q)}</div>
                    </td>
                    <td className="px-5 py-4">
                      <button
                        onClick={() => toggleActive(q)}
                        title="Holatni almashtirish"
                        className={`text-[11px] font-semibold px-2.5 py-1 rounded-md uppercase tracking-wide border ${
                          q.is_active
                            ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                            : "bg-slate-50 text-slate-500 border-slate-200"
                        }`}
                      >
                        {q.is_active ? "Faol" : "Nofaol"}
                      </button>
                    </td>
                    <td className="px-5 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        <button
                          onClick={() => startEdit(q)}
                          className="px-3 py-1.5 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 hover:text-indigo-600 transition-colors text-[13px] font-medium shadow-sm"
                        >
                          Tahrir
                        </button>
                        <button
                          onClick={() => handleDelete(q.id)}
                          className="px-3 py-1.5 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-red-50 hover:text-red-600 hover:border-red-200 transition-colors text-[13px] font-medium shadow-sm"
                        >
                          O&apos;chirish
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
