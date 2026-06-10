// Export batch results as CSV and hand them to the native share sheet (email,
// Files, AirDrop, etc.). Columns mirror the web app's export:
//   filename, overall, issues, seconds
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { FIELD_LABELS } from './theme';

function csvCell(v) {
  const s = String(v ?? '');
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function issuesFor(result) {
  return result.fields
    .filter((f) => f.verdict !== 'match' && f.verdict !== 'not_checked')
    .map((f) => `${FIELD_LABELS[f.field] || f.field}: ${f.detail}`)
    .join('; ');
}

// results: raw [{filename, ok, error, result}]; itemByKey maps the internal
// filename key back to the picked item so we can export the human name.
export function buildBatchCsv(results, itemByKey = {}) {
  const header = 'filename,overall,issues,seconds';
  const rows = results.map((it) => {
    const name = itemByKey[it.filename]?.name || it.filename;
    if (!it.ok) return [name, 'error', it.error, ''].map(csvCell).join(',');
    const r = it.result;
    return [name, r.overall, issuesFor(r), r.processing_seconds].map(csvCell).join(',');
  });
  return [header, ...rows].join('\n');
}

export async function shareBatchCsv(results, itemByKey = {}) {
  const csv = buildBatchCsv(results, itemByKey);
  const uri = `${FileSystem.cacheDirectory}batch_results.csv`;
  await FileSystem.writeAsStringAsync(uri, csv); // utf8 by default
  if (!(await Sharing.isAvailableAsync())) {
    throw new Error('Sharing is not available on this device.');
  }
  await Sharing.shareAsync(uri, {
    mimeType: 'text/csv',
    dialogTitle: 'TTB batch results',
    UTI: 'public.comma-separated-values-text',
  });
}

// The single-label determination record — same shape the web app downloads.
// meta: { filename, requestId, model, generatedAt }
export function buildDeterminationRecord(result, meta = {}) {
  return {
    determination_record: {
      generated_at: meta.generatedAt || new Date().toISOString(),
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
      note: 'Assists agent review; not a final determination.',
    },
  };
}

export async function shareDeterminationRecord(result, meta = {}) {
  const record = buildDeterminationRecord(result, meta);
  const safe = String(meta.filename || 'label').replace(/\W+/g, '_');
  const uri = `${FileSystem.cacheDirectory}determination_${safe}.json`;
  await FileSystem.writeAsStringAsync(uri, JSON.stringify(record, null, 2));
  if (!(await Sharing.isAvailableAsync())) {
    throw new Error('Sharing is not available on this device.');
  }
  await Sharing.shareAsync(uri, {
    mimeType: 'application/json',
    dialogTitle: 'TTB determination record',
    UTI: 'public.json',
  });
}
