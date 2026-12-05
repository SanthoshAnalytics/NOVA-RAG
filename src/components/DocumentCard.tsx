import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { Check, ExternalLink, Eye, FileText, MessageCircle, Pencil, RotateCw, Trash2, X } from "lucide-react";
import { api, ApiError } from "../services/api";
import { useStore } from "../store/useStore";
import { fileTypeLabel, formatBytes, formatDate } from "../lib/format";
import { StatusBadge } from "./ui";
import type { NovaDocument } from "../types";

const action = "inline-flex min-h-[2.5rem] items-center gap-1.5 rounded-xl border border-line bg-surface px-3.5 py-2 text-sm font-medium transition-colors hover:border-accent/50 hover:bg-sunken disabled:opacity-50";

export function DocumentCard({ doc }: { doc: NovaDocument }) {
  const { collections, loadDocuments, loadCollections, toast, askConfirm, openPreview, newConversation, setDraft, setScope } = useStore();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(doc.name);
  const input = useRef<HTMLInputElement>(null);
  const busy = doc.status === "uploading" || doc.status === "processing";
  const ready = doc.status === "indexed";

  useEffect(() => { if (editing) input.current?.select(); }, [editing]);

  const fail = (e: unknown) => toast("error", e instanceof ApiError ? e.message : "Something went wrong. Please try again.");

  const rename = async () => {
    const next = name.trim();
    if (!next || next === doc.name) { setEditing(false); setName(doc.name); return; }
    try { await api.renameDocument(doc.id, next); await loadDocuments(); toast("success", "Document renamed."); setEditing(false); }
    catch (e) { fail(e); }
  };

  const remove = () => askConfirm({
    title: "Delete this document?",
    body: `“${doc.name}” will be removed from NOVA, and NOVA will no longer answer from it. Past answers keep their text.`,
    confirmLabel: "Delete document", danger: true,
    onConfirm: async () => {
      try { await api.deleteDocument(doc.id); await Promise.all([loadDocuments(), loadCollections()]); toast("success", "Document deleted."); }
      catch (e) { fail(e); }
    },
  });

  const reprocess = async () => {
    try { await api.reprocess(doc.id); await loadDocuments(); toast("info", "NOVA is reading this document again."); } catch (e) { fail(e); }
  };

  const move = async (value: string) => {
    try { await api.moveDocument(doc.id, value || null); await Promise.all([loadDocuments(), loadCollections()]); } catch (e) { fail(e); }
  };

  const ask = () => {
    newConversation(); setScope(doc.collection_id ?? null);
    setDraft(`Can you summarize “${doc.name.replace(/\.[^.]+$/, "")}”?`);
    navigate("/");
    requestAnimationFrame(() => document.getElementById("chat-input")?.focus());
  };

  return (
    <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
      className="panel p-5 transition-shadow hover:shadow-lift">
      <div className="flex items-start gap-4">
        <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent"><FileText className="h-6 w-6" aria-hidden /></div>
        <div className="min-w-0 flex-1">
          {editing ? (
            <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); void rename(); }}>
              <input ref={input} className="field py-1.5" value={name} maxLength={120} aria-label="Document name"
                onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && (setEditing(false), setName(doc.name))} />
              <button type="submit" className="icon-btn" aria-label="Save name"><Check className="h-4 w-4" /></button>
              <button type="button" className="icon-btn" aria-label="Cancel rename" onClick={() => { setEditing(false); setName(doc.name); }}><X className="h-4 w-4" /></button>
            </form>
          ) : <p className="break-words text-base font-semibold">{doc.name}</p>}
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
            <span className="font-medium">{fileTypeLabel(doc.ext)}</span><span>{formatBytes(doc.size_bytes)}</span>
            {ready && doc.page_count ? <span>{doc.page_count} page{doc.page_count > 1 ? "s" : ""}</span> : null}
            <span>Added {formatDate(doc.created_at)}</span>
            {doc.collection_name && <span className="rounded-full bg-sunken px-2.5 py-0.5 text-xs font-medium text-ink">{doc.collection_name}</span>}
          </p>
        </div>
        <StatusBadge status={doc.status} />
      </div>

      {doc.status === "failed" && doc.error && <p className="mt-3 rounded-xl bg-rose-soft px-4 py-3 text-sm text-rose" role="alert">{doc.error}</p>}
      {busy && <div className="relative mt-3 h-2 overflow-hidden rounded-full bg-sunken" role="status" aria-label="Getting this document ready"><div className="absolute h-full w-1/3 animate-[slide_1.4s_ease-in-out_infinite] rounded-full bg-brand" /></div>}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button className="btn-primary !min-h-[2.5rem] !px-4" onClick={ask} disabled={!ready} title={ready ? "Ask questions about this document" : "Available when the document is ready"}>
          <MessageCircle className="h-4 w-4" /> Ask questions
        </button>
        <button className={action} onClick={() => openPreview(doc.id)}><Eye className="h-4 w-4" /> Preview</button>
        <a className={action} href={api.fileUrl(doc.id)} target="_blank" rel="noreferrer noopener"><ExternalLink className="h-4 w-4" /> Open<span className="sr-only"> in a new tab</span></a>
        <button className={action} onClick={() => setEditing(true)}><Pencil className="h-4 w-4" /> Rename</button>
        <button className={action} onClick={reprocess} disabled={busy} title="Read this document again"><RotateCw className="h-4 w-4" /> {doc.status === "failed" ? "Try again" : "Reprocess"}</button>
        <button className={`${action} hover:!border-rose/50 hover:!text-rose`} onClick={remove}><Trash2 className="h-4 w-4" /> Delete</button>
        <span className="ml-auto flex items-center gap-2">
          <label className="text-sm text-muted" htmlFor={`col-${doc.id}`}>Collection</label>
          <select id={`col-${doc.id}`} className="field !min-h-[2.5rem] w-auto py-1.5 text-sm" value={doc.collection_id ?? ""} onChange={(e) => void move(e.target.value)}>
            <option value="">None</option>
            {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </span>
      </div>
    </motion.li>
  );
}
