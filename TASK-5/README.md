# TASK-5: Grounded chatbot on Indian financial news

A desk that answers only from a Livemint archive collected on this machine. Every answer cites the article it used. If the archive does not cover the question, the reply is “I don’t know.”

## What is in here

| Requirement | Where it lives |
| --- | --- |
| Polite scrape of 500 articles | `app/scrape.py` checks `robots.txt`, waits at least 1.25s, backs off on 429 and 5xx |
| Title, URL, date, author, full text | `articles` table, boilerplate and ads stripped in `app/text.py` |
| Chunks and embeddings | `app/index.py`, `BAAI/bge-small-en-v1.5` via FastEmbed, vectors stored in SQLite |
| Hybrid search | BM25 plus cosine, fused with reciprocal rank, in `app/retrieve.py` |
| Grounded answers and citations | `app/answer.py` quotes the clips, or a model draft that is kept only when its words are in those clips |
| “I don’t know” | Low lexical overlap refuses, including when a company or date filter matches nothing |
| Chat UI | http://localhost:8025 |
| Date and company filters | Fields under the question box |
| Follow-up memory | The previous question is folded into retrieval for short follow-ups |
| Evaluation | `python -m app.evaluate` |

## Quick start

```bash
cd TASK-5
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m app.scrape
.venv/bin/python -m app.index
.venv/bin/uvicorn app.main:app --port 8025
```

Open http://localhost:8025.

The scrape reads Livemint’s public listing JSON, the same feed the site renders, so one request carries about ten full articles. Five hundred stories are a few dozen calls, not five hundred page downloads. Premium and sponsored pieces are skipped. Duplicates are dropped by URL and by a hash of the text.

An OpenRouter key is optional. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY` if you want a model to draft the reply. Without a key, the desk still answers by quoting the retrieved sentences. Either way, a reply that is not supported by the clips is replaced with “I don’t know.”

## Demo script

1. Ask “What did the RBI say about the repo rate?”
2. Follow up with “how many basis points?” The previous question stays in the retrieval query.
3. Set the company filter to Adani and ask what was reported.
4. Ask “Who wrote the novel Middlemarch?” The stamp should read “Not in the file.”

## Tests and the evaluation set

```bash
.venv/bin/pytest
.venv/bin/python -m app.evaluate
```

`eval/abstain.json` holds questions the archive should refuse. The evaluation script also asks about rare words from the collected stories and checks that the cited URL is the story that contains the word, and that the answer’s words appear in the cited excerpt.

## Architecture

```
browser  ->  POST /api/chat  ->  hybrid retrieve (BM25 + embeddings)
                                      |
                                      v
                               quote the clips, or a checked model draft
                                      |
                                      v
                               answer + Livemint links
```

One process, one SQLite file at `data/archive.db`. The database is gitignored because it holds the article text.
