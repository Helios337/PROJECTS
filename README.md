# SuperTradingProject

A set of end-to-end builds from a take-home task series, kept in one repository.
Each folder is a self-contained app with its own README, tests and environment file.
The projects share a stack on purpose: FastAPI, Jinja templates, plain CSS and SQLite, so every demo runs with one process and no external service.

| Folder | What it is | Stack |
| --- | --- | --- |
| [`TASK-1`](TASK-1/README.md) | Task 1: Customer support agent with ticketing | FastAPI, SQLite, OpenRouter |
| [`TASK 2/Task_2.ipynb`](TASK%202/Task_2.ipynb) | Task 2: Stock news lookup automation | Python notebook |
| [`TASK-3`](TASK-3/README.md) | Task 3: Motion design for an avatar voiceover video | Python, Pillow, ffmpeg |
| [`TASK-4`](TASK-4/README.md) | Task 4: Hiring landing page with an interest form | FastAPI, SQLite |
| [`TASK-5`](TASK-5/README.md) | Task 5: Grounded chatbot on Indian financial news | FastAPI, SQLite, FastEmbed |

`TASK-1` and `TASK-3` are git submodules, so clone the whole set with:

```bash
git clone --recurse-submodules https://github.com/Helios337/PROJECTS.git
```

## TASK-1: Lumen support agent

A support desk for Lumen Outfitters, a fictional trail apparel store.
A customer signs in with an email, chats with Ava, and gets answers from the store's real order data and policy handbook instead of a generic chatbot reply.
Ava can open and update tickets, and when the conversation needs a person she hands over a written summary so the customer never repeats themselves.

![Chat with Ava](TASK-1/docs/chat.png)

What the agent can do:

- Look up an order by ID and quote its real status, dates and tracking number.
- List the customer's tickets and read a single ticket by ID.
- Create a ticket with a category and priority, with duplicate protection.
- Search the policy handbook and answer only from the returned sections.
- Escalate on request, write a handoff summary and keep the transcript.
- Read replies aloud and accept voice input in the browser.
- Collect helpful / not helpful feedback per message.

The agent loop is hand written in `app/agent.py`: stream one model turn, run any tool calls, append the results, repeat up to six steps, and persist only the text a human should see.
Tools validate ownership and enum values, so a confused model cannot read another customer's ticket or write a bad status.
A deterministic pre-check in `app/escalation.py` catches "I want to talk to a human" before the model can talk the customer out of it.

| Agent desk | Escalated ticket |
| --- | --- |
| ![Support queue](TASK-1/docs/admin.png) | ![Escalated ticket with a handoff summary](TASK-1/docs/ticket.png) |

The agent desk filters by status and category, highlights escalated rows, and a ticket detail shows the handoff summary, the ticket history and the full conversation.
The queue is the same SQLite data the chat writes, so there is no sync step.

![Mobile chat](TASK-1/docs/chat-mobile.png)

## TASK-4: Alder hiring page

The finished hiring page and application flow for the AI Native Innovator role at Alder, a fictional AI studio.
It explains the role in detail, collects applications with a resume upload, and gives the hiring team an admin view, CSV export, email notifications, a Slack alert and a first-party funnel.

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

## TASK-5: The Desk

A news desk that answers only from a Livemint archive collected on this machine.
It is the opposite of a general chatbot: if the archive does not cover the question, the answer is "I don't know", and every answer that does exist points at the clips it used.

![Grounded answer with clips](TASK-5/docs/desk-desktop.png)

How it works:

- `app/scrape.py` reads Livemint's public listing feed, respects `robots.txt`, waits at least 1.25 seconds, and backs off on 429 and 5xx.
- `app/text.py` strips boilerplate and ads, and the `articles` table keeps title, URL, date, author and full text.
- `app/index.py` chunks articles and embeds them with `BAAI/bge-small-en-v1.5` through FastEmbed, stored in SQLite.
- `app/retrieve.py` fuses BM25 and cosine similarity with reciprocal rank fusion.
- `app/answer.py` answers by quoting the retrieved sentences, or keeps a model draft only where its words appear in those clips.
- Low lexical overlap refuses the question even when a date or company filter matches nothing.
- Short follow-ups fold the previous question into retrieval, so "how many basis points?" stays on topic.

![Abstention state](TASK-5/docs/desk-abstain.png)

The interface keeps the receipts visible: each answer has numbered citations and the manila card lists the clips with title, author, date and excerpt.
The evaluation script asks questions the archive should refuse and questions built from rare words in the stories, then checks that the cited URL is the story that contains the word and that the answer's words appear in the cited excerpt.

![Mobile desk](TASK-5/docs/desk-mobile.png)

## TASK 2: Stock news lookup automation

A notebook that answers one question: what is happening with this stock right now?
Type a name or ticker in the single input box, for example "TCS", "Tata Consultancy Services" or "TCS.NS", and it returns the latest news for that company in one place.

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

## TASK-3: Motion design for an avatar voiceover video

An avatar explainer turned into a finished short-form video, "India's Banking Comeback".
The source square talking-head clip is kept exactly as delivered, including its audio and runtime.
The work adds a cinematic backdrop, timed captions, keyword cards, large metric callouts and a progress bar, exported in both 16:9 and 9:16.

| 16:9 render | 9:16 render |
| --- | --- |
| ![16:9 motion design frame](TASK-3/work/verify/avatar-explainer-16x9-18.jpg) | ![9:16 motion design frame](TASK-3/work/verify/avatar-explainer-9x16-38.jpg) |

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

Outputs are `outputs/avatar-explainer-16x9.mp4` (1920x1080) and `outputs/avatar-explainer-9x16.mp4` (1080x1920).
The renderer currently needs macOS because the font path is hardcoded, and the overlay is rasterized at 1 fps, so cards step rather than animate.

## Running a project

Each folder README has the exact commands and environment variables.
As a rule, every app is a FastAPI project with a local virtualenv and SQLite storage, so it runs with `uvicorn` and no external service.

The apps are demos, not production deployments.
Resumes and article text stay out of git, and the demo credentials in the READMEs should be changed before any public use.
`TASK-4` assumes one app instance because SQLite and local resume storage are single-writer; its README explains the Postgres and object-storage migration path.
