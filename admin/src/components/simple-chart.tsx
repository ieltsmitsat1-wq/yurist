"use client";

import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

interface SimpleChartProps {
  data: { date: string; [key: string]: string | number }[];
  dataKey: string;
  color: string;
  label: string;
}

/** 2500000 -> "2.5 mln", 150000 -> "150 ming" */
function shortNumber(v: number): string {
  if (v >= 1_000_000) return `${+(v / 1_000_000).toFixed(1)} mln`;
  if (v >= 1_000) return `${+(v / 1_000).toFixed(1)} ming`;
  return String(v);
}

export default function SimpleChart({ data, dataKey, color, label }: SimpleChartProps) {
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
          <linearGradient id={`gradient-${dataKey}-${color.slice(1)}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={color} stopOpacity={0.15} />
            <stop offset="95%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{ fontSize: 11, fill: "#94a3b8" }}
          tickLine={false}
          axisLine={false}
          tickFormatter={(v: string) => `${v.slice(8)}.${v.slice(5, 7)}`}
          minTickGap={24}
        />
        <YAxis
          tick={{ fontSize: 11, fill: "#94a3b8" }}
          tickLine={false}
          axisLine={false}
          width={60}
          allowDecimals={false}
          tickFormatter={shortNumber}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "white",
            border: "1px solid #e2e8f0",
            borderRadius: "10px",
            fontSize: "13px",
            boxShadow: "0 4px 6px -1px rgb(0 0 0 / 0.1)",
          }}
        />
        <Area
          type="monotone"
          dataKey={dataKey}
          name={label}
          stroke={color}
          strokeWidth={2.5}
          fill={`url(#gradient-${dataKey}-${color.slice(1)})`}
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, fill: "white", stroke: color }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
