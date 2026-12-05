import { fileType } from "../lib/format";
import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { api } from "../services/api";
import { useStore } from "../store/useStore";

export function DocumentPreview() {
  const { preview, closePreview, documents } = useStore();
  const doc = documents.find((d) => d.id === preview?.docId);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setText(null); setError(null);
    if (!preview || !doc || fileType(doc.ext) === "pdf") return;
    let cancelled = false;
    fetch(api.fileUrl(doc.id))
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error())))
      .then((t) => !cancelled && setText(t))
      .catch(() => !cancelled && setError("The file could not be loaded for preview."));
    return () => { cancelled = true; };
  }, [preview, doc]);

  useEffect(() => {
    if (!preview) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closePreview();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [preview, closePreview]);

  return (
    <AnimatePresence>
      {preview && (
        <motion.div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/50 p-3 sm:p-8" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && closePreview()}>
          <motion.div role="dialog" aria-modal="true" aria-label="Document preview" initial={{ y: 16, scale: 0.98 }} animate={{ y: 0, scale: 1 }} exit={{ y: 8 }}
            className="panel flex h-full max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden shadow-lift">
            <div className="flex items-center justify-between border-b border-line px-5 py-3">
              <div className="min-w-0">
                <p className="eyebrow">Preview{preview.page ? ` · page ${preview.page}` : ""}</p>
                <p className="truncate font-medium">{doc?.name ?? "Document"}</p>
              </div>
              <button className="icon-btn" onClick={closePreview} aria-label="Close preview"><X className="h-4 w-4" /></button>
            </div>
            <div className="min-h-0 flex-1 bg-sunken">
              {!doc ? <p className="p-6 text-sm text-muted">This document no longer exists.</p>
                : fileType(doc.ext) === "pdf" ? (
                  <iframe title={doc.name} className="h-full w-full" src={`${api.fileUrl(doc.id)}#page=${preview.page ?? 1}`} />
                ) : error ? <p className="p-6 text-sm text-rose">{error}</p>
                  : text === null ? <p className="p-6 text-sm text-muted">Loading…</p>
                    : <pre className="h-full overflow-auto whitespace-pre-wrap p-6 font-mono text-sm leading-6">{text}</pre>}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
