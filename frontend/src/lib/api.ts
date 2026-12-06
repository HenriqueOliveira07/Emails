import axios, { type InternalAxiosRequestConfig } from "axios";

const BASE = process.env.NEXT_PUBLIC_API_URL || "";

export const api = axios.create({ baseURL: BASE + "/api" });

// Controle de acesso: a chave (API_ACCESS_KEY do backend) fica só no navegador
// do operador, nunca no bundle. Em 401 o painel pede a chave e repete a chamada.
const KEY_STORAGE = "emailMonitorApiKey";

function readKey(): string | null {
  try {
    return typeof window !== "undefined" ? window.localStorage.getItem(KEY_STORAGE) : null;
  } catch {
    return null;
  }
}

api.interceptors.request.use((config) => {
  const key = readKey();
  if (key) config.headers.set("X-API-Key", key);
  return config;
});

api.interceptors.response.use(undefined, async (error) => {
  const cfg = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
  if (error.response?.status === 401 && typeof window !== "undefined" && cfg && !cfg._retried) {
    const key = window.prompt("Informe a chave de acesso da API (API_ACCESS_KEY):");
    if (key) {
      try {
        window.localStorage.setItem(KEY_STORAGE, key);
      } catch {
        /* armazenamento indisponível: usa só nesta chamada */
      }
      cfg._retried = true;
      cfg.headers.set("X-API-Key", key);
      return api.request(cfg);
    }
  }
  return Promise.reject(error);
});

export interface EmailItem {
  id: number;
  message_id: string;
  subject: string;
  sender_email: string;
  sender_name: string;
  body_preview: string;
  received_at: string | null;
  processed_at: string | null;
  priority: "CRITICO" | "ALTO" | "MEDIO" | "BAIXO";
  category: string;
  ai_summary: string;
  action_required: boolean;
  has_attachments: boolean;
  attachment_count: number;
  whatsapp_sent: boolean;
  whatsapp_sent_at: string | null;
  is_spam: boolean;
  processing_time_ms: number | null;
}

export interface DashboardStats {
  date: string;
  total_emails: number;
  by_priority: Record<string, number>;
  spam: number;
  attachments_saved: number;
  whatsapp_sent: number;
  errors: number;
}

export interface NotificationItem {
  id: number;
  email_id: number | null;
  channel: string;
  recipient: string;
  message_body: string;
  status: string;
  sent_at: string | null;
  error_message: string;
  retry_count: number;
  external_id: string;
  created_at: string | null;
}

export const fetchStats = (): Promise<DashboardStats> =>
  api.get("/dashboard/stats").then((r) => r.data);

export const fetchRecentEmails = (limit = 50): Promise<{ items: EmailItem[]; total: number }> =>
  api.get(`/dashboard/recent-emails?limit=${limit}`).then((r) => r.data);

export const fetchNotifications = (limit = 30): Promise<NotificationItem[]> =>
  api.get(`/dashboard/notifications?limit=${limit}`).then((r) => r.data);

export const fetchHealth = () => api.get("/dashboard/health").then((r) => r.data);

export const triggerCheck = () => api.post("/settings/trigger-check").then((r) => r.data);

export const fetchEmails = (params?: Record<string, string | number | boolean>) =>
  api.get("/emails", { params }).then((r) => r.data);
