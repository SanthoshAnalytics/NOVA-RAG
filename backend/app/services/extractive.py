"""Answer without a language model: pick the sentences / list items that actually answer the question.

Retrieval already chose the relevant passages; this step goes one level finer so the user sees the few lines that
match the question instead of whole chunks. Every line keeps the [n] number of the passage it came from.
"""
from __future__ import annotations

import re

from app.services.query_understanding import understand
from app.services.retriever import tokenize

MAX_UNITS = 8
MAX_LIST_ITEMS = 12
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")


def _units(text: str) -> list[dict]:
    """Split a passage into sentences / bullets. 'Heading:' lines remember the bullets that follow them."""
    body = re.sub(r"^#{1,6}\s+.*\n?", "", text.strip(), count=1)
    lines = [ln.rstrip() for ln in body.splitlines() if ln.strip()]
    units: list[dict] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        m = _BULLET.match(line)
        if m:
            units.append({"text": m.group(1).strip(), "kind": "bullet", "children": []})
        elif re.match(r"(?i)^question\s*:", line) and i + 1 < len(lines) and re.match(r"(?i)^answer\s*:", lines[i + 1].strip()):
            q = re.sub(r"(?i)^question\s*:\s*", "", line)
            a = re.sub(r"(?i)^answer\s*:\s*", "", lines[i + 1].strip())
            units.append({"text": a, "match_text": f"{q} {a}", "kind": "qa", "children": []})
            i += 1
        elif line.endswith(":") and i + 1 < len(lines) and _BULLET.match(lines[i + 1]):
            kids = []
            while i + 1 < len(lines) and _BULLET.match(lines[i + 1]):
                kids.append(_BULLET.match(lines[i + 1]).group(1).strip())  # type: ignore[union-attr]
                i += 1
            units.append({"text": line.rstrip(":"), "kind": "heading", "children": kids})
        else:
            for sent in _SENTENCE_SPLIT.split(line):
                if sent.strip():
                    units.append({"text": sent.strip(), "kind": "sentence", "children": []})
        i += 1
    return units


def build_extractive_answer(passages: list[str], question: str) -> str:
    plan = understand(question)
    q_terms = {t for k in plan.keywords for t in tokenize(k)}
    entity_terms = {t for e in plan.entities for t in tokenize(e)}
    scored: list[tuple[float, int, int, dict]] = []
    for pi, passage in enumerate(passages, start=1):
        for ui, unit in enumerate(_units(passage)):
            toks = set(tokenize(unit.get("match_text", unit["text"])))
            list_title_hit = False
            if unit["kind"] == "heading" and unit["children"]:
                # "Projects:" + bullets: the heading says what the list is; the question's other words choose items
                head = set(tokenize(unit["text"]))
                residual = q_terms - head
                if head & q_terms and residual:
                    hit_kids = [k for k in unit["children"] if residual & set(tokenize(k))]
                    best_cov = max((len(residual & set(tokenize(k))) / len(residual) for k in hit_kids), default=0)
                    # narrow a list only when the question clearly singles out items (several hits, or one strong hit)
                    if len(hit_kids) >= 2 or best_cov >= 0.75:
                        unit = {**unit, "children": hit_kids}
                        for k in hit_kids:
                            toks |= set(tokenize(k))
                if head & q_terms:  # the list's title is what the question asks about ("projects")
                    list_title_hit = True
            if not toks or not q_terms:
                continue
            content_terms = q_terms - entity_terms
            if content_terms and not (content_terms & toks):
                continue  # matching only the person/product name says nothing about the question asked
            score = len(q_terms & toks) / len(q_terms)
            if list_title_hit:
                score = max(score, 0.5)
            if entity_terms and entity_terms & toks:
                score += 0.2
            if score > 0:
                scored.append((score, pi, ui, unit))
    keep0 = [x for x in scored if x[0] >= max(0.34, max((y[0] for y in scored), default=0) * 0.5)]
    if not keep0:
        for pi, passage in enumerate(passages, start=1):
            body = re.sub(r"\s*\n\s*", " ", re.sub(r"^#{1,6}\s+.*\n?", "", passage.strip(), count=1)).strip()
            if body:
                return f"The closest passage in your documents says: {body[:400].rsplit(' ', 1)[0] if len(body) > 400 else body} [{pi}]"
        return ""
    best = max(s[0] for s in scored)
    keep = [s for s in scored if s[0] >= max(0.34, best * 0.5)]
    keep.sort(key=lambda s: -s[0])
    keep = keep[:MAX_UNITS]
    keep.sort(key=lambda s: (s[1], s[2]))  # reading order: by passage, then position
    lines: list[str] = []
    seen: set[str] = set()
    for _, pi, _, unit in keep:
        key = unit["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        if unit["kind"] == "heading" and unit["children"]:
            lines.append(f"**{unit['text']}** [{pi}]")
            for kid in unit["children"][:MAX_LIST_ITEMS]:
                lines.append(f"- {kid} [{pi}]")
        else:
            lines.append(f"{unit['text']} [{pi}]")
    if len(lines) == 1:
        return lines[0]
    if any(ln.startswith("- ") or ln.startswith("**") for ln in lines):
        return "\n".join(f"- {ln}" if not ln.startswith(("- ", "**")) else ln for ln in lines)
    return "\n".join(f"- {ln}" for ln in lines)
