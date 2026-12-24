const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" ? "/api/v1" : "http://localhost:8000/api/v1");

export function getSavedToken(): string {
  if (typeof window !== "undefined") {
    return localStorage.getItem("yurist_admin_token") || "";
  }
  return "";
}

export function saveToken(token: string): void {
  if (typeof window !== "undefined") {
    localStorage.setItem("yurist_admin_token", token);
    // Nothing reads a cookie copy of the token; clear any left by older versions.
    document.cookie = "yurist_admin_token=; path=/; max-age=0; SameSite=Lax";
  }
}

export function removeToken(): void {
  if (typeof window !== "undefined") {
    localStorage.removeItem("yurist_admin_token");
    document.cookie = "yurist_admin_token=; path=/; max-age=0; SameSite=Lax";
  }
}

export async function fetchApi<T>(
  endpoint: string,
  options?: RequestInit
): Promise<T> {
  // Only the token from the login page is sent: a NEXT_PUBLIC_ value would be built into the
  // public JavaScript and give anyone who opens the page full API access.
  const token = getSavedToken();
  const authHeaders: Record<string, string> = token
    ? {
        "X-Admin-Key": token,
        Authorization: `Bearer ${token}`,
      }
    : {};

  const res = await fetch(`${API_BASE}${endpoint}`, {
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...options?.headers,
    },
    ...options,
  });

  if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
    removeToken();
    window.location.href = "/login";
  }

  if (!res.ok) {
    let errorDetail = "";
    try {
      const errJson = await res.json();
      // 422 validation errors carry a list of {msg, loc}, not a text
      errorDetail = Array.isArray(errJson.detail)
        ? errJson.detail.map((d: { loc?: string[]; msg?: string }) => `${d.loc?.at(-1) ?? ""}: ${d.msg ?? ""}`).join("; ")
        : errJson.detail || errJson.message || JSON.stringify(errJson);
    } catch {
      errorDetail = res.statusText;
    }
    throw new Error(errorDetail || `API Error ${res.status}`);
  }
  return res.json();
}

export interface LoginResponse {
  ok: boolean;
  access_token: string;
  token_type: string;
  username: string;
}

export const loginAdmin = (username: string, password: string) =>
  fetchApi<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });

export const checkAuth = () =>
  fetchApi<{ ok: boolean; username: string }>("/auth/me");

// Changing the password signs out every older session; the reply carries a fresh token
// for this browser, which the caller saves.
export const changeCredentials = (data: { current_password: string; new_username: string; new_password: string }) =>
  fetchApi<{ ok: boolean; username: string; access_token: string; token_type: string }>(
    "/auth/change-credentials",
    {
      method: "POST",
      body: JSON.stringify(data),
    }
  );

// Signs out every session of the CRM login, this browser included.
export const logoutAllSessions = () =>
  fetchApi<{ ok: boolean }>("/auth/logout-all", { method: "POST" });

// Dashboard
export const getDashboardStats = () => fetchApi<DashboardStats>("/dashboard/stats");
export const getLeadPipeline = () => fetchApi<PipelineItem[]>("/dashboard/pipeline");
export const getRiskBreakdown = () => fetchApi<RiskItem[]>("/dashboard/risk-breakdown");
export const getUsersChart = (days = 30) => fetchApi<ChartPoint[]>(`/dashboard/users-chart?days=${days}`);
export const getInquiriesChart = (days = 30) => fetchApi<ChartPoint[]>(`/dashboard/inquiries-chart?days=${days}`);
export const getRevenueChart = (days = 30) => fetchApi<RevenuePoint[]>(`/dashboard/revenue-chart?days=${days}`);
export const getReferralAnalytics = () => fetchApi<ReferralAnalytics>("/dashboard/referral-stats");

// CRM
export const getLeads = (status?: string, limit = 50) =>
  fetchApi<Lead[]>(`/crm/leads?limit=${limit}${status ? `&lead_status=${status}` : ""}`);
export const getLeadDetail = (id: number) => fetchApi<LeadDetail>(`/crm/leads/${id}`);
export const updateLeadStatus = (id: number, lead_status: string) =>
  fetchApi<{ ok: boolean }>(`/crm/leads/${id}/status`, {
    method: "PUT",
    body: JSON.stringify({ lead_status }),
  });
export const updateLeadProfile = (
  id: number,
  data: { full_name?: string; phone_number?: string; lead_status?: string; free_questions_left?: number }
) =>
  fetchApi<{
    ok: boolean;
    full_name: string | null;
    phone_number: string | null;
    lead_status: string;
    free_questions_left: number;
  }>(
    `/crm/leads/${id}/profile`,
    {
      method: "PUT",
      body: JSON.stringify(data),
    }
  );

// Appointments (office / online consultations)
export interface Appointment {
  id: number;
  user_id: number;
  service_id: number | null;
  service_title: string | null;
  client_name: string | null;
  phone_number: string | null;
  platform: string | null;
  appointment_type: "online" | "offline" | string;
  scheduled_at: string | null;
  status: "pending_payment" | "confirmed" | "completed" | "cancelled" | string;
  created_at: string | null;
}

export const getAppointments = (status?: string, limit = 200) =>
  fetchApi<Appointment[]>(`/crm/appointments?limit=${limit}${status ? `&status_filter=${status}` : ""}`);
export const updateAppointmentStatus = (id: number, status: string) =>
  fetchApi<{ ok: boolean; id: number; status: string }>(`/crm/appointments/${id}/status`, {
    method: "PUT",
    body: JSON.stringify({ status }),
  });

// Instagram AI pause (human takeover)
export const getInstagramPause = (instagramId: string) =>
  fetchApi<{ instagram_id: string; paused: boolean }>(`/instagram/pause/${encodeURIComponent(instagramId)}`);
export const setInstagramPause = (instagram_id: string, pause: boolean, duration_minutes = 60) =>
  fetchApi<{ ok: boolean; paused: boolean }>("/instagram/pause", {
    method: "POST",
    body: JSON.stringify({ instagram_id, pause, duration_minutes }),
  });

// CRM (full): board, lead card, notes, tasks, analytics, export
export interface CrmProfile {
  email: string | null;
  company: string | null;
  source: string | null;
  tags: string[];
  deal_value: number | null;
  priority: "low" | "normal" | "high";
  assigned_to_id: number | null;
  assigned_to_name: string | null;
  next_follow_up_at: string | null;
  lost_reason: string | null;
}

export interface CrmLead extends Lead, CrmProfile {
  platform: string;
  instagram_username: string | null;
  inquiry_count: number;
  open_tasks: number;
  total_paid: number;
  last_activity_at: string | null;
  days_idle: number | null;
  health: "ok" | "warning" | "danger";
  next_task: { id: number; title: string; due_at: string | null; is_overdue: boolean } | null;
  needs_next_step: boolean;
  practice_area: string | null;
  temperature: "hot" | "warm" | "cold" | null;
  score: number;
  score_reasons: string[];
}

export type CrmTodayLead = Pick<
  CrmLead,
  | "id" | "full_name" | "phone_number" | "platform" | "instagram_username" | "lead_status"
  | "priority" | "deal_value" | "days_idle" | "temperature" | "practice_area" | "next_follow_up_at"
>;

export interface CrmToday {
  generated_at: string;
  counts: Record<
    "overdue_tasks" | "today_tasks" | "follow_ups" | "new_leads" | "forgotten" | "no_next_step" | "hot" | "unanswered" | "deadlines" | "total_actions",
    number
  >;
  unanswered: CrmUnansweredChat[];
  deadlines: CrmMatter[];
  overdue_tasks: CrmTask[];
  today_tasks: CrmTask[];
  follow_ups: CrmTodayLead[];
  new_leads: CrmTodayLead[];
  forgotten: CrmTodayLead[];
  no_next_step: CrmTodayLead[];
  hot: CrmTodayLead[];
}

export interface CrmUnansweredChat {
  id: number;
  full_name: string | null;
  platform: string;
  instagram_username: string | null;
  last_message: string;
  last_time: string;
}

// Legal cases (ishlar) with court dates / deadlines
export interface CrmMatter {
  id: number;
  user_id: number;
  lead_name: string | null;
  title: string;
  case_number: string | null;
  court: string | null;
  status: "open" | "closed";
  next_date: string | null;
  next_date_label: string | null;
  notes: string | null;
  assigned_to_id: number | null;
  assigned_to_name: string | null;
  is_overdue: boolean;
  is_soon: boolean;
}

export type CrmMatterInput = Omit<CrmMatter, "id" | "lead_name" | "assigned_to_name" | "is_overdue" | "is_soon">;

export const getCrmMatters = (p: { status?: string; user_id?: number } = {}) =>
  fetchApi<CrmMatter[]>(`/crm/matters${toQuery(p)}`);
export const createCrmMatter = (data: CrmMatterInput) =>
  fetchApi<CrmMatter>("/crm/matters", { method: "POST", body: JSON.stringify(data) });
export const updateCrmMatter = (id: number, data: CrmMatterInput) =>
  fetchApi<CrmMatter>(`/crm/matters/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteCrmMatter = (id: number) =>
  fetchApi<{ ok: boolean }>(`/crm/matters/${id}`, { method: "DELETE" });

export const getCrmToday = () => fetchApi<CrmToday>("/crm/today");

export interface CrmNote {
  id: number;
  user_id: number;
  note_type: "note" | "call" | "meeting" | "email" | "stage_change" | "system";
  text: string;
  author: string | null;
  created_at: string | null;
}

export interface CrmTask {
  id: number;
  user_id: number | null;
  lead_name: string | null;
  title: string;
  description: string | null;
  due_at: string | null;
  priority: "low" | "normal" | "high";
  status: "open" | "done";
  assigned_to_id: number | null;
  assigned_to_name: string | null;
  completed_at: string | null;
  created_at: string | null;
  is_overdue: boolean;
}

export interface CrmLeadCard {
  id: number;
  telegram_id: number;
  full_name: string | null;
  phone_number: string | null;
  language: string;
  platform: string;
  instagram_username: string | null;
  lead_status: string;
  free_questions_left: number;
  is_subscribed: boolean;
  referral_code: string | null;
  referral_count: number;
  created_at: string | null;
  total_paid: number;
  insights: Pick<
    CrmLead,
    "last_activity_at" | "days_idle" | "health" | "next_task" | "needs_next_step" | "practice_area" | "temperature" | "score" | "score_reasons"
  >;
  profile: CrmProfile;
  notes: CrmNote[];
  tasks: CrmTask[];
  inquiries: {
    id: number;
    question_text: string | null;
    risk_level: string | null;
    status: string;
    channel: string | null;
    detected_category: string | null;
    created_at: string | null;
  }[];
  transactions: { id: number; amount: number; payment_method: string; payment_status: string; created_at: string | null }[];
  appointments: { id: number; appointment_type: string; scheduled_at: string | null; status: string }[];
}

export interface CrmAnalytics {
  period_days: number;
  total_leads: number;
  new_leads_period: number;
  won: number;
  lost: number;
  conversion_rate: number;
  win_rate: number;
  open_pipeline_value: number;
  revenue_period: number;
  total_revenue: number;
  paying_clients: number;
  avg_revenue_per_client: number;
  funnel: { stage: string; count: number; value: number }[];
  other_stages: { stage: string; count: number }[];
  sources: { source: string; count: number }[];
  tasks: { open: number; overdue: number; done_period: number };
  team: { id: number; name: string; leads: number }[];
}

export interface CrmBoardFilters {
  search?: string;
  platform?: string;
  assigned_to_id?: number | "";
  tag?: string;
  priority?: string;
}

export interface CrmProfileUpdate {
  full_name?: string;
  phone_number?: string;
  email?: string;
  company?: string;
  source?: string;
  tags?: string[] | string;
  deal_value?: number | null;
  priority?: "low" | "normal" | "high";
  assigned_to_id?: number | null;
  next_follow_up_at?: string | null;
  lost_reason?: string;
  clear_fields?: string[];
}

function toQuery(params: Record<string, string | number | undefined | null>): string {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  });
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const getCrmBoard = (f: CrmBoardFilters = {}) =>
  fetchApi<CrmLead[]>(`/crm/board${toQuery({ ...f })}`);
export const getLeadCard = (id: number) => fetchApi<CrmLeadCard>(`/crm/leads/${id}/card`);
export const createCrmLead = (data: CrmProfileUpdate & { full_name: string; language?: string; lead_status?: string; note?: string }) =>
  fetchApi<{ ok: boolean; id: number }>("/crm/leads", { method: "POST", body: JSON.stringify(data) });
export const updateCrmProfile = (id: number, data: CrmProfileUpdate) =>
  fetchApi<CrmLeadCard>(`/crm/leads/${id}/crm-profile`, { method: "PUT", body: JSON.stringify(data) });
export const moveLeadStage = (id: number, lead_status: string, lost_reason?: string) =>
  fetchApi<{ ok: boolean; lead_status: string }>(`/crm/leads/${id}/stage`, {
    method: "PUT",
    body: JSON.stringify({ lead_status, lost_reason }),
  });
export const bulkMoveStage = (user_ids: number[], lead_status: string) =>
  fetchApi<{ ok: boolean; updated: number }>("/crm/leads/bulk-stage", {
    method: "POST",
    body: JSON.stringify({ user_ids, lead_status }),
  });
export const addLeadNote = (id: number, text: string, note_type: string = "note") =>
  fetchApi<CrmNote>(`/crm/leads/${id}/notes`, { method: "POST", body: JSON.stringify({ text, note_type }) });
export const deleteLeadNote = (noteId: number) =>
  fetchApi<{ ok: boolean }>(`/crm/notes/${noteId}`, { method: "DELETE" });
export const getCrmTasks = (p: { task_status?: string; due?: string; assigned_to_id?: number | ""; user_id?: number } = {}) =>
  fetchApi<CrmTask[]>(`/crm/tasks${toQuery(p)}`);
export const createCrmTask = (data: {
  title: string;
  description?: string;
  user_id?: number | null;
  due_at?: string | null;
  priority?: string;
  assigned_to_id?: number | null;
}) => fetchApi<CrmTask>("/crm/tasks", { method: "POST", body: JSON.stringify(data) });
export const updateCrmTask = (id: number, data: Partial<Omit<CrmTask, "id">> & { clear_fields?: string[] }) =>
  fetchApi<CrmTask>(`/crm/tasks/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteCrmTask = (id: number) =>
  fetchApi<{ ok: boolean }>(`/crm/tasks/${id}`, { method: "DELETE" });
export const getCrmAnalytics = (days = 30) => fetchApi<CrmAnalytics>(`/crm/analytics?days=${days}`);

export async function downloadLeadsCsv(f: CrmBoardFilters = {}): Promise<void> {
  const token = getSavedToken();
  const res = await fetch(`${API_BASE}/crm/export.csv${toQuery({ ...f })}`, {
    headers: token ? { "X-Admin-Key": token, Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`Eksport xatosi: ${res.status}`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `leads_${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// Inquiries
export const getInquiries = (risk?: string, limit = 50, inquiryStatus?: string) =>
  fetchApi<Inquiry[]>(`/crm/inquiries?limit=${limit}${risk ? `&risk_level=${risk}` : ""}${inquiryStatus ? `&inquiry_status=${inquiryStatus}` : ""}`);
export const approveInquiry = (id: number, final_response: string, send_to_client = false) =>
  fetchApi<{ ok: boolean; delivered: boolean; delivery_error: string | null }>(`/crm/inquiries/${id}/approve`, {
    method: "POST",
    body: JSON.stringify({ final_response, send_to_client }),
  });

// Services
export const getServices = () => fetchApi<Service[]>("/services");
export const createService = (data: Partial<Service>) =>
  fetchApi<{ ok: boolean; id: number }>("/services", {
    method: "POST",
    body: JSON.stringify(data),
  });
export const updateService = (id: number, data: Partial<Service>) =>
  fetchApi<{ ok: boolean }>(`/services/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const deleteService = (id: number) =>
  fetchApi<{ ok: boolean }>(`/services/${id}`, { method: "DELETE" });

// Transactions
export const getTransactions = (status?: string, limit = 50) =>
  fetchApi<Transaction[]>(`/transactions?limit=${limit}${status ? `&payment_status=${status}` : ""}`);
export const updateTransactionStatus = (id: number, payment_status: string) =>
  fetchApi<{ ok: boolean }>(`/transactions/${id}/status`, {
    method: "PUT",
    body: JSON.stringify({ payment_status }),
  });

// Types
export interface DashboardStats {
  total_users: number;
  users_today: number;
  total_inquiries: number;
  inquiries_today: number;
  total_revenue: number;
  pending_payments: number;
  referred_users: number;
  subscribers: number;
}

export interface PipelineItem {
  status: string;
  count: number;
}

export interface RiskItem {
  level: string;
  count: number;
}

export interface ChartPoint {
  date: string;
  count: number;
  [key: string]: string | number;
}

export interface RevenuePoint {
  date: string;
  revenue: number;
  [key: string]: string | number;
}

export interface ReferralAnalytics {
  total_referred: number;
  verified_referred: number;
  conversion_rate: number;
  top_referrers: { full_name: string; telegram_id: number; referral_count: number }[];
}

export interface Lead {
  id: number;
  telegram_id: number;
  full_name: string | null;
  phone_number: string | null;
  language: string;
  lead_status: string;
  free_questions_left: number;
  is_subscribed: boolean;
  created_at: string | null;
}

export interface LeadDetail extends Lead {
  referral_code: string | null;
  referred_by_id: number | null;
  inquiry_count: number;
  referral_count: number;
}

export interface Inquiry {
  id: number;
  user_id: number;
  channel?: string;
  detected_category?: string | null;
  question_text: string | null;
  stt_transcript: string | null;
  risk_level: string | null;
  risk_score: number | null;
  ai_draft_response: string | null;
  ai_upsell_offer: string | null;
  final_response: string | null;
  status: string;
  created_at: string | null;
}

export interface Service {
  id: number;
  title_uz: string;
  title_ru: string;
  description_uz: string | null;
  description_ru: string | null;
  price: string;
  service_type: string;
  is_active: boolean;
}

export interface Transaction {
  id: number;
  user_id: number;
  user_name: string;
  telegram_id: number;
  phone_number: string | null;
  amount: number;
  payment_method: string;
  payment_status: string;
  transaction_ref: string | null;
  service_title: string | null;
  problem_summary: string | null;
  inquiry_id: number | null;
  appointment_id: number | null;
  created_at: string | null;
}

// Helplines

export interface Helpline {
  id: number;
  category_uz: string | null;
  category_ru: string | null;
  organization_uz: string;
  organization_ru: string;
  phone_number: string;
  description_uz: string | null;
  description_ru: string | null;
  order: number;
  is_active: boolean;
}

// Helpline routes are admin-protected, so they must go through fetchApi (auth headers).
export const getHelplines = () => fetchApi<Helpline[]>("/helplines");
export const createHelpline = (data: Partial<Helpline>) =>
  fetchApi<Helpline>("/helplines", { method: "POST", body: JSON.stringify(data) });
export const updateHelpline = (id: number, data: Partial<Helpline>) =>
  fetchApi<Helpline>(`/helplines/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteHelpline = async (id: number): Promise<void> => {
  await fetchApi<{ ok: boolean }>(`/helplines/${id}`, { method: "DELETE" });
};

// Document templates («📄 Ariza namunalari»); blank Russian fields fall back to Uzbek in the bot.

export interface DocTemplate {
  id: number;
  category_uz: string;
  category_ru: string | null;
  title_uz: string;
  title_ru: string | null;
  body_uz: string;
  body_ru: string | null;
  order: number;
  is_active: boolean;
  file_name: string | null;
}

export type DocTemplateInput = Omit<DocTemplate, "id" | "file_name">;

export const getDocTemplates = () => fetchApi<DocTemplate[]>("/doc-templates");
export const createDocTemplate = (data: DocTemplateInput) =>
  fetchApi<DocTemplate>("/doc-templates", { method: "POST", body: JSON.stringify(data) });
export const updateDocTemplate = (id: number, data: DocTemplateInput) =>
  fetchApi<DocTemplate>(`/doc-templates/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteDocTemplate = async (id: number): Promise<void> => {
  await fetchApi<{ ok: boolean }>(`/doc-templates/${id}`, { method: "DELETE" });
};

// Upload a .docx/.pdf/.txt sample and get its text back for the template body.
export async function extractDocTemplateText(file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file);
  return (await postForm<{ text: string }>("/doc-templates/extract", body)).text;
}

async function postForm<T>(endpoint: string, body: FormData): Promise<T> {
  const token = getSavedToken();
  const res = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: token ? { "X-Admin-Key": token, Authorization: `Bearer ${token}` } : {},
    body,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Yuklash xatosi: ${res.status}`);
  return data as T;
}

// The original .docx/.pdf the bot sends as-is for this template.
export function attachDocTemplateFile(id: number, file: File): Promise<DocTemplate> {
  const body = new FormData();
  body.append("file", file);
  return postForm<DocTemplate>(`/doc-templates/${id}/file`, body);
}

export const removeDocTemplateFile = (id: number) =>
  fetchApi<DocTemplate>(`/doc-templates/${id}/file`, { method: "DELETE" });

// One template per file; blank category = guessed from the file name.
export function bulkUploadDocTemplates(
  files: File[],
  category: string
): Promise<{ created: string[]; skipped: string[]; failed: string[] }> {
  const body = new FormData();
  files.forEach((f) => body.append("files", f));
  if (category.trim()) body.append("category", category.trim());
  return postForm(`/doc-templates/bulk`, body);
}

// Legal codes («📚 Kodekslar»): the team's own PDF per edition; without one the bot builds a PDF from Lex.uz.

export interface LegalCodeUpload {
  file_name: string;
  file_size: number;
  uploaded_at: string;
}

export interface LegalCodeEdition {
  variant: "lat" | "cyr" | "ru";
  title: string;
  page_url: string;
  upload: LegalCodeUpload | null;
}

export interface LegalCode {
  key: string;
  title_uz: string;
  title_ru: string;
  editions: LegalCodeEdition[];
}

export const getLegalCodes = () => fetchApi<LegalCode[]>("/legal-codes");

export function uploadLegalCodePdf(key: string, variant: string, file: File): Promise<LegalCodeUpload> {
  const body = new FormData();
  body.append("file", file);
  return postForm<LegalCodeUpload>(`/legal-codes/${key}/${variant}/pdf`, body);
}

export const deleteLegalCodePdf = async (key: string, variant: string): Promise<void> => {
  await fetchApi<{ ok: boolean }>(`/legal-codes/${key}/${variant}/pdf`, { method: "DELETE" });
};

// Mandatory Subscription Channels & Groups
export interface MandatoryChannel {
  id: number;
  title: string;
  chat_id: string;
  url: string;
  order: number;
  is_active: boolean;
  created_at?: string;
  updated_at?: string;
}

export const getMandatoryChannels = () => fetchApi<MandatoryChannel[]>("/channels");
export const createMandatoryChannel = (data: Partial<MandatoryChannel>) =>
  fetchApi<MandatoryChannel>("/channels", {
    method: "POST",
    body: JSON.stringify(data),
  });
export const updateMandatoryChannel = (id: number, data: Partial<MandatoryChannel>) =>
  fetchApi<MandatoryChannel>(`/channels/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const deleteMandatoryChannel = (id: number) =>
  fetchApi<{ ok: boolean }>(`/channels/${id}`, { method: "DELETE" });
export const toggleMandatoryChannel = (id: number) =>
  fetchApi<MandatoryChannel>(`/channels/${id}/toggle`, { method: "PATCH" });

// Chats
export interface Dialog {
  user_id: number;
  telegram_id: number;
  full_name: string;
  phone_number: string | null;
  language: string;
  lead_status: string;
  free_questions_left?: number;
  last_message: string;
  last_sender: string;
  last_time: string | null;
  total_messages: number;
  platform?: "telegram" | "instagram" | "both" | string;
  instagram_id?: string | null;
  instagram_username?: string | null;
  channel?: string | null;
  inquiry_summary?: string | null;
  detected_category?: string | null;
  risk_level?: string | null;
}

export interface ChatMessageItem {
  id: number;
  user_id: number;
  telegram_id: number;
  sender_type: "user" | "bot" | "lawyer";
  message_type: string;
  text: string;
  media_url?: string | null;
  created_at: string;
  channel?: string | null;
}

export const getDialogs = (leadStatus = "") =>
  fetchApi<Dialog[]>(leadStatus ? `/chats?lead_status=${encodeURIComponent(leadStatus)}` : "/chats");
export const getMessages = (userId: number) => fetchApi<ChatMessageItem[]>(`/chats/${userId}`);
export const getReceiptImageBlob = async (userId: number, messageId: number): Promise<Blob> => {
  const token = getSavedToken();
  const authHeaders: Record<string, string> = token
    ? {
        "X-Admin-Key": token,
        Authorization: `Bearer ${token}`,
      }
    : {};
  const res = await fetch(`${API_BASE}/chats/${userId}/receipts/${messageId}`, {
    headers: authHeaders,
  });
  if (!res.ok) {
    throw new Error(`Receipt image request failed: ${res.status}`);
  }
  return res.blob();
};
export const sendLawyerMessage = (userId: number, text: string) =>
  fetchApi<ChatMessageItem>(`/chats/${userId}/send`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });

// Settings
export interface BotSettings {
  lawyer_telegram_id: number | null;
  admin_group_id: number | null;
  admin_telegram_ids: string | null;
  inquiry_debounce_seconds?: number;
}

export interface Prompts {
  PERSONA_SYSTEM_PROMPT_UZ: string;
  PERSONA_SYSTEM_PROMPT_RU: string;
  EXPRESS_AUDIT_PROMPT_UZ: string;
  EXPRESS_AUDIT_PROMPT_RU: string;
}

export const getBotSettings = () => fetchApi<BotSettings>("/settings/bot");
export const updateBotSettings = (data: BotSettings) =>
  fetchApi<{ ok: boolean }>("/settings/bot", {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const getPrompts = () => fetchApi<{ prompts: Prompts }>("/settings/prompts");
export const updatePrompts = (prompts: Prompts) =>
  fetchApi<{ ok: boolean; prompts: Prompts }>("/settings/prompts", {
    method: "PUT",
    body: JSON.stringify({ prompts }),
  });

// System Access Management (Lawyers, Groups, Admins)
export interface SystemAccessItem {
  id: number;
  telegram_id: number | null;
  instagram_id?: string | null;
  role: "lawyer" | "group" | "admin";
  name: string;
  description: string | null;
  is_active: boolean;
  created_at?: string;
  lead_topic_id?: number | null;
  contact_topic_id?: number | null;
  payment_topic_id?: number | null;
}

export const getSystemAccessList = (role?: string) =>
  fetchApi<SystemAccessItem[]>(`/settings/access${role ? `?role=${role}` : ""}`);

export const createSystemAccess = (data: {
  telegram_id?: number | null;
  instagram_id?: string | null;
  role: "lawyer" | "group" | "admin";
  name: string;
  description?: string | null;
  is_active?: boolean;
  lead_topic_id?: number | null;
  contact_topic_id?: number | null;
  payment_topic_id?: number | null;
}) =>
  fetchApi<SystemAccessItem>("/settings/access", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const updateSystemAccess = (
  id: number,
  data: Partial<Omit<SystemAccessItem, "id" | "created_at">>
) =>
  fetchApi<SystemAccessItem>(`/settings/access/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });

export type InstagramRole = "lawyer" | "admin" | null;

export const setInstagramRole = (instagramId: string, role: InstagramRole, name = "") =>
  fetchApi<{ instagram_id: string; role: InstagramRole }>(
    `/settings/instagram-roles/${encodeURIComponent(instagramId)}`,
    { method: "PUT", body: JSON.stringify({ role, name }) }
  );

// Bot main-menu sections: switched off = hidden from clients (lawyers/admins still see them)
export interface BotMenuSection {
  key: string;
  title_uz: string;
  title_ru: string;
  enabled: boolean;
  default_enabled: boolean;
  commands: string[];
}

export const getBotMenuSections = () => fetchApi<BotMenuSection[]>("/settings/bot-menu");
export const updateBotMenuSections = (sections: Record<string, boolean>) =>
  fetchApi<BotMenuSection[]>("/settings/bot-menu", {
    method: "PUT",
    body: JSON.stringify({ sections }),
  });

// Weekly Lex.uz law-news digest (off until switched on here)
export interface LawDigestConfig {
  enabled: boolean;
  weekday: number; // 0 = Monday ... 6 = Sunday (Tashkent)
  hour: number;
  minute: number;
  max_items: number;
  opted_out_users: number;
  feeds: Record<string, string>;
}

export interface LawDigest {
  id: number;
  week_key: string;
  language: string;
  period_start: string | null;
  period_end: string | null;
  item_count: number;
  status: "sending" | "sent" | "empty";
  sent_count: number;
  blocked_count: number;
  failed_count: number;
  created_at: string | null;
  finished_at: string | null;
  text: string;
}

export const getLawDigestConfig = () => fetchApi<LawDigestConfig>("/law-updates/config");
export const updateLawDigestConfig = (data: Partial<Omit<LawDigestConfig, "opted_out_users" | "feeds">>) =>
  fetchApi<LawDigestConfig>("/law-updates/config", { method: "PUT", body: JSON.stringify(data) });
export const previewLawDigest = (lang: "uz" | "ru") =>
  fetchApi<{ language: string; item_count: number; text: string }>(`/law-updates/preview?lang=${lang}`);
export const getLawDigests = () => fetchApi<LawDigest[]>("/law-updates/digests");

export const setTelegramRole =(telegramId: number, role: InstagramRole, name = "") =>
  fetchApi<{ telegram_id: number; role: InstagramRole }>(`/settings/telegram-roles/${telegramId}`, {
    method: "PUT",
    body: JSON.stringify({ role, name }),
  });

// Inbox quick-reply templates
export interface QuickReply {
  id: number;
  title: string;
  text: string;
  sort_order: number;
}

export const getQuickReplies = () => fetchApi<QuickReply[]>("/quick-replies");
export const createQuickReply = (data: { title: string; text: string; sort_order?: number }) =>
  fetchApi<QuickReply>("/quick-replies", { method: "POST", body: JSON.stringify(data) });
export const deleteQuickReply = (id: number) =>
  fetchApi<{ ok: boolean }>(`/quick-replies/${id}`, { method: "DELETE" });

export const deleteSystemAccess = (id: number) =>
  fetchApi<{ ok: boolean }>(`/settings/access/${id}`, {
    method: "DELETE",
  });

// Organization Profile & Payment Settings
export interface OrgSettings {
  id: number;
  card_number: string;
  card_holder: string;
  contact_phone: string;
  office_address: string;
  working_hours: string;
}

export const getOrgSettings = () => fetchApi<OrgSettings>("/settings/organization");
// current_password is needed only when the payment card number or holder changes.
export const updateOrgSettings = (
  data: Partial<Omit<OrgSettings, "id">> & { current_password?: string }
) =>
  fetchApi<OrgSettings>("/settings/organization", {
    method: "PUT",
    body: JSON.stringify(data),
  });

// --- Daily quiz questions (bot push "Kunlik savol") ---
export type QuizOption = "A" | "B" | "C" | "D";

export interface DailyQuestionInput {
  law_title: string;
  question: string;
  option_a: string;
  option_b: string;
  option_c: string;
  option_d: string;
  correct_option: QuizOption;
  explanation: string;
  source: string;
  lex_url: string | null;
  is_active: boolean;
}

export interface DailyQuestion extends DailyQuestionInput {
  id: number;
  answers_total: number;
  answers_correct: number;
}

export const getDailyQuestions = () => fetchApi<DailyQuestion[]>("/daily-questions");
export const createDailyQuestion = (data: DailyQuestionInput) =>
  fetchApi<DailyQuestion>("/daily-questions", { method: "POST", body: JSON.stringify(data) });
export const updateDailyQuestion = (id: number, data: DailyQuestionInput) =>
  fetchApi<DailyQuestion>(`/daily-questions/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteDailyQuestion = (id: number) =>
  fetchApi<{ ok: boolean }>(`/daily-questions/${id}`, { method: "DELETE" });

// --- Huquqshunosga murojaatlar (TZ F5.5) ---
export type LawyerRequestStatus = "new" | "accepted" | "called" | "rejected" | "closed";

export interface LawyerRequest {
  id: number;
  user_id: number;
  client_name: string | null;
  client_phone: string | null;
  client_telegram_id: number | null;
  region: string;
  summary: string;
  contact_time: string;
  attachments_count: number;
  status: LawyerRequestStatus;
  lawyer_note: string | null;
  handled_by: string | null;
  created_at: string | null;
  responded_at: string | null;
  status_changed_at: string | null;
  client_notified?: boolean;
}

export interface LawyerRequestStats {
  counts: Record<LawyerRequestStatus, number>;
  avg_response_minutes: number | null;
}

export const getLawyerRequests = (p: { status?: LawyerRequestStatus } = {}) =>
  fetchApi<LawyerRequest[]>(`/lawyer-requests${toQuery(p)}`);
export const getLawyerRequestStats = () => fetchApi<LawyerRequestStats>("/lawyer-requests/stats");
export const updateLawyerRequest = (
  id: number,
  data: { status?: LawyerRequestStatus; lawyer_note?: string | null; notify_client?: boolean }
) => fetchApi<LawyerRequest>(`/lawyer-requests/${id}`, { method: "PATCH", body: JSON.stringify(data) });

// --- Huquqiy testlar (TZ F12) ---
export type QuizOptionLetter = "A" | "B" | "C" | "D";

export interface QuizQuestionInput {
  subject: string;
  topic: string | null;
  question: string;
  option_a: string;
  option_b: string;
  option_c: string;
  option_d: string;
  correct_option: QuizOptionLetter;
  explanation: string;
  source: string;
  lex_url: string | null;
  difficulty: number;
  is_active: boolean;
}

export interface QuizQuestion extends QuizQuestionInput {
  id: number;
  times_answered: number;
  times_correct: number;
  open_reports: number;
}

export interface QuizReport {
  id: number;
  status: "open" | "resolved" | "dismissed";
  comment: string | null;
  created_at: string | null;
  question: QuizQuestion;
}

export interface QuizStats {
  questions: number;
  active_questions: number;
  sessions: number;
  answers: number;
  open_reports: number;
  subjects: { name: string; count: number }[];
  weekly_top: { name: string; points: number }[];
}

export const getQuizQuestions = (p: { subject?: string } = {}) =>
  fetchApi<QuizQuestion[]>(`/quiz/questions${toQuery(p)}`);
export const createQuizQuestion = (data: QuizQuestionInput) =>
  fetchApi<QuizQuestion>("/quiz/questions", { method: "POST", body: JSON.stringify(data) });
export const updateQuizQuestion = (id: number, data: QuizQuestionInput) =>
  fetchApi<QuizQuestion>(`/quiz/questions/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteQuizQuestion = (id: number) =>
  fetchApi<{ ok: boolean }>(`/quiz/questions/${id}`, { method: "DELETE" });
export const importQuizQuestions = (csv_text: string) =>
  fetchApi<{ created: number; errors: string[] }>("/quiz/questions/import", {
    method: "POST",
    body: JSON.stringify({ csv_text }),
  });
export const getQuizReports = (status: "open" | "resolved" | "dismissed" = "open") =>
  fetchApi<QuizReport[]>(`/quiz/reports${toQuery({ status })}`);
export const updateQuizReport = (id: number, status: "open" | "resolved" | "dismissed") =>
  fetchApi<{ id: number; status: string }>(`/quiz/reports/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
export const getQuizStats = () => fetchApi<QuizStats>("/quiz/stats");