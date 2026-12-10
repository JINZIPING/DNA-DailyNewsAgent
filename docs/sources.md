# Source Registry

Human-readable registry of the configured sources.

This table mirrors [`config/sources.json`](../config/sources.json), which is the runtime config. Keep both in sync when adding, disabling or removing a source.

| ID | Type | Name | URL | Enabled | Max items | Max selected | Topics | Notes |
| --- | --- | --- | --- | --- | ---: | ---: | --- | --- |
| agentmail-inbox | email | AgentMail Inbox | env:AGENTMAIL_INBOX_ID | yes | 50 | 2 | newsletters | Inbound newsletter collector; uses `AGENTMAIL_API_KEY` |
| ai-era-baai | rss | 新智元 / AI Era | https://link.baai.ac.cn/@AI_era.rss | yes | 50 | 2 | ai, cn-ai | Mastodon RSS feed; posts link to BAAI Hub articles. Chinese hot words in `config/ranking.json` |
| anthropic-research-rsshub | rsshub | Anthropic Research | rsshub://anthropic/research | yes | 50 | 2 | ai, anthropic, research | Requires one-time/local RSSHub |
| github-trending-daily | rsshub | GitHub Trending Daily | rsshub://github/trending/daily/any | yes | 25 | 2 | development, trending | Requires one-time/local RSSHub and `RSSHUB_GITHUB_ACCESS_TOKEN` |
| openai-news | rss | OpenAI News | https://openai.com/news/rss.xml | yes | 20 | 1 | ai, openai, research | Official OpenAI RSS feed; capped at 1 selected item |
| latent-space | rss | Latent Space | https://www.latent.space/feed | yes | 50 | 2 | ai, agents, newsletter | AI engineering/newsletter feed |
| hugging-face-blog | rss | Hugging Face Blog | https://huggingface.co/blog/feed.xml | yes | 50 | 2 | ai, ml, research | Official Hugging Face blog |
| last-week-in-ai | rss | Last Week in AI | https://lastweekin.ai/feed | yes | 50 | 2 | ai, newsletter | AI news podcast/newsletter; roughly biweekly |
| ai-weekly | rss | AI Weekly | https://aiweekly.co/feed | yes | 10 | 2 | ai, agents, research, policy, newsletter | Tracks what AI experts are reading and sharing; publishes three times per week |
| google-deepmind | rss | Google DeepMind | https://deepmind.google/blog/rss.xml | yes | 20 | 2 | ai, google, gemini, research | Official DeepMind blog: Gemini model launches and research |
| google-ai-blog | rss | Google AI Blog | https://blog.google/technology/ai/rss/ | yes | 20 | 2 | ai, google, gemini | Google Keyword AI section: Gemini app/API product news |
| anthropic-news-mirror | rss | Anthropic News | https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml | yes | 15 | 2 | ai, anthropic | Community-generated mirror of anthropic.com/news (Olshansk/rss-feeds); Anthropic has no official RSS |
| anthropic-engineering-mirror | rss | Anthropic Engineering | https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml | no | 10 | 1 | ai, anthropic, engineering | Community-generated mirror of anthropic.com/engineering; stale since Nov 26, replaced by `claude-dev-blog` |
| claude-dev-blog | rss | Anthropic Engineering (claude.dev) | https://claude.dev/rss.xml | yes | 10 | 1 | ai, anthropic, engineering, agents | Official claude.dev blog, where Anthropic engineering posts live now. Timestamps are 12:00 GMT, not publish time |
| claude-changelog-mirror | rss | Claude Changelog (mirror) | https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_claude_changelog.xml | yes | 10 | 1 | ai, anthropic, changelog | Community-generated mirror of claude.com/changelog (Olshansk/rss-feeds); the official feed lags. Third-party feed, can break |
| tavily-search | tavily | Tavily Search | env:TAVILY_API_KEY | yes | 25 | 2 | ai, agents, anthropic | Search API, not a feed; five basic searches a day (1 credit each, last 24h): the Alignment Science Blog (alignment.anthropic.com, no RSS) and agent-infra topics. Queries live in `config/sources.json` (max 15 enabled). Skipped when `TAVILY_API_KEY` is unset |
| anthropic-research-mirror | rss | Anthropic Research (mirror) | https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_research.xml | no | 10 | 2 | ai, anthropic, research | Fallback for `anthropic-research-rsshub`, disabled; same weight (25). See below |
| langchain-blog | rss | LangChain Blog | https://www.langchain.com/blog/rss.xml | yes | 5 | 1 | agents, frameworks | LangChain/LangGraph/LangSmith; high volume, so `max_items` is small |
| codex-changelog | rss | Codex Changelog | https://developers.openai.com/codex/changelog/rss.xml | yes | 15 | 1 | agents, coding, openai | Codex release notes; redirects to learn.chatgpt.com |
| mcp-blog | rss | Model Context Protocol Blog | https://blog.modelcontextprotocol.io/index.xml | yes | 10 | 2 | agents, mcp | Official Model Context Protocol blog; low volume |
| cursor-changelog | rss | Cursor Changelog | https://cursor.com/changelog/rss.xml | yes | 10 | 2 | agents, coding | Official Cursor changelog; low volume |
| simon-willison | rss | Simon Willison | https://simonwillison.net/atom/everything/ | yes | 10 | 1 | ai, agents, coding | Atom feed; high volume commentary on AI tools |
| claude-code-releases | rss | Claude Code Releases | https://github.com/anthropics/claude-code/releases.atom | no | 5 | 1 | agents, coding, anthropic | Atom feed of GitHub releases; disabled, too noisy for the main ranking |
| hacker-news-topstories | api | Hacker News Top Stories | https://hacker-news.firebaseio.com/v0 | no | 50 | 2 | tech, ai, programming | v1 source; API adapter not ported yet |

## Switching Anthropic Research to the mirror

`anthropic-research-rsshub` has gone empty before (no items for 33 days in autumn 2026). If it keeps returning 0 items, for example when the zero-day alert fires, switch to the mirror: set `"enabled": true` on `anthropic-research-mirror` and `"enabled": false` on `anthropic-research-rsshub` in `config/sources.json`, and flip `Enabled` in both rows here. Keep only one of the two enabled; they carry the same articles. If GitHub Trending is also dropped, the RSSHub/Docker step can go entirely.

## CRUD Notes

- Add a source by adding it to `config/sources.json` and a row here.
- Disable a source with `"enabled": false` in `config/sources.json` and `Enabled` = `no` here.
- Update source metadata in both places.
- Remove a source from `config/sources.json`, `SOURCE_WEIGHTS` in `src/dailynews/rank/scoring.py`, and this table.
