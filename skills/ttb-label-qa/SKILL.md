---
name: ttb-label-qa
description: Run the full QA feedback loop for the TTB Label Verifier app (or any FastAPI service of similar shape). Use when the user says "run QA", "check the app", "test it", "verify it still works", "full QA pass", or after making code changes that need re-verification. Audits files for truncation, runs the pytest suite from a clean copy, boots the server, exercises the API end-to-end, and summarizes pass/fail.
---

# TTB Label Verifier — QA Feedback Loop

A repeatable, opinionated QA routine for the TTB Label Verifier (FastAPI +
vanilla-JS, pluggable mock extractor). Run it after any change before
committing or deploying.

## When to use
- The user asks to "run QA", "check it", "test the app", "make sure it works".
- Immediately after editing backend, frontend, or test files.
- Before a commit, deploy, or hand-off.

## Important environment notes
- On a mounted (host) filesystem, large file writes can flush truncated and
  delete/`git` may be blocked. **Always run pytest from a fresh copy under
  `/tmp`**, and verify file integrity first.
- Each shell call is independent: background servers die between calls.
  Boot the server and curl it **within the same command**, using absolute paths.

## Procedure

1. **Integrity audit** — every Python file must parse and JS must `node --check`:
   ```bash
   cd <project>
   for f in app/*.py scripts/*.py tests/*.py; do
     python3 -c "import ast; ast.parse(open('$f').read())" && echo "OK $f" || echo "FAIL $f"
   done
   node --check app/static/app.js
   ```
   If any file is truncated, rewrite it via `cat > file <<'EOF'` (heredoc) —
   do not trust an editor that silently truncates on this filesystem.

2. **Clean-copy test run** — copy source to `/tmp`, generate sample labels,
   run the suite:
   ```bash
   rm -rf /tmp/qa && mkdir -p /tmp/qa
   for i in app scripts tests requirements.txt; do cp -r "$i" /tmp/qa/; done
   cd /tmp/qa && python scripts/generate_test_labels.py /tmp/qa/test_labels >/dev/null
   python -m pytest tests/ -q -p no:cacheprovider
   ```
   All tests must pass. Investigate any failure before proceeding.

3. **Live smoke test** — boot with the mock extractor and exercise the real
   endpoints in one command (server dies between shell calls):
   ```bash
   cd /tmp/qa
   (EXTRACTOR=mock python -m uvicorn app.main:app --app-dir /tmp/qa --port 8061 >/tmp/s.log 2>&1 &)
   sleep 3
   curl -s localhost:8061/api/health
   # compliant -> pass; title-case warning -> fail w/ caps issue; txt -> 400
   curl -s -X POST localhost:8061/api/verify -F image=@/tmp/qa/test_labels/old_tom_compliant.png \
        -F brand_name="OLD TOM DISTILLERY" -F alcohol_content=45 -F net_contents="750 mL" \
        -F class_type="Kentucky Straight Bourbon Whiskey"
   pkill -f "port 8061"
   ```

4. **Security controls** (if the Zero Trust layer is present) — confirm headers,
   the auth gate (401/403 without a token, 200 with), and JSON audit lines:
   ```bash
   (EXTRACTOR=mock REQUIRE_AUTH=true API_TOKENS=demo ENABLE_HSTS=true \
     python -m uvicorn app.main:app --app-dir /tmp/qa --port 8062 >/tmp/s.log 2>&1 &)
   sleep 3
   curl -sI localhost:8062/api/health | grep -i "content-security\|x-frame\|strict-transport"
   curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8062/api/verify \
        -F image=@/tmp/qa/test_labels/old_tom_compliant.png -F brand_name=X   # expect 401
   pkill -f "port 8062"
   ```

5. **Expected oracle** (the six generated labels):
   | label | expected overall |
   |---|---|
   | old_tom_compliant | pass |
   | old_tom_abv_40 (app says 45%) | fail |
   | old_tom_title_case_warning | fail (caps issue) |
   | old_tom_missing_warning | fail (missing) |
   | old_tom_reworded_warning | fail (wording) |
   | stones_throw_caps (app "Stone's Throw") | pass (case-only) |

6. **Report** — summarize: integrity OK/not, N tests passed, live verdicts
   correct, security controls verified. If anything failed, fix and re-run from
   step 1. For high-stakes changes, also run a code-review subagent over the diff.
