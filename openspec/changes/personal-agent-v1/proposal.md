# Personal English Agent v0.1

## Goal
A daily learning plan, using real knowledge results and verified current ProgressMe cloud extractions. The agent chooses a workload and prepares a recommended assessment without manual topic selection. Existing provider, model, source collector and scoring engine remain unchanged.

## Requirements
- GET /api/agent/today is local-only; no cloud requests on polling.
- Only current verified linked cloud extractions are eligible. A lesson must be manually confirmed completed, or a topic must have an actual nontechnical cloud assessment attempt linked to that lesson. An available catalog entry is not proof of learning.
- Rank review, practice, diagnostic, then mastered topics due after seven days. Replay knowledge events, excluding demo and technical attempts; existing stored mastery is not overwritten by the planner.
- Select at most two topics from one source lesson, five questions per topic (existing generator limits). Prefer unused existing exact-scope work; otherwise pick an unused variant. One daily plan/job per UTC date.
- Persist queued/running/ready/failed status in PostgreSQL. Claim queued work before calling generator. No automatic retries after failure or interruption. A technical-only attempt does not complete the daily plan. Existing work/knowledge/history remain unchanged.
- Automatic preparation requires one-time opt-in, can be switched off for future work; works only while the backend worker is running. One generation attempt per UTC day through this agent; direct legacy API calls are outside this guard. No paid extraction is added.
- Agent becomes default frontend tab, shows actual source/eligible/mastered counts, recommendations, job status and a direct link to existing assessment interface. Allow explicit marking of extracted lessons as studied.

## Out of scope
Autonomous ProgressMe navigation and extraction; taxonomy normalization; cross-lesson assessment generation; semantic validation; global cost budget; adaptive intervals beyond simple seven-day review; production multi-user authentication. Existing app remains localhost-only. Frontend full build must be checked with actual dependencies.
