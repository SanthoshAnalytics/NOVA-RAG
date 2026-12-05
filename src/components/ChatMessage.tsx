import { memo, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { motion } from "framer-motion";
import { AlertCircle, Check, Copy, Library, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { useStore } from "../store/useStore";
import { CitationChip } from "./SourceCitation";
import type { ChatMessage as Msg } from "../types";

function withCitationLinks(text: string, validIds: Set<number>): string {
  // Turn [2] into a link we can render as a chip. Only numbers that match a real retrieved source.
  return text.replace(/\[(\d{1,3})\](?!\()/g, (m, n) => (validIds.has(Number(n)) ? `[${n}](#cite-${n})` : m));
}

/** Backend messages are already plain language; only guard against anything technical leaking through. */
const friendlyError = (m: string) =>
  /traceback|exception|errno|<\w+>|\bat \w+\.\w+/i.test(m) ? "Answers are temporarily unavailable. Please try again in a moment." : m;

export const ChatMessage = memo(function ChatMessage({ message, isLast }: { message: Msg; isLast: boolean }) {
  const { setFeedback, inspectSource, send, sending, toast, activeMessageId } = useStore();
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";
  const ids = useMemo(() => new Set(message.sources.map((s) => s.id)), [message.sources]);
  const markdown = useMemo(() => withCitationLinks(message.content, ids), [message.content, ids]);

  const copy = async () => {
    try { await navigator.clipboard.writeText(message.content); setCopied(true); setTimeout(() => setCopied(false), 1600); }
    catch { toast("error", "Copy is not available in this browser."); }
  };

  if (isUser) {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-brand px-5 py-3 text-base leading-7 text-accent-ink shadow-soft">{message.content}</div>
      </motion.div>
    );
  }

  const citedCount = message.sources.filter((s) => s.cited).length;
  const docCount = new Set((citedCount ? message.sources.filter((s) => s.cited) : message.sources).map((s) => s.document_id)).size;
  const waiting = message.streaming && !message.content;

  return (
    <motion.article initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} aria-label="Answer" aria-busy={!!message.streaming}>
      <div className="mb-2 flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand"><Sparkles className="h-4 w-4 text-accent-ink" aria-hidden /></span>
        <span className="text-sm font-bold">NOVA</span>
      </div>

      {waiting && (
        <div className="flex items-center gap-1.5 py-2 text-sm text-muted" role="status">
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-accent" /><span className="h-1.5 w-1.5 animate-bounce rounded-full bg-accent [animation-delay:120ms]" /><span className="h-1.5 w-1.5 animate-bounce rounded-full bg-accent [animation-delay:240ms]" />
          <span className="ml-2">{message.sources.length ? "Reading what it found…" : "Looking through your documents…"}</span>
        </div>
      )}

      {message.content && (
        <div className={`prose-nova ${message.streaming ? "caret" : ""}`}>
          <ReactMarkdown remarkPlugins={[remarkGfm]}
            components={{
              a: ({ href, children }) => {
                const m = href?.match(/^#cite-(\d+)$/);
                if (m) { const n = Number(m[1]); return <CitationChip messageId={message.id} n={n} source={message.sources.find((s) => s.id === n)} />; }
                return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
              },
            }}>
            {markdown}
          </ReactMarkdown>
        </div>
      )}

      {message.stopped && <p className="mt-2 text-xs italic text-muted">Generation stopped.</p>}
      {message.error && (
        <div role="alert" className="mt-2 flex items-start gap-2 rounded-xl bg-rose-soft px-3.5 py-2.5 text-sm text-rose">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /><span>{friendlyError(message.error)}</span>
        </div>
      )}

      {!message.streaming && message.sources.length > 0 && (
        <button onClick={() => inspectSource(message.id, null)}
          className={`mt-3 inline-flex min-h-[2.5rem] items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium transition-colors hover:border-accent ${activeMessageId === message.id ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-muted"}`}>
          <Library className="h-3.5 w-3.5" aria-hidden />
          View sources · {citedCount || message.sources.length} passage{(citedCount || message.sources.length) > 1 ? "s" : ""} from {docCount} document{docCount > 1 ? "s" : ""}
        </button>
      )}

      {!message.streaming && message.content && (
        <div className="mt-3 flex items-center gap-1">
          <button className="icon-btn" onClick={copy} aria-label="Copy answer" title="Copy answer">{copied ? <Check className="h-4 w-4 text-mint" /> : <Copy className="h-4 w-4" />}</button>
          <button className={`icon-btn ${message.feedback === "up" ? "!bg-mint-soft !text-mint" : ""}`} aria-pressed={message.feedback === "up"} aria-label="Helpful answer" title="Helpful"
            onClick={() => void setFeedback(message.id, message.feedback === "up" ? null : "up")}><ThumbsUp className="h-4 w-4" /></button>
          <button className={`icon-btn ${message.feedback === "down" ? "!bg-rose-soft !text-rose" : ""}`} aria-pressed={message.feedback === "down"} aria-label="Unhelpful answer" title="Not helpful"
            onClick={() => void setFeedback(message.id, message.feedback === "down" ? null : "down")}><ThumbsDown className="h-4 w-4" /></button>
        </div>
      )}

      {isLast && !message.streaming && message.followups.length > 0 && (
        <div className="mt-5" aria-label="Suggested follow-up questions">
          <p className="eyebrow mb-2">Ask a follow-up</p>
          <div className="flex flex-wrap gap-2">
            {message.followups.map((q) => (
              <button key={q} disabled={sending} onClick={() => void send(q)}
                className="rounded-full border border-line bg-surface px-4 py-2.5 text-left text-sm font-medium transition-colors hover:border-accent hover:bg-accent-soft disabled:opacity-50">{q}</button>
            ))}
          </div>
        </div>
      )}
    </motion.article>
  );
});
