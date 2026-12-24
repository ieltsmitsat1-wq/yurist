"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  getDialogs,
  getMessages,
  getReceiptImageBlob,
  getSystemAccessList,
  getTransactions,
  sendLawyerMessage,
  setInstagramRole,
  setTelegramRole,
  updateLeadProfile,
  type Dialog,
  type ChatMessageItem as Message,
  type Transaction,
} from "@/lib/api";
import {
  PAYMENT_METHOD_LABELS,
  PAYMENT_STATUS_LABELS,
  formatCurrency,
  formatDate,
  formatShortTime,
  getStatusColor,
  stageLabel,
} from "@/lib/utils";
import InstagramAiToggle from "@/components/instagram-ai-toggle";
import LeadAssignee from "@/components/lead-assignee";
import QuickReplies from "@/components/quick-replies";

const LEAD_STATUSES = [
  { value: "new", label: "Yangi" },
  { value: "need_call", label: "Telefon qilish kerak" },
  { value: "paid", label: "To‘lov qilgan" },
  { value: "service_purchased", label: "Xizmat sotib olgan" },
  { value: "verified_lead", label: "Tasdiqlangan" },
  { value: "express_audit", label: "Express audit" },
  { value: "proposal_sent", label: "Taklif yuborildi" },
  { value: "appointment_booked", label: "Uchrashuv belgilandi" },
  { value: "in_progress", label: "Jarayonda" },
  { value: "completed", label: "Tugallandi" },
  { value: "closed_won", label: "Muvaffaqiyatli" },
  { value: "lost", label: "Yo‘qotildi" },
] as const;

const TEAM_ROLES = [
  { value: "client", label: "Mijoz" },
  { value: "lawyer", label: "Yurist" },
  { value: "admin", label: "Admin" },
] as const;

/** The backend gives staff this balance or more: unlimited questions, not a number to edit. */
const UNLIMITED_QUESTIONS = 999999;

type RoleValue = (typeof TEAM_ROLES)[number]["value"];

/** Key of a dialog's account in the team-role map, or null when it has no account a role can attach to. */
function roleKey(dialog: Dialog): string | null {
  if (dialog.platform === "instagram" || dialog.channel === "instagram" || dialog.instagram_id) {
    return dialog.instagram_id ? `ig:${dialog.instagram_id}` : null;
  }
  return dialog.telegram_id > 0 ? `tg:${dialog.telegram_id}` : null;
}

export default function ChatsPage() {
  const searchParams = useSearchParams();
  const [dialogs, setDialogs] = useState<Dialog[]>([]);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [receiptUrls, setReceiptUrls] = useState<Record<number, string>>({});
  const [replyText, setReplyText] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [platformFilter, setPlatformFilter] = useState<"all" | "telegram" | "instagram">("all");
  // "" = every status; the ref lets the 5s poll read the current filter
  const [statusFilter, setStatusFilter] = useState("");
  const statusFilterRef = useRef("");
  // Client whose data is in the profile form; also fills it when the page opens by ?userId=
  const [profileUserId, setProfileUserId] = useState<number | null>(null);
  const [profileName, setProfileName] = useState("");
  const [profilePhone, setProfilePhone] = useState("");
  const [profileStatus, setProfileStatus] = useState("new");
  const [profileFree, setProfileFree] = useState(0);
  // null = role not touched; the shown role then comes from the loaded access list
  const [roleDraft, setRoleDraft] = useState<RoleValue | null>(null);
  // Team roles from the access list, keyed by roleKey(): "ig:<instagram id>" or "tg:<telegram id>"
  const [teamRoles, setTeamRoles] = useState<Record<string, "lawyer" | "admin">>({});
  const [savingProfile, setSavingProfile] = useState(false);
  const [loadingDialogs, setLoadingDialogs] = useState(true);
  const [loadingTransactions, setLoadingTransactions] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [profileNotice, setProfileNotice] = useState<{ ok: boolean; text: string } | null>(null);
  // Lets a slow response see that another client was opened meanwhile
  const openUserIdRef = useRef<number | null>(null);
  const [showMessages, setShowMessages] = useState(false);
  // Customer info panel: open by default only where it fits beside the chat (xl+).
  // Safe to read window here: the page renders only after the client-side auth check.
  const [showInfo, setShowInfo] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(min-width: 1280px)").matches,
  );
  const messagesEndRef = useRef<HTMLDivElement>(null);

  async function fetchDialogs() {
    const status = statusFilterRef.current;
    try {
      const data = await getDialogs(status);
      if (status === statusFilterRef.current) setDialogs(data || []);
    } catch (error) {
      console.error("Failed to fetch dialogs:", error);
    } finally {
      if (status === statusFilterRef.current) setLoadingDialogs(false);
    }
  }

  function changeStatusFilter(value: string) {
    statusFilterRef.current = value;
    setStatusFilter(value);
    setLoadingDialogs(true);
    void fetchDialogs();
  }

  async function fetchDialogsSilently() {
    const status = statusFilterRef.current;
    try {
      const data = await getDialogs(status);
      // a poll started before the filter changed must not overwrite the new list
      if (data && status === statusFilterRef.current) {
        setDialogs(data);
      }
    } catch (error) {
      console.debug("Silent dialog poll failed:", error);
    }
  }

  async function fetchTeamRoles() {
    try {
      const items = await getSystemAccessList();
      const map: Record<string, "lawyer" | "admin"> = {};
      for (const item of items || []) {
        if (!item.is_active || (item.role !== "lawyer" && item.role !== "admin")) continue;
        if (item.instagram_id) map[`ig:${item.instagram_id}`] = item.role;
        if (item.telegram_id && item.telegram_id > 0) map[`tg:${item.telegram_id}`] = item.role;
      }
      setTeamRoles(map);
    } catch (error) {
      console.error("Failed to fetch team roles:", error);
    }
  }

  async function fetchTransactions() {
    try {
      const data = await getTransactions(undefined, 200);
      setTransactions(data || []);
    } catch (error) {
      console.error("Failed to fetch transactions:", error);
    } finally {
      setLoadingTransactions(false);
    }
  }

  async function fetchMessages(userId: number) {
    openUserIdRef.current = userId;
    setLoadingMessages(true);
    setMessages([]);
    setSendError("");
    try {
      const data = await getMessages(userId);
      if (openUserIdRef.current === userId) setMessages(data || []);
    } catch (error) {
      console.error("Failed to fetch messages:", error);
      if (openUserIdRef.current === userId) setSendError("Xabarlar yuklanmadi. Internetni tekshirib, qayta oching.");
    } finally {
      if (openUserIdRef.current === userId) setLoadingMessages(false);
    }
  }

  async function fetchMessagesSilently(userId: number) {
    try {
      const data = await getMessages(userId);
      if (data && openUserIdRef.current === userId) {
        setMessages((prev) => {
          if (JSON.stringify(prev) !== JSON.stringify(data)) {
            return data;
          }
          return prev;
        });
      }
    } catch (error) {
      console.debug("Silent messages poll failed:", error);
    }
  }

  const handleSelectUser = (userId: number) => {
    // A draft written for one client must not be sent to the next one
    if (userId !== selectedUserId) setReplyText("");
    setProfileUserId(null);
    setSelectedUserId(userId);
    setShowMessages(true);
    fetchMessages(userId);
  };

  async function handleSaveProfile() {
    if (!selectedUserId) return;
    setSavingProfile(true);
    setProfileNotice(null);
    try {
      const saved = await updateLeadProfile(selectedUserId, {
        full_name: profileName.trim(),
        phone_number: profilePhone.trim(),
        lead_status: profileStatus,
        // staff balance is above the API limit for edits, so leave it out
        free_questions_left: profileFree >= UNLIMITED_QUESTIONS ? undefined : profileFree,
      });
      const dialog = dialogs.find((d) => d.user_id === selectedUserId);
      const key = dialog ? roleKey(dialog) : null;
      const currentRole = (key && teamRoles[key]) || "client";
      if (dialog && key && roleDraft !== null && roleDraft !== currentRole) {
        const newRole = roleDraft === "client" ? null : roleDraft;
        const result = key.startsWith("ig:")
          ? await setInstagramRole(dialog.instagram_id as string, newRole, profileName.trim())
          : await setTelegramRole(dialog.telegram_id, newRole, profileName.trim());
        setTeamRoles((previous) => {
          const next = { ...previous };
          if (result.role) next[key] = result.role;
          else delete next[key];
          return next;
        });
        setRoleDraft(null);
      }
      setDialogs((previous) =>
        previous.map((dialog) =>
          dialog.user_id === selectedUserId
            ? {
                ...dialog,
                full_name: saved.full_name || "Mijoz",
                phone_number: saved.phone_number,
                lead_status: saved.lead_status,
                free_questions_left: saved.free_questions_left,
              }
            : dialog
        )
      );
      if (openUserIdRef.current === selectedUserId) setProfileNotice({ ok: true, text: "Saqlandi" });
    } catch (error) {
      console.error("Failed to update customer profile:", error);
      if (openUserIdRef.current === selectedUserId) {
        setProfileNotice({ ok: false, text: `Saqlanmadi: ${error instanceof Error ? error.message : "xatolik"}` });
      }
    } finally {
      setSavingProfile(false);
    }
  }

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUserId || !replyText.trim()) return;

    setSending(true);
    setSendError("");
    try {
      const newMessage = await sendLawyerMessage(selectedUserId, replyText);
      if (openUserIdRef.current === selectedUserId) {
        setMessages((prev) => [...prev, newMessage]);
        setReplyText("");
      }
      setDialogs((prev) =>
        prev
          .map((d) =>
            d.user_id === selectedUserId
              ? {
                  ...d,
                  last_message: newMessage.text,
                  last_sender: "lawyer",
                  last_time: newMessage.created_at,
                  total_messages: d.total_messages + 1,
                }
              : d
          )
          .sort(
            (a, b) =>
              new Date(b.last_time || 0).getTime() - new Date(a.last_time || 0).getTime()
          )
      );
    } catch (error) {
      console.error("Error sending message:", error);
      if (openUserIdRef.current === selectedUserId) {
        setSendError(`Xabar yuborilmadi: ${error instanceof Error ? error.message : "xatolik"}`);
      }
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    const initialTimer = window.setTimeout(() => {
      void fetchDialogs();
      const requestedUserId = Number(searchParams.get("userId"));
      if (requestedUserId > 0) {
        setSelectedUserId(requestedUserId);
        setShowMessages(true);
        void fetchMessages(requestedUserId);
      }
      void fetchTransactions();
      void fetchTeamRoles();
    }, 0);
    const timer = setInterval(() => {
      fetchDialogsSilently();
    }, 5000);
    return () => {
      window.clearTimeout(initialTimer);
      clearInterval(timer);
    };
  }, [searchParams]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView();
  }, [messages]);

  useEffect(() => {
    let cancelled = false;
    const receiptMessages = messages.filter(
      (message) => message.message_type === "photo" && message.media_url
    );
    const objectUrls: string[] = [];

    async function loadReceiptImages() {
      const loaded = await Promise.all(
        receiptMessages.map(async (message) => {
          try {
            const blob = await getReceiptImageBlob(message.user_id, message.id);
            const url = URL.createObjectURL(blob);
            objectUrls.push(url);
            return [message.id, url] as const;
          } catch (error) {
            console.error("Failed to load receipt image:", error);
            return null;
          }
        })
      );
      if (!cancelled) {
        setReceiptUrls(Object.fromEntries(loaded.filter(Boolean) as [number, string][]));
      }
    }

    void loadReceiptImages();
    return () => {
      cancelled = true;
      objectUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [messages]);

  useEffect(() => {
    if (!selectedUserId) return;
    const timer = setInterval(() => {
      fetchMessagesSilently(selectedUserId);
    }, 4000);
    return () => clearInterval(timer);
  }, [selectedUserId]);

  const selectedDialog = dialogs.find((d) => d.user_id === selectedUserId);
  if (selectedDialog && profileUserId !== selectedDialog.user_id) {
    setProfileUserId(selectedDialog.user_id);
    setProfileName(selectedDialog.full_name || "");
    setProfilePhone(selectedDialog.phone_number || "");
    setProfileStatus(selectedDialog.lead_status || "new");
    setProfileFree(selectedDialog.free_questions_left ?? 0);
    setRoleDraft(null);
    setProfileNotice(null);
  }
  const selectedRoleKey = selectedDialog ? roleKey(selectedDialog) : null;
  const profileRole: RoleValue = roleDraft ?? ((selectedRoleKey && teamRoles[selectedRoleKey]) || "client");
  const selectedTransactions = transactions
    .filter((transaction) => transaction.user_id === selectedUserId)
    .sort(
      (a, b) =>
        new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()
    );
  // Every client photo is now saved, so a receipt is the photo the payment flow marked as one
  const isReceiptText = (text?: string | null) =>
    Boolean(
      text?.toLowerCase().includes("to'lov cheki") || text?.toLowerCase().includes("to‘lov cheki")
    );
  const receiptSubmitted = messages.some(
    (message) => message.sender_type === "user" && isReceiptText(message.text)
  );
  const latestReceiptMessage = [...messages]
    .reverse()
    .find(
      (message) =>
        message.message_type === "photo" &&
        message.media_url &&
        message.sender_type === "user" &&
        isReceiptText(message.text)
    );
  const filteredDialogs = dialogs.filter((dialog) => {
    const matchesSearch =
      !searchQuery ||
      dialog.full_name?.toLowerCase().includes(searchQuery.toLowerCase()) ||
      dialog.phone_number?.includes(searchQuery) ||
      dialog.last_message?.toLowerCase().includes(searchQuery.toLowerCase());
    const isInstagram =
      dialog.platform === "instagram" ||
      dialog.channel === "instagram" ||
      Boolean(dialog.instagram_id);
    const matchesPlatform =
      platformFilter === "all" ||
      (platformFilter === "instagram" && isInstagram) ||
      (platformFilter === "telegram" && !isInstagram);
    return matchesSearch && matchesPlatform;
  });
  const selectedPlatformIsInstagram =
    selectedDialog?.platform === "instagram" ||
    selectedDialog?.channel === "instagram" ||
    Boolean(selectedDialog?.instagram_id);

  return (
    <div className="relative flex h-[calc(100vh-8.5rem)] min-h-[560px] lg:h-[calc(100vh-4rem)] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* Left pane: inbox menu */}
      <aside className={`shrink-0 border-r border-slate-200 bg-white ${showMessages ? "hidden md:flex md:w-[280px]" : "flex w-full md:w-[280px]"}`}>
        <div className="flex h-full w-full flex-col">
          <div className="border-b border-slate-200 px-4 py-3.5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-950">Xabarlar</h2>
              <span className="rounded-full bg-slate-100 px-2 py-1 text-[11px] font-semibold text-slate-600">
                {dialogs.length}
              </span>
            </div>
            <div className="relative">
              <svg className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="m21 21-4.35-4.35m1.35-5.15a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z" />
              </svg>
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Qidirish..."
                className="h-10 w-full rounded-lg border border-slate-200 bg-slate-50 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400"
              />
            </div>
            <div className="mt-2.5 flex gap-1 rounded-lg bg-slate-100 p-1">
              {([
                ["all", "Hammasi"],
                ["telegram", "Telegram"],
                ["instagram", "Instagram"],
              ] as const).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setPlatformFilter(value)}
                  className={`flex-1 rounded-md px-2 py-1.5 text-[11px] font-semibold ${
                    platformFilter === value
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-500 hover:text-slate-700"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <select
              value={statusFilter}
              onChange={(event) => changeStatusFilter(event.target.value)}
              aria-label="Mijoz holati bo'yicha filtr"
              className={`mt-2.5 h-9 w-full rounded-lg border px-2.5 text-xs font-semibold ${
                statusFilter
                  ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                  : "border-slate-200 bg-white text-slate-700"
              }`}
            >
              <option value="">Barcha holatlar</option>
              {LEAD_STATUSES.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>
        </div>
          <div className="flex-1 overflow-y-auto">
          {loadingDialogs ? (
            <div className="p-8 text-center text-slate-400">
              <div className="animate-spin h-6 w-6 border-3 border-indigo-500 border-t-transparent rounded-full mx-auto mb-2" />
              Yuklanmoqda...
            </div>
          ) : filteredDialogs.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-400">Yozishmalar topilmadi</div>
          ) : (
            filteredDialogs.map((d) => (
              <div
                key={d.user_id}
                onClick={() => handleSelectUser(d.user_id)}
                className={`cursor-pointer border-b border-slate-100 px-3.5 py-3 transition-colors ${
                  selectedUserId === d.user_id
                    ? "bg-indigo-50"
                    : "hover:bg-slate-50"
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                    d.platform === "instagram" || d.channel === "instagram" || d.instagram_id
                      ? "bg-pink-100 text-pink-700"
                      : "bg-sky-100 text-sky-700"
                  }`}>
                    {d.full_name?.charAt(0)?.toUpperCase() || "?"}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="mb-0.5 flex items-start justify-between gap-2">
                      <h3 className="truncate text-[13px] font-semibold text-slate-900">{d.full_name}</h3>
                      <span className="shrink-0 text-[11px] text-slate-400">
                        {formatShortTime(d.last_time)}
                      </span>
                    </div>
                    <p className="truncate text-xs text-slate-500">
                      {d.last_sender === "user" ? "" : d.last_sender === "bot" ? "Bot: " : "Siz: "}
                      {d.last_message}
                    </p>
                    <div className="mt-1.5 flex items-center gap-1.5">
                    {d.platform === "instagram" || d.channel === "instagram" || d.instagram_id ? (
                        <span className="rounded bg-pink-50 px-1.5 py-0.5 text-[11px] font-semibold text-pink-700">Instagram</span>
                    ) : (
                        <span className="rounded bg-sky-50 px-1.5 py-0.5 text-[11px] font-semibold text-sky-700">Telegram</span>
                    )}
                      {d.total_messages > 0 && (
                        <span className="text-[11px] text-slate-400">{d.total_messages} xabar</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))
          )}
          </div>
        </div>
      </aside>

      {/* Center pane: messages */}
      <section className={`min-w-0 flex-1 flex-col bg-slate-50 ${!showMessages ? "hidden md:flex" : "flex"}`}>
        {selectedUserId ? (
          <>
            <header className="flex h-[73px] shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-4 md:px-5">
              <button
                onClick={() => {
                  setShowMessages(false);
                  setShowInfo(false);
                }}
                className="-ml-2 rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-700 md:hidden"
                aria-label="Suhbatlar ro'yxatiga qaytish"
              >
                <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M15 18l-6-6 6-6" />
                </svg>
              </button>
              <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                selectedPlatformIsInstagram ? "bg-pink-100 text-pink-700" : "bg-sky-100 text-sky-700"
              }`}>
                {selectedDialog?.full_name?.charAt(0)?.toUpperCase() || "?"}
              </div>
              <div className="min-w-0 flex-1">
                <h3 className="truncate text-sm font-semibold text-slate-950">{selectedDialog?.full_name}</h3>
                <p className="mt-0.5 truncate text-[11px] text-slate-500">
                  {selectedPlatformIsInstagram
                    ? `@${selectedDialog?.instagram_username || "Instagram"}`
                    : `Telegram • ${selectedDialog?.telegram_id}`}
                </p>
              </div>
              <span className={`hidden rounded-full px-2 py-1 text-[11px] font-semibold sm:inline ${
                selectedPlatformIsInstagram
                  ? "bg-pink-50 text-pink-700"
                  : "bg-sky-50 text-sky-700"
              }`}>
                {selectedPlatformIsInstagram ? "Instagram Direct" : "Telegram Bot"}
              </span>
              {selectedPlatformIsInstagram && selectedDialog?.instagram_id && (
                <InstagramAiToggle key={selectedDialog.instagram_id} instagramId={selectedDialog.instagram_id} />
              )}
              <button
                type="button"
                onClick={() => setShowInfo((open) => !open)}
                aria-pressed={showInfo}
                aria-label={showInfo ? "Mijoz ma’lumotlarini yopish" : "Mijoz ma’lumotlarini ochish"}
                title={showInfo ? "Ma’lumotlarni yopish" : "Mijoz ma’lumotlari"}
                className={`shrink-0 rounded-lg p-2 transition-colors ${
                  showInfo
                    ? "bg-indigo-50 text-indigo-600"
                    : "text-slate-500 hover:bg-slate-100 hover:text-slate-700"
                }`}
              >
                <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <rect x="3" y="4" width="18" height="16" rx="2" strokeWidth={1.8} />
                  <path strokeLinecap="round" strokeWidth={1.8} d="M15 4v16" />
                </svg>
              </button>
            </header>

            <div className="flex-1 overflow-y-auto px-4 py-5 md:px-7">
              {loadingMessages ? (
                <div className="mt-10 text-center text-sm text-slate-400">
                  <div className="mx-auto mb-2 h-6 w-6 animate-spin rounded-full border-2 border-indigo-500 border-t-transparent" />
                  Xabarlar yuklanmoqda...
                </div>
              ) : messages.length === 0 ? (
                <div className="mt-16 text-center">
                  <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-slate-200 text-slate-500">
                    <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.7} d="M8.5 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-3.5 3v-3Z" />
                    </svg>
                  </div>
                  <p className="text-sm text-slate-500">Bu suhbat hali bo‘sh</p>
                </div>
              ) : (
                <div className="space-y-3">
                  {messages.map((m) => {
                    const isLawyer = m.sender_type === "lawyer";
                    const isBot = m.sender_type === "bot";
                    return (
                      <div key={m.id} className={`flex ${isLawyer ? "justify-end" : "justify-start"}`}>
                        <div
                          className={`max-w-[82%] rounded-2xl px-3.5 py-2.5 ${
                            isLawyer
                              ? "rounded-br-md bg-indigo-600 text-white"
                              : isBot
                                ? "rounded-bl-md border border-blue-100 bg-blue-50 text-slate-800"
                                : "rounded-bl-md border border-slate-200 bg-white text-slate-800"
                          }`}
                        >
                          <div className={`mb-1 text-[11px] font-semibold ${isLawyer ? "text-indigo-100" : "text-slate-400"}`}>
                            {isLawyer ? "Huquqshunos" : isBot ? "Bot / AI" : "Mijoz"}
                          </div>
                          {m.message_type === "photo" && receiptUrls[m.id] && (
                            <a href={receiptUrls[m.id]} target="_blank" rel="noreferrer" className="mb-1.5 block">
                              <img
                                src={receiptUrls[m.id]}
                                alt="Rasm"
                                className="max-h-56 rounded-lg object-contain"
                              />
                            </a>
                          )}
                          <div className="whitespace-pre-wrap text-[13px] leading-[1.55]">{m.text}</div>
                          <div className={`mt-1 text-right text-[11px] ${isLawyer ? "text-indigo-100" : "text-slate-400"}`}>
                            {formatShortTime(m.created_at)}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            <div className="shrink-0 border-t border-slate-200 bg-white px-4 py-3 md:px-5">
              <QuickReplies
                draft={replyText}
                onPick={(text) => setReplyText((prev) => (prev.trim() ? `${prev}\n${text}` : text))}
              />
              {sendError && (
                <div role="alert" className="mb-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  {sendError}
                </div>
              )}
              <form onSubmit={handleSendMessage} className="flex items-end gap-2">
                <textarea
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Mijozga xabar yozing..."
                  rows={1}
                  className="max-h-28 min-h-10 flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2.5 text-sm placeholder:text-slate-400"
                  disabled={sending}
                />
                <button
                  type="submit"
                  disabled={sending || !replyText.trim()}
                  className="h-10 rounded-lg bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {sending ? "Yuborilmoqda..." : "Yuborish"}
                </button>
              </form>
            </div>
          </>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
            <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-full bg-slate-200 text-slate-500">
              <svg className="h-6 w-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.6} d="M8.5 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-3.5 3v-3Z" />
              </svg>
            </div>
            <p className="text-sm text-slate-500">Yozishmani ko‘rish uchun mijozni tanlang</p>
          </div>
        )}
      </section>

      {/* Right pane: customer information. Toggled from the chat header;
          beside the chat on xl+, slides over it on smaller screens. */}
      {showInfo && (
        <div
          className="absolute inset-0 z-20 bg-slate-900/30 xl:hidden"
          onClick={() => setShowInfo(false)}
          aria-hidden="true"
        />
      )}
      <aside
        className={`${showInfo ? "block" : "hidden"} absolute inset-y-0 right-0 z-30 w-[300px] max-w-[90%] shrink-0 border-l border-slate-200 bg-white shadow-xl xl:static xl:z-auto xl:w-[280px] xl:max-w-none xl:shadow-none`}
      >
        <button
          type="button"
          onClick={() => setShowInfo(false)}
          aria-label="Mijoz ma’lumotlarini yopish"
          className="absolute right-2 top-2 z-10 rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
        >
          <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18 18 6M6 6l12 12" />
          </svg>
        </button>
        {selectedDialog ? (
          <div className="h-full overflow-y-auto">
            <div className="border-b border-slate-200 px-5 py-5 text-center">
              <div className={`mx-auto flex h-14 w-14 items-center justify-center rounded-full text-lg font-semibold ${
                selectedPlatformIsInstagram ? "bg-pink-100 text-pink-700" : "bg-sky-100 text-sky-700"
              }`}>
                {selectedDialog.full_name?.charAt(0)?.toUpperCase() || "?"}
              </div>
              <h3 className="mt-3 truncate text-sm font-semibold text-slate-950">{selectedDialog.full_name}</h3>
              <p className="mt-1 text-[11px] text-slate-500">
                {selectedPlatformIsInstagram ? "Instagram Direct" : "Telegram Bot"}
              </p>
            </div>

            <div className="border-b border-slate-200 px-5 py-4">
              <h4 className="mb-3 text-[11px] font-bold uppercase tracking-wider text-slate-400">Mijoz ma’lumotlari</h4>
              <div className="space-y-3 text-xs">
                <label className="block">
                  <span className="mb-1 block text-slate-400">Ism</span>
                  <input
                    value={profileName}
                    onChange={(event) => setProfileName(event.target.value)}
                    className="h-9 w-full rounded-lg border border-slate-200 px-3 font-medium text-slate-800"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-slate-400">Telefon raqami</span>
                  <input
                    type="tel"
                    value={profilePhone}
                    onChange={(event) => setProfilePhone(event.target.value)}
                    placeholder="+998 ..."
                    className="h-9 w-full rounded-lg border border-slate-200 px-3 font-medium text-slate-800"
                  />
                </label>
                <div>
                  <span className="mb-1 block text-slate-400">
                    {selectedPlatformIsInstagram ? "Telegram / Instagram ID" : "Telegram ID"}
                  </span>
                  <div className="flex h-9 items-center rounded-lg border border-slate-100 bg-slate-50 px-3 font-mono text-[11px] text-slate-500">
                    {selectedPlatformIsInstagram
                      ? selectedDialog.instagram_id || "-"
                      : selectedDialog.telegram_id}
                  </div>
                </div>
                <div>
                  <span className="mb-1 block text-slate-400">Holati</span>
                  <select
                    value={profileStatus}
                    onChange={(event) => setProfileStatus(event.target.value)}
                    className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 font-medium text-slate-800"
                  >
                    {/* a status outside the list would otherwise be shown as "Yangi" */}
                    {!LEAD_STATUSES.some((status) => status.value === profileStatus) && (
                      <option value={profileStatus}>{stageLabel(profileStatus)}</option>
                    )}
                    {LEAD_STATUSES.map((status) => (
                      <option key={status.value} value={status.value}>
                        {status.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <span className="mb-1 block text-slate-400">Bepul savollar qoldi</span>
                  {profileFree >= UNLIMITED_QUESTIONS ? (
                    <div className="flex h-9 items-center rounded-lg border border-slate-100 bg-slate-50 px-3 text-slate-600">Cheksiz (jamoa a’zosi)</div>
                  ) : (
                  <>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="number"
                      min={0}
                      max={1000}
                      value={profileFree}
                      onChange={(event) =>
                        setProfileFree(Math.min(1000, Math.max(0, Math.floor(Number(event.target.value) || 0))))
                      }
                      aria-label="Bepul savollar qoldi"
                      className="h-9 w-16 rounded-lg border border-slate-200 px-2 text-center font-semibold text-slate-800"
                    />
                    {[1, 3, 5].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setProfileFree((value) => Math.min(1000, value + n))}
                        className="h-9 flex-1 rounded-lg border border-slate-200 bg-slate-50 font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        +{n}
                      </button>
                    ))}
                  </div>
                  <p className="mt-1 text-[11px] text-slate-400">«Saqlash» bosilganda yangilanadi</p>
                  </>
                  )}
                </div>
                <LeadAssignee key={selectedDialog.user_id} userId={selectedDialog.user_id} />
                {selectedRoleKey && (
                  <div>
                    <span className="mb-1 block text-slate-400">Rol</span>
                    <select
                      value={profileRole}
                      onChange={(event) => setRoleDraft(event.target.value as RoleValue)}
                      className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 font-medium text-slate-800"
                    >
                      {TEAM_ROLES.map((role) => (
                        <option key={role.value} value={role.value}>
                          {role.label}
                        </option>
                      ))}
                    </select>
                    {profileRole !== "client" && (
                      <p className="mt-1 text-[11px] text-slate-400">
                        Bot bu akkauntga mijoz sifatida javob bermaydi
                      </p>
                    )}
                  </div>
                )}
                <button
                  type="button"
                  onClick={handleSaveProfile}
                  disabled={savingProfile}
                  className="h-9 w-full rounded-lg bg-indigo-600 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {savingProfile ? "Saqlanmoqda..." : "Saqlash"}
                </button>
                {profileNotice && (
                  <p role="status" className={profileNotice.ok ? "text-emerald-700" : "text-red-700"}>
                    {profileNotice.text}
                  </p>
                )}
              </div>
            </div>

            <div className="border-b border-slate-200 px-5 py-4">
              <div className="mb-3 flex items-center justify-between">
                <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  To‘lovlar
                </h4>
                {!loadingTransactions && selectedTransactions.length > 0 && (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-500">
                    {selectedTransactions.length}
                  </span>
                )}
              </div>
              {loadingTransactions ? (
                <p className="text-xs text-slate-400">To‘lovlar yuklanmoqda...</p>
              ) : selectedTransactions.length === 0 ? (
                <p className="text-xs leading-relaxed text-slate-400">
                  Bu mijozda to‘lovlar mavjud emas.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {selectedTransactions.map((transaction) => (
                    <div
                      key={transaction.id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-sm font-bold text-slate-900">
                          {formatCurrency(transaction.amount)}
                        </span>
                        <span
                          className={`rounded-full px-1.5 py-0.5 text-[11px] font-semibold ${getStatusColor(
                            transaction.payment_status
                          )}`}
                        >
                          {PAYMENT_STATUS_LABELS[transaction.payment_status] ||
                            transaction.payment_status}
                        </span>
                      </div>
                      <p className="mt-1 truncate text-xs font-medium text-slate-700">
                        {transaction.service_title || "Yuridik xizmat / Konsultatsiya"}
                      </p>
                      <div className="mt-2 space-y-1 text-[11px] text-slate-500">
                        <div className="flex justify-between gap-2">
                          <span>Usul</span>
                          <span className="text-right font-medium text-slate-700">
                            {PAYMENT_METHOD_LABELS[transaction.payment_method] ||
                              transaction.payment_method}
                          </span>
                        </div>
                        {transaction.payment_method === "p2p_card" && (
                          <>
                            <div className="flex justify-between gap-2">
                              <span>Chek</span>
                              <span
                                className={`text-right font-semibold ${
                                  receiptSubmitted ? "text-emerald-600" : "text-amber-600"
                                }`}
                              >
                                {receiptSubmitted ? "Yuborilgan" : "Kutilmoqda"}
                              </span>
                            </div>
                            {latestReceiptMessage && receiptUrls[latestReceiptMessage.id] && (
                              <a
                                href={receiptUrls[latestReceiptMessage.id]}
                                target="_blank"
                                rel="noreferrer"
                                className="mt-2 block overflow-hidden rounded-md border border-slate-200 bg-white"
                              >
                                <img
                                  src={receiptUrls[latestReceiptMessage.id]}
                                  alt="To‘lov cheki"
                                  className="max-h-36 w-full object-contain"
                                />
                                <span className="block border-t border-slate-100 px-2 py-1 text-center text-[11px] font-semibold text-indigo-600">
                                  Chekni kattalashtirish
                                </span>
                              </a>
                            )}
                          </>
                        )}
                        <div className="flex justify-between gap-2">
                          <span>Sana</span>
                          <span className="text-right font-medium text-slate-700">
                            {formatDate(transaction.created_at)}
                          </span>
                        </div>
                        {transaction.transaction_ref && (
                          <div className="flex justify-between gap-2">
                            <span>Tranzaksiya</span>
                            <span className="max-w-[145px] truncate text-right font-mono text-slate-700">
                              {transaction.transaction_ref}
                            </span>
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="px-5 py-4">
              <h4 className="mb-3 text-[11px] font-bold uppercase tracking-wider text-slate-400">Suhbat haqida</h4>
              <div className="space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-500">Jami xabarlar</span>
                  <span className="font-semibold text-slate-800">{selectedDialog.total_messages}</span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-500">Oxirgi faollik</span>
                  <span className="font-semibold text-slate-800">
                    {formatShortTime(selectedDialog.last_time) || "-"}
                  </span>
                </div>
                {(selectedDialog.detected_category || selectedDialog.risk_level) && (
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="text-slate-500">Murojaat turi</span>
                    <span className="text-right font-semibold text-slate-800">
                      {selectedDialog.detected_category || "-"}
                      {selectedDialog.risk_level ? ` · ${selectedDialog.risk_level}` : ""}
                    </span>
                  </div>
                )}
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <span className="mb-1.5 block text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Murojaat mazmuni
                  </span>
                  <p className="text-xs leading-relaxed text-slate-700">
                    {selectedDialog.inquiry_summary ||
                      "Mijoz hali murojaat mazmunini qoldirmagan."}
                  </p>
                </div>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex h-full items-center justify-center px-6 text-center text-xs text-slate-400">
            Mijozni tanlagandan so‘ng ma’lumotlar bu yerda ko‘rinadi
          </div>
        )}
      </aside>
    </div>
  );
}
