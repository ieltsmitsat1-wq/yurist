"use client";

import { useEffect, useState } from "react";
import {
  getCrmAnalytics,
  getDashboardStats,
  getRiskBreakdown,
  getUsersChart,
  getInquiriesChart,
  getRevenueChart,
  type CrmAnalytics,
  type RevenuePoint,
  type DashboardStats,
  type RiskItem,
  type ChartPoint,
} from "@/lib/api";
import { PLATFORM_LABELS, formatCurrency, getRiskColor, stageLabel } from "@/lib/utils";
import StatsCard from "@/components/stats-card";
import SimpleChart from "@/components/simple-chart";

const PERIODS = [7, 30, 90, 365];

const RISK_LABELS: Record<string, string> = {
  low: "Past xavf",
  medium: "O'rta xavf",
  high: "Yuqori xavf",
  unrated: "Baholanmagan",
};

export default function DashboardPage() {
  const [days, setDays] = useState(30);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [crm, setCrm] = useState<CrmAnalytics | null>(null);
  const [risks, setRisks] = useState<RiskItem[]>([]);
  const [usersChart, setUsersChart] = useState<ChartPoint[]>([]);
  const [inquiriesChart, setInquiriesChart] = useState<ChartPoint[]>([]);
  const [revenueChart, setRevenueChart] = useState<RevenuePoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      getDashboardStats(),
      getCrmAnalytics(days),
      getRiskBreakdown(),
      getUsersChart(days),
      getInquiriesChart(days),
      getRevenueChart(days),
    ])
      .then(([s, c, r, uc, ic, rc]) => {
        setStats(s);
        setCrm(c);
        setRisks(r);
        setUsersChart(uc);
        setInquiriesChart(ic);
        setRevenueChart(rc);
        setError(null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Ma'lumotlarni yuklab bo'lmadi"))
      .finally(() => setLoading(false));
  }, [days]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin h-8 w-8 border-4 border-indigo-500 border-t-transparent rounded-full" />
      </div>
    );
  }

  const maxFunnel = Math.max(1, ...(crm?.funnel.map((f) => f.count) || [1]));
  const maxSource = Math.max(1, ...(crm?.sources.map((s) => s.count) || [1]));
  const maxTeam = Math.max(1, ...(crm?.team.map((t) => t.leads) || [1]));
  const riskTotal = risks.reduce((s, item) => s + item.count, 0) || 1;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Dashboard</h1>
          <p className="text-sm text-slate-500 mt-1">Umumiy ko&apos;rsatkichlar, voronka, manbalar va jamoa</p>
        </div>
        <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden">
          {PERIODS.map((p) => (
            <button key={p} onClick={() => setDays(p)} className={`text-sm px-3 py-2 ${days === p ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}>
              {p} kun
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          Dashboard yuklanmadi: {error}
        </div>
      )}

      {crm && (
        <div className="rounded-xl bg-white border border-slate-200 p-5">
          <div className="text-sm font-semibold text-slate-800 mb-2">📝 Qisqacha xulosa</div>
          <ul className="text-sm text-slate-700 space-y-1.5 list-disc pl-5">
            <li>So&apos;nggi {days} kunda <b>{crm.new_leads_period}</b> ta yangi murojaat keldi. Hammasi bo&apos;lib bazada <b>{crm.total_leads}</b> ta mijoz bor.</li>
            <li>
              Har 100 ta murojaatdan taxminan <b>{Math.round(crm.conversion_rate)}</b> tasi haqiqiy mijozga aylanyapti.
              {crm.conversion_rate < 10 ? " Bu ko'rsatkichni oshirish uchun yangi murojaatlarga tezroq javob bering." : " Yaxshi natija!"}
            </li>
            {crm.won + crm.lost > 0 && (
              <li>Yakunlangan muzokaralarning <b>{crm.win_rate}%</b>ida mijoz rozi bo&apos;ldi ({crm.won} ta rozi, {crm.lost} ta rad etdi).</li>
            )}
            <li>Hozir jarayondagi bitimlar umumiy qiymati: <b>{formatCurrency(crm.open_pipeline_value)}</b>.</li>
            {crm.tasks.overdue > 0 && (
              <li className="text-red-600"><b>{crm.tasks.overdue}</b> ta vazifaning muddati o&apos;tib ketgan — &quot;Bugun&quot; sahifasida ko&apos;ring.</li>
            )}
          </ul>
        </div>
      )}

      {stats && crm && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          <StatsCard title="Jami foydalanuvchilar" value={stats.total_users} subtitle={`+${stats.users_today} bugun · +${crm.new_leads_period} so'nggi ${days} kunda`} icon="👥" color="indigo" />
          <StatsCard title="Jami so'rovlar" value={stats.total_inquiries} subtitle={`+${stats.inquiries_today} bugun`} icon="💬" color="blue" />
          <StatsCard title="Jami daromad" value={formatCurrency(stats.total_revenue)} subtitle={`${days} kunda: ${formatCurrency(crm.revenue_period)} · ${stats.pending_payments} kutilmoqda`} icon="💰" color="green" />
          <StatsCard title="Referrallar" value={stats.referred_users} subtitle={`${stats.subscribers} obunachi`} icon="🔗" color="purple" />
        </div>
      )}

      {crm && (
        <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
          <Kpi label="Mijozga aylanish (konversiya)" value={`${crm.conversion_rate}%`} sub={`${crm.won} ta murojaat mijoz bo'ldi`} />
          <Kpi label="Rozi bo'lganlar ulushi" value={`${crm.win_rate}%`} sub={`${crm.won} rozi / ${crm.lost} rad etdi`} />
          <Kpi label="Ochiq bitimlar" value={formatCurrency(crm.open_pipeline_value)} sub="bitim summalari bo'yicha" />
          <Kpi label="To'lagan mijozlar" value={String(crm.paying_clients)} sub={`O'rtacha: ${formatCurrency(crm.avg_revenue_per_client)}`} />
          <Kpi label="Ochiq vazifalar" value={String(crm.tasks.open)} sub={`${crm.tasks.done_period} ta bajarildi (${days} kun)`} />
          <Kpi label="Muddati o'tgan" value={String(crm.tasks.overdue)} sub="vazifalar" danger={crm.tasks.overdue > 0} />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title={`📈 Yangi foydalanuvchilar (${days} kun)`}>
          <SimpleChart data={usersChart} dataKey="count" color="#6366f1" />
        </Card>
        <Card title={`📊 So'rovlar (${days} kun)`}>
          <SimpleChart data={inquiriesChart} dataKey="count" color="#3b82f6" />
        </Card>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-6">
        <div className="mb-4 flex items-baseline justify-between">
          <h3 className="text-sm font-semibold text-slate-700">💰 Daromad ({days} kun)</h3>
          <span className="text-sm font-semibold text-emerald-600">
            {formatCurrency(revenueChart.reduce((sum, p) => sum + Number(p.revenue || 0), 0))}
          </span>
        </div>
        <SimpleChart data={revenueChart} dataKey="revenue" color="#10b981" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {crm && (
          <Card title="🔻 Sotuv voronkasi">
            <div className="space-y-3">
              {crm.funnel.map((f) => (
                <Bar key={f.stage} label={stageLabel(f.stage)} count={f.count} max={maxFunnel} extra={f.value ? formatCurrency(f.value) : undefined} color={f.stage === "closed_lost" ? "bg-red-400" : f.stage === "closed_won" ? "bg-emerald-500" : "bg-indigo-500"} />
              ))}
              {crm.other_stages.map((f) => (
                <Bar key={f.stage} label={f.stage} count={f.count} max={maxFunnel} color="bg-slate-400" />
              ))}
            </div>
          </Card>
        )}

        {crm && (
          <Card title="📥 Lead manbalari">
            <div className="space-y-3">
              {crm.sources.length === 0 && <div className="text-sm text-slate-400">Ma&apos;lumot yo&apos;q</div>}
              {[...crm.sources].sort((a, b) => b.count - a.count).map((s) => (
                <Bar key={s.source} label={PLATFORM_LABELS[s.source] || s.source} count={s.count} max={maxSource} color="bg-sky-500" />
              ))}
            </div>
          </Card>
        )}

        {crm && (
          <Card title="👥 Jamoa yuklamasi (tayinlangan leadlar)">
            <div className="space-y-3">
              {crm.team.length === 0 && <div className="text-sm text-slate-400">Yurist yoki admin qo&apos;shilmagan (Sozlamalar)</div>}
              {crm.team.map((t) => (
                <Bar key={t.id} label={t.name} count={t.leads} max={maxTeam} color="bg-violet-500" />
              ))}
            </div>
          </Card>
        )}

        <Card title="⚠️ Xavf darajasi taqsimoti">
          <div className="space-y-4">
            {risks.map((r) => {
              const pct = Math.round((r.count / riskTotal) * 100);
              return (
                <div key={r.level} className="flex items-center gap-3">
                  <div className={`w-3 h-3 rounded-full ${getRiskColor(r.level)} shrink-0`} />
                  <div className="flex-1">
                    <div className="flex justify-between text-sm mb-1.5">
                      <span className="font-medium text-slate-700">{RISK_LABELS[r.level] || r.level}</span>
                      <span className="text-slate-500 font-semibold">{r.count} <span className="text-slate-400 font-normal">({pct}%)</span></span>
                    </div>
                    <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                      <div className={`h-full rounded-full transition-all duration-500 ${getRiskColor(r.level)}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>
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
