"use client";

import Image from "next/image";
import { ChangeEvent, useEffect, useRef, useState } from "react";
import {
  ACCEPT_FILE_ATTR,
  ApiError,
  AuthSession,
  deleteDocument,
  DocumentItem,
  ingestFile,
  isImageFilename,
  WRITE_ROLES,
} from "@/lib/api";

interface SidebarProps {
  session: AuthSession;
  documents: DocumentItem[];
  totalChunks: number;
  docsLoading: boolean;
  docsError: string | null;
  onRefreshDocuments: () => Promise<void>;
  onLogout: () => void;
  open: boolean;
  onClose: () => void;
}

interface PendingUpload {
  file: File;
  previewUrl: string | null;
}

const ROLE_OPTIONS = ["employee", "manager", "devops", "admin"];

export function Sidebar({
  session,
  documents,
  totalChunks,
  docsLoading,
  docsError,
  onRefreshDocuments,
  onLogout,
  open,
  onClose,
}: SidebarProps) {
  const canWrite = session.roles.some((r) => WRITE_ROLES.has(r));

  const [pendingUpload, setPendingUpload] = useState<PendingUpload | null>(null);
  const [selectedRoles, setSelectedRoles] = useState<string[]>(["employee", "manager"]);
  const [replaceExisting, setReplaceExisting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadFeedback, setUploadFeedback] = useState<{
    type: "success" | "warning" | "error";
    message: string;
  } | null>(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [deletingName, setDeletingName] = useState<string | null>(null);
  const latestPreviewRef = useRef<string | null>(null);

  useEffect(() => {
    latestPreviewRef.current = pendingUpload?.previewUrl ?? null;
  }, [pendingUpload]);

  useEffect(() => {
    return () => {
      if (latestPreviewRef.current) {
        URL.revokeObjectURL(latestPreviewRef.current);
      }
    };
  }, []);

  function clearSelectedFile() {
    if (pendingUpload?.previewUrl) {
      URL.revokeObjectURL(pendingUpload.previewUrl);
    }
    setPendingUpload(null);
  }

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    if (pendingUpload?.previewUrl) {
      URL.revokeObjectURL(pendingUpload.previewUrl);
    }
    if (!file) {
      setPendingUpload(null);
    } else {
      const previewUrl = isImageFilename(file.name) ? URL.createObjectURL(file) : null;
      setPendingUpload({ file, previewUrl });
    }
    setUploadFeedback(null);
  }

  function toggleRole(role: string) {
    setSelectedRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role]
    );
  }

  async function handleUpload() {
    if (!pendingUpload) {
      setUploadFeedback({ type: "warning", message: "لطفاً ابتدا یک فایل انتخاب کنید." });
      return;
    }

    const effectiveRoles = selectedRoles.length > 0 ? selectedRoles.join(",") : "employee";
    setUploading(true);
    setUploadFeedback(null);

    try {
      const res = await ingestFile(
        session.access_token,
        pendingUpload.file,
        effectiveRoles,
        replaceExisting
      );
      const replacedNote = res.replaced_chunks
        ? ` (${res.replaced_chunks} تکه قبلی جایگزین شد)`
        : "";
      setUploadFeedback({
        type: "success",
        message: `فایل ${res.filename} ایندکس شد · ${res.chunks_created} تکه، ${res.pages_processed} بخش${replacedNote}`,
      });
      clearSelectedFile();
      await onRefreshDocuments();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          onLogout();
          return;
        }
        setUploadFeedback({
          type: err.status === 409 ? "warning" : "error",
          message: err.detail,
        });
      } else {
        setUploadFeedback({ type: "error", message: "خطا در ارتباط با سرور FastAPI." });
      }
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(filename: string) {
    setDeletingName(filename);
    try {
      await deleteDocument(session.access_token, filename);
      await onRefreshDocuments();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onLogout();
      } else {
        setUploadFeedback({
          type: "error",
          message: err instanceof ApiError ? err.detail : "حذف سند ناموفق بود.",
        });
      }
    } finally {
      setDeletingName(null);
    }
  }

  const filteredDocs = documents.filter((doc) =>
    doc.source_file.toLowerCase().includes(searchTerm.trim().toLowerCase())
  );

  const sidebarBody = (
    <aside className="flex h-full w-80 flex-col border-l border-slate-200 bg-white dark:border-white/10 dark:bg-slate-900">
      {/* Header / User Card */}
      <div className="border-b border-slate-200 p-4 dark:border-white/10">
        <div className="flex items-start justify-between gap-2">
          <div>
            <p className="text-xs font-medium text-indigo-600 dark:text-indigo-400">
              Company Knowledge Assistant
            </p>
            <h2 className="mt-0.5 text-base font-bold text-slate-900 dark:text-white">
              {session.full_name || session.username}
            </h2>
            <p className="font-mono text-xs text-slate-500 dark:text-slate-400" dir="ltr">
              @{session.username}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onLogout}
              className="cursor-pointer rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 transition hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700 dark:border-white/10 dark:text-slate-300 dark:hover:border-rose-500/40 dark:hover:bg-rose-500/10 dark:hover:text-rose-300"
            >
              خروج
            </button>
            <button
              type="button"
              onClick={onClose}
              className="cursor-pointer rounded-lg p-1 text-slate-500 hover:bg-slate-100 lg:hidden dark:text-slate-400 dark:hover:bg-white/10"
              aria-label="بستن منو"
            >
              ✕
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {session.roles.map((role) => (
            <span
              key={role}
              className="rounded-md bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-medium text-indigo-700 ring-1 ring-indigo-600/15 dark:bg-indigo-500/15 dark:text-indigo-300 dark:ring-indigo-400/25"
            >
              {role}
            </span>
          ))}
        </div>
      </div>

      {/* Upload Section */}
      <div className="border-b border-slate-200 p-4 dark:border-white/10">
        <h3 className="text-xs font-semibold tracking-wide text-slate-500 dark:text-slate-400">
          آپلود سند یا تصویر (PDF · TXT · OCR)
        </h3>

        {!canWrite ? (
          <div className="mt-3 rounded-xl border border-amber-300/60 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
            آپلود و حذف اسناد فقط برای نقش‌های <code className="font-mono">manager</code>،{" "}
            <code className="font-mono">devops</code> و <code className="font-mono">admin</code> مجاز است.
          </div>
        ) : (
          <div className="mt-3 space-y-3">
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50 px-3 py-4 text-center transition hover:border-indigo-400 hover:bg-indigo-50/40 dark:border-white/15 dark:bg-slate-950/50 dark:hover:border-indigo-400/60 dark:hover:bg-indigo-500/10">
              <svg className="mb-1.5 h-6 w-6 text-indigo-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.7}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
              <span className="text-xs font-medium text-slate-700 dark:text-slate-200">
                {pendingUpload ? pendingUpload.file.name : "انتخاب فایل PDF، TXT یا تصویر"}
              </span>
              <span className="mt-0.5 text-[11px] text-slate-400">
                PNG, JPG, WEBP, BMP, TIFF, PDF, TXT
              </span>
              <input
                type="file"
                accept={ACCEPT_FILE_ATTR}
                onChange={handleFileChange}
                className="hidden"
              />
            </label>

            {pendingUpload?.previewUrl && (
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-100 dark:border-white/10 dark:bg-slate-950">
                <Image
                  src={pendingUpload.previewUrl}
                  alt={pendingUpload.file.name}
                  width={320}
                  height={180}
                  unoptimized
                  className="max-h-36 w-full object-contain"
                />
              </div>
            )}

            <div>
              <p className="mb-1.5 text-xs font-medium text-slate-600 dark:text-slate-300">
                نقش‌های مجاز دسترسی:
              </p>
              <div className="flex flex-wrap gap-1.5">
                {ROLE_OPTIONS.map((role) => {
                  const active = selectedRoles.includes(role);
                  return (
                    <button
                      key={role}
                      type="button"
                      onClick={() => toggleRole(role)}
                      className={`cursor-pointer rounded-lg px-2.5 py-1 font-mono text-[11px] font-medium transition ${
                        active
                          ? "bg-indigo-600 text-white shadow-sm"
                          : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100 dark:border-white/10 dark:bg-slate-950 dark:text-slate-300 dark:hover:bg-white/5"
                      }`}
                    >
                      {role}
                    </button>
                  );
                })}
              </div>
            </div>

            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                checked={replaceExisting}
                onChange={(e) => setReplaceExisting(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600"
              />
              جایگزینی در صورت وجود قبلی
            </label>

            <button
              type="button"
              onClick={handleUpload}
              disabled={uploading || !pendingUpload}
              className="w-full cursor-pointer rounded-xl bg-indigo-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {uploading ? "در حال پردازش و ایندکس..." : "آپلود و ایندکس در پایگاه دانش"}
            </button>

            {uploadFeedback && (
              <div
                className={`rounded-xl border px-3 py-2 text-xs ${
                  uploadFeedback.type === "success"
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200"
                    : uploadFeedback.type === "warning"
                    ? "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200"
                    : "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
                }`}
              >
                {uploadFeedback.message}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Documents List */}
      <div className="flex min-h-0 flex-1 flex-col p-4">
        <div className="mb-2.5 flex items-center justify-between">
          <h3 className="text-xs font-semibold text-slate-500 dark:text-slate-400">
            اسناد قابل دسترس ({documents.length} سند · {totalChunks} تکه)
          </h3>
          <button
            type="button"
            onClick={() => void onRefreshDocuments()}
            disabled={docsLoading}
            className="cursor-pointer text-[11px] font-medium text-indigo-600 hover:underline disabled:opacity-50 dark:text-indigo-400"
          >
            {docsLoading ? "..." : "بروزرسانی"}
          </button>
        </div>

        <input
          type="text"
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="جست‌وجو در نام فایل..."
          className="mb-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-800 placeholder-slate-400 outline-none focus:border-indigo-400 dark:border-white/10 dark:bg-slate-950 dark:text-slate-100"
        />

        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pl-1">
          {docsError ? (
            <p className="text-xs text-rose-500">{docsError}</p>
          ) : filteredDocs.length === 0 ? (
            <p className="rounded-xl border border-slate-200/80 bg-slate-50 p-3 text-center text-xs text-slate-500 dark:border-white/10 dark:bg-slate-950/40 dark:text-slate-400">
              سندی متناسب با نقش شما یافت نشد.
            </p>
          ) : (
            filteredDocs.map((doc) => (
              <div
                key={doc.source_file}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-2.5 dark:border-white/10 dark:bg-slate-950/60"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <p
                      className="truncate font-mono text-xs font-semibold text-slate-800 dark:text-slate-100"
                      dir="ltr"
                      title={doc.source_file}
                    >
                      {doc.source_file}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                      {doc.chunk_count} تکه
                      {doc.pages && doc.pages.length > 0
                        ? ` · صفحات ${doc.pages.join(", ")}`
                        : ""}
                    </p>
                  </div>
                  {canWrite && (
                    <button
                      type="button"
                      disabled={deletingName === doc.source_file}
                      onClick={() => void handleDelete(doc.source_file)}
                      title={`حذف ${doc.source_file}`}
                      className="cursor-pointer rounded-lg p-1 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50 dark:hover:bg-rose-500/15 dark:hover:text-rose-300"
                    >
                      {deletingName === doc.source_file ? (
                        <span className="text-[10px]">...</span>
                      ) : (
                        <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                        </svg>
                      )}
                    </button>
                  )}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {doc.allowed_roles.map((r) => (
                    <span
                      key={r}
                      className="rounded bg-slate-200/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-700 dark:bg-white/10 dark:text-slate-300"
                    >
                      {r}
                    </span>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </aside>
  );

  return (
    <>
      <div className="hidden h-full lg:block">{sidebarBody}</div>

      {open && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="h-full">{sidebarBody}</div>
          <button
            type="button"
            aria-label="بستن پس‌زمینه"
            onClick={onClose}
            className="flex-1 bg-black/50 backdrop-blur-xs"
          />
        </div>
      )}
    </>
  );
}
