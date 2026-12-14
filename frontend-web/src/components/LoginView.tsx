"use client";

import { FormEvent, useEffect, useState } from "react";
import { ApiError, AuthSession, checkHealth, HealthResponse, loginUser } from "@/lib/api";

interface LoginViewProps {
  onSuccess: (session: AuthSession) => void;
}

const DEMO_ACCOUNTS = [
  { username: "employee", password: "employee123", label: "Employee", roles: "employee" },
  { username: "manager", password: "manager123", label: "Manager", roles: "employee, manager" },
  { username: "devops", password: "devops123", label: "DevOps", roles: "employee, devops" },
  { username: "admin", password: "admin123", label: "Admin", roles: "all roles" },
];

export function LoginView({ onSuccess }: LoginViewProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthChecked, setHealthChecked] = useState(false);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setHealth(null);
      })
      .finally(() => {
        if (active) setHealthChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError("نام کاربری و رمز عبور را وارد کنید.");
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const session = await loginUser(username.trim(), password);
      onSuccess(session);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("اتصال به سرور FastAPI برقرار نشد. مطمئن شوید بک‌اند روی پورت 8000 روشن است.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950 px-4 py-10 text-slate-100">
      <div className="w-full max-w-md rounded-2xl border border-white/10 bg-slate-900/80 p-7 shadow-2xl backdrop-blur-xl">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-medium tracking-wide text-indigo-400">
              Enterprise RAG · RBAC
            </p>
            <h1 className="mt-1 text-2xl font-bold text-white">
              دستیار هوشمند دانش سازمان
            </h1>
          </div>
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-400/30">
            <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 11c0 1.657-1.343 3-3 3s-3-1.343-3-3 1.343-3 3-3 3 1.343 3 3zm0 0c0 1.657 1.343 3 3 3s3-1.343 3-3-1.343-3-3-3-3 1.343-3 3zm-7 9a7 7 0 0114 0" />
            </svg>
          </div>
        </div>

        <div className="mb-5 flex items-center gap-2 rounded-lg border border-white/10 bg-slate-950/60 px-3 py-2 text-xs">
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              !healthChecked
                ? "bg-amber-400 animate-pulse"
                : health
                ? "bg-emerald-400"
                : "bg-rose-500"
            }`}
          />
          {!healthChecked ? (
            <span className="text-slate-400">در حال بررسی وضعیت سرور بک‌اند...</span>
          ) : health ? (
            <span className="text-emerald-300">
              بک‌اند متصل است
              {health.vector_store_backend ? ` · پایگاه برداری: ${health.vector_store_backend}` : ""}
            </span>
          ) : (
            <span className="text-rose-300">
              سرور FastAPI در دسترس نیست (`127.0.0.1:8000`)
            </span>
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="username" className="mb-1.5 block text-sm font-medium text-slate-300">
              نام کاربری
            </label>
            <input
              id="username"
              type="text"
              dir="ltr"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="manager"
              className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/30"
            />
          </div>

          <div>
            <label htmlFor="password" className="mb-1.5 block text-sm font-medium text-slate-300">
              رمز عبور
            </label>
            <input
              id="password"
              type="password"
              dir="ltr"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/30"
            />
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full cursor-pointer rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? "در حال ورود..." : "ورود به سامانه"}
          </button>
        </form>

        <div className="mt-6 border-t border-white/10 pt-5">
          <p className="mb-2.5 text-xs font-medium text-slate-400">
            حساب‌های نمونه برای تست سریع (کلیک کنید):
          </p>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.username}
                type="button"
                onClick={() => {
                  setUsername(acc.username);
                  setPassword(acc.password);
                  setError(null);
                }}
                className="cursor-pointer rounded-xl border border-white/10 bg-slate-950/50 px-3 py-2 text-right transition hover:border-indigo-400/50 hover:bg-indigo-500/10"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-white">{acc.label}</span>
                  <code className="font-mono text-[11px] text-indigo-300">{acc.username}</code>
                </div>
                <p className="mt-0.5 truncate font-mono text-[10px] text-slate-400" dir="ltr">
                  {acc.roles}
                </p>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
