import { createElement } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { mapChatResponse } from "../api/mapping.js";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { useChatSession } from "../state/ChatSessionContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import { SPRING_SOFT } from "../lib/motion.js";
import usePageMeta from "../app/usePageMeta.js";
import { createChatAnswerComponent } from "../../ChatAnswer.mjs";
import KubiMascot from "../components/chat/KubiMascot.jsx";
import KubiAnswerReveal from "../components/chat/KubiAnswerReveal.jsx";

const CONVERSATIONAL_INTENTS = new Set([
  "GREETING",
  "IDENTITY",
  "CAPABILITIES",
  "THANKS",
  "CREATOR",
  "CLARIFICATION",
  "UNRECOGNISED",
]);

const EXAMPLES = [
  "How much did I spend?",
  "What was my income?",
  "Which category had highest expenses?",
  "What were my largest expenses?",
  "Show my recurring payments.",
  "What anomalies were detected?",
  "What does my expense forecast look like?",
];

const ChatAnswer = createChatAnswerComponent({ createElement });

export default function Chat() {
  return DEMO_MODE ? <DemoChat /> : <ApiChat />;
}

function DemoChat() {
  usePageMeta(
    "Kubi | KubIQ",
    "Kubi preview. Live financial answers are unavailable while KubIQ is in offline preview mode.",
  );

  return (
    <div className="mx-auto w-full max-w-[1100px] space-y-6">
      <header className="mb-8">
        <p className="eyebrow-demo">Your personal financial assistant</p>
        <h1 className="page-title mt-1">Kubi</h1>
      </header>

      <section className="card p-6">
        <p className="text-sm font-semibold text-ink">Kubi is unavailable in Preview Mode</p>
        <p className="mt-2 text-sm text-muted">
          Preview Mode uses synthetic data and stays offline. I won't invent answers or contact the live API here. Switch to normal API mode to chat with Kubi.
        </p>
      </section>
    </div>
  );
}

/**
 * Presentation layer for the shared chat session. The conversation, busy state
 * and in-flight request live in ChatSessionProvider above the route outlet, so
 * leaving this page neither clears the transcript nor cancels a pending answer.
 */
function ApiChat() {
  const { client, profile, dateRange, transactions } = useFinanceData();
  const reducedMotion = useReducedMotion();
  const {
    messages,
    busy,
    mascotState,
    draft,
    setDraft,
    send,
    retry,
    finishReveal,
    busyLabel,
  } = useChatSession();

  usePageMeta(
    "Kubi | KubIQ",
    "Ask Kubi about income, expenses, categories, recurring payments, anomalies and forecasts from your saved KubIQ profile.",
  );

  const txnById = new Map((transactions ?? []).map((txn) => [String(txn.id), txn]));

  // The provider owns the request lifecycle; this page only binds it to the
  // active profile and date range at send time.
  function requestFor(text) {
    return (signal) => client.queryChat(profile.id, text, dateRange, { signal })
      .then(mapChatResponse);
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (!draft.trim()) return;
    send(draft, requestFor(draft.trim()));
  }

  const hasMessages = messages.length > 0;

  return (
    <div className="mx-auto w-full max-w-[1100px] space-y-6">
      {/* HEADER */}
      <header className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between" style={{ maxWidth: "1100px", marginInline: "auto" }}>
        <div className="flex flex-col">
          <p style={{ fontSize: "11px", textTransform: "uppercase", letterSpacing: "1.2px", color: "var(--text-secondary)" }}>
            YOUR PERSONAL FINANCIAL ASSISTANT
          </p>
          <h1 style={{ fontSize: "36px", fontWeight: 700, color: "var(--text-primary)", marginTop: "4px" }}>Kubi</h1>
        </div>
      </header>

      {/* SUGGESTED PROMPTS CARD */}
      <section
        style={{
          backgroundColor: "#16161B",
          border: "1px solid #27272F",
          borderRadius: "16px",
          padding: "24px",
        }}
      >
        <p style={{ fontSize: "13px", textTransform: "uppercase", color: "#A1A1AA", marginBottom: "16px" }}>
          TRY ASKING KUBI
        </p>
        <div className="flex flex-wrap" style={{ gap: "10px" }}>
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              disabled={busy}
              onClick={() => setDraft(example)}
              style={{
                backgroundColor: "#202027",
                border: "1px solid #32323D",
                borderRadius: "8px",
                padding: "8px 14px",
                fontSize: "13px",
                color: "#E4E4E7",
              }}
              className="transition-colors hover:border-[#532B7A] hover:text-[#b7a6f6] disabled:opacity-60"
            >
              {example}
            </button>
          ))}
        </div>
      </section>

      {/* WHITE KUBI CONTAINER */}
      <section
        style={{
          backgroundColor: "#FFFFFF",
          borderRadius: "18px",
          padding: "24px 28px",
          boxShadow: "0 8px 28px rgba(0, 0, 0, 0.12)",
          overflow: "visible",
        }}
      >
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1fr) 110px",
            columnGap: "14px",
            alignItems: "start",
            marginBottom: "20px",
          }}
        >
          <div style={{ minWidth: 0 }}>
            <h2 style={{ fontSize: "22px", fontWeight: 700, color: "#111115" }}>Hello! I'm Kubi!</h2>
            <p style={{ fontSize: "15px", color: "#27272A", marginTop: "4px" }}>
              How can I help you understand your finances today?
            </p>
          </div>
          <div
            id="kubi-mascot-container"
            style={{
              width: "110px",
              height: "85px",
              backgroundColor: "#FFFFFF",
            }}
          >
            <KubiMascot state={mascotState} reducedMotion={Boolean(reducedMotion)} />
          </div>
        </div>

        <form
          onSubmit={handleSubmit}
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1fr) 110px",
            columnGap: "14px",
            alignItems: "center",
            width: "100%",
          }}
        >
          <label className="sr-only" htmlFor="chat-question-input">
            Message Kubi
          </label>
          <input
            id="chat-question-input"
            type="text"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Message Kubi..."
            maxLength={500}
            disabled={busy}
            className="kubi-chat-input"
            style={{
              gridColumn: "1",
              minWidth: 0,
              width: "100%",
              height: "48px",
              backgroundColor: "#141418",
              color: "#FFFFFF",
              border: "none",
              borderRadius: "10px",
              padding: "0 18px",
            }}
          />
          <button
            type="submit"
            disabled={busy || !draft.trim()}
            style={{
              gridColumn: "2",
              width: "110px",
              height: "48px",
              backgroundColor: "#532B7A",
              color: "#FFFFFF",
              fontSize: "15px",
              fontWeight: "bold",
              border: "none",
              borderRadius: "10px",
            }}
            className="kubi-chat-send transition-colors hover:bg-[#643592] disabled:opacity-60 disabled:pointer-events-none"
          >
            {busyLabel}
          </button>
        </form>
      </section>

      {/* CHAT HISTORY */}
      <>
        {hasMessages &&
          [...messages]
            .reverse()
            .map((entry) => (
              <ChatEntry
                key={entry.id}
                entry={entry}
                txnById={txnById}
                reducedMotion={Boolean(reducedMotion)}
                onRevealComplete={() => finishReveal(entry.id)}
                onRetry={() => retry(entry, requestFor(entry.question))}
              />
            ))}
      </>
    </div>
  );
}

function ChatEntry({ entry, txnById, onRetry, onRevealComplete, reducedMotion }) {
  const { reply, pending, error, revealing } = entry;
  const intent = String(reply?.intent || "").toUpperCase();
  const isConversational = CONVERSATIONAL_INTENTS.has(intent);

  return (
    <motion.article
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={SPRING_SOFT}
      style={{
        backgroundColor: "var(--bg-card)",
        border: "1px solid var(--border)",
        borderRadius: "14px",
        padding: "18px 24px",
      }}
      className="transition-colors hover:border-[#4A4A5A]"
    >
      <p className="text-xs font-semibold text-muted">You</p>
      <p className="mt-1 text-sm font-semibold text-ink">{entry.question}</p>

      <div className="mt-4 border-t border-line pt-4">
        <p className="text-xs font-semibold text-brand">Kubi</p>

        {pending ? (
          <div className="mt-2">
            <ThinkingBubble />
          </div>
        ) : reply === null ? (
          <div className="mt-2 space-y-2" role="alert">
            <p className="rounded-xl border border-negative bg-negative-soft p-3 text-sm text-negative">
              {error || "Kubi couldn't answer that question."}
            </p>
            <button type="button" className="btn btn-secondary" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : (
          <>
            {!isConversational && (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {reply.intent && (
                  <span className="chip chip-positive">{reply.intent}</span>
                )}
                {reply.currency && (
                  <span className="chip chip-neutral">{reply.currency}</span>
                )}
                {reply.period && (
                  <span className="text-xs text-muted">
                    Period:{" "}
                    {reply.period.month ||
                      reply.period.from ||
                      reply.period.to ||
                      "…"}
                  </span>
                )}
              </div>
            )}

            {revealing ? (
              <KubiAnswerReveal
                text={reply.answer}
                onComplete={onRevealComplete}
                reducedMotion={reducedMotion}
              />
            ) : (
              <ChatAnswer text={reply.answer} />
            )}

            {!isConversational && reply.limitations.length > 0 && (
              <ul className="mt-3 space-y-1 rounded-lg bg-warning-soft p-3 text-xs text-warning">
                {reply.limitations.map((note, index) => (
                  <li key={index}>Note: {note}</li>
                ))}
              </ul>
            )}

            {!isConversational && reply.evidenceTransactionIds.length > 0 && (
              <div className="mt-3 border-t border-line pt-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-medium text-muted">
                    Evidence transaction IDs ({reply.evidenceTransactionIds.length}):
                    {reply.evidenceTransactionIds.slice(0, 10).join(", ")}
                    {reply.evidenceTransactionIds.length > 10 ? "…" : ""}
                  </p>
                  <Link
                    to="/transactions"
                    className="text-xs font-semibold text-brand hover:underline"
                  >
                    View in Transactions
                  </Link>
                </div>
                <ul className="mt-2 space-y-1 text-xs text-muted">
                  {reply.evidenceTransactionIds.slice(0, 4).map((id) => {
                    const txn = txnById.get(String(id));
                    return (
                      <li key={id}>
                        #{id}{txn ? ` · ${txn.date} · ${txn.merchant} · ${txn.currency} ${(txn.amountPaise / 100).toFixed(2)}` : ""}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </motion.article>
  );
}

function ThinkingBubble() {
  return (
    <div className="flex items-center gap-2 text-sm font-medium text-muted" role="status">
      <span className="flex gap-1" aria-hidden="true">
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:0ms]" />
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:150ms]" />
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:300ms]" />
      </span>
      Kubi is thinking
    </div>
  );
}
