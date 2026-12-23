"use client";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchAllNotifications, retryNotification, fmtDate, NotificationItem } from "@/lib/api";
import { PageShell, Panel, StateRow, TH, TD, THEAD_ROW, TBODY_ROW } from "@/components/Layout/PageShell";

const STATUS_COLOR: Record<string, string> = {
  enviado: "text-emerald-400",
  entregue: "text-emerald-400",
  lido: "text-emerald-400",
  falhou: "text-red-400",
  pendente: "text-amber-400",
};

export default function NotificationsPage() {
  const qc = useQueryClient();
  const { data, isLoading, isError } = useQuery<NotificationItem[]>({
    queryKey: ["all-notifications"],
    queryFn: () => fetchAllNotifications(200),
    refetchInterval: 30_000,
  });
  const retry = useMutation({
    mutationFn: retryNotification,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["all-notifications"] }),
  });

  return (
    <PageShell title="Notificações WhatsApp">
      <Panel title="Histórico de notificações">
        <table className="w-full text-sm">
          <thead>
            <tr className={THEAD_ROW}>
              <th className={TH}>Data</th>
              <th className={TH}>Destinatário</th>
              <th className={TH}>Status</th>
              <th className={TH}>Mensagem</th>
              <th className={TH}>Tentativas</th>
              <th className={TH}></th>
            </tr>
          </thead>
          <tbody>
            {isLoading && <StateRow cols={6} text="Carregando…" />}
            {isError && <StateRow cols={6} text="Falha ao carregar notificações." />}
            {data?.length === 0 && <StateRow cols={6} text="Nenhuma notificação enviada ainda." />}
            {data?.map((n) => (
              <tr key={n.id} className={TBODY_ROW}>
                <td className={TD + " whitespace-nowrap"}>{fmtDate(n.sent_at || n.created_at)}</td>
                <td className={TD}>{n.recipient}</td>
                <td className={"px-4 py-3 font-medium " + (STATUS_COLOR[n.status] || "text-slate-300")}>{n.status}</td>
                <td className={TD + " max-w-md"}>
                  <pre className="whitespace-pre-wrap font-sans text-xs text-slate-400 line-clamp-4">{n.message_body}</pre>
                  {n.error_message && <p className="text-xs text-red-400 mt-1">{n.error_message}</p>}
                </td>
                <td className={TD}>{n.retry_count}</td>
                <td className="px-4 py-3">
                  {n.status === "falhou" && (
                    <button
                      onClick={() => retry.mutate(n.id)}
                      disabled={retry.isPending}
                      className="text-xs px-3 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50"
                    >
                      Reenviar
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </PageShell>
  );
}
