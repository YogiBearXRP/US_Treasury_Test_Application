/* TTB Label Verifier — frontend logic. Plain JS, no build step. */
"use strict";

const FIELD_LABELS = {
  brand_name: "Brand Name", class_type: "Class / Type",
  alcohol_content: "Alcohol Content", net_contents: "Net Contents",
  barcode: "UPC / Barcode", government_warning: "Government Warning",
};
const VERDICT_LABELS = {
  match: "Match", mismatch: "Mismatch", missing: "Not Found",
  needs_review: "Needs Review", not_checked: "Not Checked",
};
const OVERALL = {
  pass: { icon: "✓", title: "All checks passed", sub: "Every provided field matches the application." },
  fail: { icon: "✗", title: "Problems found", sub: "One or more fields need to be corrected." },
  needs_review: { icon: "⚠", title: "Needs human review", sub: "An agent should take a closer look." },
};
const VALID_VERDICTS = new Set(["match", "mismatch", "missing", "needs_review", "not_checked"]);
const VALID_OVERALL = new Set(["pass", "fail", "needs_review"]);

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const verdictClass = (v) => (VALID_VERDICTS.has(v) ? v : "needs_review");
const overallClass = (v) => (VALID_OVERALL.has(v) ? v : "needs_review");

/* ---------------- service health ---------------- */
(async function pingHealth() {
  const wrap = $("header-status"), label = $("status-label");
  try {
    const d = await (await fetch("/api/health")).json();
    wrap.classList.add("ok");
    label.textContent = d.extractor === "mock" ? "Demo mode" : "Service online";
  } catch { wrap.classList.add("down"); label.textContent = "Service offline"; }
})();

/* ---------------- tabs (roving tabindex + arrow keys) ---------------- */
const PANELS = ["single", "batch", "insights"];
function showTab(which) {
  PANELS.forEach((p) => {
    $("panel-" + p).hidden = p !== which;
    const t = $("tab-" + p);
    t.classList.toggle("active", p === which);
    t.setAttribute("aria-selected", p === which);
    t.tabIndex = p === which ? 0 : -1;
  });
}
PANELS.forEach((p, i) => {
  const t = $("tab-" + p);
  t.addEventListener("click", () => showTab(p));
  t.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = (i + (e.key === "ArrowRight" ? 1 : PANELS.length - 1)) % PANELS.length;
    showTab(PANELS[next]); $("tab-" + PANELS[next]).focus();
  });
});

/* ---------------- helpers ---------------- */
function setStatus(el, kind, text) {
  el.hidden = !text; el.className = "status " + (kind || ""); el.textContent = text || "";
}
function setLoading(btn, on) {
  btn.disabled = on;
  const spin = btn.querySelector(".spinner"); if (spin) spin.hidden = !on;
}
function wireDropzone(zoneEl, inputEl, onFiles) {
  zoneEl.addEventListener("dragover", (e) => { e.preventDefault(); zoneEl.classList.add("dragover"); });
  zoneEl.addEventListener("dragleave", () => zoneEl.classList.remove("dragover"));
  zoneEl.addEventListener("drop", (e) => {
    e.preventDefault(); zoneEl.classList.remove("dragover");
    if (e.dataTransfer.files.length) onFiles(e.dataTransfer.files);
  });
  inputEl.addEventListener("change", () => { if (inputEl.files.length) onFiles(inputEl.files); });
}
function download(filename, text, type) {
  const blob = new Blob([text], { type: type || "text/plain" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function verdictBanner(result) {
  const o = OVERALL[result.overall] || OVERALL.needs_review;
  const time = result.processing_seconds ? `Checked in ${result.processing_seconds}s` : "";
  return `<div class="verdict-banner ${overallClass(result.overall)}">
    <div class="vb-icon">${o.icon}</div>
    <div class="vb-text"><span class="vb-title">${o.title}</span><span class="vb-sub">${o.sub}</span></div>
    <div class="vb-time">${time}</div></div>`;
}
function valueOrNone(v) {
  return v ? `<span class="value">${esc(v)}</span>` : `<span class="value none">not found</span>`;
}
function correctionText(f) { return `${FIELD_LABELS[f.field] || f.field}: ${f.detail}`; }

function fieldCards(result) {
  const cards = result.fields.map((f) => {
    const cls = verdictClass(f.verdict);
    const compare = (f.field === "government_warning" || cls === "not_checked") ? "" :
      `<div class="fc-compare">
         <div><span class="lbl">Application:</span>${valueOrNone(f.application_value)}</div>
         <div><span class="lbl">Label:</span>${valueOrNone(f.label_value)}</div>
       </div>`;
    const fixBtn = (cls === "mismatch" || cls === "missing")
      ? `<button type="button" class="copy-fix" data-fix="${esc(correctionText(f))}">Copy correction</button>` : "";
    // Explainability footer: which rule fired, the CFR basis, similarity if any.
    const bits = [];
    if (f.rule) bits.push(`Rule: ${esc(f.rule)}`);
    if (typeof f.similarity === "number") bits.push(`Similarity: ${Math.round(f.similarity * 100)}%`);
    if (f.cfr_reference) bits.push(esc(f.cfr_reference));
    const why = bits.length ? `<div class="fc-why">${bits.join(" · ")}</div>` : "";
    return `<div class="field-card ${cls}">
      <div class="stripe"></div>
      <div class="fc-body">
        <div class="fc-top">
          <span class="fc-name">${esc(FIELD_LABELS[f.field] || f.field)}</span>
          <span class="chip ${cls}">${VERDICT_LABELS[f.verdict] || esc(f.verdict)}</span>
          ${fixBtn}
        </div>
        <div class="fc-detail">${esc(f.detail)}</div>
        ${compare}
        ${why}
      </div></div>`;
  }).join("");
  return `<div class="field-list">${cards}</div>`;
}

// Delegated handler for all "Copy correction" buttons.
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".copy-fix, .copy-notice");
  if (!btn) return;
  try { await navigator.clipboard.writeText(btn.dataset.fix); const t = btn.textContent; btn.textContent = "Copied ✓";
        setTimeout(() => (btn.textContent = t), 1500); }
  catch { btn.textContent = "Copy failed"; }
});

/* ---------------- single ---------------- */
let singleFile = null;
let lastRecord = null;   // {result, meta} for the determination record

function resetSingle() {
  singleFile = null; lastRecord = null;
  if (typeof stopScanner === "function") stopScanner();
  $("form-single").reset();
  $("preview-single").hidden = true;
  $("results-single").hidden = true;
  $("btn-reset-single").hidden = true;
  setStatus($("status-single"), "", "");
  $("drop-single").querySelector(".drop-text").innerHTML =
    `Click to choose a label image<br><small>or drag &amp; drop it here</small>`;
  $("form-single").querySelector("input[name=brand_name]").focus();
}
$("btn-reset-single").addEventListener("click", resetSingle);

function setSingleFile(file) {
  singleFile = file;
  const preview = $("preview-single");
  preview.src = URL.createObjectURL(file); preview.hidden = false;
  $("drop-single").querySelector(".drop-text").innerHTML =
    `<strong>${esc(file.name)}</strong><br><small>click to choose a different image</small>`;
}
wireDropzone($("drop-single"), $("file-single"), (files) => setSingleFile(files[0]));

$("form-single").addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") $("form-single").requestSubmit();
});

function buildFilerNotice(result) {
  const problems = result.fields.filter((f) => f.verdict === "mismatch" || f.verdict === "missing");
  if (!problems.length) return "";
  const lines = problems.map((f, i) =>
    `${i + 1}. ${FIELD_LABELS[f.field] || f.field} — ${f.detail}${f.cfr_reference ? ` (${f.cfr_reference})` : ""}`);
  return ["Thank you for your label application. Before it can be approved, please correct the following:",
          "", ...lines, "",
          "Please resubmit a corrected label. This notice was generated to assist review and is not a final determination."].join("\n");
}

function determinationRecord(result, meta) {
  return {
    determination_record: {
      generated_at: new Date().toISOString(),
      request_id: meta.requestId || null,
      image_filename: meta.filename || null,
      model: meta.model || null,
      overall: result.overall,
      processing_seconds: result.processing_seconds,
      legible: result.legible,
      fields: result.fields.map((f) => ({
        field: f.field, verdict: f.verdict, detail: f.detail,
        application_value: f.application_value, label_value: f.label_value,
        rule: f.rule, similarity: f.similarity, cfr_reference: f.cfr_reference,
      })),
      note: "Assists agent review; not a final determination.",
    },
  };
}

$("form-single").addEventListener("submit", async (e) => {
  e.preventDefault();
  const status = $("status-single"), results = $("results-single"), btn = $("btn-single");
  results.hidden = true;
  if (!singleFile) { setStatus(status, "error", "Please choose a label image first (Step 1)."); return; }
  const fd = new FormData(e.target); fd.append("image", singleFile);
  setLoading(btn, true);
  setStatus(status, "working", "Reading the label… this usually takes a few seconds.");
  try {
    const resp = await fetch("/api/verify", { method: "POST", body: fd });
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || "Something went wrong.");
    setStatus(status, "", "");
    const meta = { filename: singleFile.name, requestId: resp.headers.get("X-Request-ID"), model: null };
    lastRecord = { result: body, meta };
    const notice = buildFilerNotice(body);
    const actions = `<div class="result-actions">
      <button type="button" id="dl-record" class="small-button">⬇ Download determination record</button>
      <button type="button" id="print-record" class="small-button">🖨 Print / Save as PDF</button>
      ${notice ? `<button type="button" class="small-button copy-notice" data-fix="${esc(notice)}">📋 Copy filer notice</button>` : ""}
    </div>`;
    results.innerHTML = verdictBanner(body) + fieldCards(body) +
      (body.extraction_notes ? `<div class="note">📝 ${esc(body.extraction_notes)}</div>` : "") + actions;
    results.hidden = false;
    $("btn-reset-single").hidden = false;
    $("dl-record").addEventListener("click", () =>
      download(`determination_${(meta.filename || "label").replace(/\W+/g, "_")}.json`,
               JSON.stringify(determinationRecord(body, meta), null, 2), "application/json"));
    $("print-record").addEventListener("click", () => window.print());
    results.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) { setStatus(status, "error", err.message); }
  finally { setLoading(btn, false); }
});

/* ---------------- barcode scanning (camera) ----------------
   Two paths: the native BarcodeDetector API when present (fast, on-device),
   otherwise capture a frame and let the server decode it (/api/scan-barcode).
   Either way the decoded digits land in the UPC field for cross-checking. */
const scanner = {
  stream: null, detector: null, raf: null, active: false,
  els: {
    panel: $("scanner"), video: $("scan-video"), msg: $("scan-msg"),
    capture: $("scan-capture"), cancel: $("scan-cancel"),
    input: $("upc-single"), open: $("btn-scan"),
  },
};

function stopScanner() {
  scanner.active = false;
  if (scanner.raf) { cancelAnimationFrame(scanner.raf); scanner.raf = null; }
  if (scanner.stream) { scanner.stream.getTracks().forEach((t) => t.stop()); scanner.stream = null; }
  scanner.els.video.srcObject = null;
  scanner.els.panel.hidden = true;
  scanner.els.capture.hidden = true;
}

function onScanned(value) {
  const digits = String(value || "").replace(/\D/g, "");
  if (!digits) { scanner.els.msg.textContent = "No barcode detected — try again, closer and steadier."; return; }
  scanner.els.input.value = digits;
  stopScanner();
  scanner.els.input.focus();
}

async function detectLoop() {
  if (!scanner.active) return;
  try {
    const codes = await scanner.detector.detect(scanner.els.video);
    if (codes && codes.length) { onScanned(codes[0].rawValue); return; }
  } catch { /* transient decode error — keep trying */ }
  scanner.raf = requestAnimationFrame(detectLoop);
}

async function captureToServer() {
  const v = scanner.els.video;
  if (!v.videoWidth) { scanner.els.msg.textContent = "Camera still warming up — try again in a moment."; return; }
  const canvas = document.createElement("canvas");
  canvas.width = v.videoWidth; canvas.height = v.videoHeight;
  canvas.getContext("2d").drawImage(v, 0, 0);
  scanner.els.msg.textContent = "Reading…";
  const blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.92));
  try {
    const fd = new FormData(); fd.append("image", blob, "scan.jpg");
    const resp = await fetch("/api/scan-barcode", { method: "POST", body: fd });
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || "Scan failed.");
    if (body.barcode) onScanned(body.barcode);
    else scanner.els.msg.textContent = "No barcode found in that frame — line it up and capture again.";
  } catch (err) { scanner.els.msg.textContent = err.message || "Scan failed — please try again."; }
}

async function startScanner() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setStatus($("status-single"), "error",
      "This browser can't access a camera here. Enter the UPC by hand, or use the label image — its barcode is checked automatically.");
    return;
  }
  scanner.els.panel.hidden = false;
  scanner.els.msg.textContent = "Starting camera…";
  try {
    scanner.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "environment" }, audio: false });
  } catch {
    scanner.els.msg.textContent = "Camera permission was blocked. Allow camera access, or type the UPC in by hand.";
    return;
  }
  scanner.els.video.srcObject = scanner.stream;
  await scanner.els.video.play().catch(() => {});
  scanner.active = true;
  if ("BarcodeDetector" in window) {
    try {
      scanner.detector = new window.BarcodeDetector({
        formats: ["upc_a", "upc_e", "ean_13", "ean_8"] });
      scanner.els.msg.textContent = "Point the camera at the barcode…";
      scanner.els.capture.hidden = true;
      detectLoop();
      return;
    } catch { /* fall through to manual capture */ }
  }
  // Fallback: manual capture decoded server-side.
  scanner.els.msg.textContent = "Line up the barcode, then press Capture.";
  scanner.els.capture.hidden = false;
}

scanner.els.open.addEventListener("click", () =>
  (scanner.els.panel.hidden ? startScanner() : stopScanner()));
scanner.els.cancel.addEventListener("click", stopScanner);
scanner.els.capture.addEventListener("click", captureToServer);

/* ---------------- try a sample ---------------- */
(async function loadSamples() {
  try {
    const samples = await (await fetch("/api/samples")).json();
    const wrap = $("sample-buttons");
    wrap.innerHTML = samples.map((s, i) =>
      `<button type="button" class="sample-btn" data-i="${i}">${esc(s.title)}</button>`).join("");
    wrap.querySelectorAll(".sample-btn").forEach((b) => b.addEventListener("click", async () => {
      const s = samples[b.dataset.i];
      const blob = await (await fetch(s.image_url)).blob();
      setSingleFile(new File([blob], s.filename, { type: blob.type || "image/png" }));
      const form = $("form-single");
      form.brand_name.value = s.application.brand_name || "";
      form.class_type.value = s.application.class_type || "";
      form.alcohol_content.value = s.application.alcohol_content || "";
      form.net_contents.value = s.application.net_contents || "";
      form.upc.value = s.application.upc || "";
      showTab("single");
      form.requestSubmit();
    }));
  } catch { $("try-bar").hidden = true; }
})();

/* ---------------- batch ---------------- */
let batchFiles = [];
let lastBatch = null;
wireDropzone($("drop-batch"), $("file-batch"), (files) => {
  batchFiles = Array.from(files);
  const tbody = $("batch-table").querySelector("tbody");
  tbody.innerHTML = batchFiles.map((f, i) => `
    <tr data-file="${esc(f.name)}">
      <td>${esc(f.name)}</td>
      <td><input data-i="${i}" data-k="brand_name" placeholder="required"></td>
      <td><input data-i="${i}" data-k="class_type"></td>
      <td><input data-i="${i}" data-k="alcohol_content"></td>
      <td><input data-i="${i}" data-k="net_contents"></td>
      <td><input data-i="${i}" data-k="upc" inputmode="numeric"></td>
    </tr>`).join("");
  $("batch-data-card").hidden = false;
  $("drop-batch").querySelector(".drop-text").innerHTML =
    `<strong>${batchFiles.length} image(s) selected</strong><br><small>click to choose different images</small>`;
});

$("btn-csv").addEventListener("click", () => {
  const lines = $("csv-input").value.split("\n").map((l) => l.trim()).filter(Boolean);
  let filled = 0;
  for (const line of lines) {
    const cols = line.split(",").map((c) => c.trim());
    if (cols.length < 2) continue;
    if (/^filename$/i.test(cols[0])) continue;
    const row = $("batch-table").querySelector(`tr[data-file="${CSS.escape(cols[0])}"]`);
    if (!row) continue;
    ["brand_name", "class_type", "alcohol_content", "net_contents", "upc"].forEach((k, idx) => {
      const input = row.querySelector(`input[data-k="${k}"]`);
      if (input && cols[idx + 1] !== undefined) input.value = cols[idx + 1];
    });
    filled++;
  }
  setStatus($("status-batch"), filled ? "working" : "error",
    filled ? `Filled in details for ${filled} file(s).`
           : "No rows matched. The first column must exactly match a chosen file name.");
});

function renderBatch(body, failuresOnly) {
  const counts = { pass: 0, fail: 0, needs_review: 0, error: 0 };
  body.forEach((item) => { counts[item.ok ? item.result.overall : "error"]++; });
  const shown = failuresOnly ? body.filter((it) => !it.ok || it.result.overall !== "pass") : body;
  const rows = shown.map((item) => {
    if (!item.ok) return `<tr><td>${esc(item.filename)}</td><td class="row-verdict mismatch">⚠ Error</td>
      <td class="detail" colspan="2">${esc(item.error)}</td></tr>`;
    const r = item.result;
    const issues = r.fields.filter((f) => f.verdict !== "match" && f.verdict !== "not_checked")
      .map((f) => `${FIELD_LABELS[f.field]}: ${f.detail}`).join(" ");
    const o = OVERALL[r.overall];
    return `<tr><td>${esc(item.filename)}</td>
      <td class="row-verdict ${overallClass(r.overall)}">${o.icon} ${o.title}</td>
      <td class="detail">${esc(issues) || "All fields match."}</td>
      <td>${r.processing_seconds}s</td></tr>`;
  }).join("");
  const pill = (cls, label, n) => n ? `<span class="pill ${cls}"><span class="count">${n}</span> ${label}</span>` : "";
  return `
    <div class="summary-bar">
      ${pill("pass", "passed", counts.pass)}${pill("fail", "failed", counts.fail)}
      ${pill("needs_review", "need review", counts.needs_review)}${pill("error", "errors", counts.error)}
      <span class="batch-tools">
        <label class="chk"><input type="checkbox" id="only-fail" ${failuresOnly ? "checked" : ""}> Show only problems</label>
        <button type="button" id="export-csv" class="small-button">⬇ Export CSV</button>
      </span>
    </div>
    <table class="batch-results">
      <thead><tr><th>File</th><th>Result</th><th>Issues</th><th>Time</th></tr></thead>
      <tbody>${rows}</tbody></table>`;
}

function wireBatchTools() {
  const only = $("only-fail");
  if (only) only.addEventListener("change", () => {
    $("results-batch").innerHTML = renderBatch(lastBatch, only.checked); wireBatchTools();
  });
  const exp = $("export-csv");
  if (exp) exp.addEventListener("click", () => {
    const header = "filename,overall,issues,seconds";
    const rows = lastBatch.map((it) => {
      if (!it.ok) return [it.filename, "error", it.error, ""].map(csvCell).join(",");
      const r = it.result;
      const issues = r.fields.filter((f) => f.verdict !== "match" && f.verdict !== "not_checked")
        .map((f) => `${FIELD_LABELS[f.field]}: ${f.detail}`).join("; ");
      return [it.filename, r.overall, issues, r.processing_seconds].map(csvCell).join(",");
    });
    download("batch_results.csv", [header, ...rows].join("\n"), "text/csv");
  });
}
function csvCell(v) { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; }

$("btn-batch").addEventListener("click", async () => {
  const status = $("status-batch"), results = $("results-batch"), btn = $("btn-batch");
  results.hidden = true;
  const applications = {}; let missingBrand = null;
  for (const row of $("batch-table").querySelectorAll("tbody tr")) {
    const name = row.dataset.file;
    const get = (k) => row.querySelector(`input[data-k="${k}"]`).value.trim();
    const entry = { brand_name: get("brand_name"), class_type: get("class_type") || null,
      alcohol_content: get("alcohol_content") || null, net_contents: get("net_contents") || null,
      upc: get("upc") || null };
    if (!entry.brand_name) missingBrand = name;
    applications[name] = entry;
  }
  if (missingBrand) { setStatus(status, "error", `Please enter a Brand Name for "${missingBrand}" (it's required).`); return; }
  const fd = new FormData();
  batchFiles.forEach((f) => fd.append("images", f));
  fd.append("applications", JSON.stringify(applications));
  setLoading(btn, true);
  setStatus(status, "working", `Checking ${batchFiles.length} label(s)…`);
  try {
    const resp = await fetch("/api/verify-batch", { method: "POST", body: fd });
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || "Something went wrong.");
    lastBatch = body;
    setStatus(status, "", "");
    results.innerHTML = renderBatch(body, false); wireBatchTools();
    results.hidden = false;
    results.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) { setStatus(status, "error", err.message); }
  finally { setLoading(btn, false); }
});

/* ---------------- insights ---------------- */
$("btn-insights").addEventListener("click", async () => {
  const status = $("status-insights"), results = $("results-insights"), btn = $("btn-insights");
  results.hidden = true;
  setLoading(btn, true);
  setStatus(status, "working", "Crunching the numbers and writing the briefing…");
  try {
    const resp = await fetch("/api/analytics/insight");
    if (resp.status === 404) throw new Error("Analytics is not enabled on this deployment (set ANALYTICS_ENABLED=true).");
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || "Something went wrong.");
    const s = body.summary;
    setStatus(status, "", "");
    if (!s || s.total === 0) {
      results.innerHTML = `<div class="note">No labels have been checked yet this session. Run a few checks, then load insights.</div>`;
      results.hidden = false; return;
    }
    const metric = (label, val) => `<div class="metric"><span class="m-val">${val}</span><span class="m-label">${label}</span></div>`;
    const within = Math.round((s.within_5s_rate || 0) * 100);
    const passRate = Math.round((s.pass_rate || 0) * 100);
    const fieldRows = (s.top_problem_fields || []).filter((f) => f.checked).map((f) => {
      const pct = Math.round(f.problem_rate * 100);
      return `<tr><td>${esc(FIELD_LABELS[f.field] || f.field)}</td>
        <td><div class="bar"><div class="bar-fill" style="width:${pct}%" role="img" aria-label="${pct} percent"></div></div></td>
        <td class="bar-num">${pct}% <span class="detail">(${f.problems}/${f.checked})</span></td></tr>`;
    }).join("");
    results.innerHTML = `
      ${body.insight ? `<div class="ai-brief"><div class="ai-brief-head">🧠 AI briefing for leadership</div><p>${esc(body.insight)}</p></div>` : ""}
      <div class="metric-grid">
        ${metric("Labels checked", s.total)}
        ${metric("Clean pass rate", passRate + "%")}
        ${metric("Within 5 seconds", within + "%")}
        ${metric("Agent minutes saved", s.estimated_agent_minutes_saved)}
      </div>
      <div class="card" style="margin-top:18px">
        <h3 style="margin:0 0 12px;color:var(--blue);font-size:17px">Where problems show up</h3>
        <table class="bars"><tbody>${fieldRows}</tbody></table>
      </div>`;
    results.hidden = false;
    results.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) { setStatus(status, "error", err.message); }
  finally { setLoading(btn, false); }
});
