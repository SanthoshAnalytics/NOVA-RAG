"""Retrieval pipeline.

    question -> query understanding (keywords, entities, intent, careful expansion)
             -> semantic search (embeddings)  +  keyword search (BM25)
             -> Reciprocal Rank Fusion -> rerank -> relevance gate
             -> de-duplicate -> choose passages within a character (token) budget

Why both searches: embeddings catch paraphrases ("how many days can I miss" ~ "absence policy") but can miss
names, codes and numbers; BM25 is the opposite. The reranker is a transparent weighted score (semantic similarity,
keyword score, query-term coverage, phrase match, entity match) rather than a downloaded cross-encoder model, so it
runs offline on a laptop and every ranking decision can be inspected in the debug panel.
"""
from __future__ import annotations

import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

from app.services.embeddings import get_embedder
from app.services.query_understanding import STOPWORDS, QueryPlan, understand
from app.services.runtime_settings import get_runtime_config
from app.services.vector_store import Hit, get_vector_store

RRF_K = 60
CANDIDATE_FACTOR = 4          # fetch this many times top_k from each search before fusing
MIN_CANDIDATES = 20
CONTEXT_CHAR_BUDGET = 7000    # total excerpt characters sent to the LLM
KEYWORD_RESCUE_COVERAGE = 0.6  # a passage can pass on keywords alone if it contains this share of query terms
ANCHORED_FACTOR = 0.6          # entity-anchored passages need this share of the similarity threshold
EXPANSION_WEIGHT = 0.35        # expansion words count for this much of a real keyword
CUTOFF = {"fact": 0.5, "list": 0.3}  # keep passages scoring at least this share of the best one

_WORD = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
_SUFFIXES = ("izations", "ization", "ational", "ations", "ation", "ically", "ities", "ments", "ement", "ments",
             "ings", "ing", "ics", "ical", "ity", "ment", "ive", "ize", "ised", "ized", "edly", "ed", "es", "ly", "al", "s")


_IZ = re.compile(r"(ization|isation|izing|ising|ized|ised|izes|ises|ize|ise)$")


def _stem(w: str) -> str:
    m = _IZ.search(w)
    if m and m.start() >= 4:  # specialization / specializing / specialise -> "specializ"
        return w[: m.start()] + "iz"
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def tokenize(text: str, *, keep_stopwords: bool = False) -> list[str]:
    """Lower-case word stems. Hyphenated words are split ("data-analysis" -> data, analysis) unless they look
    like a code (contain a digit, e.g. ZX-4471), which stays whole."""
    out: list[str] = []
    text = re.sub(r"(?<=\w)['’]s\b", "", text.lower())
    for w in _WORD.findall(text):
        parts = [w] if any(c.isdigit() for c in w) else re.split(r"[-.]", w)
        for p in parts:
            if p and (keep_stopwords or p not in STOPWORDS):
                out.append(_stem(p))
    return out


# --------------------------------------------------------------------------- BM25
class _BM25:
    def __init__(self, chunks: list[Hit]) -> None:
        self.chunks = chunks
        self.tf: list[Counter[str]] = []
        self.len: list[int] = []
        df: Counter[str] = Counter()
        for c in chunks:
            # name and section are searchable too: "refund policy" should find the section titled that
            toks = tokenize(f"{c.document_name} {c.section or ''} {c.text}")
            tf = Counter(toks)
            self.tf.append(tf)
            self.len.append(len(toks))
            df.update(tf.keys())
        n = max(len(chunks), 1)
        self.avg = (sum(self.len) / n) or 1.0
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, weights: dict[str, float], k1: float = 1.4, b: float = 0.75) -> list[float]:
        scores = [0.0] * len(self.chunks)
        for term, weight in weights.items():
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(term)
                if f:
                    scores[i] += weight * idf * f * (k1 + 1) / (f + k1 * (1 - b + b * self.len[i] / self.avg))
        return scores


_index_lock = threading.Lock()
_index_cache: dict[str, object] = {"key": None, "bm25": None}


def _get_index() -> _BM25:
    store = get_vector_store()
    key = (id(store), store.version)
    with _index_lock:
        if _index_cache["key"] != key:
            _index_cache["bm25"] = _BM25(store.all_chunks())
            _index_cache["key"] = key
        return _index_cache["bm25"]  # type: ignore[return-value]


# ------------------------------------------------------------------- orchestration
@dataclass
class RetrievalResult:
    hits: list[Hit]  # relevant passages, best first (score = semantic cosine similarity)
    candidates: int  # distinct passages considered before the relevance gate
    query_used: str
    threshold: float
    top_k: int
    plan: QueryPlan | None = None
    debug: dict = field(default_factory=dict)


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _brief(h: Hit, **extra) -> dict:
    return {"chunk_id": h.chunk_id, "document": h.document_name, "page": h.page, "section": h.section,
            "preview": h.text[:140].replace("\n", " "), **extra}


def retrieve(question: str, previous_questions: list[str], collection_id: str | None = None) -> RetrievalResult:
    cfg = get_runtime_config()
    plan = understand(question, previous_questions)
    query = plan.processed
    empty = RetrievalResult(hits=[], candidates=0, query_used=query, threshold=cfg.similarity_threshold,
                            top_k=cfg.top_k, plan=plan)
    store = get_vector_store()
    if store.count() == 0:  # empty knowledge base: skip loading the embedding model entirely
        return empty

    n_fetch = max(cfg.top_k * CANDIDATE_FACTOR, MIN_CANDIDATES)

    # 1) semantic candidates
    q_vec = get_embedder().embed_query(query)
    vec_hits = store.query(q_vec, n_fetch, collection_id)
    cosine = {h.chunk_id: h.score for h in vec_hits}
    by_id = {h.chunk_id: h for h in vec_hits}

    # 2) keyword candidates: the user's own words at full weight, expansions at reduced weight
    weights: dict[str, float] = {}
    for w in plan.keywords:
        for t in tokenize(w):
            weights[t] = 1.0
    for w in plan.expansions:
        for t in tokenize(w):
            weights.setdefault(t, EXPANSION_WEIGHT)
    q_terms = [t for t, wt in weights.items() if wt == 1.0]          # coverage uses real keywords only
    entity_terms = {t for e in plan.entities for t in tokenize(e)}
    bm25 = _get_index()
    known = [t for t in q_terms if t in bm25.idf]
    raw = bm25.score(weights)
    allowed = [i for i, c in enumerate(bm25.chunks) if not collection_id or c.collection_id == collection_id]
    kw_order = sorted((i for i in allowed if raw[i] > 0), key=lambda i: raw[i], reverse=True)[:n_fetch]
    kw_rank: dict[str, int] = {}
    for rank, i in enumerate(kw_order, start=1):
        cid = bm25.chunks[i].chunk_id
        kw_rank[cid] = rank
        by_id.setdefault(cid, bm25.chunks[i])
    max_bm = max((raw[i] for i in kw_order), default=0.0) or 1.0
    bm_by_id = {bm25.chunks[i].chunk_id: raw[i] / max_bm for i in kw_order}
    tf_by_id = {bm25.chunks[i].chunk_id: bm25.tf[i] for i in kw_order}

    # semantic score for passages only the keyword search found (one batch)
    missing = [h for cid, h in by_id.items() if cid not in cosine]
    if missing:
        vecs = get_embedder().embed_documents(
            [h.document_name + (f" - {h.section}" if h.section else "") + f"\n{h.text}" for h in missing])
        for h, v in zip(missing, vecs):
            cosine[h.chunk_id] = float(sum(a * b for a, b in zip(q_vec, v)))

    # 3) reciprocal rank fusion
    vec_rank = {h.chunk_id: r for r, h in enumerate(vec_hits, start=1)}
    fused = {cid: (1 / (RRF_K + vec_rank[cid]) if cid in vec_rank else 0.0)
             + (1 / (RRF_K + kw_rank[cid]) if cid in kw_rank else 0.0) for cid in by_id}

    # 4) rerank with transparent signals, then gate on relevance
    bigrams = {(a, b) for a, b in zip(q_terms, q_terms[1:])}
    scored: list[tuple[float, Hit, dict]] = []
    for cid, hit in by_id.items():
        cos = cosine[cid]
        tf = tf_by_id.get(cid) or Counter(tokenize(f"{hit.document_name} {hit.section or ''} {hit.text}"))
        # coverage counts only question words that exist somewhere in the library: a word nobody wrote
        # (e.g. "educational") cannot discriminate between passages, so it counts less; but at least half of the
        # question's words must still be matched, so one common word ("machine") cannot carry a long question
        coverage = (sum(1 for t in known if t in tf) / max(len(known), math.ceil(len(q_terms) / 2))) if known else 0.0
        content_known = [t for t in known if t not in entity_terms]
        content_q = [t for t in q_terms if t not in entity_terms]
        content_match = any(t in tf for t in content_q) or not content_q  # name-only matches are not evidence
        bm = bm_by_id.get(cid, 0.0)
        toks = tokenize(hit.text)
        pairs = set(zip(toks, toks[1:]))
        phrase = (len(bigrams & pairs) / len(bigrams)) if bigrams else 0.0
        entity = 1.0 if entity_terms and all(t in tf for t in entity_terms) else (
            0.5 if entity_terms and any(t in tf for t in entity_terms) else 0.0)
        # A passage that names the entity the question is about (e.g. "NOVA") gets a slightly lower semantic bar:
        # questions like "which technologies are used in NOVA?" share no words with "React frontend, FastAPI backend".
        anchored = bool(entity_terms) and all(t in tf for t in entity_terms) and bm > 0
        semantic_ok = cos >= cfg.similarity_threshold or (anchored and cos >= ANCHORED_FACTOR * cfg.similarity_threshold)
        # a question word that is also the passage's section title ("projects" -> section "Projects") is strong evidence
        title_hit = bool(hit.section) and any(t in set(tokenize(hit.section)) for t in q_terms)
        keyword_ok = bm > 0 and content_match and (coverage >= KEYWORD_RESCUE_COVERAGE or title_hit)
        parts = {"semantic": round(cos, 4), "keyword": round(bm, 4), "coverage": round(coverage, 3),
                 "phrase": round(phrase, 3), "entity": entity}
        if not (semantic_ok or keyword_ok):
            continue
        final = (0.35 * min(max(cos, 0.0) / 0.6, 1.0) + 0.30 * bm + 0.15 * coverage + 0.10 * phrase
                 + 0.05 * entity + 0.05 * fused[cid] * RRF_K / 2)
        parts["final"] = round(final, 4)
        scored.append((final, hit, parts))
    candidates = len(by_id)

    debug = {
        "query": {"original": plan.original, "processed": plan.processed, "keywords": plan.keywords,
                  "entities": plan.entities, "expansions": plan.expansions, "intent": plan.intent, "notes": plan.notes},
        "semantic_results": [_brief(h, score=h.score) for h in vec_hits[:10]],
        "keyword_results": [_brief(bm25.chunks[i], score=round(raw[i], 3)) for i in kw_order[:10]],
        "reranked": [], "selected": [],
    }
    if not scored:
        return RetrievalResult(hits=[], candidates=candidates, query_used=query, threshold=cfg.similarity_threshold,
                               top_k=cfg.top_k, plan=plan, debug=debug)
    scored.sort(key=lambda t: t[0], reverse=True)
    best = scored[0][0]
    debug["reranked"] = [_brief(h, **p) for _, h, p in scored[:12]]

    # 5) pick relevant, non-duplicate passages within the context budget
    chosen: list[Hit] = []
    seen: list[set[str]] = []
    used = 0
    for final, hit, parts in scored:
        if final < best * CUTOFF[plan.intent]:
            break
        words = set(tokenize(hit.text))
        if any(_jaccard(words, s) > 0.85 for s in seen):
            continue
        if chosen and used + len(hit.text) > CONTEXT_CHAR_BUDGET:
            continue
        chosen.append(Hit(**{**hit.__dict__, "score": round(cosine.get(hit.chunk_id, hit.score), 4)}))
        seen.append(words)
        used += len(hit.text)
        if len(chosen) >= cfg.top_k:
            break
    debug["selected"] = [h.chunk_id for h in chosen]
    return RetrievalResult(hits=chosen, candidates=candidates, query_used=query, threshold=cfg.similarity_threshold,
                           top_k=cfg.top_k, plan=plan, debug=debug)
