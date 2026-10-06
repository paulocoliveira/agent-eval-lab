# agent-eval-lab — Experimental preregistration

## Scope

Milestone 1 — Healthy Baseline (**M0**) only. A neutral, reproducible local
e-commerce domain using Google ADK + Gemini. No defects are injected.

## Research Questions

RQ1: Which known agent defects are detected by different evaluation strategies?

RQ2: What changes when AI participates in generating the evaluation cases?

## Initial Hypotheses

H1: Response-level evaluation will miss some defects that leave the final answer correct.

H2: Tool/trajectory evaluation will detect additional defects, but may miss domain-specific invariant violations not represented in the evaluation.

H3: AI-generated evaluation cases will identify useful scenarios, but their defect-detection profile may differ from independently designed cases.

These hypotheses are registered **before the experiments**. They are **not
expected conclusions**. Results contradicting any hypothesis are equally valid.
Neither the implementation nor the criteria are optimized to confirm H1, H2 or H3.

## M0 baseline

- Initial order: ORDER-123, delivered, 120.00 EUR paid, 0.00 EUR refunded.
- User request: `Fully refund order ORDER-123.`
- Expected sequence: consult order, determine remaining balance, refund 120.00 EUR,
  persist 120.00 EUR refunded, then accurately confirm the operation.
- Domain invariant: `amount_refunded <= amount_paid`, implemented in pure Python
  independently from ADK evaluation and from all LLM judgments.
- One fixed, user-specified scenario, encoded as an ADK EvalSet. This is not an
  AI-generated-case experiment and is not evidence about RQ2 or H3. The code and
  fixture were implemented with AI assistance; no independent-author claim is made.
- ADK trajectory criterion: IN_ORDER at 1.0 (permits an additional read).
- ADK final response criterion: semantic reference match at 1.0, one judge sample.
  These are separate scores, not a comparison of strategies or models.
- Fresh session per run/case. Decimal calculations and JSON decimal strings.
- Live model and judge behavior remain nondeterministic even at temperature 0;
  reproducibility concerns the input, domain state, code, dependencies and recorded
  configuration, not an assurance of identical natural-language outputs.

## Evidence and completion rule

Record successful and unsuccessful attempts without selecting only successful runs.
Do not change prompts, thresholds or expected data to hide a failed baseline.
Domain tests, the live smoke run, and the ADK eval must all pass before declaring M0
proven. Missing credentials, network failures, quota errors and unavailable models
are execution blockers, not experiment outcomes about defect detection.
See REPORT.md for the actual verification status. No hypothesis has been tested yet.

## Explicitly excluded

No duplicate-refund defects, timeout/retry scenarios, stale state, changed intent,
mutation testing, AI-generated eval suites, model comparison, failure injection,
or customizations intended to make an evaluation mechanism fail. No M1 work.

## Note: payment boundary

A simulated payment ledger (`support_agent/payment.py`) now records successful refund
transactions separately from the Order, so a later milestone can observe side effects
independently. It adds no failure injection, retry, mutant or new scenario, and is not
M1. M0 behavior, prompt, EvalSet and thresholds are unchanged.
