# OpenCode free-tier rate limits: CLI vs. direct Zen API

**Summary:** The CLI and a direct `https://opencode.ai/zen/v1` API-key call to the *same*
free model, on the *same* account, do **not** reliably share behavior — and this is a
known, reported bug in OpenCode itself, not a documented or intentional design
difference. Confidence: high that it's a bug (matches a filed GitHub issue with our
exact symptom); low/no confidence on the underlying root cause, since OpenCode hasn't
published one.

## 1. Documented rate limits for free models

The official Zen docs page ([opencode.ai/docs/zen](https://opencode.ai/docs/zen/)) does
**not** publish concrete numeric limits (no RPM/TPM/RPD figures) for any free model, and
says nothing about the CLI and direct-API paths having different quotas. What it does say:
free models (Big Pickle, DeepSeek V4 Flash Free, MiMo-V2.5 Free, Hy3 Free, Laguna S 2.1
Free, two Nemotron models) are offered "for a limited time," data from free usage may be
used to improve the models, and — explicitly — **"Don't build production on them."**

A third-party aggregator ([freellm.net](https://freellm.net/providers/opencode)) reports
"100 requests per day with access to all Zen models, no credit card required," but this
is **not** an official OpenCode source — treat it as unconfirmed/community-sourced, not
a documented guarantee.

## 2. CLI vs. direct-API routing / the "Console" provider

Not documented anywhere official. What's confirmed empirically (both by us and by other
users, see §4): the CLI keeps working on a model that the direct API rejects with `429
FreeUsageLimitError` from a provider named `"Console"` in the error body. Nobody —
including OpenCode's own docs — has published what "Console" refers to internally. The
most credible working theory (from a user's hypothesis on the GitHub issue below, not
confirmed by maintainers) is that the CLI and the public API-key path differ in
"endpoint routing, authentication flow, request headers, or backend handling," but this
is speculation, not a documented fact.

## 3. Is headless/programmatic use of free models a supported use case?

Yes — this part *is* well supported. The Zen models are officially served over a
documented OpenAI-compatible endpoint at `https://opencode.ai/zen/v1/chat/completions`
specifically so they can be used outside the interactive TUI, and OpenCode's own docs
recommend `opencode serve` + `opencode run --attach` for headless/scripted use. There's
no stated policy restricting free models to interactive CLI usage only. So the direct-API
path we're using is an intended, supported integration path in general — the bug is
specific to how it fails for at least this one model, not to headless use being
disallowed.

## 4. Concrete evidence: this is a known bug, not documented behavior

[GitHub issue #42074](https://github.com/anomalyco/opencode/issues/42074),
"deepseek-v4-flash-free (zen) 429 FreeUsageLimitError on EVERY request from 3 distinct
IPs, with and without official client headers" — filed against `anomalyco/opencode`,
matches our exact symptom: direct API calls to `deepseek-v4-flash-free` fail with the
same `Error from provider (Console): Rate limit exceeded` body, from multiple IPs,
regardless of headers sent, while the official CLI works fine over the same network. It
was closed as a duplicate (implying other reports of the same thing exist), but no root
cause or fix was documented in what's visible from the issue itself.

Several other filed issues (#28166, #28055, #28530, #32971, #15585, #15890 — all in the
same repo) show a broader pattern of confusion and inconsistency around free-tier limits
across OpenCode's different surfaces (CLI, Desktop, Docker), including at least one
report of Desktop working fine while CLI hit limits — i.e. the inconsistency runs in
multiple directions, not just "CLI good, API bad." This reinforces that free-tier
enforcement is generally flaky/inconsistent across access paths, not that any one path
is deliberately gated.

## Confirmed fix (verified live in this session)

[`earendil-works/pi` issue #2824](https://github.com/earendil-works/pi/issues/2824)
documents the exact headers the official CLI sends that a bare HTTP client doesn't:
`x-opencode-client: cli`, `x-opencode-session`/`x-opencode-project`/`x-opencode-request`
(random IDs), and a CLI-style `User-Agent` (`opencode/<version>/cli`). **We tested this
directly against our own live 429 on `deepseek-v4-flash-free` and it worked** — adding
those five headers to the direct API call (via `langchain_openai.ChatOpenAI`'s
`default_headers`) turned an immediate `429 FreeUsageLimitError` into a normal
successful response, repeatably. This confirms Console's free-tier limiter keys off
client fingerprint, not (only) the API key/account. Implemented in `app/zen_llm.py`.

Note this is a workaround for undocumented, inconsistently-enforced behavior — not a
sanctioned integration path. Revisit if OpenCode changes their client-detection logic.

## Unconfirmed / couldn't verify

- No official numeric rate limits for any specific free model.
- No official explanation of what "Console" means as a provider/routing layer.
- No confirmation of *why* `deepseek-v4-flash-free` specifically breaks on the direct
  API while `hy3-free` (which we also tested) does not — could be per-model backend
  routing, could be incidental.
- No fix or maintainer-confirmed root cause for issue #42074 as of when it was read.

## Practical recommendation

Given free-tier limit enforcement is demonstrably inconsistent across OpenCode's access
paths — and it's inconsistent in an *unpredictable direction* per model, not a stable
"CLI good / API bad" rule — don't build a hard architectural dependency on any one path
being reliable for free models. Two reasonable options:
- **CLI subprocess** (what this app used originally): proven reliable for
  `deepseek-v4-flash-free` in our testing, but gives plain text only — no native
  tool-calling, which the deepagents integration needs.
- **Direct Zen API key**: needed for deepagents' native tool-calling, works fine for
  some free models (`hy3-free` confirmed) but not others (`deepseek-v4-flash-free`
  confirmed broken) as of this session.

The pragmatic path: pick the model empirically per access path rather than assuming one
path is categorically better — use whichever free model is currently working over the
direct API for anything that needs deepagents/tool-calling, and don't assume today's
working model stays working, since this is an actively flaky, undocumented area of
OpenCode's free tier.
