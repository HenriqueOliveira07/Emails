"use client";
import { ReactNode } from "react";
import { Sidebar } from "./Sidebar";
import { Header } from "./Header";

export function PageShell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <Header title={title} />
        <main className="flex-1 p-6 space-y-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}

export function Panel({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="bg-slate-800 border border-slate-700 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-700 flex items-center justify-between gap-4 flex-wrap">
        <h3 className="text-sm font-semibold text-white">{title}</h3>
        {actions}
      </div>
      <div className="overflow-x-auto">{children}</div>
    </div>
  );
}

export function StateRow({ cols, text }: { cols: number; text: string }) {
  return (
    <tr>
      <td colSpan={cols} className="px-4 py-8 text-center text-slate-400">{text}</td>
    </tr>
  );
}

export const TH = "px-4 py-3 text-left";
export const TD = "px-4 py-3 text-slate-300";
export const THEAD_ROW = "border-b border-slate-700 text-xs text-slate-400 uppercase tracking-wide";
export const TBODY_ROW = "border-b border-slate-700/50 hover:bg-slate-700/30";
