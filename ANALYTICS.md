# End-User Flow & AI-Powered Data Analytics

This document does two things the TTB team asked about: it walks the **end-user
flow** an agent actually experiences, and it lays out how **AI ties into data
analytics** on top of this tool — turning thousands of routine verifications
into compliance intelligence for leadership, without weakening the privacy and
Zero Trust posture in `COMPLIANCE.md`.

## Part 1 — End-user flow review

### The agent's journey today (single label)
1. **Land on a clean screen.** One purpose, two tabs ("Check One Label" /
   "Check Many Labels"), a live service-status dot. Nothing to configure.
2. **Step 1 — drop the image.** Drag-and-drop or click; an instant thumbnail
   confirms the right file. (Addresses Jenny's "photographed at an angle" pain:
   the model is told to read imperfect images and flag genuinely unreadable
   ones for review rather than guessing.)
3. **Step 2 — type the application fields.** Brand is required; the rest
   optional. Big inputs, real placeholder examples.
4. **One green button.** A spinner shows work in progress; results return in a
   few seconds (the hard 5-second bar from the vendor-pilot lesson).
5. **Read the verdict.** A color-coded banner (Pass / Fail / Needs Review) then
   one card per field with a plain-English reason and a side-by-side
   "Application vs Label" comparison — so the agent sees *exactly* what differs,
   e.g. `Stone's Throw` vs `STONE'S THROW` shown as a match-with-note.
6. **Act.** Approve, or use the specific reason (e.g. "GOVERNMENT WARNING must
   be all caps") to send the filer a precise correction.

### Batch flow (peak season — Janet's 200-300 dumps)
Select many images → a table (or paste-from-spreadsheet) for the per-file
fields → one button → a summary strip (passed / failed / need-review counts)
over a per-file results table. The agent triages the reds, not the greens.

### Friction points this surfaces (and where analytics helps)
- Agents repeat the same rejections (warning formatting, ABV mismatches) over
  and over with no system memory of *which* problems are most common.
- Leadership has **no aggregate view**: how many labels, how fast, what's
  driving rework, how much agent time is being saved.
- There's no early signal when a **specific importer** floods the queue with the
  same defect.

Those gaps are exactly what an analytics layer closes.

## Part 2 — How AI ties into the data analytics

### Principle: the decisions are the dataset
Once the tool verifies at volume, the *aggregate of its verdicts* is itself
high-value compliance intelligence. We capture that aggregate as **metadata
only** — verdict, per-field verdict, beverage class bucket, processing time,
timestamp. **Never** brand names, label text, application values, or images.
This keeps the analytics layer inside the no-PII posture (NIST 800-53 AU-3,
privacy minimization) and is enforced in code (`app/analytics.py`) and tested
(`tests/test_analytics.py` asserts the event object carries no content fields).

### Three layers of AI value

**1. Descriptive — what happened (built, working today).**
`/api/analytics/summary` returns throughput, pass/fail/review split, **per-field
problem rates** (which field drives the most rejections), latency percentiles
with a "within 5s" rate that ties straight to the program's responsiveness bar,
and an estimated agent-minutes-saved figure. This is the BI backbone.

**2. Generative — what it means (built, working today).**
`/api/analytics/insight` feeds that aggregate table to Claude and gets back a
4-6 sentence **plain-language briefing for a non-technical director**: the
headline split, the single biggest rejection driver with a plausible
operational reason, whether the 5-second bar is met, and one grounded
recommendation. It degrades gracefully to a deterministic narrative offline or
without an API key, so it always works in a demo. *This is the literal "tie AI
into data analytics" ask: the model reads the numbers and writes the memo.*

**3. Predictive & proactive — what's next (roadmap).**
With a longer event history the same data supports:
- **Anomaly / spike detection** — flag when a field's failure rate jumps or one
  filer suddenly submits many identical defects (catch a bad batch early).
- **Filer-level guidance** — "Importer X fails the warning check 60% of the
  time" → targeted education that reduces future rework at the source.
- **Workload forecasting** — seasonality in volume to plan staffing for peak.
- **Reviewer assist** — cluster the free-text reasons to propose new check
  rules the engine should add (a feedback loop from analytics back into the
  verification logic).

### Where this plugs into the architecture
The collector is opt-in (`ANALYTICS_ENABLED`, off by default) and emits each
outcome as a structured metric log line **as well as** holding a bounded
in-memory window for the live endpoints. In production that same line flows to
the agency's existing log/BI pipeline (the data lake, a dashboard like
Grafana/Power BI, or a notebook) — so analytics scales horizontally without
this service owning a database, keeping the container stateless and the Zero
Trust boundary simple.

### Compliance alignment (important)
- **Metadata only**, enforced and tested — no new PII, no new retention duty.
- **Opt-in and access-gated** — the endpoints 404 when disabled and require a
  bearer token when auth is on (AC-3).
- **Auditable** — every outcome is a structured, correlatable log record
  (AU-2/AU-3).
- **Human-in-the-loop preserved** — analytics informs leadership and targets
  guidance; it never auto-approves or replaces an agent's determination.

## Phased roadmap
1. **Now (prototype):** descriptive summary + AI briefing endpoints (done).
2. **Next:** a dashboard view (live tab or an agency BI tool) reading the
   summary; nightly AI briefing emailed to supervisors.
3. **Then:** anomaly detection + filer-level rework reports.
4. **Later:** analytics-driven suggestions for new verification rules, closing
   the loop from outcomes back into the engine.

> 📊 **Diagrams:** see [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all 8 architecture & flow charts (request flow, verification logic, batch, Zero Trust topology, end-user flow, analytics pipeline, agent architecture, records data model).
