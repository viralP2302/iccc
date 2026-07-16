"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  AppWindow,
  BadgePlus,
  Bell,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  ScrollText,
  Search,
  TrendingDown,
  UserPlus,
} from "lucide-react";

import { AssistantWidget } from "@/components/assistant/assistant-widget";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { BrandMark, InceptionWordmark } from "@/components/layout/brand-mark";
import { api, type NotificationItem } from "@/lib/api";
import { ASSISTANT_ENABLED, DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME } from "@/lib/runtime-config";
import { cn } from "@/lib/utils";

// Temporary until Entra SSO session is enforced.
const OPERATOR_EMAIL = DEFAULT_OPERATOR_EMAIL;
const OPERATOR_NAME = DEFAULT_OPERATOR_NAME || "Operator";
const OPERATOR_INITIALS = OPERATOR_NAME
  .split(/\s+/)
  .filter(Boolean)
  .slice(0, 2)
  .map((part) => part[0]?.toUpperCase())
  .join("") || "OP";
const LAST_SEEN_STORAGE_KEY = `iam-notifications:last-seen:${OPERATOR_EMAIL}`;
const SHELL_COLLAPSED_STORAGE_KEY = "iam-shell-collapsed";
const NOTIFICATION_POLL_MS = 120000;

type NavItem = { href: string; label: string; icon: typeof LayoutDashboard };
type NavSection = { label: string; items: NavItem[] };

const navSections: NavSection[] = [
  {
    label: "Identity & Access",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { href: "/cases", label: "Requests & Approvals", icon: ClipboardList },
      { href: "/onboarding", label: "Onboarding & Offboarding", icon: UserPlus },
      { href: "/add-access", label: "Add & Remove Access", icon: BadgePlus },
    ],
  },
  {
    label: "Security",
    items: [{ href: "/app-review", label: "Application Review", icon: AppWindow }],
  },
  {
    label: "Infrastructure",
    items: [{ href: "/cost-optimization", label: "Cost Optimization", icon: TrendingDown }],
  },
  {
    label: "System",
    items: [
      { href: "/audit", label: "Audit Log", icon: ScrollText },
      // AI Assistant (OpenClaw) is deferred to V2 - hidden unless explicitly enabled.
      ...(ASSISTANT_ENABLED
        ? [{ href: "/assistant", label: "AI Assistant", icon: MessageSquare }]
        : []),
    ],
  },
];

const allNavItems: NavItem[] = navSections.flatMap((section) => section.items);

function isNavActive(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(`${href}/`);
}

function getPageTitle(pathname: string) {
  if (pathname.startsWith("/cases/")) return "Request Detail";
  if (pathname === "/access-intelligence") return "Access Intelligence";
  const match = allNavItems.find((item) => isNavActive(pathname, item.href));
  return match?.label ?? "ICCC";
}

function formatRelativeTime(value: string) {
  const timestamp = new Date(value).getTime();
  if (Number.isNaN(timestamp)) return "";

  const deltaSeconds = Math.round((timestamp - Date.now()) / 1000);
  const abs = Math.abs(deltaSeconds);
  const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

  if (abs < 60) return formatter.format(Math.round(deltaSeconds), "second");
  if (abs < 3600) return formatter.format(Math.round(deltaSeconds / 60), "minute");
  if (abs < 86400) return formatter.format(Math.round(deltaSeconds / 3600), "hour");
  return formatter.format(Math.round(deltaSeconds / 86400), "day");
}

const TopbarActionsContext = createContext<((actions: ReactNode | null) => void) | null>(null);

export function useAppShellTopbarActions() {
  return useContext(TopbarActionsContext);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [shellCollapsed, setShellCollapsed] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationsLoading, setNotificationsLoading] = useState(false);
  const [lastSeenAt, setLastSeenAt] = useState<string | null>(null);
  const [topbarActions, setTopbarActions] = useState<ReactNode | null>(null);
  const notificationsRef = useRef<HTMLDivElement | null>(null);

  const loadNotifications = useCallback(async (showLoader: boolean) => {
    if (showLoader) setNotificationsLoading(true);
    try {
      if (!OPERATOR_EMAIL) {
        setNotifications([]);
        return;
      }
      const feed = await api.getNotifications(OPERATOR_EMAIL, 20);
      setNotifications(feed.items);
    } catch (error) {
      console.error("Failed to load notifications", error);
    } finally {
      setNotificationsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    setLastSeenAt(window.localStorage.getItem(LAST_SEEN_STORAGE_KEY));
    const storedShellState = window.localStorage.getItem(SHELL_COLLAPSED_STORAGE_KEY);
    setShellCollapsed(storedShellState == null ? true : storedShellState === "1");
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(SHELL_COLLAPSED_STORAGE_KEY, shellCollapsed ? "1" : "0");
  }, [shellCollapsed]);

  useEffect(() => {
    let intervalId: number | null = null;

    const refreshNotifications = () => {
      if (document.visibilityState !== "visible") return;
      void loadNotifications(false);
    };

    const startPolling = () => {
      if (intervalId !== null) return;
      intervalId = window.setInterval(refreshNotifications, NOTIFICATION_POLL_MS);
    };

    const stopPolling = () => {
      if (intervalId === null) return;
      window.clearInterval(intervalId);
      intervalId = null;
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void loadNotifications(false);
        startPolling();
        return;
      }
      stopPolling();
    };

    const handleWindowFocus = () => {
      if (document.visibilityState === "visible") {
        void loadNotifications(false);
      }
    };

    void loadNotifications(true);
    handleVisibilityChange();

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("focus", handleWindowFocus);

    return () => {
      stopPolling();
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("focus", handleWindowFocus);
    };
  }, [loadNotifications]);

  useEffect(() => {
    const refreshNotifications = () => {
      void loadNotifications(false);
    };

    window.addEventListener("iam:notifications-refresh", refreshNotifications);
    return () => window.removeEventListener("iam:notifications-refresh", refreshNotifications);
  }, [loadNotifications]);

  useEffect(() => {
    if (!notificationsOpen || notifications.length === 0) return;
    const latestTimestamp = notifications[0]?.created_at;
    if (!latestTimestamp) return;
    window.localStorage.setItem(LAST_SEEN_STORAGE_KEY, latestTimestamp);
    setLastSeenAt(latestTimestamp);
  }, [notifications, notificationsOpen]);

  useEffect(() => {
    if (!notificationsOpen) return;

    const onPointerDown = (event: MouseEvent) => {
      if (notificationsRef.current && !notificationsRef.current.contains(event.target as Node)) {
        setNotificationsOpen(false);
      }
    };

    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [notificationsOpen]);

  const unreadCount = useMemo(() => {
    if (!lastSeenAt) return notifications.length;
    const lastSeen = new Date(lastSeenAt).getTime();
    return notifications.filter((item) => new Date(item.created_at).getTime() > lastSeen).length;
  }, [lastSeenAt, notifications]);

  const handleSignOut = () => {
    // Clear the session and hard-navigate so middleware sends us to sign-in.
    document.cookie = "iccc_session=; path=/; max-age=0; samesite=lax";
    window.location.assign("/auth/signin");
  };

  // Auth screens (sign-in) render standalone - no sidebar/header chrome.
  if (pathname?.startsWith("/auth")) {
    return <>{children}</>;
  }

  return (
    <TopbarActionsContext.Provider value={setTopbarActions}>
    <div className="relative min-h-screen overflow-hidden bg-transparent text-stone-950">
      <div className="pointer-events-none fixed inset-0 -z-10">
        <div className="absolute inset-0 bg-[#f3f0e9]" />
        <div className="absolute inset-y-0 right-0 w-[58vw] bg-[url('/brand/inception42-background.jpg')] bg-cover bg-right opacity-[0.055]" />
        <div className="absolute inset-0 bg-[linear-gradient(90deg,#f3f0e9_0%,rgba(243,240,233,0.94)_44%,rgba(243,240,233,0.72)_100%)]" />
      </div>

      <aside
        className={cn(
          "fixed inset-y-0 left-0 hidden flex-col border-r border-white/10 bg-[#1b1b1a] text-white shadow-[18px_0_48px_-42px_rgba(0,0,0,0.9)] transition-[width] duration-300 lg:flex",
          shellCollapsed ? "w-24" : "w-72",
        )}
      >
        <div
          className={cn(
            "border-b border-white/10 py-5",
            shellCollapsed ? "px-3" : "px-6",
          )}
        >
          <div className={cn(shellCollapsed ? "flex flex-col items-center gap-3" : "space-y-4")}>
            {shellCollapsed ? (
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/8 shadow-[0_12px_30px_rgba(0,0,0,0.20)] ring-1 ring-white/12">
                <BrandMark className="h-8 w-8" variant="mono-light" />
              </div>
            ) : (
              <InceptionWordmark className="w-full" />
            )}
            {shellCollapsed ? null : (
              <div className="rounded-2xl border border-[#8BD80B]/20 bg-[#8BD80B]/8 px-4 py-3">
                <p className="text-lg font-semibold tracking-[0.16em] text-[#B7E84B]">ICCC</p>
                <p className="mt-1 text-xs font-medium leading-5 text-white/68">Infrastructure Capacity Command Centre</p>
              </div>
            )}
            <button
              aria-label={shellCollapsed ? "Expand navigation" : "Collapse navigation"}
              className={cn(
                "rounded-2xl border border-white/10 bg-white/5 p-2 text-white/55 transition hover:bg-white/10 hover:text-white",
                !shellCollapsed && "absolute right-4 top-6",
              )}
              onClick={() => setShellCollapsed((current) => !current)}
              type="button"
            >
              {shellCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <nav className={cn("flex-1 space-y-1 overflow-y-auto py-6", shellCollapsed ? "px-3" : "px-4")}>
          {navSections.map((section, sectionIndex) => (
            <div key={section.label} className={cn(sectionIndex > 0 && "pt-4")}>
              {shellCollapsed ? (
                sectionIndex > 0 ? <div className="mx-auto mb-2 h-px w-8 bg-white/10" /> : null
              ) : (
                <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-white/35">
                  {section.label}
                </p>
              )}
              <div className="space-y-1">
                {section.items.map((item) => {
                  const Icon = item.icon;
                  const active = isNavActive(pathname, item.href);

                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      title={shellCollapsed ? item.label : undefined}
                      className={cn(
                        "rounded-2xl text-sm font-medium transition-colors",
                        active
                          ? "bg-[#8bd80b] text-[#10100f] shadow-[0_14px_34px_-24px_rgba(139,216,11,0.75)]"
                          : "text-white/68 hover:bg-white/8 hover:text-white",
                        shellCollapsed
                          ? "flex justify-center px-0 py-3"
                          : "flex items-center gap-3 px-3 py-2.5",
                      )}
                    >
                      <Icon className="h-4 w-4" />
                      {shellCollapsed ? null : item.label}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className={cn("border-t border-white/10 py-4", shellCollapsed ? "px-3" : "px-4")}>
          <div
            className={cn(
              "rounded-2xl bg-white/8 text-white ring-1 ring-white/10",
              shellCollapsed ? "flex justify-center px-0 py-3" : "flex items-center gap-3 px-3 py-3",
            )}
            title={shellCollapsed ? OPERATOR_NAME : undefined}
          >
            <Avatar className="h-10 w-10">
              <AvatarFallback>{OPERATOR_INITIALS}</AvatarFallback>
            </Avatar>
            {shellCollapsed ? null : (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-white">{OPERATOR_NAME}</p>
                <p className="text-xs text-white/50">Access Operations</p>
              </div>
            )}
            {shellCollapsed ? null : (
              <button
                aria-label="Sign out"
                className="rounded-xl p-2 text-white/50 transition hover:bg-white/10 hover:text-white"
                onClick={handleSignOut}
                title="Sign out"
                type="button"
              >
                <LogOut className="h-4 w-4" />
              </button>
            )}
          </div>
          {shellCollapsed ? (
            <button
              aria-label="Sign out"
              className="mt-2 flex w-full justify-center rounded-2xl border border-white/10 bg-white/5 py-3 text-white/55 transition hover:bg-white/10 hover:text-white"
              onClick={handleSignOut}
              title="Sign out"
              type="button"
            >
              <LogOut className="h-4 w-4" />
            </button>
          ) : null}
        </div>
      </aside>

      <div className={cn("transition-[margin] duration-300", shellCollapsed ? "lg:ml-24" : "lg:ml-72")}>
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-stone-200/80 bg-[#f8f6f0]/90 px-4 backdrop-blur-xl sm:px-6">
          <div>
            <h1 className="text-lg font-semibold text-stone-950">{getPageTitle(pathname)}</h1>
          </div>
          <div className="flex items-center gap-2">
            {topbarActions ? <div className="mr-1 flex items-center">{topbarActions}</div> : null}
            <div className="relative" ref={notificationsRef}>
              <button
                className="relative rounded-full p-2 text-stone-500 transition hover:bg-white hover:text-stone-950"
                type="button"
                onClick={() => setNotificationsOpen((current) => !current)}
              >
                <Bell className="h-5 w-5" />
                {unreadCount > 0 ? (
                  <span className="absolute right-1 top-1 rounded-full bg-[#8bd80b] px-1.5 text-[10px] font-semibold text-[#10100f]">
                    {unreadCount > 9 ? "9+" : unreadCount}
                  </span>
                ) : null}
              </button>
              {notificationsOpen ? (
                <div className="absolute right-0 top-12 w-[24rem] overflow-hidden rounded-3xl border border-stone-200 bg-white/96 shadow-[0_25px_60px_rgba(27,27,26,0.14)] backdrop-blur-xl">
                  <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">Notifications</p>
                      <p className="text-xs text-slate-500">
                        {notificationsLoading ? "Refreshingâ€¦" : `${notifications.length} recent updates`}
                      </p>
                    </div>
                    <Link href="/audit" className="text-xs font-medium text-[#4f7800] hover:text-[#2f4700]">
                      View audit
                    </Link>
                  </div>
                  <div className="max-h-[28rem] overflow-y-auto p-2">
                    {notifications.length === 0 ? (
                      <div className="rounded-2xl border border-dashed border-slate-200 px-4 py-8 text-center text-sm text-slate-500">
                        No recent notifications yet.
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {notifications.map((item) => {
                          const accent =
                            item.direction === "received"
                              ? "bg-emerald-500"
                              : item.direction === "sent"
                                ? "bg-[#8bd80b]"
                                : "bg-slate-300";
                          return (
                            <Link
                              key={item.id}
                              href={item.href || "/audit"}
                              className="block rounded-2xl border border-stone-100 bg-stone-50/70 px-3 py-3 transition hover:border-[#d4ec9d] hover:bg-white"
                              onClick={() => setNotificationsOpen(false)}
                            >
                              <div className="flex items-start justify-between gap-3">
                                <div className="min-w-0 flex-1">
                                  <div className="mb-1 flex items-center gap-2">
                                    <span className={cn("h-2.5 w-2.5 rounded-full", accent)} />
                                    <p className="truncate text-sm font-semibold text-slate-900">{item.title}</p>
                                  </div>
                                  <p className="text-sm leading-5 text-slate-600">{item.message}</p>
                                </div>
                                <span className="shrink-0 text-[11px] font-medium text-slate-400">
                                  {formatRelativeTime(item.created_at)}
                                </span>
                              </div>
                              <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] font-medium">
                                <span className="rounded-full border border-slate-200 bg-white px-2 py-1 text-slate-500">
                                  {item.direction === "received"
                                    ? "Received"
                                    : item.direction === "sent"
                                      ? "Sent"
                                      : "System"}
                                </span>
                                <span className="rounded-full border border-slate-200 bg-white px-2 py-1 text-slate-500">
                                  {item.channel === "teams" ? "Teams" : "IAM"}
                                </span>
                                {item.case_number ? (
                                  <span className="rounded-full border border-slate-200 bg-white px-2 py-1 text-slate-500">
                                    {item.case_number}
                                  </span>
                                ) : null}
                                <span
                                  className={cn(
                                    "rounded-full border px-2 py-1",
                                    item.status === "sent" || item.status === "success" || item.status === "approved"
                                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                                      : item.status === "failed" || item.status === "rejected"
                                        ? "border-red-200 bg-red-50 text-red-700"
                                        : "border-slate-200 bg-white text-slate-500",
                                  )}
                                >
                                  {item.status}
                                </span>
                              </div>
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              ) : null}
            </div>
            <button className="rounded-full p-2 text-stone-500 transition hover:bg-white hover:text-stone-950" type="button">
              <Search className="h-5 w-5" />
            </button>
            <Avatar className="h-9 w-9">
              <AvatarFallback>{OPERATOR_INITIALS}</AvatarFallback>
            </Avatar>
          </div>
        </header>

        <div className="border-b border-stone-200/80 bg-[#f8f6f0]/90 px-4 py-3 backdrop-blur-xl lg:hidden">
          <div className="flex gap-2 overflow-x-auto">
            {allNavItems.map((item) => {
              const active = isNavActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "whitespace-nowrap rounded-full border px-3 py-1.5 text-sm font-medium",
                    active
                      ? "border-[#8bd80b] bg-[#effad8] text-[#10100f]"
                      : "border-stone-200 bg-white/70 text-stone-700",
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </div>
        </div>

        <main className="min-h-[calc(100vh-3.5rem)] p-4 sm:p-6">{children}</main>
      </div>

      {ASSISTANT_ENABLED && <AssistantWidget />}
    </div>
    </TopbarActionsContext.Provider>
  );
}

