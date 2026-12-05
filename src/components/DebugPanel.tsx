import { Bug } from "lucide-react";
import type { DebugInfo } from "../types";

type Row = { chunk_id: string; document?: string; page?: number | null; section?: string | null; preview?: string; score?: number; final?: number; semantic?: number; keyword?: number; coverage?: number };

function List({ title, rows, scoreKey = "score" }: { title: string; rows?: Row[]; scoreKey?: keyof Row }) {
  if (!rows?.length) return <p className="mt-2 text-xs text-muted">{title}: none</p>;
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs font-semibold">{title} ({rows.length})</summary>
      <ol className="mt-1 space-y-1">
        {rows.map((r, i) => (
          <li key={`${r.chunk_id}-${i}`} className="rounded-lg bg-surface px-2 py-1.5 text-xs">
            <span className="font-mono text-[11px]">{r.chunk_id}</span>{" "}
            <span className="font-semibold">{typeof r[scoreKey] === "number" ? (r[scoreKey] as number).toFixed(3) : ""}</span>
            <span className="block truncate text-muted">{r.document}{r.page ? ` · p.${r.page}` : ""}{r.section ? ` · ${r.section}` : ""}</span>
            {r.preview && <span className="block truncate text-muted">{r.preview}</span>}
            {r.semantic !== undefined && <span className="block text-muted">semantic {r.semantic} · keyword {r.keyword} · coverage {r.coverage}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

/** Developer-mode only: how the search was done. Hidden unless "Developer mode" is switched on in Settings. */
export function DebugPanel({ info }: { info: DebugInfo }) {
  const q = info.query ?? {};
  return (
    <section aria-label="Retrieval debug" className="rounded-xl border border-dashed border-line bg-sunken px-4 py-3 text-sm">
      <h3 className="flex items-center gap-2 font-semibold"><Bug className="h-4 w-4" aria-hidden /> Retrieval debug</h3>
      <dl className="mt-2 space-y-1 text-xs">
        <div><dt className="inline font-semibold">Original: </dt><dd className="inline">{q.original}</dd></div>
        <div><dt className="inline font-semibold">Processed: </dt><dd className="inline">{q.processed}</dd></div>
        <div><dt className="inline font-semibold">Intent: </dt><dd className="inline">{q.intent}</dd></div>
        <div><dt className="inline font-semibold">Keywords: </dt><dd className="inline">{(q.keywords ?? []).join(", ") || "none"}</dd></div>
        <div><dt className="inline font-semibold">Entities: </dt><dd className="inline">{(q.entities ?? []).join(", ") || "none"}</dd></div>
        <div><dt className="inline font-semibold">Expansions: </dt><dd className="inline">{(q.expansions ?? []).join(", ") || "none"}</dd></div>
        {q.notes?.length > 0 && <div><dt className="inline font-semibold">Notes: </dt><dd className="inline">{q.notes.join("; ")}</dd></div>}
      </dl>
      <List title="Semantic results" rows={info.semantic_results} />
      <List title="Keyword results" rows={info.keyword_results} />
      <List title="Reranked" rows={info.reranked} scoreKey="final" />
      <details className="mt-2">
        <summary className="cursor-pointer text-xs font-semibold">Final context sent to the AI ({info.final_context?.length ?? 0})</summary>
        {(info.final_context ?? []).map((c: any) => (
          <pre key={c.chunk_id} className="mt-1 whitespace-pre-wrap rounded-lg bg-surface p-2 text-[11px]">[{c.id}] {c.document} · {c.chunk_id}{"\n"}{c.text}</pre>
        ))}
      </details>
    </section>
  );
}
