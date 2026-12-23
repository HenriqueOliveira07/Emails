"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { fetchEmails, EmailItem } from "@/lib/api";
import { PageShell } from "@/components/Layout/PageShell";
import { EmailTable } from "@/components/Dashboard/EmailTable";

const PRIORITIES = [
  { v: "", l: "Todas" },
  { v: "CRITICO", l: "Crítico" },
  { v: "ALTO", l: "Alto" },
  { v: "MEDIO", l: "Médio" },
  { v: "BAIXO", l: "Baixo" },
];

export default function EmailsPage() {
  const [priority, setPriority] = useState("");
  const [sender, setSender] = useState("");
  const [onlyAttachments, setOnlyAttachments] = useState(false);

  const params: Record<string, string | number | boolean> = { limit: 200 };
  if (priority) params.priority = priority;
  if (sender.trim()) params.sender = sender.trim();
  if (onlyAttachments) params.has_attachments = true;

  const { data, isLoading, isError } = useQuery<{ items: EmailItem[] }>({
    queryKey: ["emails", params],
    queryFn: () => fetchEmails(params),
    refetchInterval: 30_000,
  });

  const input = "bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200";

  return (
    <PageShell title="E-mails">
      <div className="flex flex-wrap gap-3 items-center">
        <select className={input} value={priority} onChange={(e) => setPriority(e.target.value)}>
          {PRIORITIES.map((p) => <option key={p.v} value={p.v}>{p.l}</option>)}
        </select>
        <input
          className={input + " w-64"}
          placeholder="Filtrar por remetente…"
          value={sender}
          onChange={(e) => setSender(e.target.value)}
        />
        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input type="checkbox" checked={onlyAttachments} onChange={(e) => setOnlyAttachments(e.target.checked)} />
          Somente com anexos
        </label>
      </div>
      {isLoading && <p className="text-slate-400 text-sm">Carregando…</p>}
      {isError && <p className="text-red-400 text-sm">Falha ao carregar e-mails.</p>}
      {data && <EmailTable emails={data.items} />}
    </PageShell>
  );
}
