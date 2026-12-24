interface StatsCardProps {
  title: string;
  value: string | number;
  subtitle: string;
}

/** One figure of a stats strip: put several inside <StatsStrip>. */
export default function StatsCard({ title, value, subtitle }: StatsCardProps) {
  return (
    <div className="bg-white p-5">
      <p className="text-sm text-slate-500">{title}</p>
      <p className="mt-1 whitespace-nowrap text-2xl font-semibold tabular-nums text-slate-900">{value}</p>
      <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
    </div>
  );
}

/** Figures side by side in one panel; the 1px gap shows the background as divider lines. */
export function StatsStrip({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid gap-px overflow-hidden rounded-xl border border-slate-200 bg-slate-200 sm:auto-cols-fr sm:grid-flow-col">
      {children}
    </div>
  );
}
