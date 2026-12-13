"use client";

import { useEffect, useState } from "react";
import { changeCredentials, checkAuth } from "@/lib/api";

const INPUT =
  "w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100";

/** Settings section: change the CRM login and password. */
export default function CredentialsSettings() {
  const [form, setForm] = useState({ current_password: "", new_username: "", new_password: "", confirm: "" });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    checkAuth()
      .then((me) => setForm((f) => (f.new_username ? f : { ...f, new_username: me.username })))
      .catch(() => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    if (form.new_password !== form.confirm) {
      setMessage({ type: "error", text: "Yangi parol va takrori mos kelmadi." });
      return;
    }
    setSaving(true);
    try {
      const res = await changeCredentials({
        current_password: form.current_password,
        new_username: form.new_username,
        new_password: form.new_password,
      });
      setForm({ current_password: "", new_username: res.username, new_password: "", confirm: "" });
      setMessage({ type: "success", text: "Login va parol yangilandi. Keyingi kirishda yangisidan foydalaning." });
    } catch (error) {
      setMessage({ type: "error", text: error instanceof Error ? error.message : "Saqlab bo'lmadi." });
    } finally {
      setSaving(false);
    }
  }

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [key]: e.target.value });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
          <span>🔐</span> Login va parol
        </h2>
        <p className="text-xs text-slate-500 mt-0.5">
          CRMga kirish loginini va parolini o&apos;zgartirish. Tasdiqlash uchun joriy parol kerak.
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

      <form onSubmit={submit} className="bg-white rounded-xl shadow-sm border border-slate-200 p-5 space-y-4 max-w-md">
        <label className="block space-y-1.5">
          <span className="text-xs font-semibold text-slate-600">Joriy parol</span>
          <input type="password" required autoComplete="current-password" className={INPUT}
            value={form.current_password} onChange={set("current_password")} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs font-semibold text-slate-600">Yangi login</span>
          <input type="text" required minLength={3} maxLength={100} autoComplete="username" className={INPUT}
            value={form.new_username} onChange={set("new_username")} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs font-semibold text-slate-600">Yangi parol (kamida 8 belgi)</span>
          <input type="password" required minLength={8} maxLength={200} autoComplete="new-password" className={INPUT}
            value={form.new_password} onChange={set("new_password")} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs font-semibold text-slate-600">Yangi parolni takrorlang</span>
          <input type="password" required minLength={8} maxLength={200} autoComplete="new-password" className={INPUT}
            value={form.confirm} onChange={set("confirm")} />
        </label>
        <button type="submit" disabled={saving}
          className="w-full rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 disabled:opacity-60 cursor-pointer">
          {saving ? "Saqlanmoqda..." : "Saqlash"}
        </button>
      </form>
    </div>
  );
}
