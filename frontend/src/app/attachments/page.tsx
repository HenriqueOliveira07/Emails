"use client";
import { useQuery } from "@tanstack/react-query";
import { fetchAttachments, fmtDate, fmtBytes, AttachmentItem } from "@/lib/api";
import { PageShell, Panel, StateRow, TH, TD, THEAD_ROW, TBODY_ROW } from "@/components/Layout/PageShell";

export default function AttachmentsPage() {
  const { data, isLoading, isError } = useQuery<AttachmentItem[]>({
    queryKey: ["attachments"],
    queryFn: () => fetchAttachments(200),
    refetchInterval: 60_000,
  });

  return (
    <PageShell title="Anexos salvos">
      <Panel title="Arquivos em /Emails_Importantes">
        <table className="w-full text-sm">
          <thead>
            <tr className={THEAD_ROW}>
              <th className={TH}>Salvo em</th>
              <th className={TH}>Arquivo</th>
              <th className={TH}>Remetente</th>
              <th className={TH}>Tamanho</th>
              <th className={TH}>Caminho</th>
            </tr>
          </thead>
          <tbody>
            {isLoading && <StateRow cols={5} text="Carregando…" />}
            {isError && <StateRow cols={5} text="Falha ao carregar anexos." />}
            {data?.length === 0 && <StateRow cols={5} text="Nenhum anexo salvo ainda." />}
            {data?.map((a) => (
              <tr key={a.id} className={TBODY_ROW}>
                <td className={TD + " whitespace-nowrap"}>{fmtDate(a.saved_at)}</td>
                <td className={TD}>
                  <div className="text-white">{a.filename}</div>
                  {a.original_filename !== a.filename && (
                    <div className="text-xs text-slate-500">original: {a.original_filename}</div>
                  )}
                  {a.is_malicious && <div className="text-xs text-red-400">⚠ bloqueado (suspeito)</div>}
                </td>
                <td className={TD}>
                  <div>{a.sender_email}</div>
                  <div className="text-xs text-slate-500 truncate max-w-xs">{a.subject}</div>
                </td>
                <td className={TD + " whitespace-nowrap"}>{fmtBytes(a.file_size)}</td>
                <td className="px-4 py-3 text-xs font-mono text-slate-400 break-all">{a.file_path}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </PageShell>
  );
}
