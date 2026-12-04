# Adaptive Learning v0.1

- The agent SHALL derive review dates from real knowledge events, excluding demo and technical attempts.
- Mastery SHALL follow the existing strict >80% rule, with at least five items, or manual confirmation.
- Successful independent works on different UTC days SHALL extend review intervals 7, 14, 30, 60 days. Repeated works SHALL NOT extend the interval.
- A qualifying failed assessment SHALL reset the interval and make the topic due. A small sample SHALL NOT change the mastery or review date.
- The planner SHALL continue using only eligible topics from current extracted lessons.
- GET /api/agent/today SHALL expose adaptive review status and dates without calling the LLM.
- Daily generation cap and no-auto-retry rules SHALL remain unchanged.
- Existing database tables SHALL remain unchanged.

Limits: exact topic identity, not semantic normalization; fixed intervals, not a calibrated memory model; structural question validation only.
