import { useEffect } from "react";
import { PanelRightClose, Quote } from "lucide-react";
import { useStore } from "../store/useStore";
import { fileTypeLabel, formatBytes, formatDate } from "../lib/format";
import { SourceCard } from "./SourceCitation";
import { StatusBadge } from "./ui";
import { DebugPanel } from "./DebugPanel";

export function SourcePanel() {
  const { messages, activeMessageId, activeSourceId, inspectSource, panelOpen, setPanelOpen, documents } = useStore();
  const message = messages.find((m) => m.id === activeMessageId && m.role === "assistant");
  const sources = message?.sources ?? [];
  const cited = sources.filter((s) => s.cited);
  const other = sources.filter((s) => !s.cited);

  useEffect(() => {
    if (activeSourceId) document.getElementById(`source-${activeSourceId}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeSourceId]);

  if (!panelOpen) return null;

  const docIds = [...new Set(sources.map((s) => s.document_id))];
  const docs = docIds.map((id) => documents.find((d) => d.id === id)).filter(Boolean);
  const select = (id: number) => message && inspectSource(message.id, activeSourceId === id ? null : id);
  const renderList = (list: typeof sources) => list.map((s) => <SourceCard key={s.chunk_id} source={s} active={activeSourceId === s.id} onSelect={() => select(s.id)} />);

  return (
    <aside id="sources-panel" aria-label="Sources" className="fixed inset-y-0 right-0 z-30 flex w-[min(24rem,100vw)] flex-col border-l border-line bg-paper xl:static xl:z-auto xl:w-96 xl:shrink-0">
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <div><p className="eyebrow">Where this came from</p><h2 className="headline text-xl">Sources</h2></div>
        <button className="icon-btn" onClick={() => setPanelOpen(false)} aria-label="Hide sources"><PanelRightClose className="h-4 w-4" /></button>
      </div>

      <div className="flex-1 space-y-6 overflow-y-auto p-5">
        {message?.debug && <DebugPanel info={message.debug} />}
        {!message || sources.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center text-muted">
            <Quote className="mb-3 h-8 w-8 opacity-50" aria-hidden />
            <p className="max-w-[16rem] text-sm">{message?.streaming ? "Looking through your documents…" : message ? "This answer didn’t use any passages from your documents." : "When NOVA answers, the exact passages it used appear here. Click a number in an answer to see its source."}</p>
          </div>
        ) : (
          <>
            {message.retrieval && (
              <details className="rounded-xl bg-sunken px-4 py-3 text-sm text-muted">
                <summary className="cursor-pointer font-medium text-ink">NOVA found {message.retrieval.kept} relevant passage{message.retrieval.kept === 1 ? "" : "s"}</summary>
                <p className="mt-2 leading-6">
                  It checked {message.retrieval.candidates} possible passages and kept {message.retrieval.kept} that matched your question closely enough
                  (minimum match {message.retrieval.threshold.toFixed(2)}). A close match shows a passage is related, not that it is correct.
                </p>
              </details>
            )}
            {cited.length > 0 && <section aria-label="Cited passages"><h3 className="eyebrow mb-2">Used in the answer · {cited.length}</h3><div className="space-y-3">{renderList(cited)}</div></section>}
            {other.length > 0 && <section aria-label="Other retrieved passages"><h3 className="eyebrow mb-2">Also related · {other.length}</h3><div className="space-y-3">{renderList(other)}</div></section>}
            <section aria-label="Document metadata">
              <h3 className="eyebrow mb-2">Documents</h3>
              <ul className="space-y-2">
                {docs.map((d) => d && (
                  <li key={d.id} className="rounded-xl border border-line bg-surface px-4 py-3 text-sm">
                    <p className="truncate font-medium">{d.name}</p>
                    <p className="mt-1 text-xs text-muted">
                      {fileTypeLabel(d.ext)} · {formatBytes(d.size_bytes)}{d.page_count ? ` · ${d.page_count} pages` : ""} · added {formatDate(d.created_at)}
                    </p>
                    <div className="mt-2"><StatusBadge status={d.status} /></div>
                    {d.collection_name && <p className="mt-1 text-xs text-muted">Collection: {d.collection_name}</p>}
                  </li>
                ))}
              </ul>
            </section>
          </>
        )}
      </div>
    </aside>
  );
}
