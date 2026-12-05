"""Generate `sample_product_docs.pdf`, a 3-page fictional product manual used to test PDF extraction
and page-number citations.

Usage (from the backend folder, with the virtual environment active):
    python samples/make_sample_pdf.py
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

PAGES = [
    (
        "Lumen Notes: Product Guide (SAMPLE DATA)",
        [
            "SAMPLE DATA: Lumen Notes is a fictional app invented to test NOVA.",
            "",
            "Page 1: Getting started",
            "Lumen Notes is a note-taking app for students. To create your first notebook,",
            "open the app and tap the plus button in the lower right corner.",
            "Each notebook can hold up to 500 pages. Notebooks sync automatically",
            "every 30 seconds when the device is online.",
        ],
    ),
    (
        "Sync and Storage",
        [
            "Page 2: Sync and storage",
            "The free plan includes 2 GB of cloud storage. The Plus plan costs $4 per month",
            "and includes 100 GB of cloud storage and offline search.",
            "If two devices edit the same page at once, Lumen Notes keeps both versions",
            "and marks the older one as a conflict copy. Conflict copies are deleted after 14 days.",
        ],
    ),
    (
        "Troubleshooting",
        [
            "Page 3: Troubleshooting",
            "If sync stops working, first check that the device is connected to the internet.",
            "Next, open Settings, choose Account, and select Force Sync.",
            "If the problem continues, contact support at the help address shown in Settings.",
            "Data is encrypted in transit using TLS 1.3.",
        ],
    ),
]


def main() -> None:
    out = Path(__file__).with_name("sample_product_docs.pdf")
    c = canvas.Canvas(str(out), pagesize=A4)
    for title, lines in PAGES:
        c.setFont("Helvetica-Bold", 16)
        c.drawString(56, 780, title)
        c.setFont("Helvetica", 11)
        y = 750
        for line in lines:
            c.drawString(56, y, line)
            y -= 18
        c.showPage()
    c.save()
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
