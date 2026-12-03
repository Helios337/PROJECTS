# PROJECTS

Five builds from an AI Native Innovator take-home series, kept in one repository.
Each folder is self-contained and has its own README, tests and environment file.
The web apps share the same stack on purpose: FastAPI, Jinja templates, plain CSS and SQLite, so every demo runs with one process and no external service.

## At a glance

| Task | Build | Stack | Run |
| --- | --- | --- | --- |
| [`TASK-1`](TASK-1/README.md) | Customer support agent with ticketing | FastAPI, SQLite, OpenRouter | `uvicorn app.main:app` |
| [`TASK 2`](TASK%202/Task_2.ipynb) | Stock news lookup automation | Python notebook | Jupyter or Colab |
| [`TASK-3`](https://github.com/Helios337/task-3-motion-design-for-an) | Motion design for an avatar voiceover video | Python, Pillow, ffmpeg | `python3 work/render.py` |
| [`TASK-4`](TASK-4/README.md) | Hiring landing page with an interest form | FastAPI, SQLite | `uvicorn app.main:app --port 8022` |
| [`TASK-5`](TASK-5/README.md) | Grounded chatbot on Indian financial news | FastAPI, SQLite, FastEmbed | `uvicorn app.main:app --port 8025` |

`TASK-1` and `TASK-3` are git submodules, so clone the whole set with:

```bash
git clone --recurse-submodules https://github.com/Helios337/PROJECTS.git
```

## Task 1: Customer support agent with ticketing

The problem: support teams burn most of their time on the same few requests, and a generic chatbot makes it worse by inventing policy.
This is a support desk for Lumen Outfitters, a fictional trail apparel store, where the agent answers from the store's real order data and policy handbook and hands over to a human with a written summary when it should.

![Chat with Ava](TASK-1/docs/chat.png)

What the agent can do:

- Look up an order by ID and quote its real status, dates and tracking number.
- List the customer's tickets and read a single ticket by ID.
- Create a ticket with a category and priority, with duplicate protection.
- Search the policy handbook and answer only from the returned sections.
- Escalate on request, write a handoff summary and keep the transcript.
- Read replies aloud and accept voice input in the browser.
- Collect helpful / not helpful feedback per message.

How it works:

- The agent loop in `app/agent.py` is hand written: stream one model turn, run any tool calls, append the results, repeat up to six steps, and persist only the text a human should see.
- Seven tools cover `lookup_order`, `search_policy`, `create_ticket`, `get_ticket`, `list_tickets`, `update_ticket` and `escalate`.
- Tools validate ownership and enum values, so a confused model cannot read another customer's ticket or write a bad status.
- Policy search uses SQLite FTS5 over eight seeded documents, which avoids a vector database at this size.
- A deterministic pre-check in `app/escalation.py` runs before the model, so a clear request for a human is never talked out of.
- Escalation rules cover legal threats, fraud, abuse, frustration signals, refunds above the approval line and out-of-scope requests.
- Escalation is idempotent: a second escalation appends a note instead of overwriting the first summary.

| Agent desk | Escalated ticket |
| --- | --- |
| ![Support queue](TASK-1/docs/admin.png) | ![Escalated ticket with a handoff summary](TASK-1/docs/ticket.png) |

The agent desk filters by status and category, highlights escalated rows, and the ticket detail shows the handoff summary, ticket history and full conversation.
It reads the same SQLite database the chat writes, so there is no sync step.

![Mobile chat](TASK-1/docs/chat-mobile.png)

Tests: 32 tests cover ticket ownership, duplicate handling, escalation rules and idempotency, policy search, order scoping, the streaming loop with a fake model, the SSE endpoint, admin auth and feedback, and need no API key.
Known limits: the email at chat start is not authentication, SQLite allows one uvicorn worker, and the pre-check escalates the most recent active ticket rather than matching on category.

## Task 2: Stock news lookup automation

The problem: investors check several sites to find out what is happening with a company.
This notebook answers one question: what is happening with this stock right now?
Type a name or ticker, for example "TCS", "Tata Consultancy Services" or "TCS.NS", and it returns the latest news for that company in one place.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Helios337/PROJECTS/blob/main/TASK%202/Task_2.ipynb)

How it works:

- `resolve_ticker` asks Yahoo Finance search for the symbol, so a name, a short name and an exchange suffix all resolve to the same company.
- News comes from two sources, the Yahoo Finance headline RSS feed and Google News RSS scoped to India.
- Headlines and summaries are cleaned with BeautifulSoup, and duplicate stories are removed with a Jaccard similarity check on the headlines.
- Results are sorted newest first and show headline, source, publish time, link and a short summary.
- Each article gets a TextBlob sentiment tag: positive, negative or neutral.
- An optional Gemini summary explains what is going on across all the articles.
- Unknown tickers and empty feeds produce a clear message instead of an exception.

It is a notebook rather than a web app, so it has no screenshot.
Open `TASK 2/Task_2.ipynb` in Jupyter or Colab, add a Gemini key if you want the summary, and run the cells in order.
Known limits: both feeds are public and can rate limit, the notebook keeps no history, and sentiment is lexicon based rather than finance specific.

## Task 3: Motion design for an avatar voiceover video

The problem: an avatar reading a script looks flat.
This project takes the provided square talking-head clip and turns it into "India's Banking Comeback", a finished explainer with motion graphics, keeping the original avatar, voiceover and runtime untouched.

| 16:9 render | 9:16 render |
| --- | --- |
| ![16:9 motion design frame](TASK-3/work/verify/avatar-explainer-16x9-18.jpg) | ![9:16 motion design frame](TASK-3/work/verify/avatar-explainer-9x16-38.jpg) |

| Output | Resolution | Codec | Duration | Size |
| --- | --- | --- | --- | --- |
| [16:9 render](https://github.com/Helios337/task-3-motion-design-for-an/blob/main/outputs/avatar-explainer-16x9.mp4) | 1920x1080 | H.264 / AAC | 76.10s | 10.3 MB |
| [9:16 render](https://github.com/Helios337/task-3-motion-design-for-an/blob/main/outputs/avatar-explainer-9x16.mp4) | 1080x1920 | H.264 / AAC | 76.10s | 10.8 MB |

What each render contains:

- A graded, blurred copy of the avatar fills the frame, so the square source fits wide and vertical output without black bars.
- The sharp avatar sits in a framed inset with a thin lime border.
- A title block opens the video, then segment cards such as `CREDIT DEMAND ↑` and `THE TWIST` follow the script.
- Caption boxes stay in a safe area and change in time with the voiceover.
- Large lime metrics highlight the key statistics: `2.8%`, `15%`, `PROFITS ↑ RISK ↓`.
- A lime progress bar runs along the bottom edge.

The pipeline is two ffmpeg passes driven by one Python file.
`render()` builds the blurred background and avatar inset, `make_overlay_frame()` draws one RGBA overlay frame per second with Pillow, and ffmpeg composites the overlay over the base while passing the original audio through.
All copy and timing live in `work/timeline.json`, so the next video is a timeline edit, not a code change.
A unit test checks segment ordering, non-empty text and coverage to the end of the source, and `ffprobe` confirms both exports are 1080p H.264 with AAC audio at the same 76.096 second duration as the source.

| 16:9 late frame | 9:16 late frame |
| --- | --- |
| ![16:9 end card frame](TASK-3/work/verify/avatar-explainer-16x9-58.jpg) | ![9:16 end card frame](TASK-3/work/verify/avatar-explainer-9x16-74.jpg) |

Known limits: the renderer currently needs macOS because the font path is hardcoded, and the overlay is rasterized at 1 fps, so cards step rather than animate.

## Task 4: Alder hiring page

The problem: we are hiring an AI Native Innovator and need a page that explains the role and collects interest, as if it were going live tomorrow.
This build does that for Alder, a fictional AI studio: a public landing page, an application form with a resume upload, a thank-you state and an admin view, with the reliability work a real hiring pipeline needs.

| Landing page | Admin list |
| --- | --- |
| ![Alder landing page](TASK-4/docs/hero-desktop.png) | ![Alder admin list](TASK-4/docs/admin-desktop.png) |

The page is one long argument for the role:

- A hero with the pitch and the role card.
- Five concrete duties instead of a generic responsibilities list.
- Who the role is for, and who it is not for.
- The deal: compensation, start date, location and process.
- An FAQ that answers the questions candidates actually ask.
- A short application form with name, email, phone, link, current role and why they fit.

| Application form | Form errors |
| --- | --- |
| ![Application form](TASK-4/docs/section-apply.png) | ![Inline form errors](TASK-4/docs/form-errors.png) |

Validation runs twice: once in the browser in `app/static/site.js` for instant feedback, and again on the server in `app/validation.py` because the browser cannot be trusted.
Resumes are checked by extension, size and file signature, and stored outside the public static path.

The admin side is built for a small hiring team:

- Counts, a 30-day funnel and notification health on `/admin`.
- Search and status filters, with status changes saved immediately.
- A detail page with the full answer, contact details, resume preview and notification status.
- CSV export with spreadsheet formula injection escaped.

![Application detail with the handoff summary and transcript](TASK-4/docs/admin-detail.png)

Reliability was the point of this task, so the submission path is deliberately boring:

- One SQLite transaction writes the application, the three notification rows and the form token together.
- The candidate sees the thank-you page only after the commit succeeds.
- A normalized email has a unique index, so the same person cannot create two rows.
- Each rendered form gets a one-time token, so replaying an old form cannot create a second application.
- A honeypot, a minimum fill time, a per-IP rate limit and optional Cloudflare Turnstile block casual spam.
- Email and Slack are outbox rows, retried on startup and after each submission, so a provider outage never loses a candidate.

| Thank-you state | Mobile form |
| --- | --- |
| ![Thank-you page](TASK-4/docs/thanks-desktop.png) | ![Mobile application form](TASK-4/docs/section-apply-mobile.png) |

Analytics are first-party: a `view` event once, a `start` event on the first form interaction, and successful submissions recorded server-side.
No cookies, no third-party scripts and no fingerprinting.

Known limits: SQLite and local resume storage assume one app instance, resumes are validated but not virus-scanned, and email and Slack stay queued until real credentials are supplied.
The README explains the Postgres and object-storage migration path.

## Task 5: Grounded chatbot on Indian financial news

The problem: general chatbots do not know recent market news, and when they guess they make things up.
The Desk answers only from a Livemint archive collected on this machine.
Every answer points at the clips it used, and questions the archive cannot cover get "I don't know".

![Grounded answer with clips](TASK-5/docs/desk-desktop.png)

How the archive is built:

- `app/scrape.py` reads Livemint's public listing feed, respects `robots.txt`, waits at least 1.25 seconds, and backs off on 429 and 5xx.
- `app/text.py` strips boilerplate and ads, and the `articles` table keeps title, URL, date, author and full text.
- `app/index.py` chunks articles and embeds them with `BAAI/bge-small-en-v1.5` through FastEmbed, stored in SQLite.
- `app/retrieve.py` fuses BM25 and cosine similarity with reciprocal rank fusion.
- `app/answer.py` answers by quoting the retrieved sentences, or keeps a model draft only where its words appear in those clips.
- Low lexical overlap refuses the question even when a date or company filter matches nothing.
- Short follow-ups fold the previous question into retrieval, so "how many basis points?" stays on topic.

![Abstention state](TASK-5/docs/desk-abstain.png)

The interface keeps the receipts visible: each answer has numbered citations and the manila card lists the clips with title, author, date and excerpt.
The evaluation set checks that cited URLs are the stories that contain the asked-about words, that answers match their clips, and that out-of-archive questions abstain.

![Mobile desk](TASK-5/docs/desk-mobile.png)

Known limits: the archive is a point-in-time crawl, premium and sponsored stories are skipped, and the answer quality depends on retrieval, so a question phrased far from the article wording can abstain too eagerly.

## Repository layout

```
PROJECTS/
  TASK-1/          support agent, submodule
  TASK 2/          stock news notebook
  TASK-3/          motion design pipeline, submodule
  TASK-4/          hiring landing page
  TASK-5/          grounded news desk
```

## Requirements

- Python 3.10 or newer for the apps and the notebook.
- ffmpeg and ffprobe for Task 3.
- Pillow for Task 3.
- An OpenRouter key for Task 1 chat.
- An optional Gemini key for the Task 2 summary.
- An optional OpenRouter key for Task 5 model drafts.
- No Docker, no external database and no build step.

## Tests

| Task | Command | Covers |
| --- | --- | --- |
| TASK-1 | `.venv/bin/python -m pytest -q` | Tools, ownership, escalation rules, streaming loop, SSE, admin auth |
| TASK-3 | `python3 -m unittest work/test_timeline.py` | Segment order, text, coverage |
| TASK-4 | `.venv/bin/pytest` | Validation, duplicates, token replay, rate limit, resumes, CSV, notifications |
| TASK-5 | `.venv/bin/pytest` | Retrieval, grounding, abstention, citations |

Run the tests from inside each task folder, except the notebook, which has no suite.

## Notes

The apps are demos, not production deployments.
Resumes and article text stay out of git.
The demo credentials in the task READMEs should be changed before any public use.
`TASK-4` and `TASK-5` assume one app instance because SQLite is single-writer; both READMEs explain the migration path.
