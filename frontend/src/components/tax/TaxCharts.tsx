"use client";
// Loaded as one chunk (next/dynamic from the pages): Recharts axes and series must mount together.
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette } from "@/lib/chartColors";
import { useTaxMoney } from "./shared";

/** Tax charged (output) against tax claimable (input), month by month. */
export default function TaxTrendChart({ data }: { data: { label: string; output: number; input: number }[] }) {
  const { theme } = useAppConfig();
  const palette = chartPalette(theme === "dark");
  const money = useTaxMoney();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data}>
        <CartesianGrid vertical={false} stroke={palette.grid} strokeDasharray="3 3" />
        <XAxis dataKey="label" tick={{ fontSize: 10, fill: palette.tick }} />
        <YAxis width={70} tick={{ fontSize: 10, fill: palette.tick }} />
        <Tooltip formatter={(v) => money(Number(v))} contentStyle={palette.tooltip} />
        <Legend iconType="circle" wrapperStyle={{ fontSize: 11 }} />
        <Bar isAnimationActive={false} name="Tax charged" dataKey="output" fill={palette.primary} radius={[3, 3, 0, 0]} />
        <Bar isAnimationActive={false} name="Tax claimable" dataKey="input" fill={palette.muted} radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
