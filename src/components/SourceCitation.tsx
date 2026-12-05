import { BookOpen, ExternalLink } from "lucide-react";
import { useStore } from "../store/useStore";
import type { Source } from "../types";

/** Cosine similarity between the question and the passage (0 to 1). Shown as-is, not as a "confidence". */
export function RelevanceBar({ score }: { score: number }) {
  const pct = Math.max(0, Math.min(1, score)) * 100;
  return (
    <div className="flex items-center gap-2" title="How closely this passage matches your question (0 to 1). A higher number is a closer match; it does not prove the passage is correct.">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-sunken" aria-hidden><div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} /></div>
      <span className="text-xs text-muted">Match {score.toFixed(2)}</span>
    </div>
  );
}

/** Excerpts are stored as Markdown; show them as readable plain text (the stored text is unchanged). */
const plainExcerpt = (t: string) => t.replace(/^#{1,6}\s+/gm, "").replace(/(\*\*|__)(.+?)\1/g, "$2").replace(/\s*\n\s*/g, " ").trim();

/** Small inline chip such as [2] inside an answer. Clicking opens the excerpt in the right panel. */
export function CitationChip({ messageId, source, n }: { messageId: string; source?: Source; n: number }) {
  const inspect = useStore((s) => s.inspectSource);
  if (!source) return <span className="text-muted">[{n}]</span>;
  return (
    <button onClick={() => inspect(messageId, source.id)}
      className="mx-0.5 inline-flex h-5 min-w-[1.25rem] -translate-y-0.5 items-center justify-center rounded-md bg-accent-soft px-1 text-xs font-bold text-accent transition-colors hover:bg-accent hover:text-accent-ink"
      aria-label={`Source ${n}: ${source.document_name}${source.page ? `, page ${source.page}` : ""}`} title={`${source.document_name}${source.page ? ` · p.${source.page}` : ""}`}>
      {n}
    </button>
  );
}

/** One source excerpt card used in the right panel. */
export function SourceCard({ source, active, onSelect }: { source: Source; active: boolean; onSelect: () => void }) {
  const openPreview = useStore((s) => s.openPreview);
  return (
    <article id={`source-${source.id}`} className={`rounded-xl border p-4 transition-colors ${active ? "border-accent bg-accent-soft/50" : "border-line bg-surface"}`}>
      <button onClick={onSelect} className="flex w-full items-start gap-3 text-left" aria-expanded={active}>
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-accent-soft text-xs font-bold text-accent">{source.id}</span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{source.document_name}</span>
          <span className="mt-0.5 block text-xs text-muted">
            {source.page ? `Page ${source.page}` : "Page not available"}{source.section ? ` · ${source.section}` : ""}
          </span>
        </span>
      </button>
      <div className="mt-3"><RelevanceBar score={source.score} /></div>
      <blockquote className={`mt-3 border-l-2 border-accent/40 pl-3 text-sm leading-6 text-ink/85 ${active ? "" : "line-clamp-4"}`}>{plainExcerpt(source.excerpt)}</blockquote>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <span className={`inline-flex items-center gap-1.5 text-xs ${source.cited ? "text-mint" : "text-muted"}`}>
          <BookOpen className="h-3.5 w-3.5" aria-hidden /> {source.cited ? "Used in the answer" : "Related, not used"}
        </span>
        <span className="flex items-center gap-3">
          <button className="text-xs font-semibold text-muted hover:text-ink hover:underline" onClick={onSelect} aria-expanded={active}>{active ? "Show less" : "Show more"}</button>
          <button className="inline-flex items-center gap-1 py-1 text-xs font-semibold text-accent hover:underline" onClick={() => openPreview(source.document_id, source.page)}>
            Open document <ExternalLink className="h-3.5 w-3.5" aria-hidden />
          </button>
        </span>
      </div>
    </article>
  );
}
