import { Suspense, lazy, useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { Menu } from "lucide-react";
import { applyTheme, useStore } from "./store/useStore";
import { Sidebar } from "./components/Sidebar";
import { SourcePanel } from "./components/SourcePanel";
import { DocumentPreview } from "./components/DocumentPreview";
import { HelpDialog } from "./components/HelpDialog";
import { StatusBanner } from "./components/StatusBanner";
import { ConfirmDialog, LoadingState, Toasts } from "./components/ui";
import Chat from "./pages/Chat";
import Documents from "./pages/Documents";
import Settings from "./pages/Settings";

// Heavy pages (charts, graph) are loaded on demand to keep the first screen fast.
const KnowledgeAtlas = lazy(() => import("./pages/KnowledgeAtlas"));
const Analytics = lazy(() => import("./pages/Analytics"));

function Page({ children }: { children: React.ReactNode }) {
  return (
    <motion.div className="h-full overflow-y-auto" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
      <MobileBar />
      {children}
    </motion.div>
  );
}

function MobileBar() {
  const setMobileNav = useStore((s) => s.setMobileNav);
  return (
    <div className="flex items-center gap-2 px-4 pt-3 lg:hidden">
      <button className="icon-btn" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu className="h-5 w-5" /></button>
      <span className="headline text-lg">NOVA</span>
    </div>
  );
}

export default function App() {
  const location = useLocation();
  const s = useStore();
  const { theme } = s;

  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const on = () => applyTheme("system");
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [theme]);

  useEffect(() => {
    void s.loadHealth(); void s.loadSettings(); void s.loadDocuments(); void s.loadCollections(); void s.loadConversations();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep checking the server so the banner appears/clears by itself (cheap request, every 4 s).
  useEffect(() => {
    const t = setInterval(() => void s.loadHealth(), 4000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While any document is still being processed, poll until it finishes.
  const busy = s.documents.some((d) => d.status === "processing" || d.status === "uploading");
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => { void s.loadDocuments(); void s.loadCollections(); void s.loadHealth(); }, 1500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);

  // Close the mobile drawer on navigation.
  useEffect(() => { s.setMobileNav(false); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [location.pathname]);

  const onChat = location.pathname === "/";

  return (
    <MotionConfig reducedMotion="user">
    <div className="flex h-full overflow-hidden">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-[70] focus:rounded-lg focus:bg-brand focus:px-4 focus:py-2 focus:text-accent-ink">Skip to content</a>
      <Sidebar />
      <main id="main" className="flex min-w-0 flex-1 flex-col">
        <StatusBanner />
        <div className="relative min-h-0 flex-1">
        <Suspense fallback={<div className="p-8"><LoadingState label="Loading page" /></div>}>
          <AnimatePresence mode="wait" initial={false}>
            <Routes location={location} key={location.pathname}>
              <Route path="/" element={<Chat />} />
              <Route path="/welcome" element={<Navigate to="/" replace />} />
              <Route path="/documents" element={<Page><Documents /></Page>} />
              <Route path="/atlas" element={<Page><KnowledgeAtlas /></Page>} />
              <Route path="/analytics" element={<Page><Analytics /></Page>} />
              <Route path="/settings" element={<Page><Settings /></Page>} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </AnimatePresence>
        </Suspense>
        </div>
      </main>
      {onChat && <SourcePanel />}
      <DocumentPreview />
      <HelpDialog />
      <ConfirmDialog />
      <Toasts />
    </div>
    </MotionConfig>
  );
}
