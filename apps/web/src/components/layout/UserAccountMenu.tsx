"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  ChevronDown,
  LogOut,
  Settings,
  ShieldCheck,
  User as UserIcon,
} from "lucide-react";

import { useLogoutMutation, useSessionQuery } from "@/lib/queries";
import { Popover } from "@/components/ui";

export function UserAccountMenu() {
  const router = useRouter();
  const { data: session } = useSessionQuery();
  const logout = useLogoutMutation();
  const [settingsOpen, setSettingsOpen] = useState(false);

  if (!session) return null;

  const initials = session.user.displayName
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");

  const handleLogout = async () => {
    await logout.mutateAsync();
    router.replace("/login");
    router.refresh();
  };

  return (
    <>
      <Popover
        align="right"
        trigger={({ open, toggle }) => (
          <button
            type="button"
            onClick={toggle}
            aria-haspopup="menu"
            aria-expanded={open}
            className="flex h-8 items-center gap-2 rounded-starkSm border border-stark-border bg-stark-panel px-2.5 font-sans text-xs text-stark-text transition-colors hover:border-stark-borderStrong hover:bg-stark-elevated"
          >
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-stark-accentStrong/25 font-sans text-[10px] font-semibold text-stark-accent">
              {initials || <UserIcon className="h-3 w-3" />}
            </span>
            <span className="hidden max-w-[140px] truncate font-medium sm:inline">
              {session.user.displayName}
            </span>
            <ChevronDown className="h-3.5 w-3.5 text-stark-dim" />
          </button>
        )}
      >
        {(close) => (
          <div role="menu" className="w-60 space-y-1">
            <div className="border-b border-stark-border px-2.5 py-2">
              <div className="font-sans text-xs font-semibold text-stark-text">
                {session.user.displayName}
              </div>
              <div className="mt-0.5 truncate font-sans text-[11px] text-stark-muted">
                {session.user.email}
              </div>
              <div className="mt-1.5 flex items-center gap-1.5 font-sans text-[11px] text-stark-ok">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>Authenticated Studio Session</span>
              </div>
            </div>

            <button
              type="button"
              role="menuitem"
              onClick={() => {
                close();
                setSettingsOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-text transition-colors hover:bg-stark-elevated"
            >
              <Settings className="h-3.5 w-3.5 text-stark-muted" />
              <span>Account Settings</span>
            </button>

            <Link
              href="/system"
              onClick={close}
              className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-text transition-colors hover:bg-stark-elevated"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-stark-muted" />
              <span>System Health &amp; Diagnostics</span>
            </Link>

            <button
              type="button"
              role="menuitem"
              disabled={logout.isPending}
              onClick={() => {
                close();
                void handleLogout();
              }}
              className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-fault transition-colors hover:bg-stark-fault/10 disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>{logout.isPending ? "Signing out..." : "Sign Out"}</span>
            </button>
          </div>
        )}
      </Popover>

      {settingsOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Account Settings"
          onClick={() => setSettingsOpen(false)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-starkLg border border-stark-borderStrong bg-stark-panel p-5 shadow-2xl"
          >
            <h2 className="font-sans text-sm font-semibold text-stark-text">
              Account &amp; Workspace Profile
            </h2>
            <p className="mt-1 font-sans text-xs text-stark-muted">
              Active studio credentials and private library isolation details.
            </p>
            <dl className="mt-4 space-y-2.5 rounded-starkMd border border-stark-border bg-stark-surface p-3.5 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-stark-dim">Display Name</dt>
                <dd className="font-medium text-stark-text">{session.user.displayName}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-stark-dim">Email</dt>
                <dd className="font-medium text-stark-text">{session.user.email}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-stark-dim">Account ID</dt>
                <dd className="font-mono text-[11px] text-stark-muted">{session.user.id}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-stark-dim">Workspace Mode</dt>
                <dd className="text-stark-accent">Metric (+Y Up / -Z Forward)</dd>
              </div>
            </dl>
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="rounded-starkSm border border-stark-borderStrong bg-stark-elevated px-3.5 py-1.5 font-sans text-xs font-medium text-stark-text hover:bg-stark-hover"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
