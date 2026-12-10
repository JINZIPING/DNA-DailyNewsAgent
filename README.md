# DNA Daily News Agent CLI

A `dailynews` command-line tool for collecting AI news, ranking recent stories, summarizing them with an LLM, rendering an email, and sending it through Resend.

The v1 prototype is kept at [`JINZIPING/DNA-DailyNewsAgent-V1`](https://github.com/JINZIPING/DNA-DailyNewsAgent-V1).

## Pipeline

```text
collect sources -> normalize -> dedupe -> rank -> summarize -> render email -> send
```

There is no database in the current version. Each run writes JSON/HTML artifacts under the output path you choose, which fits the current one-shot daily brief workflow.

## Setup

Install the project as a local CLI tool with `uv`:

```bash
uv tool install --editable .
dailynews --help
```

If `dailynews` is not found after installation, run `uv tool update-shell`, restart the shell, and try again.

Create a local environment file:

```bash
cp .env.example .env
```

Required environment variables:

```text
RESEND_API_KEY=
AGENTMAIL_API_KEY=
AGENTMAIL_INBOX_ID=
RSSHUB_GITHUB_ACCESS_TOKEN=
OPENROUTER_API_KEY=
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=deepseek/deepseek-v4-flash
DAILYNEWS_RECIPIENT=
```

`RSSHUB_GITHUB_ACCESS_TOKEN` is passed into the one-time RSSHub Docker container as `GITHUB_ACCESS_TOKEN` for GitHub routes.

## Run Locally

Prepare ranked stories:

```bash
dailynews prepare \
  --sources config/sources.json \
  --hot-words config/ranking.json \
  --since-hours 24 \
  --fallback-hours 120 \
  --min-items 7 \
  --min-sources 2 \
  --max-per-source 3 \
  --limit 12 \
  --out output/ranked.json \
  --stats-out output/source-stats.json \
  --state state/source-health.json
```

Generate and send the email:

```bash
dailynews summarize --in output/ranked.json --out output/brief.json --max-items 12
dailynews render-email --in output/brief.json --out output/brief.html --stats output/source-stats.json
dailynews send-email --brief output/brief.json --html output/brief.html --to "$DAILYNEWS_RECIPIENT"
```

`send-email` sends to `--to` (default `$DAILYNEWS_RECIPIENT`) plus `$DAILYNEWS_EXTRA_RECIPIENTS`. With `--test-recipient` (or `$DAILYNEWS_TEST_RECIPIENT`) it sends only to that one address, ignores both recipient settings, and prefixes the subject with `[TEST]`.

`prepare` prints a per-source table (fetched, after dedupe, selected, error, duration, consecutive zero-item days) and writes it to `--stats-out` as JSON plus a Markdown copy. `--state` keeps a dated per-source history across runs; a source with 0 items for `--alert-after-days` (default 3) days is flagged in the table, the Actions job summary, and a footer line of the email.

`prepare --sent state/sent.json` drops every URL sent in the last 14 days before ranking, in every window, and prints the window it used. After a successful send, `record-sent --brief output/brief.json --state state/sent.json` stores the brief's URLs; it never writes when a test recipient is set.

Network calls to RSS feeds, OpenRouter and Resend retry transient failures up to 3 times with exponential backoff. A failing source is skipped for the day. If OpenRouter still fails, the brief is sent as a headline list without LLM summaries.

Run the unit tests:

```bash
uv run python -m unittest discover -s tests
```

Useful source checks:

```bash
dailynews agentmail-fetch --limit 25 --metadata-only
dailynews rss-fetch --url https://openai.com/news/rss.xml --limit 10
dailynews rsshub-fetch rsshub://anthropic/research --limit 10
```

## Configuration

Runtime sources live in [`config/sources.json`](./config/sources.json).

Supported source types:

- `rss`: direct RSS 2.0 or Atom feed.
- `rsshub`: starts a temporary local RSSHub Docker container and fetches the route.
- `agentmail`: reads inbound newsletter messages from AgentMail.
- `tavily`: runs the `queries` of the source against the [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search) (basic depth, last day). Each query sets `max_items`, and optionally `topic` (`general` or `news`) and `include_domains`. At most 15 queries may be enabled in total, one credit each, to stay inside the free tier. Without `TAVILY_API_KEY` the source is skipped with one log line.

Human-readable source notes live in [`docs/sources.md`](./docs/sources.md).

Ranking hot words live in [`config/ranking.json`](./config/ranking.json). Increase a term's weight to push matching stories higher.

Each source can set `max_items` (how many of its newest items are fetched and may enter ranking; the older `limit` key is still read) and `max_selected` (how many of its items may enter the brief, default 2). `max_items` only limits what is fetched and ranked; `max_selected` is what limits a source's daily items in the brief.

AgentMail sources can define `exclude_subject_prefixes` to filter signup, verification, welcome, and test messages before ranking.

## Agent Skill

Agent-facing CLI instructions live in [`skills/dailynews/SKILL.md`](./skills/dailynews/SKILL.md).

Use this file when you want another AI agent to operate the project without rediscovering the workflow. It tells the agent how to run the daily brief pipeline, check individual sources, preserve the source/ranking config boundaries, and report results without exposing secrets.

## GitHub Action

Workflow: [`.github/workflows/daily-brief.yml`](./.github/workflows/daily-brief.yml)

Triggers (the only ones; push and pull request events never send email):

- Daily at `00:17 UTC`, which is `08:17` China Standard Time / Singapore Time.
- Manual `workflow_dispatch`, with an optional `test_recipient` input:

```bash
gh workflow run daily-brief.yml --ref <branch> -f test_recipient=you@example.com
```

A test run sends only to `test_recipient` with a `[TEST]` subject; the real recipient secrets are not passed to the send step.

Unit tests run in a separate [`tests.yml`](./.github/workflows/tests.yml) workflow on pushes to `main` and on pull requests. It uses no secrets and cannot send email.

[`keepalive.yml`](./.github/workflows/keepalive.yml) commits a timestamp to `.github/keepalive` once a month so GitHub does not disable the daily schedule after 60 days without repository activity.

Required Actions secrets:

```text
RESEND_API_KEY
AGENTMAIL_API_KEY
AGENTMAIL_INBOX_ID
RSSHUB_GITHUB_ACCESS_TOKEN
OPENROUTER_API_KEY
OPENROUTER_BASE_URL
OPENROUTER_MODEL
DAILYNEWS_RECIPIENT
TAVILY_API_KEY               (optional, enables the tavily source)
DAILYNEWS_EXTRA_RECIPIENTS   (optional, comma-separated)
```

The workflow uploads generated artifacts from `output/` (including `source-stats.json`) for seven days, appends the per-source table to the job summary, and carries `state/` (`source-health.json`, `sent.json`) between runs with `actions/cache`.

## Project Layout

```text
src/dailynews/
  core/          pipeline policy and shared models
  ingest/        RSS, RSSHub, AgentMail collection
  normalize/     source records to common item schema
  rank/          dedupe and scoring
  summarize/     OpenRouter-backed brief generation
  publish/       email rendering and Resend delivery
  cli.py         command entrypoint

config/
  sources.json   runtime source list
  ranking.json   hot-word ranking config

docs/
  sources.md     human-editable source registry

skills/
  dailynews/      agent-facing CLI instructions
```
