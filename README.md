# SuperTradingProject

A set of end-to-end builds from a take-home task series, kept in one repository.
Each folder is a self-contained app with its own README, tests and screenshots.

| Folder | What it is | Stack |
| --- | --- | --- |
| [`TASK-1`](TASK-1/README.md) | Customer support agent for a fictional outdoor store, with tickets and human handoff | FastAPI, SQLite, OpenAI |
| [`TASK-2`](TASK-2/README.md) | Alder hiring page, first pass at the application flow | FastAPI, SQLite |
| [`TASK-4`](TASK-4/README.md) | Alder hiring page, finished build with admin, notifications and analytics | FastAPI, SQLite |
| [`TASK-5`](TASK-5/README.md) | Grounded question answering over a Livemint archive, with citations and abstention | FastAPI, SQLite, FastEmbed |
| [`TASK 2/Task_2.ipynb`](TASK%202/Task_2.ipynb) | Stock news lookup notebook: fetch, dedupe, sentiment and summary | Python notebook |

`TASK-1` is a git submodule, so clone the whole set with:

```bash
git clone --recurse-submodules https://github.com/Helios337/SuperTradingProject.git
```

## Screenshots

### TASK-1: Lumen support agent

A customer chats with Ava, who answers from a policy handbook, creates and updates tickets, and escalates to a person with a written summary when needed.

| Customer chat | Agent desk |
| --- | --- |
| ![Chat with Ava](TASK-1/docs/chat.png) | ![Support queue](TASK-1/docs/admin.png) |

![Escalated ticket with a handoff summary](TASK-1/docs/ticket.png)

### TASK-2: Alder hiring page, first pass

The first version of the hiring page and application flow.
It was later replaced by `TASK-4`, which keeps the same design and adds the reliability work.

![Alder hiring page, first pass](TASK-2/docs/hero-desktop.png)

### TASK-4: Alder hiring page

The finished hiring page for the AI Native Innovator role.
It explains the role, collects applications with a resume upload, and gives the hiring team an admin view, CSV export, email and Slack notifications, and a first-party funnel.

| Landing page | Admin view |
| --- | --- |
| ![Landing page](TASK-4/docs/hero-desktop.png) | ![Admin list](TASK-4/docs/admin-desktop.png) |

| Application form | Thank-you state |
| --- | --- |
| ![Application form](TASK-4/docs/section-apply.png) | ![Thank-you page](TASK-4/docs/thanks-desktop.png) |

### TASK-5: The Desk

A news desk that answers only from a Livemint archive collected on this machine.
Every answer cites the clips it used, and questions the archive does not cover get "Not in the file".

![Grounded answer with clips](TASK-5/docs/desk-desktop.png)

### TASK 2: Stock news notebook

A notebook that fetches and cleans recent stock news from several feeds, removes duplicates, scores sentiment and writes an optional AI summary.
It has no UI, so there is no screenshot.

## Running a project

Each folder README has the exact commands and environment variables.
As a rule, every app is a FastAPI project with a local virtualenv and SQLite storage, so it runs with `uvicorn` and no external service.

The apps are demos, not production deployments.
Resumes and article text stay out of git, and the demo credentials in the READMEs should be changed before any public use.
