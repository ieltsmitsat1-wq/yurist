"use client";

import { useEffect, useState } from "react";
import { getCrmAnalytics, type CrmAnalytics } from "@/lib/api";
import { PLATFORM_LABELS, formatCurrency, stageLabel } from "@/lib/utils";

const PERIODS = [7, 30, 90, 365];

export default function ReportsPage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<CrmAnalytics | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getCrmAnalytics(days)
      .then((d) => { setData(d); setError(""); })
      .catch((e) => setError(e instanceof Error ? e.message : "Xatolik"));
  }, [days]);

  const maxFunnel = Math.max(1, ...(data?.funnel.map((f) => f.count) || [1]));
  const maxSource = Math.max(1, ...(data?.sources.map((s) => s.count) || [1]));
  const maxTeam = Math.max(1, ...(data?.team.map((t) => t.leads) || [1]));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">CRM Hisobotlar</h1>
          <p className="text-sm text-slate-500 mt-1">Konversiya, voronka, manbalar va jamoa samaradorligi</p>
        </div>
        <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden">
          {PERIODS.map((p) => (
            <button key={p} onClick={() => setDays(p)} className={`text-sm px-3 py-2 ${days === p ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}>
              {p} kun
            </button>
          ))}
        </div>
      </div>

      {error && <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{error}</div>}

      {!data ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin h-8 w-8 border-4 border-indigo-500 border-t-transparent rounded-full" />
        </div>
      ) : (
        <>
          <div className="rounded-xl bg-white border border-slate-200 p-5">
            <div className="text-sm font-semibold text-slate-800 mb-2">📝 Qisqacha xulosa</div>
            <ul className="text-sm text-slate-700 space-y-1.5 list-disc pl-5">
              <li>So&apos;nggi {days} kunda <b>{data.new_leads_period}</b> ta yangi murojaat keldi. Hammasi bo&apos;lib bazada <b>{data.total_leads}</b> ta mijoz bor.</li>
              <li>
                Har 100 ta murojaatdan taxminan <b>{Math.round(data.conversion_rate)}</b> tasi haqiqiy mijozga aylanyapti.
                {data.conversion_rate < 10 ? " Bu ko'rsatkichni oshirish uchun yangi murojaatlarga tezroq javob bering." : " Yaxshi natija!"}
              </li>
              {data.won + data.lost > 0 && (
                <li>Yakunlangan muzokaralarning <b>{data.win_rate}%</b>ida mijoz rozi bo&apos;ldi ({data.won} ta rozi, {data.lost} ta rad etdi).</li>
              )}
              <li>Hozir jarayondagi bitimlar umumiy qiymati: <b>{formatCurrency(data.open_pipeline_value)}</b>.</li>
              {data.tasks.overdue > 0 && (
                <li className="text-red-600"><b>{data.tasks.overdue}</b> ta vazifaning muddati o&apos;tib ketgan — &quot;Bugun&quot; sahifasida ko&apos;ring.</li>
              )}
            </ul>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Kpi label="Jami leadlar" value={String(data.total_leads)} sub={`+${data.new_leads_period} so'nggi ${days} kunda`} />
            <Kpi label="Mijozga aylanish (konversiya)" value={`${data.conversion_rate}%`} sub={`${data.won} ta murojaat mijoz bo'ldi`} />
            <Kpi label="Rozi bo'lganlar ulushi" value={`${data.win_rate}%`} sub={`${data.won} rozi / ${data.lost} rad etdi`} />
            <Kpi label="Ochiq bitimlar" value={formatCurrency(data.open_pipeline_value)} sub="bitim summalari bo'yicha" />
            <Kpi label={`Daromad (${days} kun)`} value={formatCurrency(data.revenue_period)} sub={`Jami: ${formatCurrency(data.total_revenue)}`} />
            <Kpi label="To'lagan mijozlar" value={String(data.paying_clients)} sub={`O'rtacha: ${formatCurrency(data.avg_revenue_per_client)}`} />
            <Kpi label="Ochiq vazifalar" value={String(data.tasks.open)} sub={`${data.tasks.done_period} ta bajarildi (${days} kun)`} />
            <Kpi label="Muddati o'tgan" value={String(data.tasks.overdue)} sub="vazifalar" danger={data.tasks.overdue > 0} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card title="🔻 Sotuv voronkasi">
              <div className="space-y-3">
                {data.funnel.map((f) => (
                  <Bar key={f.stage} label={stageLabel(f.stage)} count={f.count} max={maxFunnel} extra={f.value ? formatCurrency(f.value) : undefined} color={f.stage === "closed_lost" ? "bg-red-400" : f.stage === "closed_won" ? "bg-emerald-500" : "bg-indigo-500"} />
                ))}
                {data.other_stages.map((f) => (
                  <Bar key={f.stage} label={f.stage} count={f.count} max={maxFunnel} color="bg-slate-400" />
                ))}
              </div>
            </Card>

            <Card title="📥 Lead manbalari">
              <div className="space-y-3">
                {data.sources.length === 0 && <div className="text-sm text-slate-400">Ma&apos;lumot yo&apos;q</div>}
                {[...data.sources].sort((a, b) => b.count - a.count).map((s) => (
                  <Bar key={s.source} label={PLATFORM_LABELS[s.source] || s.source} count={s.count} max={maxSource} color="bg-sky-500" />
                ))}
              </div>
            </Card>

            <Card title="👥 Jamoa yuklamasi (tayinlangan leadlar)">
              <div className="space-y-3">
                {data.team.length === 0 && <div className="text-sm text-slate-400">Yurist yoki admin qo&apos;shilmagan (Sozlamalar)</div>}
                {data.team.map((t) => (
                  <Bar key={t.id} label={t.name} count={t.leads} max={maxTeam} color="bg-violet-500" />
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

function Kpi({ label, value, sub, danger }: { label: string; value: string; sub?: string; danger?: boolean }) {
  return (
    <div className={`bg-white rounded-xl border p-4 ${danger ? "border-red-200" : "border-slate-200"}`}>
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-xl font-bold mt-1 ${danger ? "text-red-600" : "text-slate-900"}`}>{value}</div>
      {sub && <div className="text-xs text-slate-400 mt-1">{sub}</div>}
    </div>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-6">
      <h3 className="text-sm font-semibold text-slate-700 mb-5">{title}</h3>
      {children}
    </div>
  );
}

function Bar({ label, count, max, extra, color }: { label: string; count: number; max: number; extra?: string; color: string }) {
  return (
    <div>
      <div className="flex justify-between text-sm mb-1">
        <span className="font-medium text-slate-700">{label}</span>
        <span className="text-slate-500">
          <span className="font-semibold">{count}</span>
          {extra && <span className="text-xs text-slate-400 ml-2">{extra}</span>}
        </span>
      </div>
      <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.round((count / max) * 100)}%` }} />
      </div>
    </div>
  );
}
