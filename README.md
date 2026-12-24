# kestrel-sync: OptiBot mini-clone

Scrapes the OptiSigns help center, converts every article to Markdown, keeps a **Gemini File Search
store** in sync once a day, and answers support questions as OptiBot with cited article URLs.

## Setup and running locally
Python 3.12 and a Gemini API key from [AI Studio](https://aistudio.google.com/apikey) (free tier).
```
python -m venv .venv && .venv\Scripts\activate    # Windows; `source .venv/bin/activate` elsewhere
pip install -r requirements-dev.txt
copy .env.sample .env                              # then set GEMINI_API_KEY in .env
python main.py                                     # one sync run: scrape, upload the delta, log counts
python ask.py "How do I add a YouTube video?"      # ask OptiBot
python app.py                                      # chat UI on http://127.0.0.1:8000 (localhost only)
pytest                                             # 26 offline tests
```
Docker: `docker build -t kestrel-sync .` then `docker run --rm -e API_KEY=... kestrel-sync` runs one sync and exits 0.
Without `FILE_SEARCH_STORE_NAME` the job reuses (or creates) the store named `optibot-articles`.

## How it works
- **Scrape** ([scraper.py](scraper.py)): the public Zendesk Help Center API, all pages (399 articles, drafts skipped).
  The API `body` holds only the article, so there is no nav or ads to strip. BeautifulSoup cleans it
  (scripts/styles dropped, embeds → links, one-column NOTE tables → blockquotes, `<pre>` → fenced code),
  then markdownify writes ATX headings; relative links, tables and images are kept.
  Each file is `articles/<id>-<slug>.md` and starts with `# Title` and `Article URL: …`, which the bot cites.
- **Upload** ([uploader.py](uploader.py)): one document per article via the File Search API (no UI upload),
  with metadata `article_id`, `updated_at`, `content_hash` (sha256 of the Markdown).
- **Delta** ([delta.py](delta.py), [main.py](main.py)): each run lists the store's metadata and compares hashes:
  new → **added**, changed → **updated** (old version deleted only after the new one is indexed),
  same → **skipped**. The state lives in the store, so the stateless cron container needs no local files.
  Log line: `added=0 updated=0 skipped=399 removed=0 failed=0 files_embedded=0 chunks_embedded_estimate=0`.

## Chunking strategy
Whitespace chunks of **512 tokens** (the API maximum) with **100 tokens overlap**, one file per article:
a chunk holds a whole section or several steps, and the overlap keeps a step that crosses a boundary
readable. First full upload: **399 files, ~1,665 chunks**. Gemini does not report chunk counts, so the
number is computed with tiktoken using the same window (approximate: Gemini's tokenizer differs).

## Daily job and logs
[Railway](https://railway.com) cron job from [railway.toml](railway.toml): builds the Dockerfile, runs
`main.py` daily at `0 19 * * *` UTC (02:00 Vietnam time), `GEMINI_API_KEY` set as a service variable.
Railway logs need a login, so here are the schedule and the scheduled run of 24 Dec 2026, which found one
article edited upstream and re-uploaded only that one (`added=0 updated=1 skipped=398`):

![Railway run log](docs/railway-logs.png) ![Railway cron schedule](docs/railway-schedule.png)

## Assistant
The AI Studio Playground offers no File Search tool (only Google Search, URL context, code execution…),
so OptiBot is configured through the API in [ask.py](ask.py): the system prompt verbatim, `gemini-3.5-flash`,
File Search on our store. Answer to "How do I add a YouTube video?" in the local chat UI ([app.py](app.py)):

![OptiBot answer with Article URL](docs/assistant-answer.png)

## What I cut
Per-section chunking (split by `##`, title + URL repeated per section) and a public `last_run.json`
(written each run, but only inside the container). Railway runs on its 30-day trial.
