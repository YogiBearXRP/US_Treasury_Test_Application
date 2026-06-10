import { View, Text, StyleSheet } from 'react-native';
import { VERDICT, FIELD_LABELS, colors } from '../theme';

function Row({ label, value }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={[styles.rowValue, !value && styles.rowValueNone]}>{value || 'not found'}</Text>
    </View>
  );
}

export default function FieldCard({ field }) {
  const v = VERDICT[field.verdict] || VERDICT.needs_review;
  const isWarning = field.field === 'government_warning';
  const showCompare = !isWarning && field.verdict !== 'not_checked';
  const why = [
    field.rule && `Rule: ${field.rule}`,
    typeof field.similarity === 'number' && `Similarity: ${Math.round(field.similarity * 100)}%`,
    field.cfr_reference,
  ].filter(Boolean).join('  ·  ');

  return (
    <View style={styles.card}>
      <View style={[styles.stripe, { backgroundColor: v.color }]} />
      <View style={styles.body}>
        <View style={styles.top}>
          <Text style={styles.name}>{FIELD_LABELS[field.field] || field.field}</Text>
          <View style={[styles.chip, { backgroundColor: v.bg }]}>
            <Text style={[styles.chipText, { color: v.color }]}>{v.icon} {v.label}</Text>
          </View>
        </View>
        {!!field.detail && <Text style={styles.detail}>{field.detail}</Text>}
        {showCompare && (
          <View style={styles.compare}>
            <Row label="Application" value={field.application_value} />
            <Row label="Label" value={field.label_value} />
          </View>
        )}
        {!!why && <Text style={styles.why}>{why}</Text>}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', backgroundColor: colors.card, borderRadius: 12, overflow: 'hidden',
    borderWidth: 1, borderColor: colors.line },
  stripe: { width: 8 },
  body: { flex: 1, padding: 14 },
  top: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
  name: { fontWeight: '800', fontSize: 16, color: colors.ink, flexShrink: 1 },
  chip: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: 999 },
  chipText: { fontSize: 12, fontWeight: '800' },
  detail: { marginTop: 8, color: '#333', fontSize: 14, lineHeight: 19 },
  compare: { marginTop: 10, gap: 4 },
  row: { flexDirection: 'row', gap: 8 },
  rowLabel: { width: 86, color: colors.muted, fontSize: 13, fontWeight: '700' },
  rowValue: { flex: 1, color: colors.ink, fontSize: 14 },
  rowValueNone: { color: colors.muted, fontStyle: 'italic' },
  why: { marginTop: 10, color: colors.muted, fontSize: 12 },
});
