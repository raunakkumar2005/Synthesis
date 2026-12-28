# Synthesis backend

FastAPI service for the Synthesis research pipeline.

## Run

Run from the project root. Python 3.12 and 3.13 both work, including the local reranker.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r server\requirements.txt
Copy-Item server\.env.example server\.env   # skip if you already have one
python -m uvicorn server.main:app --reload --port 8000
```

Use one worker process: live runs and their WebSocket subscribers are held in memory.

The Vite development server proxies API and progress requests to `http://127.0.0.1:8000`. Set `VITE_API_URL`
in the frontend environment to use a different API origin, or set it to an empty string for a deployed site that
serves the API at the same origin.

For a public deployment, set `VITE_SITE_URL` to the full homepage URL before building the frontend. Vite uses
it for the canonical URL and absolute social preview image URLs. An absolute `FIGMA_PUBLIC_URL` also works.

The reranker loads in the background and can take most of a minute the first time. `GET /api/health` reports
`"model": "loading"` until it is ready, and a run that needs it sooner waits.

## Layout

| Path | Responsibility |
|---|---|
| `main.py`, `services.py`, `config.py` | App creation, wiring, environment settings |
| `pipeline.py` | Runs the stages and emits progress events |
| `models.py` | `Record`, `Source`, `Passage`, `Job`, `ResearchRequest` |
| `db.py`, `store.py`, `documents.py`, `accounts.py` | SQLite schema, runs, uploaded files, users and sessions |
| `net.py` | HTTP sessions, including the one that blocks private addresses |
| `circuit.py` | Leaves a failing service alone for a while |
| `llm/` | Provider requests, fallbacks, throttling, JSON parsing |
| `retrieval/` | Scholarly and web search, full text, PDF extraction, ranking |
| `agents/` | Planner, critic, writer and verifier |
| `reports/` | Citations, claims, metrics, fallback reports; LaTeX, Word, BibTeX and RIS export |
| `audit/` | Draft auditor: reads a draft, links its citations, finds the papers, checks each sentence |
| `analyses/` | Evidence table, disagreement map, viva practice, and the runner that saves their progress |
| `reviews/` | Living reviews: the schedule, and each check for new and retracted papers |
| `sharing.py` | Supervisor links and comments |
| `projects.py` | Groups runs, files and analyses |
| `api/` | Routes, sign-in, access control and limits |

## Accounts

Everyone signs up with an email and password, and sees only their own runs and files. Emails are not verified.
Set `ALLOW_REGISTRATION=false` once everyone has an account. There is no reset email; the server's administrator runs:

```powershell
python -m server.reset_password someone@example.org
```

Serve the API and the site from the same hostname, or browsers will not send the session cookie. For anything other
than localhost, use HTTPS and set `COOKIE_SECURE=true`.

## API

All routes except `/api/health`, `/api/auth/config`, `login`, `register` and `/api/shared` need a session cookie.

- `POST /api/auth/register`, `login`, `logout`; `GET /api/auth/me`
- `POST /api/documents?name=paper.pdf` with the file as the body; `GET /api/documents`; `DELETE /api/documents/{id}`;
  `GET /api/documents/{id}/file`
- `POST /api/research` with `{ "query", "urls", "documents", "document_ids", "include_web" }`
- `GET /api/research` for recent runs, `GET /api/research/{id}` for one
- `GET /api/research/{id}/report.docx`, `.tex`, `.bib` or `.ris`
- `WS /api/research/{id}/stream` for progress events
- `/api/projects` and `/api/projects/{id}`; `PATCH /api/{research|documents|analyses}/{id}` with `{ "project_id" }` to file something
- `POST /api/audits?name=chapter.docx` with the draft as the body, then `POST /api/audits/{id}/start` with
  `{ "document_ids", "chosen", "online" }`
- `POST /api/analyses` with `{ "kind": "table|map|viva", "target": "job|project|audit:<id>" }`; poll `GET /api/analyses/{id}`
- `GET /api/analyses/{id}/table.csv`; `POST /api/analyses/{id}/answers` with `{ "question", "answer" }` for viva feedback

- `GET`, `PUT` (`{ "days": 7|30|90 }`) and `DELETE /api/reviews/{run id}`; `POST .../check` and `.../read`; `GET /api/news`
- `GET`, `POST` (`{ "target", "days" }`) and `DELETE /api/shares?target=job:<id>` (or `audit:<id>`); `/api/comments` for the owner
- `GET /api/shared` and `POST /api/shared/comments` need no account, only the link's token in `X-Share-Token`

## Pipeline

Semantic Scholar paper search uses the Academic Graph API. Request a key on the
[Semantic Scholar API overview](https://www.semanticscholar.org/product/api) and set
`SEMANTIC_SCHOLAR_API_KEY` in `server/.env`.

1. **Planner** splits the question into angles and writes keyword queries.
2. **Researcher** searches OpenAlex, Europe PMC and arXiv (Semantic Scholar with a key, web pages if asked). Copies of a
   paper are merged by DOI or title. Results are ordered by fusing BM25, the local reranker and each database's ranking,
   then open-access full text is fetched for the best. Many publishers refuse automated downloads, so some papers are
   read as abstracts only and are labelled that way. Uploads are always included.
3. **Critic** judges each source. A source it did not judge is `not_assessed`. Retracted papers are never used.
4. **Writer** sees only accepted sources. Citations to unknown sources become `[citation needed]`. The writer tries the
   next configured model, including Gemini, if a response has no usable cited findings. The pipeline produces an
   evidence digest if every available writer attempt fails.
5. **Verifier** checks up to 40 cited sentences against everything read from the sources they cite. The report can be
   opened while this runs.

## Speed and provider limits

Most of a run's time is spent waiting for provider quotas. Each Groq model has its own, so a rate-limited model is
swapped for the stage's other model at once, and the run waits only when both are used up. Broken JSON from a model is
asked for once more, and so are any sources the critic skipped. Full text gets 15 seconds for all papers together; if
Europe PMC's full-text service hangs, it is skipped for ten minutes and PDFs or abstracts are used.

## How far to trust claim checks

A model proposes a verdict and a quotation, and code then looks for that quotation in the cited source. If it is not
there, the verdict is thrown away and the claim is `not_checked`. A "supported" claim containing a figure that appears
nowhere in the cited text is lowered to `partial`. The judgement itself is still a model's and can be wrong. When a
sentence cites several sources, it needs support from only one of them.

## Drafts, tables, maps and viva practice

The same rule applies everywhere: a quotation that is not in the source is never shown.

- **Draft auditor.** Citations are found and linked to the reference list by rules, not a model. Author-year and numbered
  styles work; footnote citations do not. Papers come from uploads, then OpenAlex and Europe PMC, which receive only the
  reference list. If only an abstract could be read and it does not mention a claim, the claim is `not_checked`, not wrong.
  Each pass checks up to 60 sentences; checking again continues with the rest. The draft's text is kept in the database
  until the draft is deleted.
- **Evidence table.** A cell without a located quotation, or with a figure that is not in the paper, is left out.
- **Disagreement map.** Each position is checked a second time against its paper. The reasons are a model's suggestions.
- **Viva practice.** Questions start from the claims that failed their check.

Everything read from a run's sources is stored with the run, so these can use full papers. Older runs have only excerpts.

## Living reviews

A watched report is checked every 7, 30 or 90 days, but only while the server is running; an overdue check runs soon
after it starts. A failed check is retried a day later. Nothing is emailed: results appear on the report and in History.

- Each search reaches back 60 days before the last complete one, because databases list papers late. Papers already
  seen are not reported again. If a database does not answer, the next check covers its period again.
- Retractions are looked up in OpenAlex by DOI, so a cited paper without a DOI is not covered.
- A model suggests which claims a new paper bears on, and the claim checker then judges each pair. The report is not changed.

## Supervisor links

Anyone with a link can read that one report or draft check and comment on it. A link expires after 30, 90 or 365 days,
and can be turned off at any time. Uploaded files are not shared, but their names and quotations from them are.
Each link accepts 30 visitor comments an hour. Visitors choose their own name, so a name proves nothing about who wrote a comment.

## Tests

```powershell
pip install -r server\requirements-dev.txt
python -m pytest server/tests
```

The tests are offline and need no API keys.
