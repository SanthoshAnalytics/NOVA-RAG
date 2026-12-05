# NOVA — Your Personal Knowledge Studio

Upload PDF, TXT and Markdown files, then ask questions about them. NOVA finds the relevant passages
(semantic search), has an LLM answer **only from those passages**, and shows citations with document,
page and section. If your files don't contain the answer, it says so. Everything runs locally, no Docker,
no GPU, no account.

```
Upload → Validate → Extract (per page) → Clean → Chunk (256/48 tokens, sentence-aware) → Embed → ChromaDB + SQLite → Indexed
Message → small talk? answer instantly (no key, no documents)
Question → Hybrid search (vector + BM25 keywords, fused and reranked, relevance gate) → Prompt → LLM (streamed) → Citations → Saved
Nothing relevant → "couldn't find in your documents" (never invented); everyday question → labelled general answer (needs an AI model)
```

## Stack

| Part | Technology |
|---|---|
| Frontend | React 18, Vite, TypeScript, Tailwind CSS, Zustand, Framer Motion, Recharts, Lucide |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Documents | pypdf (page-aware), plain text/Markdown with heading-path sections |
| Embeddings | Sentence Transformers (`all-MiniLM-L6-v2`, CPU) |
| Vector DB | ChromaDB (persistent, cosine similarity) |
| App data | SQLite (documents, collections, chats, feedback, activity) |
| LLM | Any OpenAI-compatible API, **Ollama** (local), or `extractive` (no model, for testing) |

Decision note: LangChain is not used. The pipeline (chunk → embed → search → prompt) is short enough to
write directly, which is easier to read, debug and explain in a presentation than a framework.

## Quick start (Windows, easiest)

1. Install **Python 3.12** (<https://www.python.org/downloads/>, tick "Add python.exe to PATH") and **Node.js LTS** (<https://nodejs.org/>). Python must be 3.11, 3.12 or 3.13; newer versions cannot install the AI packages.
2. Open the NOVA folder in VS Code, open a terminal, and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-nova.ps1
```

It installs everything the first time (several minutes), starts the backend and frontend in two windows, and opens <http://localhost:5173>.
Keep both windows open while you use NOVA.

3. For written answers, add a **free** AI key (about one minute):

```powershell
powershell -ExecutionPolicy Bypass -File .\configure-llm.ps1
```
Choose 1 (Groq), paste the key from <https://console.groq.com/keys> (typed hidden), then restart the backend window.
Without a key NOVA still works: it shows the matching passages from your documents.

## Troubleshooting

| What you see | What it means and what to do |
|---|---|
| **"Request failed (500)"**, uploads never finish, "0 ready" | The backend is not running (or crashed while starting). Look for the red banner in NOVA, run `start-nova.ps1`, and read the **NOVA backend** window for red errors. |
| `pip install` fails | Check `python --version` is 3.11 to 3.13. Delete `backend\.venv` and run `start-nova.ps1` again. |
| Blue banner "NOVA is getting ready" | First run only: the ~90 MB search model is downloading. Wait a few minutes; it needs internet once. |
| Orange banner "search model couldn't load" | No internet during the first download, or a firewall blocked it. Connect, then restart the backend. |
| Answers only show passages | No AI key is configured. Run `configure-llm.ps1`. |
| Groq rejects the model | Models change. Open the Groq console, pick a current model name and set `NOVA_LLM_MODEL` in `backend\.env` (for example `llama-3.1-8b-instant`). |

## Manual setup

## Requirements (Windows 11)

- Python 3.11–3.13: <https://www.python.org/downloads/> (tick "Add python.exe to PATH")
- Node.js 20+ LTS: <https://nodejs.org/>
- VS Code. 16 GB RAM is plenty; no GPU needed.

## Setup (once) — PowerShell

Open the project folder in VS Code (`File > Open Folder`), then open a terminal (`Ctrl+``).

```powershell
# 1) Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt        # large download (PyTorch); takes a few minutes
Copy-Item .env.example .env
```

If PowerShell blocks activation: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then retry.

```powershell
# 2) Frontend (a second terminal: Terminal > New Terminal)
cd frontend
npm install
```

## Configure the LLM

Edit `backend/.env` (keys live only here, never in the browser) and restart the backend.

**Option A — cloud (OpenAI-compatible):**
```
NOVA_LLM_PROVIDER=openai
NOVA_LLM_MODEL=gpt-4o-mini
NOVA_LLM_API_KEY=sk-...your key...
```
Groq, OpenRouter and LM Studio also work: set `NOVA_LLM_BASE_URL` (examples are in `.env.example`).

**Option B — local with Ollama (free, offline):**
```powershell
winget install Ollama.Ollama
ollama pull llama3.2:3b
```
```
NOVA_LLM_PROVIDER=ollama
NOVA_LLM_MODEL=llama3.2:3b
```

**Option C — no model:** `NOVA_LLM_PROVIDER=extractive` shows the best-matching passages instead of a written
answer. Good for a first test of upload and retrieval.

The first document upload downloads the embedding model (~90 MB, once) and caches it.

## Run (two terminals)

```powershell
# Terminal 1 — backend  (http://127.0.0.1:8000, API docs at /docs)
cd backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
```
```powershell
# Terminal 2 — frontend (http://localhost:5173)
cd frontend
npm run dev
```

Open <http://localhost:5173>. Try the sample files in `backend/samples/` (clearly labelled **sample data**):
`sample_college_handbook.md` ("How many absences are allowed?") and `sample_product_docs.pdf`.

Data is kept in `backend/data/` (SQLite, ChromaDB, uploaded files) and survives restarts.

## Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest
```
Tests use an offline hashing embedder and the extractive LLM, so they need no internet or API key.
Frontend: `cd frontend; npm run typecheck; npm run build`.

The frontend talks to the backend through the dev proxy by default. If your backend runs elsewhere, copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE`. Never put API keys in this file; anything starting with `VITE_` is visible in the browser. LLM keys stay in `backend/.env`.

## Features

- **Friendly first run:** a welcome screen with two clear actions, clickable example questions that fill the message box, and a plain "upload a document first" note when nothing is added yet.
- **My Documents:** multi-file and drag-and-drop upload with real progress, status (Uploading / Processing / Indexed / Failed) with readable errors, search, filters by type/status/collection, rename, delete with confirmation, retry failed, preview (PDF at the cited page, text/Markdown), duplicate detection by content hash.
- **Chat:** streaming answers, Markdown (tables, code), stop, clear, Enter / Shift+Enter, collection scoping, clickable `[n]` citations that open the exact excerpt in the right panel, follow-up suggestions, copy, thumbs up/down, saved history.
- **Natural chat:** greetings, thanks, goodbyes, "how are you", who/what is NOVA, date/time and simple maths are answered instantly without documents or an API key. General everyday questions use the AI model and are labelled "not from your documents".
- **Hybrid retrieval:** meaning (embeddings) plus exact words, names and codes (BM25), reranked, several non-duplicate passages, weak matches dropped.
- **Developer mode (off by default):** Settings > Advanced > *Developer mode* shows, in the Sources panel, the processed query, keywords, semantic / keyword / reranked results with scores, and the exact context sent to the AI.
- **Honest retrieval:** cosine-similarity scores shown as-is (no invented "confidence %"), a similarity threshold, "not found" answer when nothing passes, uploaded text treated as untrusted data (prompt-injection guard).
- **Document map (Knowledge Atlas):** documents as nodes grouped by collection; links only where documents are genuinely similar (centroid similarity) or were cited together; indexed state; "used in latest answer" ring; search, filter, detail card, open document; list view for accessibility.
- **Activity (Analytics):** all numbers computed from the database.
- **Settings:** appearance (light/dark/system), plain-language answer mode, advanced search options (collapsed), help guide, clear chats, clear knowledge base, app info. Provider, model and keys are read-only and come from `backend/.env`.
- **Chats:** search, rename (sidebar or chat header) and delete conversations; history is kept in the backend.
- **Upload flow:** real upload progress, then the document's real processing status, then "Your document is ready. Ask NOVA anything about it." Duplicate files are detected and you can open the existing one. Pick or create a collection while uploading.
- **Accessibility:** keyboard navigation, visible focus, ARIA labels, large tap targets, status shown with text and icons (not colour alone), and reduced-motion support.
- **Security:** type/size validation, path-traversal-safe storage, no execution of uploads, secrets never returned or logged, no stack traces to the client.

## Known limitations

- Scanned (image-only) PDFs have no extractable text and fail with a clear message; OCR is not included.
- Changing chunk size or the embedding model only affects documents processed afterwards; use **Retry/reprocess** to re-index older ones. Documents uploaded before the new 256/48 chunk defaults keep their old chunks until reprocessed (and if you saved custom retrieval settings, those still apply).
- Answer quality depends on the LLM; small local models (3B) are weaker at citing than cloud models.
- The upload steps show real upload progress and then one combined "reading and preparing" stage, because the backend reports only a single processing status.
- "Ask questions" on a document starts a chat with a prefilled question; the chat API can limit searches to a collection but not to a single document.
- Single local user; there is no authentication, so don't expose the backend to a network.
- Section names come from Markdown headings; PDFs have page numbers but no section names.
