import { useEffect, useRef } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FileUp, MessageCircle, Quote, ThumbsUp, X } from "lucide-react";
import { useStore } from "../store/useStore";

const TIPS = [
  { icon: FileUp, title: "1. Add a document", body: "Open My Documents and drop in a PDF, text or Markdown file. Wait until it says Ready." },
  { icon: MessageCircle, title: "2. Ask in your own words", body: "Type a question like you would to a person. You can keep asking follow-ups in the same chat." },
  { icon: Quote, title: "3. Check where it came from", body: "Numbers like [1] in an answer open the exact passage, with the document name and page." },
  { icon: ThumbsUp, title: "4. Tell us if it helped", body: "Use the thumbs up or down under an answer. Your choice is saved with that answer." },
];

export function HelpDialog() {
  const { helpOpen, setHelpOpen } = useStore();
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!helpOpen) return;
    close.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setHelpOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [helpOpen, setHelpOpen]);

  return (
    <AnimatePresence>
      {helpOpen && (
        <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && setHelpOpen(false)}>
          <motion.div role="dialog" aria-modal="true" aria-labelledby="help-title" initial={{ scale: 0.96, y: 8 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.97 }}
            className="panel max-h-[90vh] w-full max-w-lg overflow-y-auto p-6 shadow-lift">
            <div className="flex items-start justify-between gap-3">
              <div><h2 id="help-title" className="headline text-2xl">Help &amp; feedback</h2><p className="mt-1 text-sm text-muted">NOVA answers from your own documents. Here’s how to get the most from it.</p></div>
              <button ref={close} className="icon-btn" aria-label="Close help" onClick={() => setHelpOpen(false)}><X className="h-5 w-5" /></button>
            </div>
            <ul className="mt-5 space-y-4">
              {TIPS.map(({ icon: Icon, title, body }) => (
                <li key={title} className="flex gap-3">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent"><Icon className="h-5 w-5" aria-hidden /></span>
                  <div><p className="font-semibold">{title}</p><p className="text-sm text-muted">{body}</p></div>
                </li>
              ))}
            </ul>
            <div className="mt-6 rounded-xl bg-sunken p-4 text-sm">
              <p className="font-semibold">Good to know</p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-muted">
                <li>If the answer isn’t in your documents, NOVA says so instead of guessing.</li>
                <li>Press <kbd className="rounded border border-line bg-surface px-1.5">Enter</kbd> to send and <kbd className="rounded border border-line bg-surface px-1.5">Shift</kbd>+<kbd className="rounded border border-line bg-surface px-1.5">Enter</kbd> for a new line.</li>
                <li>Everything stays on this computer.</li>
              </ul>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
