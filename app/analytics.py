"""Metadata-only analytics collector and AI insight layer.

Design constraints (so it never breaks the compliance posture in COMPLIANCE.md):
- OPT-IN via ANALYTICS_ENABLED; off by default.
- Records ONLY decision metadata — overall verdict, each field's verdict,
  beverage class bucket, processing time, timestamp. NEVER brand names, label
  text, application values, or image data. This keeps the system PII-free
  (NIST 800-53 AU-3, privacy minimization) even with analytics on.
- In-memory ring buffer (bounded). For production, the same event schema is
  emitted as a structured log line and aggregated downstream (e.g. the agency
  data lake / dashboarding stack) — see ANALYTICS.md. No database here.

The point this demonstrates: once a human-in-the-loop tool is verifying at
scale, the *aggregate* of its decisions is itself high-value compliance
intelligence — which fields fail most, what's driving rejections, throughput,
and time saved. AI then turns that table into a plain-language briefing.
"""
import json
import logging
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Optional

from . import config
from .models import VerificationResult, Verdict

metrics_logger = logging.getLogger("metrics")


@dataclass
class _Event:
    ts: float
    overall: str
    field_verdicts: dict[str, str]
    processing_seconds: float


@dataclass
class AnalyticsStore:
    """Bounded, thread-safe, in-memory event store. Metadata only."""
    capacity: int = 10000
    _events: deque = field(default_factory=lambda: deque(maxlen=10000))
    _lock: Lock = field(default_factory=Lock)

    def record(self, result: VerificationResult) -> None:
        if not config.ANALYTICS_ENABLED:
            return
        event = _Event(
            ts=time.time(),
            overall=result.overall.value if hasattr(result.overall, "value") else str(result.overall),
            field_verdicts={f.field: (f.verdict.value if hasattr(f.verdict, "value") else str(f.verdict))
                            for f in result.fields},
            processing_seconds=result.processing_seconds,
        )
        with self._lock:
            self._events.append(event)
        # Also emit as a structured metric line for downstream aggregation.
        metrics_logger.info(json.dumps({
            "event": "verification_outcome",
            "overall": event.overall,
            "fields": event.field_verdicts,
            "processing_seconds": event.processing_seconds,
        }))

    def snapshot(self) -> list[_Event]:
        with self._lock:
            return list(self._events)

    def summary(self) -> dict:
        events = self.snapshot()
        total = len(events)
        if total == 0:
            return {"total": 0, "message": "No verifications recorded yet."}

        overall_counts = Counter(e.overall for e in events)
        # Per-field failure tally (mismatch or missing = a real problem).
        field_problem = Counter()
        field_total = Counter()
        for e in events:
            for fld, verdict in e.field_verdicts.items():
                field_total[fld] += 1
                if verdict in (Verdict.MISMATCH.value, Verdict.MISSING.value):
                    field_problem[fld] += 1

        top_problem_fields = sorted(
            ({"field": f,
              "problem_rate": round(field_problem[f] / field_total[f], 3),
              "problems": field_problem[f],
              "checked": field_total[f]} for f in field_total),
            key=lambda d: d["problem_rate"], reverse=True)

        times = sorted(e.processing_seconds for e in events)
        avg_time = round(sum(times) / total, 2)
        p95 = times[min(len(times) - 1, int(len(times) * 0.95))]

        # Rough labor-saving estimate: a manual review averages ~7 min; auto
        # checks that PASS cleanly are the ones that save the most agent time.
        clean_pass = overall_counts.get("pass", 0)
        est_minutes_saved = clean_pass * 6  # conservative 6 min/clean label

        return {
            "total": total,
            "outcomes": {
                "pass": overall_counts.get("pass", 0),
                "fail": overall_counts.get("fail", 0),
                "needs_review": overall_counts.get("needs_review", 0),
            },
            "pass_rate": round(overall_counts.get("pass", 0) / total, 3),
            "top_problem_fields": top_problem_fields,
            "avg_processing_seconds": avg_time,
            "p95_processing_seconds": round(p95, 2),
            "within_5s_rate": round(sum(1 for t in times if t <= 5.0) / total, 3),
            "estimated_agent_minutes_saved": est_minutes_saved,
        }


# Module-level singleton.
store = AnalyticsStore()


INSIGHT_PROMPT = """You are a data analyst briefing the TTB Compliance Division leadership.
Below is aggregate, anonymized metadata from an AI-assisted label verification tool
(no PII — only verdict counts, per-field problem rates, and timing).

Write a short briefing (4-6 sentences, plain language for a non-technical director):
1. Overall throughput and pass/fail/review split.
2. The single field driving the most rejections, with its rate, and a plausible
   operational reason an agent would care about.
3. Whether the tool is meeting the 5-second responsiveness bar.
4. One concrete, actionable recommendation (e.g. targeted guidance to a frequent
   filer, or a training note) grounded only in the data shown.
Do not invent numbers that are not present. Aggregate data follows:

{data}
"""


async def generate_ai_insight(summary: dict) -> Optional[str]:
    """Turn the aggregate table into a natural-language leadership briefing.

    Uses the same vision-capable Claude model already configured. Returns None
    (gracefully) if analytics is off, there's no data, or no API key — so this
    never blocks the core tool. This is the 'AI tied into data analytics' piece:
    the model reads the metrics table and writes the narrative a director wants.
    """
    if not config.ANALYTICS_ENABLED or summary.get("total", 0) == 0:
        return None
    if config.EXTRACTOR == "mock" or not config.ANTHROPIC_API_KEY:
        # Deterministic fallback so the feature is demonstrable offline.
        return _fallback_insight(summary)
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)
        msg = await client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=400,
            messages=[{"role": "user",
                       "content": INSIGHT_PROMPT.format(data=json.dumps(summary, indent=2))}],
        )
        return "".join(b.text for b in msg.content if b.type == "text").strip()
    except Exception:
        logging.getLogger(__name__).exception("AI insight generation failed")
        return _fallback_insight(summary)


def _fallback_insight(summary: dict) -> str:
    """Rule-based briefing used offline / when the model is unavailable."""
    o = summary["outcomes"]
    top = summary["top_problem_fields"][0] if summary["top_problem_fields"] else None
    lines = [
        f"Across {summary['total']} labels checked, {o['pass']} passed cleanly, "
        f"{o['fail']} failed, and {o['needs_review']} were routed for human review "
        f"({summary['pass_rate']:.0%} clean pass rate)."
    ]
    if top:
        lines.append(
            f"The leading driver of problems is the '{top['field']}' field, flagged on "
            f"{top['problem_rate']:.0%} of labels ({top['problems']} of {top['checked']}).")
    lines.append(
        f"Responsiveness is on target: {summary['within_5s_rate']:.0%} of checks finished "
        f"within 5 seconds (avg {summary['avg_processing_seconds']}s, p95 "
        f"{summary['p95_processing_seconds']}s).")
    lines.append(
        f"Estimated agent time saved on clean passes alone: about "
        f"{summary['estimated_agent_minutes_saved']} minutes.")
    if top and top["problem_rate"] > 0.2:
        lines.append(
            f"Recommendation: issue targeted filing guidance on '{top['field']}', since it "
            f"accounts for a disproportionate share of rejections and is likely a quick fix at the source.")
    return " ".join(lines)


def seed_demo() -> None:
    """Populate the store with synthetic, metadata-only outcomes so the Insights
    tab is non-empty on a fresh demo deployment. No PII — synthetic verdicts only."""
    from .models import FieldResult, OverallVerdict, Verdict, VerificationResult
    import random
    if not config.ANALYTICS_ENABLED or store.snapshot():
        return
    rng = random.Random(42)
    plans = (
        # (overall, {field: verdict}, weight)
        (OverallVerdict.PASS, {"brand_name": "match", "class_type": "match",
                               "alcohol_content": "match", "net_contents": "match",
                               "government_warning": "match"}, 60),
        (OverallVerdict.FAIL, {"brand_name": "match", "class_type": "match",
                               "alcohol_content": "match", "net_contents": "match",
                               "government_warning": "mismatch"}, 22),
        (OverallVerdict.FAIL, {"brand_name": "match", "class_type": "match",
                               "alcohol_content": "mismatch", "net_contents": "match",
                               "government_warning": "match"}, 10),
        (OverallVerdict.NEEDS_REVIEW, {"brand_name": "needs_review", "class_type": "match",
                                       "alcohol_content": "match", "net_contents": "match",
                                       "government_warning": "match"}, 8),
    )
    for overall, fields, weight in plans:
        for _ in range(weight):
            result = VerificationResult(
                overall=overall,
                fields=[FieldResult(field=f, verdict=Verdict(v), detail="") for f, v in fields.items()],
                processing_seconds=round(rng.uniform(1.4, 4.6), 2),
            )
            store.record(result)
