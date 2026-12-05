import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  BarChart3, Check, Compass, HelpCircle, Layers, Library, MessageSquare, MessageSquarePlus, PanelLeftClose,
  PanelLeftOpen, Pencil, Plus, Search, Settings, Trash2, X,
} from "lucide-react";
import { api, ApiError } from "../services/api";
import { useStore } from "../store/useStore";
import { COLLECTION_COLORS } from "../lib/format";
import { Logo } from "./ui";
import type { Conversation } from "../types";

const touchShow = "[@media(hover:none)]:inline-flex";

function ConversationRow({ c, onOpen }: { c: Conversation; onOpen: () => void }) {
  const { conversationId, renameConversation, newConversation, askConfirm, loadConversations, toast } = useStore();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(c.title);
  const input = useRef<HTMLInputElement>(null);
  const active = conversationId === c.id;

  useEffect(() => { if (editing) input.current?.select(); }, [editing]);
  useEffect(() => { setTitle(c.title); }, [c.title]);

  const save = async () => {
    const next = title.trim();
    setEditing(false);
    if (next && next !== c.title) await renameConversation(c.id, next); else setTitle(c.title);
  };

  const remove = () => askConfirm({
    title: "Delete this conversation?", confirmLabel: "Delete", danger: true,
    body: `“${c.title}” and its messages will be permanently removed. Your documents are not affected.`,
    onConfirm: async () => {
      try { await api.deleteConversation(c.id); if (active) newConversation(); await loadConversations(); }
      catch (err) { toast("error", err instanceof ApiError ? err.message : "Could not delete the conversation."); }
    },
  });

  if (editing) {
    return (
      <li>
        <form className="flex items-center gap-1" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <input ref={input} className="field !min-h-[2.5rem] py-1.5" value={title} maxLength={120} aria-label="Conversation name"
            onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Escape" && (setEditing(false), setTitle(c.title))} />
          <button type="submit" className="icon-btn !h-9 !w-9" aria-label="Save name"><Check className="h-4 w-4" /></button>
        </form>
      </li>
    );
  }

  const actions = `icon-btn absolute top-1/2 hidden !h-8 !w-8 -translate-y-1/2 bg-sunken group-hover:inline-flex group-focus-within:inline-flex ${active ? "!inline-flex" : ""} ${touchShow}`;
  return (
    <li className="group relative">
      <button onClick={onOpen} aria-current={active ? "true" : undefined}
        className={`flex min-h-[2.5rem] w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm transition-colors hover:bg-sunken ${active ? "bg-accent-soft font-semibold text-accent" : "text-ink/85"}`}>
        <MessageSquare className="h-4 w-4 shrink-0 opacity-70" aria-hidden /><span className="truncate pr-14">{c.title}</span>
      </button>
      <button className={`${actions} right-9`} aria-label={`Rename conversation ${c.title}`} title="Rename" onClick={() => setEditing(true)}><Pencil className="h-3.5 w-3.5" /></button>
      <button className={`${actions} right-1 hover:!text-rose`} aria-label={`Delete conversation ${c.title}`} title="Delete" onClick={remove}><Trash2 className="h-3.5 w-3.5" /></button>
    </li>
  );
}

export function Sidebar() {
  const s = useStore();
  const navigate = useNavigate();
  const collapsed = s.sidebarCollapsed;
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState("");
  const [search, setSearch] = useState("");

  const go = () => s.setMobileNav(false);
  const newChat = () => { s.newConversation(); navigate("/"); go(); };

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q ? s.conversations.filter((c) => c.title.toLowerCase().includes(q)) : s.conversations;
  }, [s.conversations, search]);

  const createCollection = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    try {
      await api.createCollection(name, COLLECTION_COLORS[s.collections.length % COLLECTION_COLORS.length]);
      setNewName(""); setAdding(false); await s.loadCollections(); s.toast("success", `Collection “${name}” created.`);
    } catch (err) { s.toast("error", err instanceof ApiError ? err.message : "Could not create the collection."); }
  };

  const removeCollection = (id: string, name: string) => s.askConfirm({
    title: "Delete this collection?", confirmLabel: "Delete collection", danger: true,
    body: `“${name}” will be removed. Its documents stay in My Documents and simply have no collection.`,
    onConfirm: async () => {
      try {
        await api.deleteCollection(id);
        if (s.scopeCollectionId === id) s.setScope(null);
        await Promise.all([s.loadCollections(), s.loadDocuments()]);
      } catch (err) { s.toast("error", err instanceof ApiError ? err.message : "Could not delete the collection."); }
    },
  });

  const link = ({ isActive }: { isActive: boolean }) =>
    `flex min-h-[2.75rem] items-center gap-3 rounded-xl px-3 py-2 text-sm transition-colors ${isActive ? "bg-brand font-semibold text-accent-ink shadow-soft" : "text-ink/85 hover:bg-sunken"} ${collapsed ? "lg:justify-center" : ""}`;
  const hideWhenCollapsed = collapsed ? "lg:hidden" : "";

  return (
    <>
      {s.mobileNavOpen && <div className="fixed inset-0 z-30 bg-ink/40 lg:hidden" onClick={() => s.setMobileNav(false)} aria-hidden />}
      <aside
        aria-label="Main navigation"
        className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-line bg-surface transition-all duration-200 lg:static ${
          s.mobileNavOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"} ${collapsed ? "w-72 lg:w-[4.75rem]" : "w-72"}`}
      >
        <div className={`flex items-center gap-3 px-4 py-4 ${collapsed ? "lg:justify-center" : "justify-between"}`}>
          <NavLink to="/" onClick={go} className="flex items-center gap-3" aria-label="NOVA home">
            <Logo size={36} />
            <span className={hideWhenCollapsed}>
              <span className="headline block text-xl leading-none">NOVA</span>
              <span className="block text-xs font-medium text-muted">Knowledge Studio</span>
            </span>
          </NavLink>
          <button className="icon-btn lg:hidden" aria-label="Close menu" onClick={() => s.setMobileNav(false)}><X className="h-5 w-5" /></button>
        </div>

        <div className="px-3">
          <button onClick={newChat} className={`btn-primary w-full ${collapsed ? "lg:px-0" : ""}`} aria-label="New chat" title="New chat">
            <MessageSquarePlus className="h-5 w-5" /><span className={hideWhenCollapsed}>New chat</span>
          </button>
        </div>

        <nav className="mt-4 flex-1 space-y-5 overflow-y-auto px-3 pb-3" aria-label="Sections">
          <div className="space-y-1">
            <NavLink to="/documents" className={link} onClick={go} title="My Documents"><Library className="h-5 w-5 shrink-0" /><span className={hideWhenCollapsed}>My Documents</span></NavLink>
          </div>

          <section aria-labelledby="nav-collections" className={hideWhenCollapsed}>
            <div className="mb-1.5 flex items-center justify-between px-3">
              <h2 id="nav-collections" className="eyebrow">Collections</h2>
              <button className="icon-btn !h-8 !w-8" aria-label="Create a collection" title="Create a collection" onClick={() => setAdding((v) => !v)}><Plus className="h-4 w-4" /></button>
            </div>
            {adding && (
              <form onSubmit={createCollection} className="mb-2 px-1">
                <input autoFocus className="field" placeholder="Name your collection" value={newName} maxLength={60}
                  aria-label="New collection name" onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setAdding(false)} />
              </form>
            )}
            <ul className="space-y-0.5">
              <li>
                <button onClick={() => { s.setScope(null); navigate("/"); go(); }} aria-pressed={s.scopeCollectionId === null}
                  className={`flex min-h-[2.5rem] w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm hover:bg-sunken ${s.scopeCollectionId === null ? "bg-sunken font-semibold" : "text-ink/85"}`}>
                  <Layers className="h-4 w-4 text-muted" aria-hidden /> All documents
                </button>
              </li>
              {s.collections.map((c) => (
                <li key={c.id} className="group relative">
                  <button onClick={() => { s.setScope(c.id); navigate("/"); go(); }} aria-pressed={s.scopeCollectionId === c.id}
                    className={`flex min-h-[2.5rem] w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm hover:bg-sunken ${s.scopeCollectionId === c.id ? "bg-sunken font-semibold" : "text-ink/85"}`}>
                    <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: c.color }} aria-hidden />
                    <span className="flex-1 truncate">{c.name}</span>
                    <span className="text-xs text-muted group-hover:hidden group-focus-within:hidden">{c.document_count}</span>
                  </button>
                  <button className={`icon-btn absolute right-1 top-1/2 hidden !h-8 !w-8 -translate-y-1/2 group-hover:inline-flex group-focus-within:inline-flex ${touchShow}`}
                    aria-label={`Delete collection ${c.name}`} title="Delete collection" onClick={() => removeCollection(c.id, c.name)}><Trash2 className="h-3.5 w-3.5" /></button>
                </li>
              ))}
            </ul>
            {s.collections.length === 0 && !adding && <p className="px-3 pt-1 text-sm text-muted">Collections group related documents, like “Work” or “School”.</p>}
          </section>

          <section aria-labelledby="nav-history" className={hideWhenCollapsed}>
            <h2 id="nav-history" className="eyebrow mb-2 px-3">Recent chats</h2>
            {s.conversations.length > 3 && (
              <div className="relative mb-2" role="search">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden />
                <input className="field pl-9" type="search" placeholder="Search chats" aria-label="Search chats" value={search} onChange={(e) => setSearch(e.target.value)} />
              </div>
            )}
            {s.conversations.length === 0 ? <p className="px-3 text-sm text-muted">Your chats will appear here.</p>
              : shown.length === 0 ? <p className="px-3 text-sm text-muted">No chats match “{search}”.</p> : (
                <ul className="space-y-0.5">
                  {shown.map((c) => <ConversationRow key={c.id} c={c} onOpen={() => { void s.openConversation(c.id); navigate("/"); go(); }} />)}
                </ul>
              )}
          </section>

          <div className="space-y-1">
            <p className={`eyebrow px-3 pb-1 ${hideWhenCollapsed}`}>Explore</p>
            <NavLink to="/atlas" className={link} onClick={go} title="Document map"><Compass className="h-5 w-5 shrink-0" /><span className={hideWhenCollapsed}>Document map</span></NavLink>
            <NavLink to="/analytics" className={link} onClick={go} title="Activity"><BarChart3 className="h-5 w-5 shrink-0" /><span className={hideWhenCollapsed}>Activity</span></NavLink>
          </div>
        </nav>

        <div className="space-y-1 border-t border-line p-3">
          <NavLink to="/settings" className={link} onClick={go} title="Settings"><Settings className="h-5 w-5 shrink-0" /><span className={hideWhenCollapsed}>Settings</span></NavLink>
          <button className={`flex min-h-[2.75rem] w-full items-center gap-3 rounded-xl px-3 py-2 text-sm text-ink/85 hover:bg-sunken ${collapsed ? "lg:justify-center" : ""}`}
            onClick={() => { s.setHelpOpen(true); go(); }} title="Help and feedback">
            <HelpCircle className="h-5 w-5 shrink-0" /><span className={hideWhenCollapsed}>Help &amp; feedback</span>
          </button>
          <button className={`hidden min-h-[2.75rem] w-full items-center gap-3 rounded-xl px-3 py-2 text-sm text-muted hover:bg-sunken lg:flex ${collapsed ? "justify-center" : ""}`} onClick={s.toggleSidebar}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed}>
            {collapsed ? <PanelLeftOpen className="h-5 w-5" /> : <><PanelLeftClose className="h-5 w-5" /> Collapse menu</>}
          </button>
        </div>
      </aside>
    </>
  );
}
