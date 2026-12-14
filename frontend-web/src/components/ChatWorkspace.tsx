"use client";

import Image from "next/image";
import { ChangeEvent, FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import {
  ACCEPT_FILE_ATTR,
  ApiError,
  askQuestion,
  AuthSession,
  CitationItem,
  ingestFile,
  isImageFilename,
  WRITE_ROLES,
} from "@/lib/api";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: CitationItem[];
  attachedNames?: string[];
  isError?: boolean;
}

interface AttachedItem {
  id: string;
  file: File;
  thumbUrl: string | null;
}

interface ChatWorkspaceProps {
  session: AuthSession;
  onRefreshDocuments: () => Promise<void>;
  onLogout: () => void;
  onOpenSidebar: () => void;
}

const SAMPLE_PROMPTS = [
  "Employees can take how many days of emergency leave?",
  "What are the remote work and PTO rules?",
  "What is the server root password?",
];

export function ChatWorkspace({
  session,
  onRefreshDocuments,
  onLogout,
  onOpenSidebar,
}: ChatWorkspaceProps) {
  const canWrite = session.roles.some((r) => WRITE_ROLES.has(r));

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(3);
  const [roleFilter, setRoleFilter] = useState<string[]>(session.roles);
  const [attachedItems, setAttachedItems] = useState<AttachedItem[]>([]);
  const [sending, setSending] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const idCounterRef = useRef(0);
  const attachedItemsRef = useRef<AttachedItem[]>([]);

  useEffect(() => {
    attachedItemsRef.current = attachedItems;
  }, [attachedItems]);

  useEffect(() => {
    return () => {
      for (const item of attachedItemsRef.current) {
        if (item.thumbUrl) URL.revokeObjectURL(item.thumbUrl);
      }
    };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  function nextId(prefix: string): string {
    idCounterRef.current += 1;
    return `${prefix}-${idCounterRef.current}`;
  }

  function toggleRoleFilter(role: string) {
    setRoleFilter((prev) => {
      if (prev.includes(role)) {
        return prev.length === 1 ? prev : prev.filter((r) => r !== role);
      }
      return [...prev, role];
    });
  }

  function handleAttachFiles(e: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    if (files.length > 0) {
      const nextItems: AttachedItem[] = files.map((file) => ({
        id: nextId("attach"),
        file,
        thumbUrl: isImageFilename(file.name) ? URL.createObjectURL(file) : null,
      }));
      setAttachedItems((prev) => [...prev, ...nextItems]);
    }
    e.target.value = "";
  }

  function removeAttached(id: string) {
    setAttachedItems((prev) => {
      const target = prev.find((item) => item.id === id);
      if (target?.thumbUrl) URL.revokeObjectURL(target.thumbUrl);
      return prev.filter((item) => item.id !== id);
    });
  }

  async function submitPrompt(customQuery?: string) {
    const trimmed = (customQuery ?? query).trim();
    const pendingItems = [...attachedItems];

    if (!trimmed && pendingItems.length === 0) return;
    if (sending) return;

    const userMsg: ChatMessage = {
      id: nextId("user"),
      role: "user",
      content: trimmed || "فایل‌های پیوست‌شده را در پایگاه دانش ذخیره کن.",
      attachedNames: pendingItems.map((item) => item.file.name),
    };

    for (const item of pendingItems) {
      if (item.thumbUrl) URL.revokeObjectURL(item.thumbUrl);
    }

    setMessages((prev) => [...prev, userMsg]);
    if (customQuery === undefined) setQuery("");
    setAttachedItems([]);
    setSending(true);

    const statusNotes: string[] = [];
    let uploadSucceeded = 0;

    try {
      if (pendingItems.length > 0) {
        const effectiveRoles = Array.from(new Set(session.roles)).join(",");
        for (const { file } of pendingItems) {
          try {
            const ingestRes = await ingestFile(session.access_token, file, effectiveRoles, false);
            uploadSucceeded += 1;
            statusNotes.push(
              `✅ فایل ${ingestRes.filename} پردازش و ذخیره شد (${ingestRes.chunks_created} تکه).`
            );
          } catch (err) {
            if (err instanceof ApiError) {
              if (err.status === 401) {
                onLogout();
                return;
              }
              if (err.status === 409) {
                uploadSucceeded += 1;
                statusNotes.push(`ℹ️ ${file.name}: ${err.detail}`);
              } else {
                statusNotes.push(`❌ خطا در ${file.name}: ${err.detail}`);
              }
            } else {
              statusNotes.push(`❌ خطا در ارسال ${file.name}.`);
            }
          }
        }
        await onRefreshDocuments();
      }

      if (trimmed && (pendingItems.length === 0 || uploadSucceeded > 0)) {
        const askRes = await askQuestion(session.access_token, trimmed, {
          userRoles: roleFilter,
          topK,
        });
        const prefix = statusNotes.length > 0 ? `${statusNotes.join("\n")}\n\n` : "";
        setMessages((prev) => [
          ...prev,
          {
            id: nextId("assistant"),
            role: "assistant",
            content: `${prefix}${askRes.answer}`,
            citations: askRes.citations,
          },
        ]);
      } else {
        setMessages((prev) => [
          ...prev,
          {
            id: nextId("assistant"),
            role: "assistant",
            content: statusNotes.join("\n") || "فایلی پردازش نشد.",
            isError: uploadSucceeded === 0 && pendingItems.length > 0,
          },
        ]);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onLogout();
        return;
      }
      const detail =
        err instanceof ApiError
          ? err.detail
          : "اتصال به سرور FastAPI برقرار نشد. مطمئن شوید بک‌اند روشن است.";
      setMessages((prev) => [
        ...prev,
        {
          id: nextId("error"),
          role: "assistant",
          content: detail,
          isError: true,
        },
      ]);
    } finally {
      setSending(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitPrompt();
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitPrompt();
    }
  }

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-slate-50 dark:bg-slate-950">
      {/* Top bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur dark:border-white/10 dark:bg-slate-900/80">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onOpenSidebar}
            className="cursor-pointer rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 lg:hidden dark:border-white/10 dark:text-slate-300 dark:hover:bg-white/10"
            aria-label="باز کردن منو"
          >
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
          <div>
            <h1 className="text-sm font-bold text-slate-900 dark:text-white">
              گفت‌وگو با پایگاه دانش سازمانی
            </h1>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              پاسخ‌دهی مستند به اسناد مجاز بر اساس توکن تاییدشده
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {session.roles.length > 1 && (
            <div className="flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-2 py-1 dark:border-white/10 dark:bg-slate-950">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">فیلتر نقش:</span>
              {session.roles.map((role) => {
                const active = roleFilter.includes(role);
                return (
                  <button
                    key={role}
                    type="button"
                    onClick={() => toggleRoleFilter(role)}
                    className={`cursor-pointer rounded-md px-2 py-0.5 font-mono text-[11px] transition ${
                      active
                        ? "bg-indigo-600 text-white"
                        : "text-slate-500 hover:bg-slate-200 dark:text-slate-400 dark:hover:bg-white/10"
                    }`}
                  >
                    {role}
                  </button>
                );
              })}
            </div>
          )}

          <label className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-600 dark:border-white/10 dark:bg-slate-950 dark:text-slate-300">
            <span>Top-K:</span>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="bg-transparent font-mono text-xs outline-none"
            >
              <option value={2}>2</option>
              <option value={3}>3</option>
              <option value={5}>5</option>
            </select>
          </label>

          {messages.length > 0 && (
            <button
              type="button"
              onClick={() => setMessages([])}
              className="cursor-pointer rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-100 dark:border-white/10 dark:text-slate-300 dark:hover:bg-white/10"
            >
              پاک کردن گفتگو
            </button>
          )}
        </div>
      </header>

      {/* Messages area */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-5">
          {messages.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-white/10 dark:bg-slate-900/70">
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                سلام {session.full_name || session.username} 👋
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                سؤال خود را درباره قوانین، مستندات PDF، فایل‌های متنی یا تصاویر آپلودشده بپرسید.
                سیستم فقط بر اساس اسنادی پاسخ می‌دهد که نقش کاربری شما به آن‌ها دسترسی دارد.
              </p>

              <div className="mt-4">
                <p className="mb-2 text-xs font-medium text-slate-500 dark:text-slate-400">
                  نمونه پرسش‌ها:
                </p>
                <div className="flex flex-wrap gap-2">
                  {SAMPLE_PROMPTS.map((sample) => (
                    <button
                      key={sample}
                      type="button"
                      onClick={() => void submitPrompt(sample)}
                      dir="ltr"
                      className="cursor-pointer rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs text-slate-700 transition hover:border-indigo-400 hover:bg-indigo-50/50 dark:border-white/10 dark:bg-slate-950 dark:text-slate-200 dark:hover:border-indigo-400/50 dark:hover:bg-indigo-500/10"
                    >
                      {sample}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex ${msg.role === "user" ? "justify-start" : "justify-end"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-xs ${
                    msg.role === "user"
                      ? "bg-indigo-600 text-white"
                      : msg.isError
                      ? "border border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
                      : "border border-slate-200 bg-white text-slate-800 dark:border-white/10 dark:bg-slate-900 dark:text-slate-100"
                  }`}
                >
                  {msg.attachedNames && msg.attachedNames.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {msg.attachedNames.map((name) => (
                        <span
                          key={name}
                          dir="ltr"
                          className="rounded-md bg-white/20 px-2 py-0.5 font-mono text-[11px]"
                        >
                          📎 {name}
                        </span>
                      ))}
                    </div>
                  )}

                  <p dir="auto" className="whitespace-pre-wrap break-words">
                    {msg.content}
                  </p>

                  {msg.citations && msg.citations.length > 0 && (
                    <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-200/80 pt-2.5 dark:border-white/10">
                      <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                        منابع:
                      </span>
                      {msg.citations.map((cit, idx) => (
                        <span
                          key={`${cit.source_file}-${cit.page_number ?? "all"}-${idx}`}
                          dir="ltr"
                          className="rounded-md bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-medium text-indigo-700 ring-1 ring-indigo-600/15 dark:bg-indigo-500/15 dark:text-indigo-300 dark:ring-indigo-400/25"
                        >
                          {cit.source_file}
                          {cit.page_number !== null && cit.page_number !== undefined
                            ? ` · p.${cit.page_number}`
                            : ""}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}

          {sending && (
            <div className="flex justify-end">
              <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-500 dark:border-white/10 dark:bg-slate-900 dark:text-slate-400">
                در حال جست‌وجو در اسناد و تولید پاسخ...
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Composer */}
      <div className="border-t border-slate-200 bg-white px-4 py-3 dark:border-white/10 dark:bg-slate-900">
        <form onSubmit={handleFormSubmit} className="mx-auto max-w-3xl">
          {attachedItems.length > 0 && (
            <div className="mb-2.5 flex flex-wrap gap-2">
              {attachedItems.map((item) => (
                <div
                  key={item.id}
                  className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs dark:border-white/10 dark:bg-slate-950"
                >
                  {item.thumbUrl ? (
                    <Image
                      src={item.thumbUrl}
                      alt={item.file.name}
                      width={28}
                      height={28}
                      unoptimized
                      className="h-7 w-7 rounded object-cover"
                    />
                  ) : (
                    <span>📄</span>
                  )}
                  <span
                    dir="ltr"
                    className="max-w-[160px] truncate font-mono text-[11px] text-slate-700 dark:text-slate-200"
                  >
                    {item.file.name}
                  </span>
                  <button
                    type="button"
                    onClick={() => removeAttached(item.id)}
                    className="cursor-pointer text-slate-400 hover:text-rose-500"
                    aria-label={`حذف ${item.file.name}`}
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-2 focus-within:border-indigo-400 focus-within:ring-2 focus-within:ring-indigo-500/20 dark:border-white/10 dark:bg-slate-950">
            {canWrite && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept={ACCEPT_FILE_ATTR}
                  onChange={handleAttachFiles}
                  className="hidden"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  title="پیوست PDF، TXT یا تصویر"
                  className="cursor-pointer rounded-xl p-2 text-slate-500 transition hover:bg-slate-200/70 hover:text-indigo-600 dark:text-slate-400 dark:hover:bg-white/10 dark:hover:text-indigo-300"
                >
                  <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
                  </svg>
                </button>
              </>
            )}

            <textarea
              rows={1}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                canWrite
                  ? "سؤال خود را بپرسید یا فایل PDF / تصویر پیوست کنید..."
                  : "سؤال خود را درباره اسناد شرکت بپرسید..."
              }
              className="max-h-36 min-h-[40px] flex-1 resize-none bg-transparent px-2 py-2 text-sm text-slate-900 placeholder-slate-400 outline-none dark:text-slate-100"
            />

            <button
              type="submit"
              disabled={sending || (!query.trim() && attachedItems.length === 0)}
              className="cursor-pointer rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              ارسال
            </button>
          </div>
        </form>
      </div>
    </main>
  );
}
