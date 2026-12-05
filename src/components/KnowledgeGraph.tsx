import { useMemo, useRef, useState } from "react";
import { Minus, Plus, Maximize2 } from "lucide-react";
import type { AtlasEdge, AtlasNode, Collection } from "../types";

const W = 900;
const H = 600;
const NONE = "__none__";

interface Placed extends AtlasNode { x: number; y: number; color: string }

/** Small deterministic pseudo-random generator so the layout is stable between renders. */
function rng(seed: number) { return () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296); }

export function layoutGraph(nodes: AtlasNode[], edges: AtlasEdge[], collections: Collection[]) {
  const colorOf = (id: string | null) => collections.find((c) => c.id === id)?.color ?? "#7a7f9c";
  const groups = [...new Set(nodes.map((n) => n.collection_id ?? NONE))];
  const centers = new Map<string, { x: number; y: number }>();
  groups.forEach((g, i) => {
    if (groups.length === 1) return centers.set(g, { x: W / 2, y: H / 2 });
    const a = (i / groups.length) * Math.PI * 2 - Math.PI / 2;
    centers.set(g, { x: W / 2 + Math.cos(a) * W * 0.27, y: H / 2 + Math.sin(a) * H * 0.27 });
  });

  const rand = rng(42);
  const placed: Placed[] = nodes.map((n) => {
    const c = centers.get(n.collection_id ?? NONE)!;
    return { ...n, color: colorOf(n.collection_id), x: c.x + (rand() - 0.5) * 120, y: c.y + (rand() - 0.5) * 120 };
  });
  const index = new Map(placed.map((p, i) => [p.id, i]));
  const links = edges.filter((e) => index.has(e.source) && index.has(e.target));
  const vx = new Float64Array(placed.length);
  const vy = new Float64Array(placed.length);
  const n = placed.length;
  const spacing = Math.max(60, Math.min(120, 900 / Math.sqrt(Math.max(n, 1))));

  for (let step = 0; step < 320; step++) {
    const alpha = 1 - step / 320;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      let dx = placed[i].x - placed[j].x; let dy = placed[i].y - placed[j].y;
      let d2 = dx * dx + dy * dy;
      if (d2 < 0.01) { dx = rand() - 0.5; dy = rand() - 0.5; d2 = 0.5; }
      const d = Math.sqrt(d2);
      const f = (spacing * spacing * 0.9) / d2;
      vx[i] += (dx / d) * f; vy[i] += (dy / d) * f; vx[j] -= (dx / d) * f; vy[j] -= (dy / d) * f;
    }
    for (const l of links) {
      const a = index.get(l.source)!; const b = index.get(l.target)!;
      const dx = placed[b].x - placed[a].x; const dy = placed[b].y - placed[a].y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const target = spacing * (1.6 - Math.min(1, l.weight));
      const f = (d - target) * 0.02 * Math.min(1, l.weight + 0.3);
      vx[a] += (dx / d) * f; vy[a] += (dy / d) * f; vx[b] -= (dx / d) * f; vy[b] -= (dy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      const c = centers.get(placed[i].collection_id ?? NONE)!;
      vx[i] += (c.x - placed[i].x) * 0.012; vy[i] += (c.y - placed[i].y) * 0.012;
      placed[i].x = Math.min(W - 50, Math.max(50, placed[i].x + vx[i] * 0.5 * alpha));
      placed[i].y = Math.min(H - 50, Math.max(50, placed[i].y + vy[i] * 0.5 * alpha));
      vx[i] *= 0.6; vy[i] *= 0.6;
    }
  }

  const hulls = groups.map((g) => {
    const members = placed.filter((p) => (p.collection_id ?? NONE) === g);
    const cx = members.reduce((s, m) => s + m.x, 0) / members.length;
    const cy = members.reduce((s, m) => s + m.y, 0) / members.length;
    const r = Math.max(...members.map((m) => Math.hypot(m.x - cx, m.y - cy)), 0) + 46;
    const col = collections.find((c) => c.id === g);
    return { id: g, cx, cy, r, color: col?.color ?? "#7a7f9c", label: col?.name ?? "Uncategorised" };
  });
  return { placed, links, hulls, index };
}

interface Props {
  nodes: AtlasNode[]; edges: AtlasEdge[]; collections: Collection[];
  selectedId: string | null; onSelect: (id: string | null) => void; matchIds: Set<string> | null;
}

export function KnowledgeGraph({ nodes, edges, collections, selectedId, onSelect, matchIds }: Props) {
  const { placed, links, hulls, index } = useMemo(() => layoutGraph(nodes, edges, collections), [nodes, edges, collections]);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const [hover, setHover] = useState<string | null>(null);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const many = placed.length > 25;

  const zoom = (f: number) => setView((v) => ({ ...v, k: Math.min(3, Math.max(0.5, v.k * f)) }));
  const vb = `${view.x + (W - W / view.k) / 2} ${view.y + (H - H / view.k) / 2} ${W / view.k} ${H / view.k}`;
  const focusId = hover ?? selectedId;
  const neighbours = useMemo(() => {
    const s = new Set<string>();
    if (focusId) links.forEach((l) => { if (l.source === focusId) s.add(l.target); if (l.target === focusId) s.add(l.source); });
    return s;
  }, [links, focusId]);

  return (
    <div className="panel relative overflow-hidden bg-sunken/40">
      <svg viewBox={vb} className="block h-[28rem] w-full cursor-grab touch-none select-none active:cursor-grabbing sm:h-[34rem]" role="img"
        aria-label={`Knowledge graph with ${placed.length} documents. A list version is available below.`}
        onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          const el = e.currentTarget.getBoundingClientRect();
          const sx = W / view.k / el.width;
          setView((v) => ({ ...v, x: drag.current!.vx - (e.clientX - drag.current!.x) * sx, y: drag.current!.vy - (e.clientY - drag.current!.y) * sx }));
        }}
        onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; }}
        onWheel={(e) => zoom(e.deltaY < 0 ? 1.1 : 0.9)}
        onClick={(e) => { if (e.target === e.currentTarget) onSelect(null); }}>
        {hulls.map((h) => (
          <g key={h.id} pointerEvents="none">
            <circle cx={h.cx} cy={h.cy} r={h.r} fill={h.color} fillOpacity={0.07} stroke={h.color} strokeOpacity={0.35} strokeDasharray="4 5" />
            <text x={h.cx} y={h.cy - h.r - 8} textAnchor="middle" className="fill-muted font-mono" fontSize={11} style={{ letterSpacing: "0.12em", textTransform: "uppercase" }}>{h.label}</text>
          </g>
        ))}

        {links.map((l, i) => {
          const a = placed[index.get(l.source)!]; const b = placed[index.get(l.target)!];
          const focused = focusId && (l.source === focusId || l.target === focusId);
          return (
            <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={l.kind === "co_cited" ? "stroke-mint" : "stroke-muted"}
              strokeWidth={focused ? 2.5 : 1 + l.weight * 1.2} strokeOpacity={focusId ? (focused ? 0.9 : 0.08) : 0.4} strokeDasharray={l.kind === "co_cited" ? "5 4" : undefined} pointerEvents="none" />
          );
        })}

        {placed.map((p) => {
          const dim = (matchIds && !matchIds.has(p.id)) || (focusId && p.id !== focusId && !neighbours.has(p.id));
          const selected = p.id === selectedId;
          const r = 9 + Math.min(12, Math.sqrt(p.chunk_count));
          const showLabel = !many || selected || hover === p.id || (matchIds?.has(p.id) ?? false) || p.used_in_latest_answer;
          return (
            <g key={p.id} transform={`translate(${p.x} ${p.y})`} opacity={dim ? 0.25 : 1} className="cursor-pointer transition-opacity"
              role="button" tabIndex={0} aria-label={`${p.name}, ${p.status}${p.used_in_latest_answer ? ", used in the latest answer" : ""}`} aria-pressed={selected}
              onPointerDown={(e) => e.stopPropagation()}
              onClick={(e) => { e.stopPropagation(); onSelect(selected ? null : p.id); }}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(selected ? null : p.id))}
              onMouseEnter={() => setHover(p.id)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(p.id)} onBlur={() => setHover(null)}>
              {p.used_in_latest_answer && <circle r={r + 8} fill="none" stroke="rgb(var(--accent))" strokeWidth={2} className="animate-ping origin-center [transform-box:fill-box]" opacity={0.5} />}
              {p.used_in_latest_answer && <circle r={r + 6} fill="none" stroke="rgb(var(--accent))" strokeWidth={2} />}
              <circle r={r} fill={p.color} fillOpacity={p.status === "indexed" ? 0.92 : 0.25} stroke={p.status === "indexed" ? "rgb(var(--mint))" : "rgb(var(--rose))"}
                strokeWidth={selected ? 4 : 2.5} strokeDasharray={p.status === "indexed" ? undefined : "3 3"} />
              <text y={r + 15} textAnchor="middle" fontSize={11.5} className="fill-ink font-sans" opacity={showLabel ? 1 : 0}
                style={{ paintOrder: "stroke", stroke: "rgb(var(--paper))", strokeWidth: 4 }}>
                {p.name.length > 26 ? `${p.name.slice(0, 25)}…` : p.name}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="absolute right-3 top-3 flex flex-col gap-1 rounded-xl border border-line bg-surface p-1 shadow-soft">
        <button className="icon-btn" onClick={() => zoom(1.25)} aria-label="Zoom in"><Plus className="h-4 w-4" /></button>
        <button className="icon-btn" onClick={() => zoom(0.8)} aria-label="Zoom out"><Minus className="h-4 w-4" /></button>
        <button className="icon-btn" onClick={() => setView({ x: 0, y: 0, k: 1 })} aria-label="Reset view"><Maximize2 className="h-4 w-4" /></button>
      </div>

      <ul className="absolute bottom-3 left-3 flex flex-wrap gap-x-4 gap-y-1 rounded-xl border border-line bg-surface/95 px-3 py-2 text-xs text-muted" aria-label="Legend">
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full border-2 border-mint bg-muted/60" /> Ready</li>
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full border-2 border-dashed border-rose bg-muted/20" /> Not ready</li>
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full ring-2 ring-accent" /> Used in latest answer</li>
        <li className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-muted" /> Similar content</li>
        <li className="flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dashed border-mint" /> Cited together</li>
      </ul>
    </div>
  );
}
