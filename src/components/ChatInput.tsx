import { useEffect, useRef } from "react";
import { ArrowUp, Eraser, Layers, Loader2, Square } from "lucide-react";
import { useStore } from "../store/useStore";

const MAX = 2000;

export function ChatInput({ autoFocus = false }: { autoFocus?: boolean }) {
  const { send, stop, sending, messages, clearConversation, collections, scopeCollectionId, setScope, askConfirm, conversationId, draft, setDraft } = useStore();
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft]);
  useEffect(() => { if (autoFocus) ref.current?.focus(); }, [autoFocus, conversationId]);
  useEffect(() => { if (!sending) ref.current?.focus(); }, [sending]);

  const submit = () => {
    if (!draft.trim() || sending) return;
    const q = draft; setDraft(""); void send(q);
  };

  const clear = () => askConfirm({
    title: "Clear this conversation?", confirmLabel: "Clear conversation", danger: true,
    body: "All messages in this conversation will be permanently deleted.", onConfirm: () => clearConversation(),
  });

  return (
    <div className="panel p-3 shadow-lift focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
      <label htmlFor="chat-input" className="sr-only">Ask a question about your documents</label>
      <textarea id="chat-input" ref={ref} rows={2} value={draft} maxLength={MAX} placeholder="Ask NOVA anything about your documents..."
        disabled={sending} aria-busy={sending}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }}
        className="block max-h-52 w-full resize-none bg-transparent px-2 py-1.5 text-base leading-7 placeholder:text-muted/80 focus:outline-none disabled:opacity-70" />
      <div className="mt-2 flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1">
          <Layers className="ml-1 h-4 w-4 shrink-0 text-muted" aria-hidden />
          <label htmlFor="scope" className="sr-only">Which documents to search</label>
          <select id="scope" value={scopeCollectionId ?? ""} onChange={(e) => setScope(e.target.value || null)}
            className="max-w-[9rem] truncate rounded-lg bg-transparent px-1.5 py-2 text-sm text-muted hover:bg-sunken focus:outline-none sm:max-w-[14rem]">
            <option value="">All documents</option>
            {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          {messages.length > 0 && (
            <button className="icon-btn" onClick={clear} aria-label="Clear conversation" title="Clear conversation"><Eraser className="h-4 w-4" /></button>
          )}
        </div>
        <div className="flex items-center gap-3">
          <span className="hidden text-xs text-muted sm:inline" aria-live="polite">
            {sending ? <span className="inline-flex items-center gap-1.5"><Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> NOVA is working…</span> : "Enter to send · Shift+Enter for a new line"}
          </span>
          {sending ? (
            <button onClick={stop} className="btn-ghost !h-11 !w-11 !rounded-full !p-0" aria-label="Stop" title="Stop"><Square className="h-4 w-4 fill-current" /></button>
          ) : (
            <button onClick={submit} disabled={!draft.trim()} className="btn-primary !h-11 !w-11 !rounded-full !p-0" aria-label="Send" title="Send"><ArrowUp className="h-5 w-5" /></button>
          )}
        </div>
      </div>
    </div>
  );
}
