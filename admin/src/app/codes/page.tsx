"use client";

import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  deleteLegalCodePdf,
  getLegalCodes,
  uploadLegalCodePdf,
  type LegalCode,
  type LegalCodeEdition,
} from "@/lib/api";

const VARIANT_LABEL: Record<LegalCodeEdition["variant"], string> = {
  lat: "O'zbekcha (lotin)",
  cyr: "Ўзбекча (кирилл)",
  ru: "Ruscha",
};

// Same limit as the server: a Telegram bot cannot send files over 50 MB.
const MAX_MB = 45;

function formatSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("uz-UZ", { day: "2-digit", month: "2-digit", year: "numeric" });
}

export default function CodesPage() {
  const [codes, setCodes] = useState<LegalCode[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  function load() {
    getLegalCodes()
      .then(setCodes)
      .catch(console.error)
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    load();
  }, []);

  async function handleUpload(code: LegalCode, ed: LegalCodeEdition, e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // let the same file be picked again
    if (!file) return;
    if (!/\.pdf$/i.test(file.name)) {
      alert("Faqat .pdf fayl yuklanadi");
      return;
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      alert(`Fayl ${MAX_MB} MB dan katta: Telegram bot bunday faylni yubora olmaydi`);
      return;
    }
    const id = `${code.key}:${ed.variant}`;
    setBusy(id);
    try {
      await uploadLegalCodePdf(code.key, ed.variant, file);
      load();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Yuklashda xatolik yuz berdi");
    } finally {
      setBusy(null);
    }
  }

  async function handleDelete(code: LegalCode, ed: LegalCodeEdition) {
    if (!confirm(`«${ed.title}» uchun yuklangan PDF o'chirilsinmi? Bot PDF'ni yana Lex.uz'dan yasaydi.`)) return;
    try {
      await deleteLegalCodePdf(code.key, ed.variant);
      load();
    } catch (err) {
      alert(err instanceof Error ? err.message : "O'chirishda xatolik yuz berdi");
    }
  }

  const uploaded = codes.reduce((n, c) => n + c.editions.filter((e) => e.upload).length, 0);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
          Kodekslar
        </h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Nashrga o&apos;z PDF faylingizni yuklasangiz, botdagi «PDF» tugmasi shu faylni yuboradi. PDF yuklanmagan
          nashr uchun bot PDF&apos;ni Lex.uz matnidan yasaydi; DOCX har doim Lex.uz&apos;dan olinadi. Kodeksga o&apos;zgartirish
          kirsa, yangi PDF&apos;ni o&apos;zingiz yuklaysiz. Bo&apos;limni mijozlarga Sozlamalar → Bot menyulari orqali yoqing.
        </p>
        {!loading && (
          <p className="text-xs text-slate-600 mt-2 font-semibold">
            Yuklangan PDF: {uploaded} / {codes.length * 3}
          </p>
        )}
      </div>

      {loading ? (
        <div className="p-12 text-center text-sm text-slate-500 bg-white rounded-xl border border-slate-200">
          Yuklanmoqda...
        </div>
      ) : (
        <div className="space-y-3">
          {codes.map((code) => (
            <div key={code.key} className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
              <div className="px-4 py-3 bg-slate-50 border-b border-slate-200">
                <div className="text-sm font-semibold text-slate-800">{code.title_uz}</div>
                <div className="text-xs text-slate-400">{code.title_ru}</div>
              </div>
              <ul className="divide-y divide-slate-100">
                {code.editions.map((ed) => {
                  const id = `${code.key}:${ed.variant}`;
                  return (
                    <li key={ed.variant} className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-700">
                          {VARIANT_LABEL[ed.variant]}
                          <a
                            href={ed.page_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="ml-2 text-[11px] font-normal text-blue-600 hover:underline"
                          >
                            Lex.uz
                          </a>
                        </div>
                        {ed.upload ? (
                          <div className="text-xs text-slate-500 truncate">
                            <span className="mr-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
                              O&apos;z PDF
                            </span>
                            {ed.upload.file_name} · {formatSize(ed.upload.file_size)} · {formatDate(ed.upload.uploaded_at)}
                          </div>
                        ) : (
                          <div className="text-xs text-slate-400">PDF yuklanmagan: bot Lex.uz&apos;dan yasaydi</div>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <label
                          className={`inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg cursor-pointer ${
                            busy === id ? "text-slate-400 bg-slate-50" : "text-blue-600 bg-blue-50 hover:bg-blue-100"
                          }`}
                        >
                          {busy === id ? "Yuklanmoqda..." : ed.upload ? "Almashtirish" : "PDF yuklash"}
                          <input
                            type="file"
                            accept=".pdf,application/pdf"
                            className="sr-only"
                            disabled={busy !== null}
                            onChange={(e) => handleUpload(code, ed, e)}
                          />
                        </label>
                        {ed.upload && (
                          <button
                            onClick={() => handleDelete(code, ed)}
                            aria-label="O'chirish"
                            className="px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 rounded-lg"
                          >
                            <Trash2 aria-hidden className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
