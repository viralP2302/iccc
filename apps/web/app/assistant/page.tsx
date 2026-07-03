"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Bot,
  Check,
  History,
  LoaderCircle,
  PanelRight,
  Plus,
  Search,
  Trash2,
  X,
} from "lucide-react";

import {
  api,
  formatCurrency,
  formatDateTime,
  formatRelativeTime,
  type AgentCard,
  type AgentResponseEnvelope,
  type CaseRecord,
  type ConversationMessage,
  type ConversationSummary,
  type GraphUserResult,
  type UserCostOptimization,
  type UserEntitlements,
} from "@/lib/api";
import { userProfiles } from "@/lib/mock-data";
import { DEFAULT_OPERATOR_EMAIL, DEFAULT_OPERATOR_NAME, DEMO_MODE } from "@/lib/runtime-config";
import { ApprovalCard as ApprovalCardView } from "@/components/cards/ApprovalCard";
import { CaseCard as CaseCardView } from "@/components/cards/CaseCard";
import { ErrorCard as ErrorCardView } from "@/components/cards/ErrorCard";
import { PersonCard as PersonCardView } from "@/components/cards/PersonCard";
import { StatsCard as StatsCardView } from "@/components/cards/StatsCard";
import { SuggestionCard as SuggestionCardView } from "@/components/cards/SuggestionCard";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/ui/status-badge";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

// Temporary until Entra SSO session is enforced.
const OPERATOR_EMAIL = DEFAULT_OPERATOR_EMAIL;
const OPERATOR_NAME = DEFAULT_OPERATOR_NAME || DEFAULT_OPERATOR_EMAIL || "Operator";
const ACTIVE_SESSION_STORAGE_KEY = "iam_session_id";
const ACTIVE_CONVERSATION_STORAGE_KEY = "iam_conversation_id";

type AssistantMode = "ai" | "graph";

type ChatMessage = {
  id: string;
  role: "assistant" | "user";
  content: string;
  envelope?: AgentResponseEnvelope | null;
  caseNumber?: string | null;
  source?: "app" | "verified_assistant";
  createdAt?: string;
};

const initialAssistantMessages: ChatMessage[] = [
  {
    id: "assistant-0",
    role: "assistant",
    content: "I can help with IAM requests, approvals, status lookups, and employee access questions.",
    source: "app",
    createdAt: new Date().toISOString(),
  },
];

function findProfile(query: string) {
  if (!DEMO_MODE) return null;
  const lower = query.toLowerCase();
  return userProfiles.find(
    (profile) =>
      lower.includes(profile.name.toLowerCase().split(" ")[0]) ||
      lower.includes(profile.email.toLowerCase()) ||
      lower.includes(profile.key),
  );
}

function createSessionId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `iam-${Date.now()}`;
}

function formatSessionLabel(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(date);
}

function RelativeTime({ value, fallback = "Now" }: { value: string | null | undefined; fallback?: string }) {
  const [label, setLabel] = useState(fallback);

  useEffect(() => {
    if (!value) {
      setLabel(fallback);
      return;
    }

    const update = () => setLabel(formatRelativeTime(value));
    update();
    const timer = window.setInterval(update, 30_000);
    return () => window.clearInterval(timer);
  }, [fallback, value]);

  return <>{label}</>;
}

function formatSessionTitle(conversation: ConversationSummary) {
  return conversation.title || conversation.openclaw_session_id || conversation.intent || "iam_chat";
}

type AssistantReplyBlock =
  | { type: "paragraph"; content: string }
  | { type: "list"; ordered: boolean; items: string[] };

type StagedAssistantReply = {
  lead: string | null;
  supporting: AssistantReplyBlock[];
};

function parseAssistantReply(content: string): AssistantReplyBlock[] {
  const lines = content.replace(/\r/g, "").split("\n");
  const blocks: AssistantReplyBlock[] = [];
  let paragraphBuffer: string[] = [];
  let listBuffer: string[] = [];
  let listOrdered = false;

  const flushParagraph = () => {
    if (!paragraphBuffer.length) return;
    blocks.push({
      type: "paragraph",
      content: paragraphBuffer.join(" ").trim(),
    });
    paragraphBuffer = [];
  };

  const flushList = () => {
    if (!listBuffer.length) return;
    blocks.push({
      type: "list",
      ordered: listOrdered,
      items: [...listBuffer],
    });
    listBuffer = [];
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }

    const orderedMatch = line.match(/^\d+\.\s+(.*)$/);
    const bulletMatch = line.match(/^[-*]\s+(.*)$/);

    if (orderedMatch || bulletMatch) {
      const nextOrdered = Boolean(orderedMatch);
      const item = (orderedMatch?.[1] || bulletMatch?.[1] || "").trim();

      if (paragraphBuffer.length) {
        flushParagraph();
      }
      if (listBuffer.length && listOrdered !== nextOrdered) {
        flushList();
      }

      listOrdered = nextOrdered;
      listBuffer.push(item);
      continue;
    }

    if (listBuffer.length) {
      flushList();
    }
    paragraphBuffer.push(line);
  }

  flushParagraph();
  flushList();

  return blocks.length
    ? blocks
    : [{ type: "paragraph", content: content.trim() }];
}

function stageAssistantReply(content: string): StagedAssistantReply {
  const blocks = parseAssistantReply(content);
  if (blocks[0]?.type === "paragraph") {
    return {
      lead: blocks[0].content,
      supporting: blocks.slice(1),
    };
  }

  return {
    lead: null,
    supporting: blocks,
  };
}

function parseStoredEnvelope(content: string): AgentResponseEnvelope | null {
  try {
    const parsed = JSON.parse(content);
    if (parsed && typeof parsed === "object" && "reply" in parsed && "status" in parsed) {
      return parsed as AgentResponseEnvelope;
    }
  } catch {
    return null;
  }
  return null;
}

function normalizePrompt(value: string) {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

function isTransientAssistantError(envelope?: AgentResponseEnvelope | null) {
  if (!envelope || envelope.status !== "error") return false;
  const errorCard = envelope.cards.find((card) => card.card_type === "error");
  if (!errorCard || !errorCard.recoverable) return false;
  const text = `${envelope.reply} ${errorCard.title} ${errorCard.message}`.toLowerCase();
  return (
    text.includes("retry in a moment") ||
    text.includes("retry in moment") ||
    text.includes("could not process it cleanly") ||
    text.includes("openclaw is currently unavailable") ||
    text.includes("assistant unavailable")
  );
}

function academicSignalsFor(graphUser: GraphUserResult | null, entitlements: UserEntitlements | null) {
  const values: string[] = [];

  if (graphUser?.department) values.push(graphUser.department);
  if (graphUser?.job_title) values.push(graphUser.job_title);

  const academicPattern = /(student|graduate|undergraduate|phd|msc|division|department|school|college|faculty)/i;
  for (const group of entitlements?.raw_evidence?.direct_groups ?? []) {
    const name = group.app || group.detail || "";
    if (name && academicPattern.test(name)) {
      values.push(name);
    }
  }

  const seen = new Set<string>();
  return values
    .map((value) => value.trim())
    .filter((value) => {
      const key = value.toLowerCase();
      if (!value || seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .slice(0, 6);
}

function sanitizeTranscript(messages: ChatMessage[]) {
  const sanitized: ChatMessage[] = [];

  for (let index = 0; index < messages.length; index += 1) {
    const message = messages[index];
    const next = messages[index + 1];

    if (
      message.role === "user"
      && next?.role === "assistant"
      && isTransientAssistantError(next.envelope)
    ) {
      const currentPrompt = normalizePrompt(message.content);
      let hasSuccessfulRetry = false;

      for (let later = index + 2; later < messages.length - 1; later += 1) {
        const retryUser = messages[later];
        const retryAssistant = messages[later + 1];
        if (
          retryUser?.role === "user"
          && retryAssistant?.role === "assistant"
          && normalizePrompt(retryUser.content) === currentPrompt
          && !isTransientAssistantError(retryAssistant.envelope)
        ) {
          hasSuccessfulRetry = true;
          break;
        }
      }

      if (hasSuccessfulRetry) {
        index += 1;
        continue;
      }
    }

    if (message.role === "assistant" && isTransientAssistantError(message.envelope)) {
      const hasLaterSuccess = messages.slice(index + 1).some(
        (candidate) => candidate.role === "assistant" && !isTransientAssistantError(candidate.envelope),
      );
      if (hasLaterSuccess) {
        continue;
      }
    }

    sanitized.push(message);
  }

  return sanitized;
}

function toChatMessages(messages: ConversationMessage[]): ChatMessage[] {
  const mapped: ChatMessage[] = messages.map((message) => {
    if (message.role === "assistant") {
      const envelope = parseStoredEnvelope(message.content);
      return {
        id: message.id,
        role: "assistant" as const,
        content: envelope?.reply || message.content,
        envelope,
        caseNumber: message.case_number,
        source: "verified_assistant" as const,
        createdAt: message.created_at,
      };
    }
    return {
      id: message.id,
      role: "user" as const,
      content: message.content,
      caseNumber: message.case_number,
      createdAt: message.created_at,
    };
  });

  return sanitizeTranscript(mapped);
}

function buildCaseEnvelope(reply: string, caseRecord: CaseRecord, status: AgentResponseEnvelope["status"]): AgentResponseEnvelope {
  return {
    status,
    reply,
    cards: [
      {
        card_type: "case",
        title: `Case ${caseRecord.case_number}`,
        case_number: caseRecord.case_number,
        status: caseRecord.status,
        request_type: caseRecord.request_type,
        employee_name: caseRecord.employee_name,
        employee_email: caseRecord.employee_email,
        application: caseRecord.application,
        permission_level: caseRecord.permission_level,
        approver: caseRecord.assigned_to_name,
        sla_due_at: caseRecord.sla_due_at,
        jira_ticket_url: caseRecord.jira_ticket_url,
        summary: `${caseRecord.application} - ${caseRecord.permission_level}`,
      },
    ],
    risk_flags: [],
    suggestions: [],
    clarification_questions: [],
    missing_fields: [],
    action: caseRecord.status,
    case_number: caseRecord.case_number,
    conversation_id: null,
    session_id: null,
    source: "verified_assistant",
  };
}

export default function AssistantPage() {
  const router = useRouter();
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>(initialAssistantMessages);
  const [input, setInput] = useState("");
  const [selectedProfile, setSelectedProfile] = useState<(typeof userProfiles)[number] | null>(null);
  const [graphUser, setGraphUser] = useState<GraphUserResult | null>(null);
  const [userEntitlements, setUserEntitlements] = useState<UserEntitlements | null>(null);
  const [userCostOptimization, setUserCostOptimization] = useState<UserCostOptimization | null>(null);
  const [contextLoading, setContextLoading] = useState(false);
  const [contextError, setContextError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string>("");
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [pastConversations, setPastConversations] = useState<ConversationSummary[]>([]);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [contextPanelOpen, setContextPanelOpen] = useState(false);
  const [sessionSearch, setSessionSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [deletingConversationId, setDeletingConversationId] = useState<number | null>(null);
  const [promptSuggestions, setPromptSuggestions] = useState<string[]>([]);
  const [pendingApprovalCase, setPendingApprovalCase] = useState<string | null>(null);
  const [mode] = useState<AssistantMode>("ai");
  const restoredConversationRef = useRef(false);

  const resetAssistantSession = (nextSessionId?: string) => {
    const resolvedSessionId = nextSessionId || createSessionId();
    setConversationId(null);
    setSessionId(resolvedSessionId);
    setMessages(initialAssistantMessages);
    setInput("");
    setGraphUser(null);
    setSelectedProfile(null);
    setUserEntitlements(null);
    setUserCostOptimization(null);
    setContextError(null);
    setPromptSuggestions([]);
    setContextPanelOpen(false);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(ACTIVE_SESSION_STORAGE_KEY, resolvedSessionId);
      window.localStorage.removeItem(ACTIVE_CONVERSATION_STORAGE_KEY);
    }
  };

  const loadPastConversations = async () => {
    try {
      // During VDI tenant switching, stored sessions can belong to the previous operator domain.
      const items = await api.getConversations();
      setPastConversations(items);
    } catch (error) {
      console.error(error);
    }
  };

  useEffect(() => {
    if (typeof window === "undefined") return;
    const existing = window.localStorage.getItem(ACTIVE_SESSION_STORAGE_KEY);
    const resolved = existing || createSessionId();
    if (!existing) {
      window.localStorage.setItem(ACTIVE_SESSION_STORAGE_KEY, resolved);
    }
    setSessionId(resolved);
  }, []);

  useEffect(() => {
    void loadPastConversations();
  }, []);

  useEffect(() => {
    const node = composerRef.current;
    if (!node) return;
    node.style.height = "0px";
    node.style.height = `${Math.min(node.scrollHeight, 168)}px`;
  }, [input]);

  const loadPromptSuggestions = async (nextConversationId: number | null) => {
    if (!nextConversationId) {
      setPromptSuggestions([]);
      return;
    }
    try {
      const payload = await api.getConversationPromptSuggestions(nextConversationId);
      setPromptSuggestions(payload.suggestions);
    } catch (error) {
      console.error(error);
      setPromptSuggestions([]);
    }
  };

  const loadConversation = async (conversation: ConversationSummary) => {
    try {
      setLoading(true);
      const history = await api.getMessages(conversation.id);
      setConversationId(conversation.id);
      setMessages(history.length > 0 ? toChatMessages(history) : initialAssistantMessages);
      setGraphUser(null);
      setSelectedProfile(null);
      setUserEntitlements(null);
      setUserCostOptimization(null);
      setContextError(null);
      setSessionsOpen(false);
      setContextPanelOpen(false);
      if (conversation.openclaw_session_id) {
        setSessionId(conversation.openclaw_session_id);
        if (typeof window !== "undefined") {
          window.localStorage.setItem(ACTIVE_SESSION_STORAGE_KEY, conversation.openclaw_session_id);
        }
      }
      if (typeof window !== "undefined") {
        window.localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, String(conversation.id));
      }
      await loadPromptSuggestions(conversation.id);
    } catch (error) {
      console.error(error);
      setMessages((current) => [
        ...current,
        {
          id: `assistant-error-${Date.now()}`,
          role: "assistant",
          content: error instanceof Error ? error.message : "Unable to load the selected session.",
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const startNewSession = async () => {
    if (loading) return;
    if (!OPERATOR_EMAIL) {
      setMessages([
        ...initialAssistantMessages,
        {
          id: `assistant-error-${Date.now()}`,
          role: "assistant",
          content: "Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.",
          createdAt: new Date().toISOString(),
        },
      ]);
      return;
    }
    const nextSessionId = createSessionId();
    setLoading(true);
    try {
      const started = await api.startConversation(nextSessionId, OPERATOR_EMAIL, "iam_chat");
      resetAssistantSession(nextSessionId);
      setConversationId(started.conversation_id);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, String(started.conversation_id));
      }
      await loadPastConversations();
      await loadPromptSuggestions(started.conversation_id);
      setSessionsOpen(false);
    } catch (error) {
      console.error(error);
      setMessages([
        ...initialAssistantMessages,
        {
          id: `assistant-error-${Date.now()}`,
          role: "assistant",
          content: error instanceof Error ? error.message : "Unable to start a new assistant session right now.",
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteConversation = async (conversation: ConversationSummary) => {
    if (loading || deletingConversationId) return;
    const confirmed = typeof window === "undefined" ? true : window.confirm("Delete this assistant session from the app and OpenClaw?");
    if (!confirmed) return;
    setDeletingConversationId(conversation.id);
    try {
      await api.deleteConversation(conversation.id);
      await loadPastConversations();
      if (conversationId === conversation.id) {
        resetAssistantSession();
      } else {
        await loadPromptSuggestions(conversationId);
      }
    } catch (error) {
      console.error(error);
      if (typeof window !== "undefined") {
        window.alert(error instanceof Error ? error.message : "Unable to delete this session right now.");
      }
    } finally {
      setDeletingConversationId(null);
    }
  };

  const loadUserContext = async (email: string) => {
    setContextLoading(true);
    setContextError(null);
    try {
      const [results, entitlements, costOptimization] = await Promise.all([
        api.searchUser(email),
        api.getUserEntitlements(email),
        api.getUserCostOptimization(email).catch((error) => {
          console.error(error);
          return null;
        }),
      ]);
      if (results[0]) {
        setGraphUser(results[0]);
      }
      setSelectedProfile(null);
      setUserEntitlements(entitlements);
      setUserCostOptimization(costOptimization);
    } catch (error) {
      console.error(error);
      setContextError(error instanceof Error ? error.message : "Unable to load access snapshot right now.");
    } finally {
      setContextLoading(false);
    }
  };

  const handlePersonSelection = async (email: string) => {
    setContextPanelOpen(true);
    await loadUserContext(email);
  };

  useEffect(() => {
    if (typeof window === "undefined" || restoredConversationRef.current || pastConversations.length === 0) {
      return;
    }

    const storedConversationId = window.localStorage.getItem(ACTIVE_CONVERSATION_STORAGE_KEY);
    const storedSessionId = window.localStorage.getItem(ACTIVE_SESSION_STORAGE_KEY);
    const conversation =
      (storedConversationId
        ? pastConversations.find((item) => String(item.id) === storedConversationId)
        : null)
      ?? (storedSessionId
        ? pastConversations.find((item) => item.openclaw_session_id === storedSessionId)
        : null)
      ?? pastConversations[0];

    restoredConversationRef.current = true;
    if (conversation) {
      void loadConversation(conversation);
    }
  }, [pastConversations]);

  const openRemoveAccessFlow = (email: string, displayName: string, appName?: string) => {
    const params = new URLSearchParams({
      tab: "remove",
      email,
      name: displayName,
      step: "2",
    });
    if (appName) {
      params.set("app", appName);
    }
    router.push(`/add-access?${params.toString()}`);
  };

  const appendAssistantEnvelope = (envelope: AgentResponseEnvelope) => {
    setMessages((current) => [
      ...current,
      {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: envelope.reply,
        envelope,
        caseNumber: envelope.case_number,
        source: "verified_assistant",
        createdAt: new Date().toISOString(),
      },
    ]);
  };

  const routeAssistantAction = (envelope: AgentResponseEnvelope) => {
    const actionRoutes: Record<string, string> = {
      open_dashboard: "/dashboard",
      open_requests: "/cases",
      open_approvals: "/cases",
      open_onboarding: "/onboarding",
      open_offboarding: "/onboarding",
      open_add_access: "/add-access",
      open_remove_access: "/add-access",
      open_cost_optimization: "/cost-optimization",
      open_audit_log: "/audit",
      open_application_review: "/app-review",
    };
    const action = envelope.action || "";
    const pathname = actionRoutes[action];
    if (!pathname) {
      return;
    }

    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(envelope.redirect_params || {})) {
      if (value) {
        params.set(key, value);
      }
    }
    if (envelope.conversation_id != null) {
      params.set("conversation_id", String(envelope.conversation_id));
    }
    if (envelope.session_id) {
      params.set("session_id", envelope.session_id);
    }
    if (action === "open_requests" && envelope.case_number) {
      router.push(`/cases/${encodeURIComponent(envelope.case_number)}`);
      return;
    }
    if (action === "open_approvals") {
      params.set("tab", "approvals");
      if (envelope.case_number && !params.has("case")) {
        params.set("case", envelope.case_number);
      }
    }
    if (action === "open_offboarding") {
      params.set("tab", "offboarding");
    }
    if (action === "open_remove_access") {
      params.set("tab", "remove");
    }
    router.push(`${pathname}${params.toString() ? `?${params.toString()}` : ""}`);
  };

  const syncContextFromEnvelope = async (envelope: AgentResponseEnvelope) => {
    const personCard = envelope.cards.find((card) => card.card_type === "person");
    if (!personCard) return;

    if (personCard.people.length === 1) {
      setContextPanelOpen(true);
      await loadUserContext(personCard.people[0].email);
      return;
    }

    setGraphUser(null);
    setSelectedProfile(null);
    setUserEntitlements(null);
    setUserCostOptimization(null);
    setContextError(null);
  };

  const sendAgentMessage = async (content: string) => {
    const trimmed = content.trim();
    if (!trimmed || loading) return;
    setMessages((current) => [
      ...current,
      {
        id: `user-${Date.now()}`,
        role: "user",
        content: trimmed,
        createdAt: new Date().toISOString(),
      },
    ]);
    setInput("");
    setLoading(true);
    try {
      if (!OPERATOR_EMAIL) {
        throw new Error("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      }
      const reply = await api.agentMessage({
        message: trimmed,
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
      appendAssistantEnvelope(reply);
      await syncContextFromEnvelope(reply);
      await loadPastConversations();
      await loadPromptSuggestions(reply.conversation_id ?? conversationId);
      routeAssistantAction(reply);
    } catch (error) {
      console.error(error);
      appendAssistantEnvelope({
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
      });
    } finally {
      setLoading(false);
    }
  };

  const sendGraphLookup = async (content: string) => {
    const trimmed = content.trim();
    if (!trimmed || loading) return;
    let assistantReply = "I can help with employee lookups. Try a full name or email address.";
    const isLikelyLookup = /\S+@\S+\.\S+/.test(trimmed) || trimmed.trim().split(/\s+/).length >= 2;
    const demoProfile = findProfile(trimmed) ?? (DEMO_MODE && trimmed.toLowerCase().includes("salesforce") ? userProfiles[0] : null);
    setMessages((current) => [
      ...current,
      {
        id: `user-${Date.now()}`,
        role: "user",
        content: trimmed,
        createdAt: new Date().toISOString(),
      },
    ]);
    setInput("");
    setLoading(true);
    try {
      if (isLikelyLookup) {
        const results = await api.searchUser(trimmed);
        if (results[0]) {
          setGraphUser(results[0]);
          setSelectedProfile(null);
          setContextPanelOpen(true);
          await loadUserContext(results[0].email);
          assistantReply = `I found ${results[0].display_name}. They are in ${results[0].department || "an unknown department"} and their directory status is ${results[0].account_enabled === false ? "inactive" : "active"}.`;
        } else if (demoProfile) {
          setGraphUser(null);
          setSelectedProfile(demoProfile);
          setUserEntitlements(null);
          setUserCostOptimization(null);
          setContextError(null);
          setContextPanelOpen(true);
          assistantReply = `I found ${demoProfile.name}. They are in ${demoProfile.department} and currently hold ${demoProfile.currentAccess.length} demo app entitlements.`;
        } else {
          setGraphUser(null);
          setSelectedProfile(null);
          setUserEntitlements(null);
          setUserCostOptimization(null);
          setContextError(null);
          assistantReply = "I could not verify this employee in Entra ID.";
        }
      } else if (demoProfile) {
        setGraphUser(null);
        setSelectedProfile(demoProfile);
        setUserEntitlements(null);
        setUserCostOptimization(null);
        setContextError(null);
        setContextPanelOpen(true);
        assistantReply = `I found ${demoProfile.name}. They are in ${demoProfile.department} and currently hold ${demoProfile.currentAccess.length} demo app entitlements.`;
      }
    } catch (error) {
      console.error(error);
      if (demoProfile) {
        setGraphUser(null);
        setSelectedProfile(demoProfile);
        setUserEntitlements(null);
        setUserCostOptimization(null);
        setContextError(null);
        setContextPanelOpen(true);
        assistantReply = `I found ${demoProfile.name}. They are in ${demoProfile.department} and currently hold ${demoProfile.currentAccess.length} demo app entitlements.`;
      } else {
        setGraphUser(null);
        setSelectedProfile(null);
        setUserEntitlements(null);
        setUserCostOptimization(null);
        assistantReply = "I could not verify this employee in Entra ID.";
      }
    } finally {
      setMessages((current) => [
        ...current,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: assistantReply,
          createdAt: new Date().toISOString(),
        },
      ]);
      setLoading(false);
    }
  };

  const sendMessage = async (content: string) => {
    if (mode === "ai") {
      await sendAgentMessage(content);
      return;
    }
    await sendGraphLookup(content);
  };

  const handleApprove = async (caseNumber: string) => {
    if (!OPERATOR_EMAIL) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    setPendingApprovalCase(caseNumber);
    try {
      const response = await api.approveCaseTool(caseNumber, {
        approver_email: OPERATOR_EMAIL,
        approver_name: OPERATOR_NAME,
      });
      if (response.success) {
        const refreshedCase = await api.getCase(caseNumber);
        appendAssistantEnvelope(buildCaseEnvelope(`Approved ${caseNumber}.`, refreshedCase, "action_complete"));
      }
    } catch (error) {
      console.error(error);
      appendAssistantEnvelope({
        status: "error",
        reply: error instanceof Error ? error.message : "Unable to approve this case right now.",
        cards: [
          {
            card_type: "error",
            title: "Approval failed",
            message: error instanceof Error ? error.message : "Unable to approve this case right now.",
            recoverable: true,
            retry_label: "Retry",
          },
        ],
        risk_flags: [],
        suggestions: [],
        clarification_questions: [],
        missing_fields: [],
        action: "approve",
        case_number: caseNumber,
        conversation_id: conversationId,
        session_id: sessionId,
        source: "verified_assistant",
      });
    } finally {
      setPendingApprovalCase(null);
      await loadPastConversations();
    }
  };

  const handleReject = async (caseNumber: string, reason: string) => {
    if (!OPERATOR_EMAIL) {
      window.alert("Operator email is not configured. Set NEXT_PUBLIC_OPERATOR_EMAIL until SSO is enabled.");
      return;
    }
    setPendingApprovalCase(caseNumber);
    try {
      const response = await api.rejectCaseTool(caseNumber, {
        approver_email: OPERATOR_EMAIL,
        approver_name: OPERATOR_NAME,
        reason,
      });
      if (response.success) {
        const refreshedCase = await api.getCase(caseNumber);
        appendAssistantEnvelope(buildCaseEnvelope(`Rejected ${caseNumber}.`, refreshedCase, "action_complete"));
      }
    } catch (error) {
      console.error(error);
      appendAssistantEnvelope({
        status: "error",
        reply: error instanceof Error ? error.message : "Unable to reject this case right now.",
        cards: [
          {
            card_type: "error",
            title: "Rejection failed",
            message: error instanceof Error ? error.message : "Unable to reject this case right now.",
            recoverable: true,
            retry_label: "Retry",
          },
        ],
        risk_flags: [],
        suggestions: [],
        clarification_questions: [],
        missing_fields: [],
        action: "reject",
        case_number: caseNumber,
        conversation_id: conversationId,
        session_id: sessionId,
        source: "verified_assistant",
      });
    } finally {
      setPendingApprovalCase(null);
      await loadPastConversations();
    }
  };

  const handleRetry = async () => {
    const lastAssistantIndex = [...messages].map((message, index) => ({ message, index })).reverse().find(({ message }) => message.role === "assistant")?.index;
    if (lastAssistantIndex == null) return;

    const lastAssistant = messages[lastAssistantIndex];
    const previousUserIndex = [...messages]
      .slice(0, lastAssistantIndex)
      .map((message, index) => ({ message, index }))
      .reverse()
      .find(({ message }) => message.role === "user")?.index;

    if (previousUserIndex == null) return;

    const previousUser = messages[previousUserIndex];
    if (isTransientAssistantError(lastAssistant.envelope)) {
      setMessages((current) => sanitizeTranscript(current.slice(0, previousUserIndex)));
      await sendMessage(previousUser.content);
      return;
    }

    await sendMessage(previousUser.content);
  };

  const renderAgentCard = (card: AgentCard, messageId: string) => {
    switch (card.card_type) {
      case "person":
        return <PersonCardView card={card} onSelectPerson={handlePersonSelection} />;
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
        return <SuggestionCardView card={card} onUseSuggestion={(value) => setInput(value)} />;
      case "stats":
        return <StatsCardView card={card} />;
      case "error":
        return <ErrorCardView card={card} onRetry={handleRetry} />;
      default:
        return null;
    }
  };

  const profile = useMemo(() => selectedProfile, [selectedProfile]);
  const currentConversation = useMemo(
    () =>
      pastConversations.find((conversation) => conversation.id === conversationId)
      ?? pastConversations.find((conversation) => conversation.openclaw_session_id === sessionId)
      ?? null,
    [conversationId, pastConversations, sessionId],
  );
  const filteredSessions = useMemo(() => {
    const term = sessionSearch.trim().toLowerCase();
    if (!term) return pastConversations;
    return pastConversations.filter((conversation) => {
      const haystack = [
        conversation.title,
        conversation.intent,
        conversation.openclaw_session_id,
        conversation.user_email,
        formatSessionLabel(conversation.updated_at || conversation.started_at),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(term);
    });
  }, [pastConversations, sessionSearch]);
  const showPromptSuggestions = promptSuggestions.length > 0 && input.trim().length === 0;
  const currentSessionLabel =
    currentConversation?.title
      || currentConversation?.openclaw_session_id
      || (sessionId ? (sessionId.length > 28 ? `${sessionId.slice(0, 28)}...` : sessionId) : "New session");
  const academicSignals = academicSignalsFor(graphUser, userEntitlements);
  const monthlyCostTotal = userCostOptimization?.summary.monthly_cost_total ?? null;

  const contextPanel = (
    <Card className="flex h-[calc(100vh-8.5rem)] min-h-[640px] flex-col overflow-hidden rounded-[30px] border border-white/75 bg-white/88 shadow-[0_30px_72px_-44px_rgba(15,23,42,0.24)] backdrop-blur motion-reduce:transition-none">
      <CardHeader className="border-b border-gray-100/80 px-5 pb-3 pt-5">
        <div className="flex items-center justify-between gap-3">
          <div>
            <CardTitle>User Context</CardTitle>
            <p className="mt-1 text-xs uppercase tracking-[0.18em] text-slate-400">Live profile snapshot</p>
          </div>
          <div className="flex items-center gap-2">
            <Button className="xl:hidden" onClick={() => setContextPanelOpen(false)} size="icon" variant="ghost">
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="flex-1 overflow-y-auto p-4 2xl:p-5">
        {graphUser ? (
          <div className="space-y-4">
            <div className="rounded-[26px] border border-slate-200/85 bg-white/96 p-4 shadow-[0_18px_38px_-34px_rgba(15,23,42,0.22)]">
              <div className="flex items-start gap-4">
                <Avatar className="h-14 w-14">
                  <AvatarFallback>
                    {graphUser.display_name
                      .split(" ")
                      .slice(0, 2)
                      .map((part) => part[0])
                      .join("")
                      .toUpperCase()}
                  </AvatarFallback>
                </Avatar>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[1.55rem] font-semibold leading-tight text-slate-950">{graphUser.display_name}</p>
                  <p className="mt-1 break-all text-sm text-slate-500">{graphUser.email}</p>
                </div>
              </div>

              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <Info label="Department" value={graphUser.department || "Unknown"} />
                <Info label="Job Title" value={graphUser.job_title || "Unknown"} />
                <Info label="Office" value={graphUser.office_location || "Unknown"} />
                <div>
                  <p className="text-sm font-medium text-slate-500">Status</p>
                  <div className="mt-2">
                    <StatusBadge status={graphUser.account_enabled === false ? "Inactive" : "Active"} />
                  </div>
                </div>
                <Info label="Phone" value={graphUser.phone || "Unknown"} />
                <Info label="Source" value="Microsoft Graph" />
              </div>

              <div className="mt-4 flex flex-wrap gap-2">
                <Button onClick={() => router.push(`/add-access?email=${encodeURIComponent(graphUser.email)}`)}>Add Access</Button>
                <Button variant="outline" onClick={() => router.push(`/add-access?tab=remove&email=${encodeURIComponent(graphUser.email)}`)}>
                  Remove Access
                </Button>
                <Button
                  className="border-transparent bg-[#8bd80b] font-semibold text-[#11130c] hover:bg-[#a8f133]"
                  onClick={() => void loadUserContext(graphUser.email)}
                  variant="ghost"
                >
                  Refresh Context
                </Button>
              </div>
            </div>

            {contextLoading ? (
              <div className="rounded-2xl border border-dashed border-gray-200 bg-slate-50 px-4 py-8 text-sm text-slate-500">
                Loading access snapshot...
              </div>
            ) : null}

            {contextError ? (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                {contextError}
              </div>
            ) : null}

            {userEntitlements ? (
              <div className="space-y-5">
                {academicSignals.length > 0 ? (
                  <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                    <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Academic profile</p>
                    <p className="mt-2 text-sm font-medium text-slate-900">Student and affiliation evidence</p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {academicSignals.map((signal) => (
                        <ContextPill key={signal} label={signal} />
                      ))}
                    </div>
                  </div>
                ) : null}

                <div className="grid gap-3 sm:grid-cols-2">
                  <ContextStat label="Applications" value={String(userEntitlements.applications.length)} detail="Business and SaaS access" />
                  <ContextStat label="Licenses" value={String(userEntitlements.licenses.length)} detail="Assigned subscriptions" />
                  <ContextStat label="Monthly Cost" value={formatCurrency(monthlyCostTotal)} detail="Estimated recurring licence spend" />
                  <ContextStat label="Infrastructure" value={String(userEntitlements.infrastructure.length)} detail="Groups and platform access" />
                  <ContextStat
                    label="Devices"
                    value={String(
                      userEntitlements.evidence_summary.registered_device_count
                      + userEntitlements.evidence_summary.owned_device_count,
                    )}
                    detail="Registered and owned devices"
                  />
                </div>

                <div className="rounded-2xl border border-gray-200 bg-slate-50 p-4">
                  <div className="flex flex-wrap gap-2">
                    <ContextPill label={`${userEntitlements.evidence_summary.direct_group_count} direct groups`} />
                    <ContextPill label={`${userEntitlements.evidence_summary.transitive_group_count} transitive groups`} />
                    <ContextPill label={`${userEntitlements.evidence_summary.app_role_assignment_count} app roles`} />
                    <ContextPill label={`${userEntitlements.evidence_summary.classified_group_count} classified groups`} />
                  </div>
                  {userEntitlements.evidence_summary.warnings.length > 0 ? (
                    <div className="mt-3 space-y-2">
                      {userEntitlements.evidence_summary.warnings.map((warning) => (
                        <div key={warning} className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                          {warning}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>

                <EntitlementSection
                  title="Applications"
                  subtitle="Application access returned from Graph evidence"
                  items={userEntitlements.applications.map((item) => ({
                    name: item.app,
                    detail: item.level || item.status || item.detail || "Assigned",
                    meta: item.source || item.confidence || undefined,
                  }))}
                  emptyLabel="No application access recorded."
                  onRemove={(item) => openRemoveAccessFlow(graphUser.email, graphUser.display_name, item.name)}
                />

                <EntitlementSection
                  title="Infrastructure"
                  subtitle="Workspace, network, and platform assignments"
                  items={userEntitlements.infrastructure.map((item) => ({
                    name: item.app,
                    detail: item.level || item.status || item.detail || "Assigned",
                    meta: item.source || item.confidence || undefined,
                  }))}
                  emptyLabel="No infrastructure access recorded."
                />

                <EntitlementSection
                  title="Licenses"
                  subtitle="Assigned subscriptions and paid seats"
                  items={userEntitlements.licenses.map((item) => ({
                    name: item.app,
                    detail: item.level || item.status || item.detail || "Assigned",
                    meta: item.source || item.confidence || undefined,
                  }))}
                  emptyLabel="No license assignments recorded."
                />
              </div>
            ) : null}
          </div>
        ) : profile ? (
          <div className="space-y-5">
            <div className="rounded-[26px] border border-slate-200/85 bg-white/96 p-4 shadow-[0_18px_38px_-34px_rgba(15,23,42,0.22)]">
              <div className="flex items-center gap-4">
                <Avatar className="h-14 w-14">
                  <AvatarFallback>{profile.avatar}</AvatarFallback>
                </Avatar>
                <div>
                  <p className="text-lg font-semibold text-slate-900">{profile.name}</p>
                  <p className="text-sm text-slate-500">{profile.email}</p>
                </div>
              </div>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <Info label="Department" value={profile.department} />
                <Info label="Manager" value={profile.manager} />
                <Info label="Employee Type" value={profile.employeeType} />
                <Info label="Status" value={profile.status} />
              </div>
            </div>

            <div className="rounded-[24px] border border-gray-200 bg-white p-4 shadow-[0_16px_34px_-30px_rgba(15,23,42,0.18)]">
              <p className="text-sm font-semibold text-slate-900">Current Access</p>
              <div className="mt-3 grid gap-3">
                {profile.currentAccess.map((access) => (
                  <div key={access.app} className="flex items-center justify-between rounded-xl border border-gray-200 px-4 py-3">
                    <span className="font-medium text-slate-900">{access.app}</span>
                    <span className="text-sm text-slate-500">{access.level}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <div className="flex min-h-[420px] flex-col items-center justify-center rounded-[26px] border border-dashed border-slate-200 bg-slate-50/65 px-6 text-center">
            <div className="rounded-full bg-[#effad8] p-3 text-[#5f9200] ring-1 ring-[#d4ec9d]">
              <Bot className="h-6 w-6" />
            </div>
            <p className="mt-4 text-xl font-semibold text-slate-900">No user selected</p>
            <p className="mt-2 max-w-xs text-sm leading-6 text-slate-500">
              Use the assistant for IAM tasks. When a person card appears, click it to load that user here.
            </p>
            {conversationId ? <p className="mt-4 text-xs text-slate-400">Current conversation started {formatDateTime(currentConversation?.started_at)}</p> : null}
          </div>
        )}
      </CardContent>
    </Card>
  );

  return (
    <>
      {sessionsOpen ? (
        <div className="fixed inset-0 z-40 bg-slate-950/35" onClick={() => setSessionsOpen(false)} role="presentation">
          <div className="ml-auto h-full w-[280px] border-l border-white/50 bg-white p-4 shadow-2xl" onClick={(event) => event.stopPropagation()} role="presentation">
            <div className="mb-4 flex items-center justify-between">
              <p className="text-base font-semibold text-slate-950">Sessions</p>
              <Button onClick={() => setSessionsOpen(false)} size="icon" variant="ghost">
                <X className="h-4 w-4" />
              </Button>
            </div>
            <SessionPicker
              activeConversationId={conversationId}
              conversations={filteredSessions}
              deletingConversationId={deletingConversationId}
              loading={loading}
              onClose={() => setSessionsOpen(false)}
              onCreate={() => void startNewSession()}
              onDelete={(conversation) => void handleDeleteConversation(conversation)}
              onSearchChange={setSessionSearch}
              onSelect={(conversation) => void loadConversation(conversation)}
              search={sessionSearch}
              variant="drawer"
            />
          </div>
        </div>
      ) : null}

      {contextPanelOpen ? (
        <div className="fixed inset-0 z-40 bg-slate-950/35 xl:hidden" onClick={() => setContextPanelOpen(false)} role="presentation">
          <div className="ml-auto h-full max-w-[420px] p-3" onClick={(event) => event.stopPropagation()} role="presentation">
            {contextPanel}
          </div>
        </div>
      ) : null}

      <section
        className={cn(
          "grid gap-5 xl:min-h-[calc(100vh-8.5rem)]",
          "xl:grid-cols-[minmax(0,1.9fr)_332px] 2xl:grid-cols-[minmax(0,2fr)_344px]",
        )}
      >
        <Card className="flex h-[calc(100vh-8.5rem)] min-h-[640px] flex-col overflow-hidden rounded-[32px] border border-white/80 bg-white/90 shadow-[0_34px_78px_-46px_rgba(15,23,42,0.28)] backdrop-blur">
          <CardHeader className="border-b border-gray-100/80 bg-[linear-gradient(180deg,rgba(255,255,255,0.98),rgba(248,250,252,0.88))] px-5 pb-3 pt-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <div>
                <CardTitle>AI Assistant</CardTitle>
                <p className="mt-1 truncate text-sm text-slate-500">
                  {currentConversation?.updated_at
                    ? <RelativeTime value={currentConversation.updated_at} fallback="Loading time" />
                    : "New assistant thread"}
                </p>
              </div>
            </div>

              <div className="flex items-center gap-2">
                <Button aria-label="Open session history" title="Open session history" onClick={() => setSessionsOpen(true)} size="icon" variant="outline">
                  <History className="h-4 w-4" />
                </Button>
                <Button className="xl:hidden" onClick={() => setContextPanelOpen(true)} size="icon" variant="outline">
                  <PanelRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          </CardHeader>

          <CardContent className="flex min-h-0 flex-1 flex-col p-0">
            <div className="flex-1 overflow-y-auto bg-[radial-gradient(circle_at_top,rgba(224,231,255,0.18),transparent_28%),linear-gradient(180deg,rgba(248,250,252,0.68),rgba(255,255,255,0.98))] px-4 py-5 sm:px-5">
              <div className="mx-auto flex w-full max-w-4xl flex-col gap-3">
                {messages.map((message) => (
                  <div key={message.id} className={cn("flex flex-col gap-2", message.role === "user" ? "items-end" : "items-start")}>
                    {message.role === "assistant" ? (
                      <>
                        <div className="flex items-center gap-2 px-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">
                          <span>Assistant</span>
                          <span className="h-1 w-1 rounded-full bg-slate-300" />
                          <span>{message.createdAt ? <RelativeTime value={message.createdAt} /> : "Now"}</span>
                        </div>
                        <div className="flex w-full max-w-[95%] gap-3 sm:max-w-[90%]">
                          <div className="flex w-11 shrink-0 flex-col items-center pt-1.5">
                            <div className="rounded-2xl bg-[#effad8] p-2.5 text-[#5f9200] ring-1 ring-[#d4ec9d] shadow-sm">
                              <Bot className="h-4 w-4" />
                            </div>
                            <div className="mt-3 flex-1 w-px rounded-full bg-gradient-to-b from-[#d4ec9d] via-slate-100 to-transparent" />
                          </div>
                          <div className="min-w-0 flex-1 space-y-3">
                            {(() => {
                              const stagedReply = stageAssistantReply(message.content);
                              return (
                                <div className="space-y-3">
                                  {stagedReply.lead ? (
                                    <div className="rounded-[24px] border border-slate-200/90 bg-white px-4 py-3.5 shadow-[0_14px_32px_-28px_rgba(15,23,42,0.18)]">
                                      <p className="whitespace-pre-wrap text-[15px] leading-7 text-slate-800">{stagedReply.lead}</p>
                                    </div>
                                  ) : null}
                                  {stagedReply.supporting.length > 0 ? (
                                    <div className="space-y-2.5">
                                      {stagedReply.supporting.map((block, index) => {
                                        if (block.type === "list") {
                                          const ListTag = block.ordered ? "ol" : "ul";
                                          return (
                                            <div key={`${message.id}-block-${index}`} className="rounded-[22px] border border-slate-200/85 bg-slate-50/72 px-4 py-3">
                                              <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Supporting detail</p>
                                              <ListTag
                                                className={cn(
                                                  "space-y-2 pl-5 text-sm leading-6 text-slate-700 marker:text-slate-400",
                                                  block.ordered ? "list-decimal" : "list-disc",
                                                )}
                                              >
                                                {block.items.map((item, itemIndex) => (
                                                  <li key={`${message.id}-block-${index}-item-${itemIndex}`}>{item}</li>
                                                ))}
                                              </ListTag>
                                            </div>
                                          );
                                        }

                                        return (
                                          <div key={`${message.id}-block-${index}`} className="rounded-[22px] border border-slate-200/85 bg-slate-50/72 px-4 py-3">
                                            <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Supporting detail</p>
                                            <p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{block.content}</p>
                                          </div>
                                        );
                                      })}
                                    </div>
                                  ) : null}
                                </div>
                              );
                            })()}
                            {message.envelope?.clarification_questions?.length ? (
                              <div className="rounded-[22px] border border-[#d4ec9d] bg-[#effad8]/70 px-4 py-3">
                                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Clarify these points</p>
                                <div className="mt-3 space-y-2">
                                  {message.envelope.clarification_questions.map((question, index) => (
                                    <div key={`${message.id}-clarify-${index}`} className="flex items-start gap-2 text-sm text-slate-700">
                                      <span className="mt-[2px] inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white text-[11px] font-semibold text-[#2f4700] shadow-sm">
                                        {index + 1}
                                      </span>
                                      <p>{question}</p>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            ) : null}
                            {message.envelope?.risk_flags?.length ? (
                              <div className="rounded-[22px] border border-amber-200 bg-amber-50 px-3 py-3 text-sm text-amber-800">
                                <div className="flex items-start gap-2">
                                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                                  <div className="space-y-1">
                                    <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-amber-800">Caveats / Risks</p>
                                    <ul className="list-disc space-y-1 pl-4">
                                      {message.envelope.risk_flags.map((flag) => (
                                        <li key={`${message.id}-${flag}`}>{flag}</li>
                                      ))}
                                    </ul>
                                  </div>
                                </div>
                              </div>
                            ) : null}
                            {message.envelope?.cards?.length ? (
                              <div className="mt-2 space-y-3">
                                {message.envelope.cards.map((card, index) => (
                                  <div className="max-w-[480px]" key={`${message.id}-${card.card_type}-${index}`}>{renderAgentCard(card, message.id)}</div>
                                ))}
                              </div>
                            ) : null}
                            {message.envelope?.suggestions?.length ? (
                              <div className="space-y-2">
                                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">Next prompts</p>
                                <div className="flex flex-wrap gap-2">
                                {message.envelope.suggestions.map((suggestion) => (
                                  <button
                                    key={`${message.id}-${suggestion}`}
                                    className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 transition hover:border-emerald-300 hover:bg-emerald-100"
                                    onClick={() => setInput(suggestion)}
                                    type="button"
                                  >
                                    {suggestion}
                                  </button>
                                ))}
                                </div>
                              </div>
                            ) : null}
                          </div>
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="max-w-[72%] rounded-[22px] bg-[#1b1b1a] px-4 py-3 text-sm font-medium leading-6 text-white shadow-[0_18px_36px_-28px_rgba(27,27,26,0.5)] sm:max-w-[62%]">
                          {message.content}
                        </div>
                      </>
                    )}
                    <div className={cn("px-1 text-xs text-slate-400", message.role === "user" ? "text-right" : "hidden")}>
                      {message.role === "user" ? "You" : "Assistant"}
                      {message.createdAt ? (
                        <>
                          {" · "}
                          <RelativeTime value={message.createdAt} />
                        </>
                      ) : null}
                    </div>
                  </div>
                ))}

                {loading ? (
                  <div className="flex flex-col items-start gap-2">
                    <div className="px-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Assistant</div>
                    <div className="flex items-center gap-3 rounded-[24px] border border-gray-200 bg-white px-4 py-3 shadow-sm">
                      <LoaderCircle className="h-4 w-4 animate-spin text-[#5f9200]" />
                      <div className="flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-slate-300" />
                        <span className="h-2 w-2 rounded-full bg-slate-300" />
                        <span className="h-2 w-2 rounded-full bg-slate-300" />
                      </div>
                      <span className="text-sm text-slate-500">Thinking...</span>
                    </div>
                  </div>
                ) : null}
              </div>
            </div>

            <div className="border-t border-gray-100 bg-white/96 px-4 py-4 sm:px-5">
              <div className="mx-auto max-w-3xl space-y-3">
                <div className="flex items-center justify-between gap-3 xl:hidden">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">Current session</p>
                    <p className="truncate text-sm font-medium text-slate-700">{currentSessionLabel}</p>
                  </div>
                </div>
                {showPromptSuggestions ? (
                  <div className="space-y-2">
                    <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">Next prompts</p>
                    <div className="flex flex-wrap gap-2">
                    {promptSuggestions.map((chip) => (
                      <button
                        key={chip}
                        className="rounded-full border border-gray-200 bg-slate-50 px-3 py-1.5 text-sm text-slate-600 transition hover:border-[#bfe56f] hover:bg-[#effad8] hover:text-[#2f4700]"
                        onClick={() => void sendMessage(chip)}
                        type="button"
                      >
                        {chip}
                      </button>
                    ))}
                    </div>
                  </div>
                ) : null}

                <div className="rounded-[26px] border border-slate-200 bg-white px-3 py-3 shadow-[0_10px_28px_-24px_rgba(15,23,42,0.45)]">
                  <div className="flex items-end gap-3">
                  <Textarea
                    className="min-h-[56px] max-h-40 resize-none rounded-[20px] border-slate-200 bg-slate-50/55 shadow-inner"
                    placeholder="Ask the IAM assistant anything"
                    ref={composerRef}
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
                  <Button className="h-12 min-w-20 rounded-[22px] px-5 shadow-[0_14px_30px_-20px_rgba(27,27,26,0.55)]" disabled={loading} onClick={() => void sendMessage(input)}>
                    Send
                  </Button>
                  </div>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <aside className="hidden xl:sticky xl:top-24 xl:block xl:self-start">{contextPanel}</aside>
      </section>
    </>
  );
}

function SessionPicker({
  conversations,
  activeConversationId,
  deletingConversationId,
  search,
  loading,
  onSearchChange,
  onSelect,
  onDelete,
  onCreate,
  onClose,
  variant,
}: {
  conversations: ConversationSummary[];
  activeConversationId: number | null;
  deletingConversationId: number | null;
  search: string;
  loading: boolean;
  onSearchChange: (value: string) => void;
  onSelect: (conversation: ConversationSummary) => void;
  onDelete: (conversation: ConversationSummary) => void;
  onCreate: () => void;
  onClose?: () => void;
  variant: "popover" | "drawer";
}) {
  return (
    <div className={cn("flex min-h-0 flex-col", variant === "drawer" ? "h-full gap-3" : "max-h-[32rem] gap-3")}>
      <div className="flex items-center justify-between gap-3 px-1">
        <div>
          <p className="text-sm font-semibold text-slate-900">Sessions</p>
          <p className="mt-1 text-xs text-slate-500">Assistant threads</p>
        </div>
        <Button className="gap-2 rounded-xl" disabled={loading} onClick={onCreate} size="sm" variant="outline">
          <Plus className="h-4 w-4" />
          New
        </Button>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <Input className="rounded-xl pl-9" placeholder="Search sessions" value={search} onChange={(event) => onSearchChange(event.target.value)} />
      </div>

      <div className={cn("min-h-0 flex-1 space-y-2 overflow-y-auto pr-1", variant === "popover" ? "max-h-[24rem]" : "")}>
        {conversations.length > 0 ? (
          conversations.map((conversation) => {
            const isActive = activeConversationId === conversation.id;
            return (
              <div
                key={conversation.id}
                className={cn(
                  "group relative rounded-2xl border px-3 py-2.5 transition-all duration-200 motion-reduce:transition-none",
                  isActive
                    ? "border-[#bfe56f] bg-[#effad8]/70 shadow-sm"
                    : "border-gray-200/90 bg-white/80 hover:border-[#d4ec9d] hover:bg-slate-50",
                )}
              >
                {isActive ? <span className="absolute inset-y-3 left-0 w-1 rounded-r-full bg-[#1b1b1a]" /> : null}
                <div className="flex items-start gap-3">
                  <button
                    className="min-w-0 flex-1 text-left"
                    onClick={() => {
                      onSelect(conversation);
                      onClose?.();
                    }}
                    type="button"
                  >
                    <p className="truncate pl-1 text-sm font-semibold text-slate-900">
                      {formatSessionTitle(conversation)}
                    </p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 pl-1 text-xs text-slate-500">
                      <span><RelativeTime value={conversation.updated_at || conversation.started_at} fallback="Loading time" /></span>
                      <span>-</span>
                      <span className="truncate">{conversation.intent || "iam_chat"}</span>
                      {conversation.case_count ? <Badge variant="indigo">{conversation.case_count}</Badge> : null}
                    </div>
                  </button>
                  <div className="flex items-center gap-1">
                    {isActive ? <Check className="h-4 w-4 text-[#5f9200]" /> : null}
                    <button
                      aria-label="Delete session"
                      className="rounded-full border border-transparent p-1.5 text-slate-400 transition hover:border-rose-100 hover:bg-rose-50 hover:text-rose-600 md:opacity-0 md:group-hover:opacity-100"
                      disabled={Boolean(deletingConversationId)}
                      onClick={() => onDelete(conversation)}
                      type="button"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })
        ) : (
          <div className="rounded-2xl border border-dashed border-gray-200 bg-slate-50 px-4 py-8 text-sm text-slate-500">
            No sessions match your search.
          </div>
        )}
      </div>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-900">{value}</p>
    </div>
  );
}

function ContextStat({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="rounded-2xl border border-gray-200 bg-white px-4 py-3 shadow-sm">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-slate-900">{value}</p>
      <p className="mt-1 text-xs text-slate-500">{detail}</p>
    </div>
  );
}

function ContextPill({ label }: { label: string }) {
  return <span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-600">{label}</span>;
}

function EntitlementSection({
  title,
  subtitle,
  items,
  emptyLabel,
  onRemove,
}: {
  title: string;
  subtitle: string;
  items: Array<{ name: string; detail: string; meta?: string }>;
  emptyLabel: string;
  onRemove?: (item: { name: string; detail: string; meta?: string }) => void;
}) {
  return (
    <div className="rounded-2xl border border-gray-200 bg-white">
      <div className="border-b border-gray-100 px-4 py-3">
        <p className="font-semibold text-slate-900">{title}</p>
        <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
      </div>
      <div className="max-h-56 space-y-3 overflow-y-auto px-4 py-4">
        {items.length > 0 ? (
          items.map((item) => (
            <div key={`${title}-${item.name}-${item.detail}`} className="rounded-xl border border-slate-100 bg-slate-50 px-3 py-3">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <p className="break-words font-medium text-slate-900">{item.name}</p>
                  <p className="mt-1 text-sm text-slate-600">{item.detail}</p>
                </div>
                <div className="flex max-w-[5.75rem] shrink-0 flex-col items-end gap-1.5">
                  {item.meta ? <span className="max-w-full truncate rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] text-slate-500">{item.meta}</span> : null}
                  {onRemove ? (
                    <button
                      aria-label={`Remove access to ${item.name}`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-rose-100 bg-white text-rose-500 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 focus:outline-none focus:ring-2 focus:ring-rose-200"
                      onClick={() => onRemove(item)}
                      title={`Remove access to ${item.name}`}
                      type="button"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  ) : null}
                </div>
              </div>
            </div>
          ))
        ) : (
          <div className="rounded-xl border border-dashed border-gray-200 bg-slate-50 px-4 py-6 text-sm text-slate-500">{emptyLabel}</div>
        )}
      </div>
    </div>
  );
}

