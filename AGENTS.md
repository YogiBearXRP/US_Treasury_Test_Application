# How AI Agents Could Be Built Into This Workflow

The current prototype already uses AI for one step (reading the label). This
document sketches how the same workflow could grow into a small **multi-agent
system** — several bounded, single-responsibility AI workers coordinated by an
orchestrator, with a human compliance agent kept in the loop on every
consequential decision. See the diagram in `docs/DIAGRAMS.md` (#7) and below.

The guiding idea: **don't build one big "AI that reviews labels." Build several
small agents that each do one job well, are individually testable, and hand off
to a human at the exact moment judgment is required.** That mirrors how the TTB
team already works and keeps the system auditable and Zero-Trust-friendly.

## The agents

**Orchestrator agent** — the front door. Receives a single label or a 300-label
batch, routes work to the specialists, enforces retries and the 5-second SLA,
and decides what goes to a human. Owns no compliance logic itself.

**Image-Quality agent** *(Jenny's pain point)* — inspects the photo first. If
it's glared, angled, or blurry, it attempts a de-skew/enhance; if it's still
unreadable, it short-circuits to the human with "request a better image"
instead of letting downstream agents guess.

**Extraction agent** — today's vision step: turns the (now clean) image into
structured fields, verbatim.

**Regulation agent (RAG)** — retrieves the *current* applicable rules (27 CFR
text, TTB guidance) and grounds the verification agent, so checks stay correct
as regulations change without redeploying logic. Retrieval-augmented, citeable.

**Verification agent** — the decision engine: applies the deterministic rules
(the pure functions already in `verification.py`) plus grounded judgment for the
fuzzy cases, producing per-field verdicts. Deterministic core + AI only where
judgment is genuinely needed.

**Correction-drafting agent** — when a label fails, drafts the precise,
plain-language notice to the filer ("GOVERNMENT WARNING must be all caps"),
ready for the human to review and send. (This is the `Copy correction` button in
the UI, promoted to an agent that writes the full message.)

**Insights agent** — aggregates the metadata-only outcomes into the leadership
briefing already prototyped at `/api/analytics/insight`, and on the roadmap,
flags anomalies and repeat-offender filers.

## How they work together
1. Orchestrator receives the work and calls the **Image-Quality** agent.
2. Clean images go to **Extraction**; unreadable ones go straight to the human.
3. **Verification** judges the fields, grounded by the **Regulation** agent.
4. Clean passes return immediately; failures go to the **Correction-drafting**
   agent; ambiguous cases go to the **human compliance agent**, who makes the
   final determination.
5. Every decision is logged (metadata only) and feeds the **Insights** agent.

## Why this shape (and how it honors the guidelines)
- **Human-in-the-loop by design** — agents assist and draft; a person makes
  every consequential call. The tool never auto-approves.
- **Bounded + testable** — each agent has one job and a narrow tool surface, so
  it can be unit-tested and evaluated independently (and swapped/upgraded).
- **Zero Trust & auditable** — the same guardrails already in the app apply to
  every agent: authentication, rate limiting, no PII, and a full audit trail.
  An orchestrator with least-privilege tool access is far easier to authorize
  than a monolithic black box.
- **Graceful degradation** — if a specialist fails, the orchestrator routes to a
  human rather than producing a wrong answer; the core verification still runs
  deterministically without the AI niceties.
- **Incremental** — this isn't a rewrite. Each agent is an increment on top of
  the working prototype: Image-Quality and Correction-drafting are the highest-
  value next steps, and the Insights agent already exists in prototype form.

## Build order (recommendation)
1. Promote the existing extraction + verification into named agents behind an
   orchestrator interface (no behavior change, just structure).
2. Add the **Image-Quality** agent — directly removes the "reject for bad photo"
   rework Jenny described.
3. Add the **Correction-drafting** agent — turns every failure into a
   ready-to-send filer notice.
4. Add the **Regulation (RAG)** agent — future-proofs the rules.
5. Mature the **Insights** agent into anomaly detection and filer reports.

Each step is independently shippable, independently testable, and keeps a human
firmly in control of the determination.
