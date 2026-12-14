"use client";

import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { LoginView } from "@/components/LoginView";
import { Sidebar } from "@/components/Sidebar";
import {
  ApiError,
  AuthSession,
  DocumentItem,
  fetchDocuments,
} from "@/lib/api";

const STORAGE_KEY = "cka_auth_session";
const SESSION_EVENT = "cka-session-change";

function subscribeSession(onStoreChange: () => void) {
  window.addEventListener("storage", onStoreChange);
  window.addEventListener(SESSION_EVENT, onStoreChange);
  return () => {
    window.removeEventListener("storage", onStoreChange);
    window.removeEventListener(SESSION_EVENT, onStoreChange);
  };
}

function getSessionSnapshot(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export default function Home() {
  const rawSession = useSyncExternalStore(
    subscribeSession,
    getSessionSnapshot,
    () => "__SSR__"
  );

  const session = useMemo<AuthSession | null>(() => {
    if (!rawSession || rawSession === "__SSR__") return null;
    try {
      const parsed = JSON.parse(rawSession) as AuthSession;
      return parsed?.access_token && parsed?.username ? parsed : null;
    } catch {
      return null;
    }
  }, [rawSession]);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsError, setDocsError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleLogout = useCallback(() => {
    sessionStorage.removeItem(STORAGE_KEY);
    window.dispatchEvent(new Event(SESSION_EVENT));
    setDocuments([]);
    setTotalChunks(0);
    setDocsError(null);
    setSidebarOpen(false);
  }, []);

  const refreshDocuments = useCallback(async () => {
    if (!session) return;
    setDocsLoading(true);
    setDocsError(null);
    try {
      const res = await fetchDocuments(session.access_token);
      setDocuments(res.documents);
      setTotalChunks(res.total_chunks);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      setDocsError(
        err instanceof ApiError ? err.detail : "امکان دریافت لیست اسناد وجود ندارد."
      );
    } finally {
      setDocsLoading(false);
    }
  }, [session, handleLogout]);

  useEffect(() => {
    if (!session) return;
    let active = true;
    fetchDocuments(session.access_token)
      .then((res) => {
        if (!active) return;
        setDocuments(res.documents);
        setTotalChunks(res.total_chunks);
        setDocsError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          handleLogout();
          return;
        }
        setDocsError(
          err instanceof ApiError ? err.detail : "امکان دریافت لیست اسناد وجود ندارد."
        );
      });
    return () => {
      active = false;
    };
  }, [session, handleLogout]);

  function handleLoginSuccess(newSession: AuthSession) {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(newSession));
    window.dispatchEvent(new Event(SESSION_EVENT));
  }

  if (rawSession === "__SSR__") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
        در حال بارگذاری...
      </div>
    );
  }

  if (!session) {
    return <LoginView onSuccess={handleLoginSuccess} />;
  }

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 dark:bg-slate-950">
      <Sidebar
        session={session}
        documents={documents}
        totalChunks={totalChunks}
        docsLoading={docsLoading}
        docsError={docsError}
        onRefreshDocuments={refreshDocuments}
        onLogout={handleLogout}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />
      <ChatWorkspace
        key={session.username}
        session={session}
        onRefreshDocuments={refreshDocuments}
        onLogout={handleLogout}
        onOpenSidebar={() => setSidebarOpen(true)}
      />
    </div>
  );
}
