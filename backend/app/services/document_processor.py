"""Text extraction, cleaning and chunking.

Design notes (simple on purpose):
* PDFs are extracted page by page and **chunks never cross a page boundary**, so every
  chunk has an exact page number for citations.
* Markdown files are split at headings so each chunk knows its section name.
* "Tokens" are estimated as characters / 4. That is close enough for chunk sizing and
  avoids pulling in a tokenizer dependency.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

CHARS_PER_TOKEN = 4


class ExtractionError(Exception):
    """Extraction failed. The message is user-facing, so it never contains stack traces."""


@dataclass
class Segment:
    text: str
    page: int | None = None  # 1-based; None when the format has no pages
    section: str | None = None


@dataclass
class Chunk:
    index: int
    text: str
    page: int | None
    section: str | None


# --------------------------------------------------------------------------- #
# extraction
# --------------------------------------------------------------------------- #
def extract_segments(path: Path, ext: str) -> tuple[list[Segment], int | None]:
    """Return (segments, page_count). page_count is None for non-paged formats."""
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".docx":
        return _split_markdown(docx_to_markdown(path)), None
    text = _read_text_file(path)
    if ext == ".md":
        return _split_markdown(text), None
    return _split_markdown(text), None  # plain text: 'Skills:'-style label lines become sections


def docx_to_markdown(path: Path) -> str:
    """Word file -> Markdown text: headings keep their level, list items become bullets, tables become
    "a | b | c" rows. Body order is preserved, so the existing heading-aware splitter gives each chunk its section."""
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = Document(str(path))
        lines: list[str] = []

        def para(p: Paragraph) -> None:
            text = p.text.strip()
            if not text:
                lines.append("")
                return
            style = (p.style.name if p.style is not None else "") or ""
            m = re.match(r"Heading (\d)", style)
            if style == "Title":
                lines.append(f"# {text}")
            elif m:
                lines.append(f"{'#' * min(int(m.group(1)), 6)} {text}")
            elif "List" in style:
                lines.append(f"- {text}")
            else:
                lines.append(text)

        for child in doc.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                para(Paragraph(child, doc))
            elif tag == "tbl":
                for row in Table(child, doc).rows:
                    cells: list[str] = []
                    for c in row.cells:
                        t = " ".join(c.text.split())
                        if t and (not cells or cells[-1] != t):  # merged cells repeat their text
                            cells.append(t)
                    if cells:
                        lines.append(" | ".join(cells))
                lines.append("")
        return "\n".join(lines)
    except ExtractionError:
        raise
    except Exception:  # noqa: BLE001 - python-docx raises many types for damaged files
        raise ExtractionError("This Word file could not be read. It may be corrupted or password-protected.") from None


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    # UTF-16 can "decode" almost any even-length byte string into garbage, so only trust it with a BOM.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeError:
            pass
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    raise ExtractionError("Could not decode the text file.")


def _extract_pdf(path: Path) -> tuple[list[Segment], int]:
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
            except Exception:  # noqa: BLE001 - pypdf raises several types here
                ok = 0
            if not ok:
                raise ExtractionError("This PDF is password-protected and cannot be read.")
        pages = list(reader.pages)
        segments: list[Segment] = []
        for number, page in enumerate(pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001 - a single bad page should not kill the document
                logger.warning("Could not extract page %s of %s", number, path.name)
                text = ""
            segments.append(Segment(text=text, page=number))
        return segments, len(pages)
    except ExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, OSError, AttributeError, TypeError):
        raise ExtractionError(
            "This PDF could not be read. It may be corrupted or use an unsupported format."
        ) from None


_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


_LABEL_HEADING = re.compile(r"^[A-Z][A-Za-z0-9 &/\-]{1,40}:$")


def _split_markdown(text: str) -> list[Segment]:
    """Split markdown at headings, tracking the heading path (e.g. 'Admissions > Fees')."""
    segments: list[Segment] = []
    stack: list[tuple[int, str]] = []
    buffer: list[str] = []
    current_section: str | None = None
    in_code = False
    # A single top-level "# Title" is just the document title (already shown as the document
    # name), so it is left out of section paths to keep citations short.
    h1_count = sum(1 for ln in text.splitlines() if re.match(r"^#\s+\S", ln))
    skip_title = h1_count == 1
    # Plain-text / Word files without markdown headings often use "Skills:" or "Projects:" on a line of its own.
    # Treat those as section headings so chunks stay with their topic and citations name the section.
    has_md_headings = any(_HEADING.match(ln) for ln in text.splitlines())

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            segments.append(Segment(text=body, section=current_section))
        buffer.clear()

    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m is None and not in_code and not has_md_headings and _LABEL_HEADING.match(line.strip()):
            flush()
            stack[:] = [(2, line.strip().rstrip(":").strip())]
            current_section = stack[0][1]
            buffer.append(line)
            continue
        if m:
            flush()
            level, title = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            if not (skip_title and level == 1):
                stack.append((level, title))
            current_section = " > ".join(t for _, t in stack) or None
        buffer.append(line)
    flush()
    return segments or [Segment(text=text)]


# --------------------------------------------------------------------------- #
# cleaning
# --------------------------------------------------------------------------- #
def clean_text(text: str, *, join_lines: bool = False) -> str:
    """Normalise extracted text. `join_lines` re-flows hard-wrapped lines (used for PDFs)."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    if join_lines:
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# --------------------------------------------------------------------------- #
# chunking
# --------------------------------------------------------------------------- #
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


def _units(text: str, limit: int) -> list[str]:
    """Break text into paragraph/sentence/word units that are each <= limit characters."""
    units: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= limit:
            units.append(para)
            continue
        for sent in _SENTENCE_SPLIT.split(para):
            sent = sent.strip()
            if not sent:
                continue
            if len(sent) <= limit:
                units.append(sent)
            else:  # a single enormous "sentence": fall back to words
                words, cur = sent.split(), ""
                for w in words:
                    if cur and len(cur) + 1 + len(w) > limit:
                        units.append(cur)
                        cur = w
                    else:
                        cur = f"{cur} {w}".strip()
                if cur:
                    units.append(cur)
    return units


def _overlap_tail(text: str, overlap_chars: int) -> str:
    """Last ~overlap_chars of `text`, trimmed forward to a sentence start (or word start)."""
    if overlap_chars <= 0 or not text:
        return ""
    tail = text[-overlap_chars:]
    sentence = re.search(r"(?<=[.!?])\s+", tail)
    if sentence and len(tail) - sentence.end() >= overlap_chars * 0.4:
        return tail[sentence.end():].strip()
    space = tail.find(" ")
    return tail[space + 1:].strip() if space != -1 else tail.strip()


def split_text(text: str, chunk_tokens: int, overlap_tokens: int) -> list[str]:
    """Greedy, boundary-aware splitter. Each chunk (after the first) starts with the tail of
    the previous chunk, so a fact that straddles a boundary still appears whole in one chunk."""
    if chunk_tokens < 50:
        raise ValueError("chunk_size must be at least 50 tokens")
    if not 0 <= overlap_tokens < chunk_tokens:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")
    limit = chunk_tokens * CHARS_PER_TOKEN
    overlap = overlap_tokens * CHARS_PER_TOKEN

    chunks: list[str] = []
    tail = ""  # overlap carried over from the previous chunk
    fresh: list[str] = []  # units added since the last flush
    size = 0

    def render() -> str:
        body = "\n\n".join(fresh)
        return f"{tail} {body}".strip() if tail else body

    # Units are capped at (chunk size - overlap) so a full overlap tail always fits beside them.
    for unit in _units(text, max(limit - overlap, limit // 2)):
        projected = size + len(unit) + (2 if fresh else 0)
        if fresh and projected > limit:
            chunk = render()
            chunks.append(chunk)
            tail = _overlap_tail(chunk, overlap)
            fresh, size = [], len(tail) + 1 if tail else 0
        if not fresh and tail and size + len(unit) > limit:
            tail, size = "", 0  # the overlap would not leave room for the next unit
        fresh.append(unit)
        size += len(unit) + (2 if len(fresh) > 1 else 0)
    if fresh:
        chunks.append(render())
    return chunks


def build_chunks(segments: list[Segment], chunk_tokens: int, overlap_tokens: int, *, is_pdf: bool) -> list[Chunk]:
    chunks: list[Chunk] = []
    for seg in segments:
        cleaned = clean_text(seg.text, join_lines=is_pdf)
        if not cleaned:
            continue
        for piece in split_text(cleaned, chunk_tokens, overlap_tokens):
            chunks.append(Chunk(index=len(chunks), text=piece, page=seg.page, section=seg.section))
    return chunks


def build_outline(segments: list[Segment], limit: int = 12) -> list[str]:
    """Section titles discovered in the document (used for suggested questions)."""
    seen: list[str] = []
    for seg in segments:
        if seg.section and seg.section not in seen:
            seen.append(seg.section)
        if len(seen) >= limit:
            break
    return seen


def process_file(path: Path, ext: str, chunk_tokens: int, overlap_tokens: int) -> tuple[list[Chunk], int | None, list[str], int]:
    """Full extraction pipeline. Returns (chunks, page_count, outline, char_count)."""
    segments, page_count = extract_segments(path, ext)
    chunks = build_chunks(segments, chunk_tokens, overlap_tokens, is_pdf=ext == ".pdf")
    if not chunks:
        if ext == ".pdf":
            raise ExtractionError(
                "No text could be extracted. This PDF may be a scanned image; OCR is not supported yet."
            )
        raise ExtractionError("The document contains no readable text.")
    char_count = sum(len(c.text) for c in chunks)
    return chunks, page_count, build_outline(segments), char_count
