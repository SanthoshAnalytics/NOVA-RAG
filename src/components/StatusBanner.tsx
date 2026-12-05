import { CircleAlert, Download, ServerOff } from "lucide-react";
import { useStore } from "../store/useStore";

const Code = ({ children }: { children: string }) => (
  <code className="block overflow-x-auto whitespace-pre rounded-lg bg-ink/90 px-3 py-2 text-xs text-paper">{children}</code>
);

/** Tells the person, in plain words, when NOVA can't work yet and exactly what to do about it. */
export function StatusBanner() {
  const { backendOnline, health } = useStore();

  if (backendOnline === false) {
    return (
      <div role="alert" className="border-b border-rose/30 bg-rose-soft px-4 py-3 text-sm sm:px-6">
        <p className="flex items-center gap-2 font-semibold text-rose"><ServerOff className="h-4 w-4 shrink-0" aria-hidden /> NOVA’s server isn’t running, so chat and uploads can’t work yet.</p>
        <div className="mt-2 grid gap-3 text-ink md:grid-cols-2">
          <div>
            <p className="mb-1 font-medium">Easiest: from the NOVA folder, run</p>
            <Code>{"powershell -ExecutionPolicy Bypass -File .\\start-nova.ps1"}</Code>
          </div>
          <div>
            <p className="mb-1 font-medium">Or in a second VS Code terminal</p>
            <Code>{"cd backend\n.\\.venv\\Scripts\\Activate.ps1\npython -m uvicorn app.main:app --reload --port 8000"}</Code>
          </div>
        </div>
        <p className="mt-2 text-muted">If the backend window shows red errors, copy them and ask for help. This page reconnects automatically once the server is up.</p>
      </div>
    );
  }

  if (backendOnline && health && !health.embedding_ready) {
    return health.embedding_error ? (
      <div role="alert" className="flex items-start gap-2 border-b border-amber/40 bg-coral-soft px-4 py-3 text-sm sm:px-6">
        <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-coral" aria-hidden />
        <p><strong className="font-semibold">NOVA’s search model couldn’t load.</strong> {health.embedding_error} After fixing it, restart the backend.</p>
      </div>
    ) : (
      <div role="status" className="flex items-start gap-2 border-b border-cyan/30 bg-cyan-soft px-4 py-3 text-sm sm:px-6">
        <Download className="mt-0.5 h-4 w-4 shrink-0 text-cyan" aria-hidden />
        <p><strong className="font-semibold">NOVA is getting ready.</strong> The first time, it downloads a small search model (about 90 MB), which can take a few minutes. Uploads and questions will work as soon as it finishes.</p>
      </div>
    );
  }
  return null;
}
