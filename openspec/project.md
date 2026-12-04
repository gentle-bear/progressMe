# EnglishLab — agreed product direction

Personal autonomous learning agent; multiple textbooks and teachers per one student. ProgressMe is an input adapter, never the core. A single knowledge profile across all sources. Local-first modular monolith, Python/FastAPI, PostgreSQL, React/TypeScript, future PWA, Docker Compose. No external publication or credential transfer by default.

## Domain rules
- Automatic sync, analysis, test generation, evaluation, scheduling; minimal user UI.
- User completes tests, enters external scores, manually marks learning progress or mastery.
- Assessment scope is independent from purpose: date range, week/month, module/unit, lesson(s), topic, cross-book, entire completed curriculum.
- Strict threshold >80% per topic, not overall. Manual mastery does not invent a score. Later reliable assessment <=80% moves a previously mastered topic to needs_review. Track history. Proposed minimum five independent questions per topic.
- Different formats, printable PDF, error bank, revision/retention, automatic prioritization and workload management, versioned snapshots.

## First vertical slice: v0.1
- JSON inbox adapter (synthetic input), one background process, automatic per-lesson tests and single pending-work cap.
- API supports module, arbitrary period, lesson, topic, all scopes; multiple textbooks, deterministic scoring, knowledge history, manual progress, external result.
- Demo bank for three topics, optional compatible LLM provider. Multiple-choice only; structural validation and optional model review, not guaranteed semantic correctness.
- Future: actual ProgressMe adapter after discovery and permission check; automated weekly/monthly/module scheduling, independent novel retests, knowledge taxonomy, separate error bank, secure auth, migrations, PDF, service worker/PWA, durable jobs and model spend limits. No production or multi-user claims.
