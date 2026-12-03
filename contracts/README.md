# Contracts

Machine-checked rules of engagement, copied verbatim from
[`BradKhan/open-ASS`](https://github.com/BradKhan/open-ASS) (`contracts/`).

- `task.schema.json` — required before work starts: `canonical_issue`, `risk`, `intent`,
  `acceptance`, `max_attempts`, `budget_usd`.
- `evidence.schema.json` — required on completion: `commit_sha`, `run_id`, `observed_at`,
  `checks`. Agent-reported, never trusted CI.

The portable artifact this repo produces is a *context pack*
(`schemas/context-pack.v1.schema.json`, on the implementation branch), not a task.
These two schemas govern the work, not the output.

Enforced by `scripts/verify.sh`.
