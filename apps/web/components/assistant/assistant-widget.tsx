"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertTriangle, Bot, LoaderCircle, Maximize2, Plus, Send, Sparkles, X } from "lucide-react";

import {
  api,
  type AgentCard,
  type AgentResponseEnvelope,
} from "@/lib/api";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME } from "@/lib/runtime-config";
import { ApprovalCard as ApprovalCardView } from "@/components/cards/ApprovalCard";
import { CaseCard as CaseCardView } from "@/components/cards/CaseCard";
import { ErrorCard as ErrorCardView } from "@/components/cards/ErrorCard";
import { PersonCard as PersonCardView } from "@/components/cards/PersonCard";
import { StatsCard as StatsCardView } from "@/components/cards/StatsCard";
import { SuggestionCard as SuggestionCardView } from "@/components/cards/SuggestionCard";
import { cn } from "@/lib/utils";

// Temporary until Entra SSO session is enforced.
const OPERATOR_EMAIL = DEFAULT_OPERATOR_EMAIL;
const OPERATOR_NAME = DEFAULT_OPERATOR_NAME || DEFAULT_OPERATOR_EMAIL || "Operator";
// Shared with the full-page assistant so the floating widget continues the same
// conversation thread the user may have started there (and vice-versa).
const ACTIVE_SESSION_STORAGE_KEY = "iam_session_id";
const ACTIVE_CONVERSATION_STORAGE_KEY = "iam_conversation_id";
const WIDGET_OPEN_STORAGE_KEY = "iam_assistant_widget_open";

type ChatMessage = {
  id: string;
  role: "assistant" | "user";
  content: string;
  envelope?: AgentResponseEnvelope | null;
  createdAt: string;
};

const QUICK_PROMPTS = [
  "What can you help me with?",
  "Show pending approvals",
  "Look up an employee",
];

function newId(prefix: string) {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function createSessionId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `iam-${Date.now()}`;
}

const greeting: ChatMessage = {
  id: "assistant-greeting",
  role: "assistant",
  content: "Hi — I'm your IAM assistant. Ask me to look up an employee, check approvals, create a request, or explain cost/access data.",
  createdAt: new Date().toISOString(),
};

// GitHub-flavoured markdown rendering with compact, chat-friendly styling.
// (react-markdown + remark-gfm are already project dependencies.)
function MarkdownMessage({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
        ul: ({ children }) => <ul className="mb-2 list-disc space-y-1 pl-4 last:mb-0">{children}</ul>,
        ol: ({ children }) => <ol className="mb-2 list-decimal space-y-1 pl-4 last:mb-0">{children}</ol>,
        li: ({ children }) => <li className="leading-6">{children}</li>,
        strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
        em: ({ children }) => <em className="italic">{children}</em>,
        a: ({ href, children }) => (
          <a className="font-medium text-[#4f7800] underline hover:text-[#2f4700]" href={href} rel="noreferrer noopener" target="_blank">
            {children}
          </a>
        ),
        code: ({ className, children }) => {
          // Fenced/block code carries a `language-*` class; render it plain so the
          // surrounding <pre> provides the styling. Inline code gets a pill.
          if (className?.includes("language-")) {
            return <code className={cn(className, "font-mono")}>{children}</code>;
          }
          return <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[12px] text-slate-800">{children}</code>;
        },
        pre: ({ children }) => (
          <pre className="mb-2 overflow-x-auto rounded-xl bg-slate-900 px-3 py-2 text-[12px] text-slate-100 last:mb-0">{children}</pre>
        ),
        h1: ({ children }) => <p className="mb-1 text-sm font-semibold text-slate-900">{children}</p>,
        h2: ({ children }) => <p className="mb-1 text-sm font-semibold text-slate-900">{children}</p>,
        h3: ({ children }) => <p className="mb-1 text-sm font-semibold text-slate-900">{children}</p>,
        table: ({ children }) => (
          <div className="mb-2 overflow-x-auto last:mb-0">
            <table className="w-full border-collapse text-xs">{children}</table>
          </div>
        ),
        th: ({ children }) => <th className="border border-slate-200 bg-slate-50 px-2 py-1 text-left font-semibold">{children}</th>,
        td: ({ children }) => <td className="border border-slate-200 px-2 py-1">{children}</td>,
      }}
    >
      {content}
    </ReactMarkdown>
  );
}

function pageLabelFor(pathname: string) {
  if (pathname.startsWith("/cases/")) return "Request Detail";
  if (pathname.startsWith("/cases")) return "Requests & Approvals";
  if (pathname.startsWith("/approvals")) return "Requests & Approvals";
  if (pathname.startsWith("/onboarding")) return "Onboarding & Offboarding";
  if (pathname.startsWith("/offboarding")) return "Onboarding & Offboarding";
  if (pathname.startsWith("/add-access")) return "Add & Remove Access";
  if (pathname.startsWith("/remove-access")) return "Add & Remove Access";
  if (pathname.startsWith("/cost-optimization")) return "Cost Optimization";
  if (pathname.startsWith("/access-intelligence")) return "Access Intelligence";
  if (pathname.startsWith("/audit")) return "Audit Log";
  if (pathname.startsWith("/app-review")) return "Application Review";
  if (pathname.startsWith("/dashboard")) return "Dashboard";
  return "ICCC console";
}

type PageContext = { page: string; label: string; detail: string };

// Derive screen-aware context (route + key entity) from the live URL so the
// assistant can resolve references like "this user" / "here" / "this request".
function derivePageContext(pathname: string, search: string): PageContext {
  const params = new URLSearchParams(search);
  const email = params.get("email");
  const name = params.get("name");
  const app = params.get("app");
  const tenant = params.get("tenant");
  const view = params.get("view");
  const page = pageLabelFor(pathname);

  const caseMatch = pathname.match(/^\/cases\/(.+)$/);
  const caseNumber = caseMatch ? decodeURIComponent(caseMatch[1]) : null;

  const entityParts: string[] = [];
  if (name) entityParts.push(name);
  else if (email) entityParts.push(email);
  if (app) entityParts.push(app);
  if (caseNumber) entityParts.push(caseNumber);
  const entity = entityParts.join(" · ");
  const label = entity ? `${page} · ${entity}` : page;

  const bits: string[] = [`The user is on the "${page}" screen of the ICCC IAM console.`];
  if (email || name) {
    bits.push(`They are looking at the employee ${name && email ? `${name} (${email})` : name || email}.`);
  }
  if (app) bits.push(`The application in focus is "${app}".`);
  if (caseNumber) bits.push(`The access request in focus is ${caseNumber}.`);
  if (tenant && tenant !== "all") bits.push(`The selected Azure tenant filter is "${tenant}".`);
  if (pathname.startsWith("/cost-optimization") && view === "org") bits.push(`They are in the org-wide cost view.`);
  const detail = bits.join(" ");

  return { page, label, detail };
}

export function AssistantWidget() {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([greeting]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [unread, setUnread] = useState(0);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [pendingApprovalCase, setPendingApprovalCase] = useState<string | null>(null);
  // Typewriter "streaming" reveal: the backend returns a full reply, so we
  // progressively reveal characters of the latest assistant message for a
  // responsive, chat-like feel (skipped when prefers-reduced-motion is set).
  const [streamingId, setStreamingId] = useState<string | null>(null);
  const [streamedChars, setStreamedChars] = useState(0);
  // Screen-aware context (frontend-only): captured from the live URL and, when
  // enabled, prepended to each agent message so it can resolve on-screen refs.
  const [pageContext, setPageContext] = useState<PageContext | null>(null);
  const [contextEnabled, setContextEnabled] = useState(true);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const openRef = useRef(open);
  const contentForStreamRef = useRef<string>("");

  // Hide on the full assistant page (redundant there).
  const hidden = pathname?.startsWith("/assistant");

  useEffect(() => {
    openRef.current = open;
  }, [open]);

  const noteAssistantActivity = useCallback(() => {
    if (!openRef.current) setUnread((count) => count + 1);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    setSessionId(window.localStorage.getItem(ACTIVE_SESSION_STORAGE_KEY));
    const storedConversation = window.localStorage.getItem(ACTIVE_CONVERSATION_STORAGE_KEY);
    setConversationId(storedConversation ? Number(storedConversation) : null);
    setOpen(window.localStorage.getItem(WIDGET_OPEN_STORAGE_KEY) === "1");
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(WIDGET_OPEN_STORAGE_KEY, open ? "1" : "0");
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, loading, open, streamedChars]);

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
      setUnread(0);
    }
  }, [open]);

  // Refresh the context chip on navigation and whenever the panel opens
  // (reads the live URL so query-only changes are picked up on open).
  useEffect(() => {
    if (typeof window === "undefined") return;
    setPageContext(derivePageContext(pathname || "", window.location.search));
  }, [pathname, open]);

  // Typewriter reveal for the active streaming message.
  useEffect(() => {
    if (!streamingId) return;
    const full = contentForStreamRef.current.length;
    const prefersReduced =
      typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || full === 0) {
      setStreamedChars(full);
      setStreamingId(null);
      return;
    }
    setStreamedChars(0);
    const step = Math.max(2, Math.round(full / 60));
    let current = 0;
    const timer = window.setInterval(() => {
      current += step;
      if (current >= full) {
        setStreamedChars(full);
        setStreamingId(null);
        window.clearInterval(timer);
      } else {
        setStreamedChars(current);
      }
    }, 18);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [streamingId]);

  // Global shortcut: Cmd/Ctrl+J toggles the assistant; Escape closes it.
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "j") {
        event.preventDefault();
        setOpen((current) => !current);
        return;
      }
      if (event.key === "Escape" && openRef.current) {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const sendMessage = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || loading) return;

    setMessages((current) => [
      ...current,
      { id: newId("user"), role: "user", content: trimmed, createdAt: new Date().toISOString() },
    ]);
    setInput("");
    setLoading(true);

    try {
      if (!OPERATOR_EMAIL) {
        throw new Error("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      }
      // Compute context fresh from the live URL so it reflects the exact screen
      // state at send time, then prepend it (the visible bubble stays clean).
      const ctx =
        contextEnabled && typeof window !== "undefined"
          ? derivePageContext(pathname || "", window.location.search)
          : null;
      const outgoing = ctx
        ? `[Screen context (do not repeat verbatim; use it to resolve references like "this user", "here", "this request"): ${ctx.detail}]\n\n${trimmed}`
        : trimmed;
      const reply = await api.agentMessage({
        message: outgoing,
        session_id: sessionId || createSessionId(),
        conversation_id: conversationId,
        user_email: OPERATOR_EMAIL,
      });

      if (reply.session_id && typeof window !== "undefined") {
        window.localStorage.setItem(ACTIVE_SESSION_STORAGE_KEY, reply.session_id);
        setSessionId(reply.session_id);
      }
      if (reply.conversation_id != null) {
        setConversationId(reply.conversation_id);
        if (typeof window !== "undefined") {
          window.localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, String(reply.conversation_id));
        }
      }

      const replyId = newId("assistant");
      contentForStreamRef.current = reply.reply || "";
      setMessages((current) => [
        ...current,
        {
          id: replyId,
          role: "assistant",
          content: reply.reply,
          envelope: reply,
          createdAt: new Date().toISOString(),
        },
      ]);
      setStreamingId(replyId);
      noteAssistantActivity();
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: newId("assistant"),
          role: "assistant",
          content: error instanceof Error ? error.message : "Unable to reach the assistant right now.",
          envelope: {
            status: "error",
            reply: error instanceof Error ? error.message : "Unable to reach the assistant right now.",
            cards: [
              {
                card_type: "error",
                title: "Assistant unavailable",
                message: error instanceof Error ? error.message : "Unable to reach the assistant right now.",
                recoverable: true,
                retry_label: "Retry",
              },
            ],
            risk_flags: [],
            suggestions: [],
            clarification_questions: [],
            missing_fields: [],
            action: null,
            case_number: null,
            conversation_id: conversationId,
            session_id: sessionId,
            source: "verified_assistant",
          },
          createdAt: new Date().toISOString(),
        },
      ]);
      noteAssistantActivity();
    } finally {
      setLoading(false);
    }
  };

  const startNewChat = () => {
    setMessages([greeting]);
    setConversationId(null);
    setSessionId(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(ACTIVE_CONVERSATION_STORAGE_KEY);
      window.localStorage.removeItem(ACTIVE_SESSION_STORAGE_KEY);
    }
  };

  const handleApprove = async (caseNumber: string) => {
    if (!OPERATOR_EMAIL) return;
    setPendingApprovalCase(caseNumber);
    try {
      await api.approveCaseTool(caseNumber, { approver_email: OPERATOR_EMAIL, approver_name: OPERATOR_NAME });
      setMessages((current) => [
        ...current,
        { id: newId("assistant"), role: "assistant", content: `Approved ${caseNumber}.`, createdAt: new Date().toISOString() },
      ]);
      if (typeof window !== "undefined") window.dispatchEvent(new Event("iam:notifications-refresh"));
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: newId("assistant"),
          role: "assistant",
          content: error instanceof Error ? `Could not approve ${caseNumber}: ${error.message}` : `Could not approve ${caseNumber}.`,
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setPendingApprovalCase(null);
    }
  };

  const handleReject = async (caseNumber: string, reason: string) => {
    if (!OPERATOR_EMAIL) return;
    setPendingApprovalCase(caseNumber);
    try {
      await api.rejectCaseTool(caseNumber, { approver_email: OPERATOR_EMAIL, approver_name: OPERATOR_NAME, reason: reason || null });
      setMessages((current) => [
        ...current,
        { id: newId("assistant"), role: "assistant", content: `Rejected ${caseNumber}.`, createdAt: new Date().toISOString() },
      ]);
      if (typeof window !== "undefined") window.dispatchEvent(new Event("iam:notifications-refresh"));
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: newId("assistant"),
          role: "assistant",
          content: error instanceof Error ? `Could not reject ${caseNumber}: ${error.message}` : `Could not reject ${caseNumber}.`,
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setPendingApprovalCase(null);
    }
  };

  const renderCard = (card: AgentCard) => {
    switch (card.card_type) {
      case "person":
        return <PersonCardView card={card} onSelectPerson={(email) => void sendMessage(`Show full entitlements for ${email}`)} />;
      case "case":
        return <CaseCardView card={card} />;
      case "approval":
        return (
          <ApprovalCardView
            card={card}
            loading={pendingApprovalCase === card.case_number}
            onApprove={handleApprove}
            onReject={handleReject}
          />
        );
      case "suggestion":
        return <SuggestionCardView card={card} onUseSuggestion={(value) => void sendMessage(value)} />;
      case "stats":
        return <StatsCardView card={card} />;
      case "error":
        return <ErrorCardView card={card} onRetry={() => void sendMessage("Retry")} />;
      default:
        return null;
    }
  };

  const showQuickPrompts = useMemo(() => messages.length <= 1 && !loading, [messages.length, loading]);

  if (hidden) return null;

  return (
    <>
      {/* Launcher */}
      {!open ? (
        <button
          aria-label="Open IAM assistant"
          className="group fixed bottom-5 right-5 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-[#1b1b1a] text-white shadow-[0_20px_45px_-18px_rgba(27,27,26,0.6)] ring-1 ring-[#8bd80b]/30 transition hover:scale-105 hover:bg-[#10100f] sm:bottom-6 sm:right-6"
          onClick={() => setOpen(true)}
          title="IAM Assistant (Ctrl/⌘ + J)"
          type="button"
        >
          <Bot className="h-6 w-6 text-[#8bd80b] transition group-hover:scale-110" />
          {unread > 0 ? (
            <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-[#8bd80b] px-1 text-[11px] font-bold text-[#10100f] ring-2 ring-[#1b1b1a]">
              {unread > 9 ? "9+" : unread}
            </span>
          ) : (
            <span className="absolute -right-0.5 -top-0.5 flex h-3.5 w-3.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#8bd80b] opacity-60" />
              <span className="relative inline-flex h-3.5 w-3.5 rounded-full bg-[#8bd80b]" />
            </span>
          )}
        </button>
      ) : null}

      {/* Panel */}
      {open ? (
        <div className="fixed inset-x-3 bottom-3 z-50 flex max-h-[82vh] flex-col overflow-hidden rounded-[26px] border border-stone-200 bg-white/97 shadow-[0_36px_90px_-30px_rgba(15,23,42,0.45)] backdrop-blur-xl sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[27rem]">
          {/* Header */}
          <div className="flex items-center justify-between gap-2 border-b border-stone-100 bg-[#1b1b1a] px-4 py-3 text-white">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-2xl bg-white/8 ring-1 ring-[#8bd80b]/30">
                <Bot className="h-5 w-5 text-[#8bd80b]" />
              </div>
              <div>
                <p className="text-sm font-semibold leading-tight">IAM Assistant</p>
                <p className="text-[11px] text-white/55">Powered by your MCP tools</p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <button
                aria-label="New chat"
                className="rounded-full p-1.5 text-white/60 transition hover:bg-white/10 hover:text-white"
                onClick={startNewChat}
                title="New chat"
                type="button"
              >
                <Plus className="h-4 w-4" />
              </button>
              <Link
                aria-label="Open full assistant"
                className="rounded-full p-1.5 text-white/60 transition hover:bg-white/10 hover:text-white"
                href="/assistant"
                onClick={() => setOpen(false)}
                title="Open full assistant"
              >
                <Maximize2 className="h-4 w-4" />
              </Link>
              <button
                aria-label="Close assistant"
                className="rounded-full p-1.5 text-white/60 transition hover:bg-white/10 hover:text-white"
                onClick={() => setOpen(false)}
                type="button"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Messages */}
          <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto bg-[#f8f6f0] px-3.5 py-4">
            {messages.map((message) => {
              const isStreaming = message.id === streamingId;
              const visibleContent = isStreaming ? message.content.slice(0, streamedChars) : message.content;
              // Hold cards/suggestions until the text finishes revealing.
              const showExtras = !isStreaming;
              return (
              <div key={message.id} className={cn("flex flex-col gap-2", message.role === "user" ? "items-end" : "items-start")}>
                {message.role === "user" ? (
                  <div className="max-w-[85%] rounded-[20px] rounded-br-md bg-[#1b1b1a] px-3.5 py-2.5 text-sm font-medium leading-6 text-white shadow-sm">
                    {message.content}
                  </div>
                ) : (
                  <div className="w-full space-y-2.5">
                    {visibleContent ? (
                      <div className="max-w-[92%] rounded-[20px] rounded-bl-md border border-stone-200 bg-white px-3.5 py-2.5 text-sm leading-6 text-slate-700 shadow-sm">
                        <MarkdownMessage content={visibleContent} />
                        {isStreaming ? <span className="ml-0.5 inline-block h-3.5 w-1.5 translate-y-0.5 animate-pulse rounded-sm bg-[#8bd80b]" /> : null}
                      </div>
                    ) : null}

                    {showExtras && message.envelope?.risk_flags?.length ? (
                      <div className="rounded-[16px] border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-800">
                        <div className="flex items-start gap-2">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <ul className="list-disc space-y-0.5 pl-3.5">
                            {message.envelope.risk_flags.map((flag) => (
                              <li key={`${message.id}-${flag}`}>{flag}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    ) : null}

                    {showExtras && message.envelope?.cards?.length ? (
                      <div className="space-y-2.5">
                        {message.envelope.cards.map((card, index) => (
                          <div key={`${message.id}-${card.card_type}-${index}`}>{renderCard(card)}</div>
                        ))}
                      </div>
                    ) : null}

                    {showExtras && message.envelope?.clarification_questions?.length ? (
                      <div className="space-y-1.5 rounded-[16px] border border-sky-200 bg-sky-50 px-3 py-2.5 text-xs text-sky-900">
                        {message.envelope.clarification_questions.map((question) => (
                          <p key={`${message.id}-${question}`}>{question}</p>
                        ))}
                      </div>
                    ) : null}

                    {showExtras && message.envelope?.suggestions?.length ? (
                      <div className="flex flex-wrap gap-1.5">
                        {message.envelope.suggestions.map((suggestion) => (
                          <button
                            key={`${message.id}-${suggestion}`}
                            className="rounded-full border border-[#bfe56f] bg-[#effad8] px-2.5 py-1 text-xs font-medium text-[#2f4700] transition hover:bg-[#e4f7c5]"
                            onClick={() => void sendMessage(suggestion)}
                            type="button"
                          >
                            {suggestion}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                )}
              </div>
              );
            })}

            {showQuickPrompts ? (
              <div className="flex flex-wrap gap-1.5">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    className="inline-flex items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 transition hover:border-[#bfe56f] hover:bg-[#effad8] hover:text-[#2f4700]"
                    onClick={() => void sendMessage(prompt)}
                    type="button"
                  >
                    <Sparkles className="h-3 w-3 text-[#5f9200]" />
                    {prompt}
                  </button>
                ))}
              </div>
            ) : null}

            {loading ? (
              <div className="flex items-center gap-2.5 rounded-[18px] border border-stone-200 bg-white px-3.5 py-2.5 text-sm text-slate-500 shadow-sm">
                <LoaderCircle className="h-4 w-4 animate-spin text-[#5f9200]" />
                Thinking…
              </div>
            ) : null}
          </div>

          {/* Composer */}
          <div className="border-t border-stone-100 bg-white px-3 py-3">
            {pageContext ? (
              <button
                className={cn(
                  "mb-2 flex w-full items-center gap-2 rounded-full border px-3 py-1.5 text-left text-[11px] font-medium transition",
                  contextEnabled
                    ? "border-[#bfe56f] bg-[#effad8] text-[#2f4700] hover:bg-[#e4f7c5]"
                    : "border-stone-200 bg-slate-50 text-slate-400 hover:bg-white",
                )}
                onClick={() => setContextEnabled((current) => !current)}
                title={contextEnabled ? "Screen context is shared with the assistant — click to turn off" : "Screen context is off — click to share what you're viewing"}
                type="button"
              >
                <span className={cn("h-2 w-2 shrink-0 rounded-full", contextEnabled ? "bg-[#7bbf00]" : "bg-slate-300")} />
                <span className="truncate">
                  {contextEnabled ? "Context: " : "Context off · "}
                  <span className={contextEnabled ? "font-semibold" : ""}>{pageContext.label}</span>
                </span>
                <span className="ml-auto shrink-0 text-[10px] uppercase tracking-wide opacity-70">{contextEnabled ? "On" : "Off"}</span>
              </button>
            ) : null}
            <div className="flex items-end gap-2 rounded-[20px] border border-stone-200 bg-slate-50/70 px-2.5 py-2 focus-within:border-[#bfe56f]">
              <textarea
                ref={inputRef}
                className="max-h-28 min-h-[24px] flex-1 resize-none bg-transparent px-1 py-1 text-sm text-slate-800 outline-none placeholder:text-slate-400"
                placeholder="Ask the IAM assistant…"
                rows={1}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void sendMessage(input);
                  }
                }}
              />
              <button
                aria-label="Send"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#1b1b1a] text-[#8bd80b] transition hover:bg-[#10100f] disabled:opacity-40"
                disabled={loading || !input.trim()}
                onClick={() => void sendMessage(input)}
                type="button"
              >
                <Send className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1.5 flex items-center justify-between px-1 text-[10px] text-slate-400">
              <span>
                Uses live IAM tools · open the{" "}
                <button className="underline hover:text-slate-600" onClick={() => { setOpen(false); router.push("/assistant"); }} type="button">
                  full assistant
                </button>
              </span>
              <kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[9px] text-slate-500">⌘/Ctrl + J</kbd>
            </p>
          </div>
        </div>
      ) : null}
    </>
  );
}
