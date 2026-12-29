# Crawler and format sources

The user-agent list and crawler claims should be rechecked against vendor documentation when updated. User-agent strings and behavior can change; robots.txt is not access control.

| Vendor / format | Primary source | What this project uses it for |
|---|---|---|
| OpenAI bots | [OpenAI bots](https://platform.openai.com/docs/bots) | Distinguishes GPTBot (training), OAI-SearchBot (search), and ChatGPT-User (user-triggered fetch). |
| Anthropic crawlers | [Anthropic crawler and site-owner guidance](https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler) | ClaudeBot, Claude-SearchBot, Claude-User; notes robots policy and Crawl-delay behavior. |
| Perplexity bots | [Perplexity crawlers](https://docs.perplexity.ai/guides/bots) | Separates PerplexityBot search crawling from Perplexity-User fetches. |
| Google crawlers | [Google crawler overview](https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers) | Google-Extended is a robots token for generative-AI use; Googlebot search crawling is separate. |
| Robots semantics | [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309) | Uses Protego for robots matching; robots directives are requests to compliant crawlers, not security boundaries. |
| llms.txt | [llmstxt.org proposal](https://llmstxt.org/) | Checks the proposed H1, summary blockquote, and link structure. This is a proposal, not a formal RFC. |
| Markdown discovery | [llmstxt.org Markdown links](https://llmstxt.org/) | Reports `rel="alternate" type="text/markdown"` and `rel="describedby"` discovery signals. |

The scanner does not claim that all vendors honor every directive identically. It reports policy as declared and does not verify crawler IP ranges, signatures, indexing, or citation outcomes.
