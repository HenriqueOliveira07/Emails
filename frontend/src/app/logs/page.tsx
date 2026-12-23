"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { fetchProcessingLogs, fmtDate, ProcessingLogItem } from "@/lib/api";
import { PageShell, Panel, StateRow, TH, TD, THEAD_ROW, TBODY_ROW } from "@/components/Layout/PageShell";

export default function LogsPage() {
  const [onlyErrors, setOnlyErrors] = useState(false);
  const { data, isLoading, isError } = useQuery<ProcessingLogItem[]>({
    queryKey: ["processing-logs"],
    queryFn: () => fetchProcessingLogs(300),
    refetchInterval: 15_000,
  });
  const rows = (data || []).filter((l) => !onlyErrors || !l.success);

  return (
    <PageShell title="Logs de processamento">
      <Panel
        title="Eventos (auditoria)"
        actions={
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} />
            Somente erros
          </label>
        }
      >
        <table className="w-full text-sm">
          <thead>
            <tr className={THEAD_ROW}>
              <th className={TH}>Horário</th>
              <th className={TH}>Ação</th>
              <th className={TH}>Resultado</th>
              <th className={TH}>Duração</th>
              <th className={TH}>Detalhes</th>
            </tr>
          </thead>
          <tbody>
            {isLoading && <StateRow cols={5} text="Carregando…" />}
            {isError && <StateRow cols={5} text="Falha ao carregar logs." />}
            {data && rows.length === 0 && <StateRow cols={5} text="Nenhum evento." />}
            {rows.map((l) => (
              <tr key={l.id} className={TBODY_ROW}>
                <td className={TD + " whitespace-nowrap"}>{fmtDate(l.timestamp)}</td>
                <td className={TD + " font-mono text-xs"}>{l.action}</td>
                <td className={"px-4 py-3 text-xs font-medium " + (l.success ? "text-emerald-400" : "text-red-400")}>
                  {l.success ? "OK" : l.error_type || "ERRO"}
                </td>
                <td className={TD}>{l.duration_ms != null ? `${l.duration_ms} ms` : "—"}</td>
                <td className="px-4 py-3 text-xs text-slate-400 max-w-lg">
                  {l.error_message && <div className="text-red-400">{l.error_message}</div>}
                  {l.details && <code className="break-all">{JSON.stringify(l.details)}</code>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </PageShell>
  );
}
