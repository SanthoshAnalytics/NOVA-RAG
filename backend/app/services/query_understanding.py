"""Turn a raw question into a search plan: subject entities, keywords, intent and *careful* expansion.

Nothing here calls a model, so it works without an API key. Expansion is deliberately small and
rule-based: it only adds a few closely related words when a trigger word is present, and those words
count for less than the user's own words (they can help a match but never create one on their own).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

STOPWORDS = frozenset(
    "a an and are as at be but by can could did do does for from had has have how i if in into is it its me my "
    "of on or our please say says she he so than that the their them then there these they this to was we were "
    "what when where which who whom why will with would you your about tell give show explain describe list "
    "any all some more most much many also just like his her him hers theirs part used use uses using kind "
    "name names document documents doc docs file files pdf uploaded upload".split()
)
_ABBREVIATIONS = {
    "ml": ["machine", "learning"], "ai": ["artificial", "intelligence"], "rag": ["retrieval", "augmented", "generation"],
    "nlp": ["natural", "language", "processing"], "db": ["database"], "ui": ["user", "interface"],
    "eda": ["exploratory", "data", "analysis"], "dl": ["deep", "learning"], "cv": ["resume"],
}
# trigger word -> closely related search words (only added when the trigger is in the question)
_RELATED = {
    "building": ["developing", "developed", "project"], "developing": ["building", "built", "project"],
    "developed": ["built", "project"], "built": ["developed", "project"], "project": ["projects", "built", "developed"],
    "projects": ["project", "built", "developed"],
    "skills": ["technologies", "tools", "expertise"], "skill": ["technologies", "tools"],
    "tools": ["technologies", "skills", "software"], "technologies": ["tools", "stack", "skills"],
    "technology": ["tools", "stack"], "stack": ["technologies", "tools"],
    "education": ["degree", "student", "specialization", "university"], "educational": ["education", "degree", "specialization"],
    "specialization": ["specializing", "degree", "major"], "study": ["student", "degree"],
    "purpose": ["goal", "aim", "designed"], "goal": ["purpose", "aim"],
    "analysis": ["analytics"], "analytics": ["analysis"], "analyze": ["analytics", "analysis"],
    "experience": ["worked", "role", "internship"], "contact": ["email", "phone"],
    "cost": ["price", "fee", "fees"], "price": ["cost", "fee"], "fees": ["fee", "cost", "tuition"],
}
_LIST_CUES = re.compile(r"\b(list|which|what are|name all|all the|every|projects|skills|tools|technologies|examples?|"
                        r"types|kinds)\b", re.IGNORECASE)
_PRONOUN = re.compile(r"\b(he|him|his|she|her|hers|they|them|their|it|its|this|that|those|these)\b", re.IGNORECASE)


@dataclass
class QueryPlan:
    original: str
    processed: str                     # search-friendly text (follow-up context resolved)
    keywords: list[str]                # content words, in order, stems not applied
    entities: list[str]                # names / capitalised terms / quoted phrases / codes
    intent: str                        # "list" | "fact"
    expansions: list[str] = field(default_factory=list)  # extra low-weight search words
    notes: list[str] = field(default_factory=list)


def _words(text: str) -> list[str]:
    text = re.sub(r"(?<=\w)['’]s\b", "", text)  # "Santhosh's" -> "Santhosh"
    return re.findall(r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*", text)


def extract_entities(text: str) -> list[str]:
    ents: list[str] = [m.strip() for m in re.findall(r'"([^"]{2,60})"|“([^”]{2,60})”', text) for m in m if m]
    for code in re.findall(r"\b[A-Za-z]*\d[\w-]*\b|\b[A-Z]{2,}-\w+\b", text):
        ents.append(code)
    tokens = _words(text)
    for i, w in enumerate(tokens):
        if w[0].isupper() and i > 0 and w.lower() not in STOPWORDS and not w.isupper() or (w.isupper() and len(w) > 1 and w.lower() not in _ABBREVIATIONS and w.lower() not in STOPWORDS):
            ents.append(w)
        elif i == 0 and w[0].isupper() and w.lower() not in STOPWORDS and w.lower() not in ("is", "are") and len(tokens) > 1 and False:
            ents.append(w)
    out: list[str] = []
    for e in ents:
        if e.lower() not in (x.lower() for x in out):
            out.append(e)
    return out


def understand(question: str, previous_questions: list[str] | None = None) -> QueryPlan:
    previous_questions = previous_questions or []
    q = " ".join(question.split())
    notes: list[str] = []
    entities = extract_entities(q)
    processed = q

    # Follow-ups ("what about fees?", "and his skills?") have no subject of their own: borrow the previous one.
    short = len(q.split()) < 6
    if previous_questions and (short or (_PRONOUN.search(q) and not entities)):
        prev = previous_questions[-1]
        prev_entities = extract_entities(prev)
        if short:
            processed = f"{prev} {q}"
            notes.append("short follow-up: previous question added for search")
        elif prev_entities:
            processed = f"{q} {' '.join(prev_entities)}"
            entities = entities or prev_entities
            notes.append("pronoun resolved from previous question: " + ", ".join(prev_entities))

    keywords: list[str] = []
    expansions: list[str] = []
    for w in _words(processed):
        lw = w.lower()
        if lw in STOPWORDS:
            continue
        if lw in _ABBREVIATIONS:
            expansions.extend(_ABBREVIATIONS[lw])
        if lw not in keywords:
            keywords.append(lw)
    for k in list(keywords):
        for rel in _RELATED.get(k, []):
            if rel not in keywords and rel not in expansions:
                expansions.append(rel)
    intent = "list" if _LIST_CUES.search(q) else "fact"
    return QueryPlan(original=question, processed=processed, keywords=keywords, entities=entities,
                     intent=intent, expansions=expansions[:12], notes=notes)
