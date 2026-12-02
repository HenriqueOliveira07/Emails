"use client";
import { useQuery } from "@tanstack/react-query";
import { fetchSettings, fetchHealth } from "@/lib/api";
import { PageShell, Panel } from "@/components/Layout/PageShell";

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 px-5 py-3 border-b border-slate-700/50 text-sm">
      <span className="text-slate-400">{k}</span>
      <span className="text-slate-200 text-right break-all">{v}</span>
    </div>
  );
}

const ok = (b: boolean) => (b ? <span className="text-emerald-400">configurado</span> : <span className="text-red-400">pendente</span>);

export default function SettingsPage() {
  const { data: s, isLoading, isError } = useQuery({ queryKey: ["settings"], queryFn: fetchSettings });
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: fetchHealth, refetchInterval: 60_000 });

  return (
    <PageShell title="Configurações">
      {isLoading && <p className="text-slate-400 text-sm">Carregando…</p>}
      {isError && <p className="text-red-400 text-sm">Falha ao carregar configurações.</p>}
      {s && (
        <div className="grid lg:grid-cols-2 gap-6">
          <Panel title="Integrações">
            <Row k="Outlook 365 (Graph API)" v={ok(s.integrations.outlook_configured)} />
            <Row k="Caixa monitorada" v={s.integrations.email_address} />
            <Row k="WhatsApp" v={<>{ok(s.integrations.whatsapp_configured)} · {s.whatsapp_provider}</>} />
            <Row k="Destino WhatsApp" v={s.integrations.whatsapp_to} />
            <Row k="Claude API" v={<>{ok(s.integrations.claude_configured)} · {s.claude_model}</>} />
            {health?.services &&
              Object.entries(health.services as Record<string, unknown>).map(([name, st]) => (
                <Row key={name} k={`Status: ${name}`} v={(st as { status?: string })?.status === "ok" ? <span className="text-emerald-400">ok</span> : <span className="text-red-400">{(st as { error?: string })?.error || "erro"}</span>} />
              ))}
          </Panel>
          <Panel title="Rotina">
            <Row k="Intervalo de verificação" v={`${s.check_interval_seconds}s`} />
            <Row k="E-mails por ciclo" v={s.max_emails_per_batch} />
            <Row k="Tamanho máx. de anexo" v={`${s.max_attachment_size_mb} MB`} />
            <Row k="Retenção de logs" v={`${s.log_retention_days} dias`} />
            <Row k="Ambiente" v={`${s.environment} · v${s.app_version}`} />
          </Panel>
          <Panel title="Palavras-chave de prioridade">
            {(["critical", "high", "medium"] as const).map((lvl) => (
              <div key={lvl} className="px-5 py-3 border-b border-slate-700/50">
                <div className="text-xs uppercase text-slate-400 mb-2">
                  {{ critical: "Crítico", high: "Alto", medium: "Médio" }[lvl]}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(s.priority_keywords[lvl] as string[]).map((k) => (
                    <span key={k} className="text-xs px-2 py-0.5 rounded bg-slate-700 text-slate-200">{k}</span>
                  ))}
                </div>
              </div>
            ))}
          </Panel>
        </div>
      )}
    </PageShell>
  );
}
