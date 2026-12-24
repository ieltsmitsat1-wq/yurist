"use client";

import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

interface SimpleChartProps {
  data: { date: string; [key: string]: string | number }[];
  dataKey: string;
  label: string;
}

/** 2500000 -> "2.5 mln", 150000 -> "150 ming" */
function shortNumber(v: number): string {
  if (v >= 1_000_000) return `${+(v / 1_000_000).toFixed(1)} mln`;
  if (v >= 1_000) return `${+(v / 1_000).toFixed(1)} ming`;
  return String(v);
}

const COLOR = "var(--color-indigo-600)";

export default function SimpleChart({ data, dataKey, label }: SimpleChartProps) {
  if (!data.some((point) => Number(point[dataKey]) > 0)) {
    return (
      <div className="h-48 flex items-center justify-center text-slate-400 text-sm">
        Bu davrda ma&apos;lumot yo&apos;q
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={200}>
      <AreaChart data={data}>
        <defs>
          <linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={COLOR} stopOpacity={0.15} />
            <stop offset="95%" stopColor={COLOR} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="var(--color-slate-100)" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{ fontSize: 11, fill: "var(--color-slate-400)" }}
          tickLine={false}
          axisLine={false}
          tickFormatter={(v: string) => `${v.slice(8)}.${v.slice(5, 7)}`}
          minTickGap={24}
        />
        <YAxis
          tick={{ fontSize: 11, fill: "var(--color-slate-400)" }}
          tickLine={false}
          axisLine={false}
          width={60}
          allowDecimals={false}
          tickFormatter={shortNumber}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "white",
            border: "1px solid var(--color-slate-200)",
            borderRadius: "10px",
            fontSize: "13px",
            boxShadow: "0 4px 6px -1px rgb(0 0 0 / 0.1)",
          }}
        />
        <Area
          type="monotone"
          dataKey={dataKey}
          name={label}
          stroke={COLOR}
          strokeWidth={2}
          fill="url(#chart-fill)"
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, fill: "white", stroke: COLOR }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
