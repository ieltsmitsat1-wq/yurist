"use client";

import { Plus, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  attachDocTemplateFile,
  bulkUploadDocTemplates,
  createDocTemplate,
  deleteDocTemplate,
  extractDocTemplateText,
  getDocTemplates,
  removeDocTemplateFile,
  updateDocTemplate,
  type DocTemplate,
  type DocTemplateInput,
} from "@/lib/api";

const EMPTY_FORM = {
  category_uz: "",
  category_ru: "",
  title_uz: "",
  title_ru: "",
  body_uz: "",
  body_ru: "",
  order: "0",
  is_active: true,
};

const INPUT = "w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500";

export default function TemplatesPage() {
  const [items, setItems] = useState<DocTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [editId, setEditId] = useState<number | null>(null);
  const [showModal, setShowModal] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [uploading, setUploading] = useState<"body_uz" | "body_ru" | null>(null);
  // original file the bot sends: existing name, a new File to upload on save, or none
  const [attached, setAttached] = useState<File | string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);

  async function handleBulk(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    if (!files.length) return;
    const category = prompt(
      `${files.length} ta fayl. Soha nomi (bo'sh qoldirsangiz har bir fayl nomidan taxminan aniqlanadi):`,
      ""
    );
    if (category === null) return;
    setBulkBusy(true);
    try {
      const res = await bulkUploadDocTemplates(files, category);
      alert(
        `Qo'shildi: ${res.created.length}` +
          (res.skipped.length ? `\nO'tkazib yuborildi (takror): ${res.skipped.join(", ")}` : "") +
          (res.failed.length ? `\nO'qib bo'lmadi:\n${res.failed.join("\n")}` : "")
      );
      load();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Yuklashda xatolik yuz berdi");
    } finally {
      setBulkBusy(false);
    }
  }

  async function handleUpload(field: "body_uz" | "body_ru", e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // let the same file be picked again
    if (!file) return;
    setUploading(field);
    setError(null);
    try {
      const text = await extractDocTemplateText(file);
      setForm((f) => ({
        ...f,
        [field]: text,
        title_uz: field === "body_uz" && !f.title_uz ? file.name.replace(/\.[^.]+$/, "") : f.title_uz,
      }));
      // the Uzbek sample itself is what the bot sends; .txt has no layout worth keeping
      if (field === "body_uz" && /\.(docx|pdf)$/i.test(file.name)) setAttached(file);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Faylni o'qib bo'lmadi");
    } finally {
      setUploading(null);
    }
  }

  function uploadButton(field: "body_uz" | "body_ru") {
    return (
      <label className="ml-2 inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold text-blue-600 bg-blue-50 hover:bg-blue-100 rounded-lg cursor-pointer">
        {uploading === field ? "O'qilmoqda..." : "Fayldan yuklash (.docx, .pdf, .txt)"}
        <input
          type="file"
          accept=".docx,.pdf,.txt"
          className="sr-only"
          disabled={uploading !== null}
          onChange={(e) => handleUpload(field, e)}
        />
      </label>
    );
  }

  function load() {
    getDocTemplates()
      .then(setItems)
      .catch(console.error)
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    load();
  }, []);

  function openAdd() {
    setEditId(null);
    setError(null);
    setForm(EMPTY_FORM);
    setAttached(null);
    setShowModal(true);
  }

  function openEdit(t: DocTemplate) {
    setEditId(t.id);
    setError(null);
    setForm({
      category_uz: t.category_uz,
      category_ru: t.category_ru || "",
      title_uz: t.title_uz,
      title_ru: t.title_ru || "",
      body_uz: t.body_uz,
      body_ru: t.body_ru || "",
      order: t.order.toString(),
      is_active: t.is_active,
    });
    setAttached(t.file_name);
    setShowModal(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    const payload: DocTemplateInput = {
      category_uz: form.category_uz.trim(),
      category_ru: form.category_ru.trim() || null,
      title_uz: form.title_uz.trim(),
      title_ru: form.title_ru.trim() || null,
      body_uz: form.body_uz.trim(),
      body_ru: form.body_ru.trim() || null,
      order: parseInt(form.order) || 0,
      is_active: form.is_active,
    };
    try {
      const saved = editId ? await updateDocTemplate(editId, payload) : await createDocTemplate(payload);
      if (attached instanceof File) await attachDocTemplateFile(saved.id, attached);
      else if (!attached && saved.file_name) await removeDocTemplateFile(saved.id);
      setShowModal(false);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Saqlashda xatolik yuz berdi");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(t: DocTemplate) {
    if (!confirm(`"${t.title_uz}" namunasini o'chirmoqchimisiz?`)) return;
    try {
      await deleteDocTemplate(t.id);
      load();
    } catch (err) {
      alert(err instanceof Error ? err.message : "O'chirishda xatolik yuz berdi");
    }
  }

  const categories = Array.from(new Set(items.map((t) => t.category_uz)));

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            Ariza namunalari
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Yuklangan asl fayl (.docx/.pdf) botda o&apos;zgarishsiz yuboriladi, fayl bo&apos;lmasa matndan DOCX yasaladi; ostida &quot;Yurist tayyorlab bersin&quot; (pullik) tugmasi chiqadi.
            Bo&apos;limni mijozlarga Sozlamalar → Bot menyulari orqali yoqing.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <label className="inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-white border border-slate-300 text-slate-700 rounded-xl text-sm font-semibold hover:bg-slate-50 shadow-sm cursor-pointer">
            {bulkBusy ? "Yuklanmoqda..." : "Ko'plab yuklash (.docx, .pdf)"}
            <input
              type="file"
              multiple
              accept=".docx,.pdf"
              className="sr-only"
              disabled={bulkBusy}
              onChange={handleBulk}
            />
          </label>
          <button
            onClick={openAdd}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-semibold hover:bg-indigo-700 shadow-sm"
          >
            <Plus aria-hidden className="h-4 w-4" /> Yangi namuna
          </button>
        </div>
      </div>

      {loading ? (
        <div className="p-12 text-center text-sm text-slate-500 bg-white rounded-xl border border-slate-200">
          Yuklanmoqda...
        </div>
      ) : items.length === 0 ? (
        <div className="p-12 text-center text-sm text-slate-400 bg-white rounded-xl border border-slate-200">
          Hali namuna qo&apos;shilmagan.
        </div>
      ) : (
        categories.map((cat) => (
          <div key={cat} className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
            <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 text-sm font-semibold text-slate-700">
              {cat}
            </div>
            <ul className="divide-y divide-slate-100">
              {items
                .filter((t) => t.category_uz === cat)
                .map((t) => (
                  <li key={t.id} className="p-4 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-semibold text-sm text-slate-900">
                        {t.title_uz}
                        {t.file_name && (
                          <span className="ml-2 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-600">
                            {t.file_name.split(".").pop()}
                          </span>
                        )}
                        {!t.is_active && (
                          <span className="ml-2 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-500">
                            Faol emas
                          </span>
                        )}
                      </div>
                      {t.title_ru && <div className="text-xs text-slate-400">{t.title_ru}</div>}
                      <p className="text-xs text-slate-500 mt-1 line-clamp-2 whitespace-pre-line">{t.body_uz}</p>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="text-[11px] text-slate-400">#{t.order}</span>
                      <button
                        onClick={() => openEdit(t)}
                        className="px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:text-blue-600 hover:bg-blue-50 rounded-lg"
                      >
                        Tahrirlash
                      </button>
                      <button
                        onClick={() => handleDelete(t)}
                        aria-label="O'chirish"
                        className="px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 rounded-lg"
                      >
                        <Trash2 aria-hidden className="h-4 w-4" />
                      </button>
                    </div>
                  </li>
                ))}
            </ul>
          </div>
        ))
      )}

      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm">
          <div className="bg-white rounded-2xl shadow-xl border border-slate-200 w-full max-w-3xl max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b border-slate-100 flex items-center justify-between">
              <h3 className="text-lg font-bold text-slate-900">
                {editId ? "Namunani tahrirlash" : "Yangi namuna"}
              </h3>
              <button
                onClick={() => setShowModal(false)}
                aria-label="Yopish"
                className="w-8 h-8 rounded-lg hover:bg-slate-100 text-slate-400 flex items-center justify-center"
              >
                <X aria-hidden className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="p-6 space-y-4">
              {error && (
                <div className="p-3 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl">{error}</div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block text-xs font-medium text-slate-700">
                  Soha (o&apos;zbekcha) *
                  <input
                    required
                    list="tpl-categories"
                    value={form.category_uz}
                    onChange={(e) => setForm({ ...form, category_uz: e.target.value })}
                    placeholder="Masalan: Mehnat huquqi"
                    className={`${INPUT} mt-1`}
                  />
                  <datalist id="tpl-categories">
                    {categories.map((c) => (
                      <option key={c} value={c} />
                    ))}
                  </datalist>
                </label>
                <label className="block text-xs font-medium text-slate-700">
                  Soha (ruscha)
                  <input
                    value={form.category_ru}
                    onChange={(e) => setForm({ ...form, category_ru: e.target.value })}
                    placeholder="Трудовое право"
                    className={`${INPUT} mt-1`}
                  />
                </label>
                <label className="block text-xs font-medium text-slate-700">
                  Ariza nomi (o&apos;zbekcha) *
                  <input
                    required
                    value={form.title_uz}
                    onChange={(e) => setForm({ ...form, title_uz: e.target.value })}
                    placeholder="Ish haqini undirish to'g'risida ariza"
                    className={`${INPUT} mt-1`}
                  />
                </label>
                <label className="block text-xs font-medium text-slate-700">
                  Ariza nomi (ruscha)
                  <input
                    value={form.title_ru}
                    onChange={(e) => setForm({ ...form, title_ru: e.target.value })}
                    className={`${INPUT} mt-1`}
                  />
                </label>
              </div>

              <div className="block text-xs font-medium text-slate-700">
                Matn (o&apos;zbekcha) * — bo&apos;sh qator yangi xatboshi; to&apos;ldiriladigan joylarni [qavs] ichida yozing
                {uploadButton("body_uz")}
                {attached && (
                  <span className="ml-2 inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 bg-emerald-50 rounded-lg">
                    Botda shu fayl yuboriladi: {typeof attached === "string" ? attached : attached.name}
                    <button
                      type="button"
                      onClick={() => setAttached(null)}
                      aria-label="Faylni olib tashlash"
                      className="ml-1 text-emerald-700 hover:text-red-600"
                    >
                      <X aria-hidden className="h-4 w-4" />
                    </button>
                  </span>
                )}
                <textarea
                  aria-label="Matn (o'zbekcha)"
                  required
                  rows={12}
                  value={form.body_uz}
                  onChange={(e) => setForm({ ...form, body_uz: e.target.value })}
                  className={`${INPUT} mt-1 font-mono`}
                />
              </div>
              <div className="block text-xs font-medium text-slate-700">
                Matn (ruscha) — bo&apos;sh qolsa o&apos;zbekchasi yuboriladi
                {uploadButton("body_ru")}
                <textarea
                  aria-label="Matn (ruscha)"
                  rows={6}
                  value={form.body_ru}
                  onChange={(e) => setForm({ ...form, body_ru: e.target.value })}
                  className={`${INPUT} mt-1 font-mono`}
                />
              </div>

              <div className="flex items-center gap-6">
                <label className="text-xs font-medium text-slate-700 flex items-center gap-2">
                  Tartib
                  <input
                    type="number"
                    value={form.order}
                    onChange={(e) => setForm({ ...form, order: e.target.value })}
                    className={`${INPUT} w-24`}
                  />
                </label>
                <label className="text-xs font-medium text-slate-700 flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.is_active}
                    onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
                    className="rounded w-4 h-4"
                  />
                  Botda ko&apos;rinsin
                </label>
              </div>

              <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-xl"
                >
                  Bekor qilish
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-5 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-xl hover:bg-indigo-700 disabled:opacity-50"
                >
                  {submitting ? "Saqlanmoqda..." : "Saqlash"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
