"""PDF/text extraction, cleaning, chunk creation and embedding generation."""
from pathlib import Path

import pytest

from app.services.document_processor import (
    ExtractionError, build_chunks, clean_text, extract_segments, process_file, split_text,
)
from app.services.embeddings import HashingEmbedder
from tests.conftest import SAMPLES


# ----------------------------------------------------------------- extraction
def test_pdf_extraction_keeps_page_numbers():
    segments, page_count = extract_segments(SAMPLES / "sample_product_docs.pdf", ".pdf")
    assert page_count == 3
    assert [s.page for s in segments] == [1, 2, 3]
    assert "2 GB of cloud storage" in segments[1].text
    assert "Force Sync" in segments[2].text


def test_markdown_extraction_tracks_section_path():
    segments, pages = extract_segments(SAMPLES / "sample_college_handbook.md", ".md")
    assert pages is None
    sections = [s.section for s in segments]
    assert "Admissions > Application deadlines" in sections
    assert "Campus Services > Library hours" in sections


def test_plain_text_extraction(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_text("Hello world.\n\nSecond paragraph.", encoding="utf-8")
    segments, _ = extract_segments(f, ".txt")
    assert len(segments) == 1 and "Second paragraph" in segments[0].text


def test_non_utf8_text_is_decoded(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_bytes("caf\xe9 au lait".encode("cp1252"))
    segments, _ = extract_segments(f, ".txt")
    assert "café" in segments[0].text


def test_corrupt_pdf_raises_friendly_error(tmp_path: Path):
    f = tmp_path / "bad.pdf"
    f.write_bytes(b"%PDF-1.4\nthis is not really a pdf at all")
    with pytest.raises(ExtractionError) as exc:
        extract_segments(f, ".pdf")
    assert "could not be read" in str(exc.value)


def test_empty_document_is_rejected(tmp_path: Path):
    f = tmp_path / "blank.txt"
    f.write_text("   \n\n  ", encoding="utf-8")
    with pytest.raises(ExtractionError):
        process_file(f, ".txt", 800, 120)


def test_clean_text_normalises_whitespace_and_hyphenation():
    raw = "An exam-\nple   of  messy\ttext.\n\n\n\nNext\x00 paragraph."
    cleaned = clean_text(raw)
    assert "example" in cleaned
    assert "\x00" not in cleaned and "   " not in cleaned and "\n\n\n" not in cleaned


def test_clean_text_rejoins_hard_wrapped_pdf_lines():
    assert clean_text("one line\nwrapped here\n\nnew para", join_lines=True) == "one line wrapped here\n\nnew para"


# ------------------------------------------------------------------- chunking
LONG = "\n\n".join(f"Paragraph {i}. " + " ".join(f"Sentence {i}-{j} lorem ipsum dolor." for j in range(20)) for i in range(40))


def test_chunks_respect_size_limit():
    chunks = split_text(LONG, chunk_tokens=200, overlap_tokens=30)
    assert len(chunks) > 3
    assert all(len(c) <= 200 * 4 for c in chunks)


def test_chunks_overlap_even_when_paragraphs_are_longer_than_the_overlap():
    chunks = split_text(LONG, chunk_tokens=200, overlap_tokens=60)
    assert len(chunks) > 3
    for prev, nxt in zip(chunks, chunks[1:]):
        start = nxt[:40]  # every chunk begins with text repeated from the end of the previous one
        assert start in prev, "expected the next chunk to start with the previous chunk's tail"
        assert len(prev) - prev.index(start) <= 60 * 4 + 5, "overlap should be about overlap_tokens long"
    assert all(len(c) <= 200 * 4 for c in chunks)


def test_overlap_keeps_a_sentence_that_straddles_a_boundary_intact():
    filler = "Filler sentence number {} is here. "
    text = "".join(filler.format(i) for i in range(60)) + "The deadline is 15 June. " + "".join(filler.format(i) for i in range(60))
    chunks = split_text(text, chunk_tokens=100, overlap_tokens=30)
    assert any("The deadline is 15 June." in c for c in chunks)


def test_zero_overlap_has_no_repeated_paragraphs():
    chunks = split_text(LONG, chunk_tokens=200, overlap_tokens=0)
    seen = [p for c in chunks for p in c.split("\n\n")]
    assert len(seen) == len(set(seen))


def test_giant_sentence_is_split_by_words():
    text = "word " * 5000
    chunks = split_text(text, chunk_tokens=100, overlap_tokens=10)
    assert all(len(c) <= 400 for c in chunks) and len(chunks) > 10


@pytest.mark.parametrize("size,overlap", [(10, 0), (200, 200), (200, -1)])
def test_invalid_chunk_parameters(size, overlap):
    with pytest.raises(ValueError):
        split_text("some text", size, overlap)


def test_chunks_never_cross_pdf_pages():
    segments, _ = extract_segments(SAMPLES / "sample_product_docs.pdf", ".pdf")
    chunks = build_chunks(segments, 800, 120, is_pdf=True)
    assert [c.page for c in chunks] == [1, 2, 3]
    assert [c.index for c in chunks] == [0, 1, 2]


def test_markdown_chunks_carry_section_names():
    chunks, _, outline, chars = process_file(SAMPLES / "sample_college_handbook.md", ".md", 800, 120)
    assert chunks[0].section is None  # the title block comes before the first real section
    assert all(c.section for c in chunks[1:])
    assert not any(s.startswith("Northfield") for s in outline)  # the lone H1 is the title, not a section
    assert "Tuition and Fees > Payment and refunds" in outline
    assert chars > 1000


# ----------------------------------------------------------------- embeddings
def test_embeddings_are_normalised_and_deterministic():
    e = HashingEmbedder()
    a1, a2 = e.embed_query("library opening hours"), e.embed_query("library opening hours")
    assert a1 == a2 and len(a1) == e.dim
    assert abs(sum(x * x for x in a1) - 1.0) < 1e-6


def test_related_text_scores_higher_than_unrelated():
    e = HashingEmbedder()
    q = e.embed_query("When is the library open?")
    related = e.embed_documents(["The library is open from 8 a.m. to 10 p.m."])[0]
    unrelated = e.embed_documents(["Tuition is due on the second Friday of each semester."])[0]
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    assert dot(q, related) > dot(q, unrelated)


def test_embedding_batch_size_matches_input():
    assert len(HashingEmbedder().embed_documents(["a b", "c d", "e f"])) == 3
    assert HashingEmbedder().embed_documents([]) == []
