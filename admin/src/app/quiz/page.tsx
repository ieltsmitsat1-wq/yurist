"use client";

import { useCallback, useEffect, useState } from "react";
import {
  createQuizQuestion,
  deleteQuizQuestion,
  getQuizQuestions,
  getQuizReports,
  getQuizStats,
  importQuizQuestions,
  updateQuizQuestion,
  updateQuizReport,
  type QuizOptionLetter,
  type QuizQuestion,
  type QuizQuestionInput,
  type QuizReport,
  type QuizStats,
} from "@/lib/api";

const EMPTY: QuizQuestionInput = {
  subject: "",
  topic: null,
  question: "",
  option_a: "",
  option_b: "",
  option_c: "",
  option_d: "",
  correct_option: "A",
  explanation: "",
  source: "",
  lex_url: null,
  difficulty: 1,
  is_active: true,
};
const LETTERS: QuizOptionLetter[] = ["A", "B", "C", "D"];
const DIFFICULTY = ["", "Oson", "O‘rta", "Qiyin"];
const CSV_HEADER =
  "subject,topic,question,option_a,option_b,option_c,option_d,correct_option,explanation,source,lex_url,difficulty";

type Tab = "questions" | "reports" | "import";

function toInput(q: QuizQuestion): QuizQuestionInput {
  const { id, times_answered, times_correct, open_reports, ...rest } = q;
  void id; void times_answered; void times_correct; void open_reports;
  return rest;
}

export default function QuizPage() {
  const [tab, setTab] = useState<Tab>("questions");
  const [stats, setStats] = useState<QuizStats | null>(null);
  const [questions, setQuestions] = useState<QuizQuestion[]>([]);
  const [reports, setReports] = useState<QuizReport[]>([]);
  const [subject, setSubject] = useState("");
  const [editing, setEditing] = useState<{ id: number | null; form: QuizQuestionInput } | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const fetchAll = useCallback(
    () => Promise.all([getQuizStats(), getQuizQuestions(subject ? { subject } : {}), getQuizReports("open")]),
    [subject]
  );

  async function reload() {
    const [s, q, r] = await fetchAll();
    setStats(s);
    setQuestions(q);
    setReports(r);
  }

  useEffect(() => {
    let active = true;
    fetchAll()
      .then(([s, q, r]) => {
        if (!active) return;
        setStats(s);
        setQuestions(q);
        setReports(r);
      })
      .catch((e) => active && setError(e instanceof Error ? e.message : "Xatolik"));
    return () => {
      active = false;
    };
  }, [fetchAll]);

  async function run(action: () => Promise<unknown>, ok: string) {
    try {
      setError("");
      await action();
      setNotice(ok);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  async function save() {
    if (!editing) return;
    const { id, form } = editing;
    if (!form.subject.trim() || !form.question.trim() || !form.source.trim() || !form.explanation.trim()) {
      setError("Fan, savol, izoh va manba majburiy.");
      return;
    }
    if (LETTERS.some((l) => !form[`option_${l.toLowerCase()}` as keyof QuizQuestionInput])) {
      setError("To‘rtta javob variantini ham yozing.");
      return;
    }
    await run(() => (id ? updateQuizQuestion(id, form) : createQuizQuestion(form)), "Savol saqlandi");
    setEditing(null);
  }

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Huquqiy testlar</h1>
          <p className="text-sm text-slate-500">
            Botdagi «🎓 Huquqiy testlar» uchun savollar bazasi. Har bir savolda manba (qonun va modda) majburiy.
          </p>
        </div>
        <button
          onClick={() => setEditing({ id: null, form: { ...EMPTY, subject } })}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
        >
          + Yangi savol
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Faol savollar" value={stats ? `${stats.active_questions} / ${stats.questions}` : "—"} />
        <Stat label="Test sessiyalari" value={stats ? String(stats.sessions) : "—"} />
        <Stat label="Javoblar" value={stats ? String(stats.answers) : "—"} />
        <Stat label="Ochiq shikoyatlar" value={stats ? String(stats.open_reports) : "—"} accent={!!stats?.open_reports} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1 rounded-lg border border-slate-200 bg-white p-1">
          {(
            [
              ["questions", "Savollar"],
              ["reports", `Shikoyatlar${stats?.open_reports ? ` (${stats.open_reports})` : ""}`],
              ["import", "CSV import"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`rounded-md px-3 py-1.5 text-sm ${tab === key ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-50"}`}
            >
              {label}
            </button>
          ))}
        </div>
        {tab === "questions" && stats && stats.subjects.length > 0 && (
          <select
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            className="h-9 rounded-lg border border-slate-300 bg-white px-3 text-sm"
          >
            <option value="">Barcha fanlar</option>
            {stats.subjects.map((s) => (
              <option key={s.name} value={s.name}>
                {s.name} ({s.count})
              </option>
            ))}
          </select>
        )}
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-600">{error}</div>}
      {notice && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</div>}

      {tab === "questions" && (
        <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {questions.length === 0 ? (
            <div className="px-5 py-6 text-sm text-slate-400">Savollar yo‘q. «+ Yangi savol» yoki CSV import.</div>
          ) : (
            questions.map((q) => (
              <div key={q.id} className="flex flex-wrap items-start gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium text-slate-900">{q.question}</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    📚 {q.subject}
                    {q.topic && ` · ${q.topic}`} · {DIFFICULTY[q.difficulty]} · ✅ {q.correct_option} · 📖 {q.source}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-400">
                    Javoblar: {q.times_answered}
                    {q.times_answered > 0 && ` · to‘g‘ri ${Math.round((q.times_correct / q.times_answered) * 100)}%`}
                    {q.open_reports > 0 && <span className="ml-2 text-red-600">⚠️ {q.open_reports} shikoyat</span>}
                    {!q.is_active && <span className="ml-2 text-amber-600">o‘chirilgan</span>}
                  </div>
                </div>
                <div className="flex gap-1 text-xs">
                  <button onClick={() => setEditing({ id: q.id, form: toInput(q) })} className="rounded-md px-2 py-1 text-indigo-600 hover:bg-indigo-50">
                    Tahrirlash
                  </button>
                  <button
                    onClick={() => run(() => updateQuizQuestion(q.id, { ...toInput(q), is_active: !q.is_active }), "Saqlandi")}
                    className="rounded-md px-2 py-1 text-slate-600 hover:bg-slate-100"
                  >
                    {q.is_active ? "O‘chirish (yashirish)" : "Yoqish"}
                  </button>
                  <button
                    onClick={() => window.confirm("Savolni butunlay o‘chirasizmi? Javoblar statistikasi ham o‘chadi.") && run(() => deleteQuizQuestion(q.id), "O‘chirildi")}
                    className="rounded-md px-2 py-1 text-red-500 hover:bg-red-50"
                  >
                    Butunlay o‘chirish
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "reports" && (
        <div className="space-y-3">
          {reports.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white px-5 py-6 text-sm text-slate-400">Ochiq shikoyat yo‘q.</div>
          ) : (
            reports.map((r) => (
              <div key={r.id} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="text-sm font-medium text-slate-900">{r.question.question}</div>
                <div className="mt-1 text-xs text-slate-500">
                  To‘g‘ri javob: {r.question.correct_option}) {r.question[`option_${r.question.correct_option.toLowerCase()}` as "option_a"]} · 📖 {r.question.source}
                </div>
                {r.comment && <div className="mt-1 text-xs text-slate-600">💬 {r.comment}</div>}
                <div className="mt-3 flex gap-2 text-xs">
                  <button onClick={() => setEditing({ id: r.question.id, form: toInput(r.question) })} className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700">
                    Savolni tuzatish
                  </button>
                  <button onClick={() => run(() => updateQuizReport(r.id, "resolved"), "Tuzatildi deb belgilandi")} className="rounded-lg bg-slate-100 px-3 py-1.5 text-slate-700 hover:bg-slate-200">
                    Tuzatildi
                  </button>
                  <button onClick={() => run(() => updateQuizReport(r.id, "dismissed"), "Rad etildi")} className="rounded-lg px-3 py-1.5 text-slate-500 hover:bg-slate-100">
                    Asossiz
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "import" && <ImportPanel onDone={(msg) => run(async () => undefined, msg)} onError={setError} />}

      {editing && (
        <QuestionForm
          state={editing}
          onChange={setEditing}
          onCancel={() => setEditing(null)}
          onSave={save}
        />
      )}
    </div>
  );
}

function Stat({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-xl font-semibold ${accent ? "text-red-600" : "text-slate-900"}`}>{value}</div>
    </div>
  );
}

function ImportPanel({ onDone, onError }: { onDone: (msg: string) => void; onError: (msg: string) => void }) {
  const [text, setText] = useState(CSV_HEADER + "\n");
  const [errors, setErrors] = useState<string[]>([]);

  async function submit() {
    try {
      const res = await importQuizQuestions(text);
      setErrors(res.errors);
      onDone(`${res.created} ta savol qo‘shildi${res.errors.length ? `, ${res.errors.length} ta xato` : ""}`);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Xatolik");
    }
  }

  async function loadFile(file: File) {
    setText(await file.text());
  }

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-sm text-slate-600">
        Birinchi qator — ustun nomlari. <b>correct_option</b>: A/B/C/D, <b>difficulty</b>: 1–3, <b>source</b> majburiy
        (masalan: «Mehnat kodeksi, 145-modda»). Excel’dan «CSV UTF-8» sifatida saqlang.
      </p>
      <input type="file" accept=".csv,text/csv" onChange={(e) => e.target.files?.[0] && loadFile(e.target.files[0])} className="text-sm" />
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={10}
        className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
      />
      {errors.length > 0 && (
        <ul className="max-h-40 overflow-y-auto rounded-lg bg-red-50 px-4 py-2 text-xs text-red-700">
          {errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
      <button onClick={submit} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700">
        Import qilish
      </button>
    </div>
  );
}

function QuestionForm({
  state,
  onChange,
  onCancel,
  onSave,
}: {
  state: { id: number | null; form: QuizQuestionInput };
  onChange: (s: { id: number | null; form: QuizQuestionInput }) => void;
  onCancel: () => void;
  onSave: () => void;
}) {
  const { form } = state;
  const set = (patch: Partial<QuizQuestionInput>) => onChange({ ...state, form: { ...form, ...patch } });
  const input = "h-9 w-full rounded-lg border border-slate-300 px-3 text-sm";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onCancel}>
      <div className="max-h-[90vh] w-full max-w-2xl space-y-3 overflow-y-auto rounded-2xl bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold text-slate-900">{state.id ? "Savolni tahrirlash" : "Yangi savol"}</h2>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs text-slate-500">
            Fan *
            <input value={form.subject} onChange={(e) => set({ subject: e.target.value })} placeholder="Mehnat huquqi" className={input} />
          </label>
          <label className="block text-xs text-slate-500">
            Mavzu
            <input value={form.topic ?? ""} onChange={(e) => set({ topic: e.target.value || null })} className={input} />
          </label>
        </div>
        <label className="block text-xs text-slate-500">
          Savol *
          <textarea value={form.question} onChange={(e) => set({ question: e.target.value })} rows={3} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </label>
        {LETTERS.map((l) => {
          const key = `option_${l.toLowerCase()}` as "option_a";
          return (
            <label key={l} className="flex items-center gap-2 text-xs text-slate-500">
              <input type="radio" name="correct" checked={form.correct_option === l} onChange={() => set({ correct_option: l })} title="To‘g‘ri javob" />
              <span className="w-4 font-semibold">{l})</span>
              <input value={form[key]} onChange={(e) => set({ [key]: e.target.value })} className={input} />
            </label>
          );
        })}
        <p className="text-xs text-slate-400">To‘g‘ri javobni chapdagi doiracha bilan belgilang.</p>
        <label className="block text-xs text-slate-500">
          Izoh *
          <textarea value={form.explanation} onChange={(e) => set({ explanation: e.target.value })} rows={3} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs text-slate-500">
            Manba (qonun, modda) *
            <input value={form.source} onChange={(e) => set({ source: e.target.value })} placeholder="Mehnat kodeksi, 145-modda" className={input} />
          </label>
          <label className="block text-xs text-slate-500">
            lex.uz havola
            <input value={form.lex_url ?? ""} onChange={(e) => set({ lex_url: e.target.value || null })} placeholder="https://lex.uz/docs/..." className={input} />
          </label>
          <label className="block text-xs text-slate-500">
            Qiyinlik
            <select value={form.difficulty} onChange={(e) => set({ difficulty: Number(e.target.value) })} className={`${input} bg-white`}>
              <option value={1}>Oson</option>
              <option value={2}>O‘rta</option>
              <option value={3}>Qiyin</option>
            </select>
          </label>
          <label className="flex items-end gap-2 pb-2 text-xs text-slate-600">
            <input type="checkbox" checked={form.is_active} onChange={(e) => set({ is_active: e.target.checked })} />
            Botda ko‘rsatish
          </label>
        </div>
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
