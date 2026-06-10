# Approach, Decisions & Trade-offs

This document explains how the prototype was built, why, and where its limits are. It maps directly to the stakeholder interviews in the brief.

## What the stakeholders asked for, and how it's addressed

**Sarah (Deputy Director) — "5 seconds or nobody uses it."**
The previous vendor's 30–40s latency killed adoption. Two choices keep this fast: (1) the default model is **Claude Haiku**, the quickest vision-capable model; (2) every uploaded image is **downscaled to ≤1568px** before the vision call, which is the largest dimension the model uses anyway, so we don't pay to upload 12-megapixel phone photos. A single label typically returns in a few seconds.

**Sarah — "Something my 73-year-old mother could use."**
The UI is deliberately plain: two big tabs (*Check One Label* / *Check Many Labels*), numbered steps, large high-contrast type and buttons, federal-blue styling, and a single obvious green action button per screen. Results lead with a color-coded **Pass / Fail / Needs Review** banner, then a simple table. No menus, no jargon, no hunting for buttons.

**Sarah / Janet — "Importers dump 200–300 applications at once."**
The batch tab accepts many images at once and shows a per-file table for the application data (or paste-from-spreadsheet to fill it in bulk). The backend processes them concurrently and returns a per-file results table with a roll-up count. Batch size and concurrency are configurable.

**Jenny (Junior Agent) — "The warning has to be *exact*, and `GOVERNMENT WARNING:` must be all-caps."**
The Government Warning check is intentionally the strictest part of the engine. It compares the body **word-for-word** (whitespace-insensitive) against the 27 CFR 16.21 text and **requires the prefix to be in all capital letters** — so the real-world "Government Warning" title-case rejection Jenny described is caught, and the tool tells the agent exactly which word first diverges.

**Dave (Senior Agent) — "`STONE'S THROW` vs `Stone's Throw` is obviously the same thing. You need judgment."**
Brand and class/type comparison treats **capitalization-only and punctuation-only differences as a match** (with a note explaining why), so Dave isn't fighting false mismatches. When two values are *very* similar but not clearly identical, the field is marked **Needs Review** rather than auto-deciding — the tool assists the agent, it never overrules them.

**Jenny — "Labels are often shot at an angle, with glare."**
The extraction prompt explicitly tells the model to read angled/glare images as best it can and to set a `legible: false` flag plus a note when the image quality is genuinely too poor — which surfaces as *Needs Review* rather than a silent wrong answer.

**Marcus (IT) — "Our firewall blocks a lot of outbound domains; standalone prototype; don't store anything sensitive."**
The app is a single self-contained service with **one** outbound dependency (the Anthropic API) — no scattered ML endpoints to get firewalled. It's standalone with **no COLA integration** and **no persistence**: images are processed in memory and discarded, nothing is written to disk or a database, which sidesteps the PII/retention concerns for a prototype.

## Key technical decisions

**FastAPI + a no-build vanilla-JS frontend.** Python keeps the verification logic readable for reviewers; the frontend is plain HTML/CSS/JS served as static files, so there's no build toolchain to install or break.

**The verification engine is pure functions, separate from the AI.** `verification.py` has no I/O and no model calls. That makes the compliance rules fully unit-testable and means the AI extractor can be swapped or upgraded without touching the logic that decides pass/fail.

**Pluggable extractor with a deterministic mock.** `get_extractor()` returns either the real `ClaudeExtractor` or a `MockExtractor` that reads ground-truth fields embedded as PNG metadata in the generated sample labels. This lets the entire pipeline — including the API and batch path — run and be tested **with no API key and no network**, which matters for CI and for reviewers who want to try it offline.

**Robust numeric/text normalization.** ABV is parsed from `%`, `Alc./Vol.`, or `Proof`; net contents are normalized to milliliters across mL/cL/L/oz; curly quotes and unicode are NFKC-normalized so typography never causes a false mismatch.

## Testing

51 automated tests run on the mock extractor (no API key): parsing edge cases, the brand-name nuance, ABV/proof logic, the strict warning check, overall-verdict rules, and the API including batch and error paths. A set of six generated sample labels covers the compliant case plus each failure mode (ABV mismatch, title-case warning, missing warning, reworded warning, case-only brand difference).

## Known limitations & trade-offs (prototype scope)

- **No persistence or audit log.** Nothing is stored, by design for a prototype. A production system would need a record of each decision for compliance/audit.
- **No authentication.** Anyone with the URL can use it. Production would sit behind agency SSO.
- **Single-region beverage rules.** The class/type and ABV checks are general; the prototype does not encode every beverage-specific exemption (e.g. ABV-optional cases for certain wines/beers) or non-English label rules.
- **Extraction accuracy depends on the vision model.** Genuinely unreadable images are flagged for human review rather than guessed at, but the model can still misread unusual fonts; that's why ambiguous results route to a human.
- **Upload size/type are enforced per-file**, but there is no ingress body-size middleware — fine for a prototype, worth adding at the gateway in production.
- **Batch application data is keyed by filename**, which assumes filenames are unique within a batch.

> 📊 **Diagrams:** see [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all 8 architecture & flow charts (request flow, verification logic, batch, Zero Trust topology, end-user flow, analytics pipeline, agent architecture, records data model).
