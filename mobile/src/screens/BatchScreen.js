import { useState, useRef } from 'react';
import {
  View, Text, StyleSheet, ScrollView, Pressable, Image, ActivityIndicator, Alert,
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import Field from '../components/Field';
import FieldCard from '../components/FieldCard';
import { verifyBatch } from '../api';
import { shareBatchCsv } from '../export';
import { colors, OVERALL } from '../theme';

const MAX_BATCH = 50;

export default function BatchScreen({ requestScan }) {
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [results, setResults] = useState(null);   // raw [{filename, ok, error, result}]
  const [problemsOnly, setProblemsOnly] = useState(false);
  const nextId = useRef(1);

  const update = (id, k, v) => setItems((xs) => xs.map((it) => (it.id === id ? { ...it, [k]: v } : it)));
  const remove = (id) => setItems((xs) => xs.filter((it) => it.id !== id));
  const toggle = (id) => setItems((xs) => xs.map((it) => (it.id === id ? { ...it, expanded: !it.expanded } : it)));
  const scanItem = (id) => requestScan((digits) => update(id, 'upc', digits));

  async function addImages() {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) { Alert.alert('Permission needed', 'Allow photo access to add label images.'); return; }
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'], allowsMultipleSelection: true, selectionLimit: MAX_BATCH, quality: 0.8,
    });
    if (res.canceled || !res.assets?.length) return;
    setItems((xs) => {
      const room = MAX_BATCH - xs.length;
      const next = res.assets.slice(0, Math.max(0, room)).map((asset) => {
        const id = nextId.current++;
        return {
          id, asset, key: `label-${id}.jpg`,
          name: asset.fileName || `Label ${id}`,
          brand_name: '', class_type: '', alcohol_content: '', net_contents: '', upc: '',
          expanded: false,
        };
      });
      if (res.assets.length > room) {
        Alert.alert('Batch limit', `A batch is limited to ${MAX_BATCH} labels; extra images were skipped.`);
      }
      return [...xs, ...next];
    });
    setResults(null); setError('');
  }

  async function checkAll() {
    setError(''); setResults(null);
    if (!items.length) { setError('Add at least one label image.'); return; }
    const missing = items.find((it) => !it.brand_name.trim());
    if (missing) {
      setError(`Enter a Brand Name for "${missing.name}" (it's required).`);
      update(missing.id, 'expanded', true);
      return;
    }
    setBusy(true);
    try {
      setResults(await verifyBatch(items));
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function startOver() { setItems([]); setResults(null); setError(''); setProblemsOnly(false); }

  if (results) {
    return (
      <BatchResults items={items} results={results} problemsOnly={problemsOnly}
        onToggleFilter={() => setProblemsOnly((v) => !v)} onStartOver={startOver}
        onBack={() => setResults(null)} />
    );
  }

  return (
    <ScrollView style={styles.fill} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
      <Pressable style={styles.dropzone} onPress={addImages}>
        <Text style={styles.dropIcon}>🗂️</Text>
        <Text style={styles.dropText}>
          {items.length ? 'Add more label images' : 'Tap to choose label images'}
        </Text>
        <Text style={styles.dropSub}>Pick several at once (up to {MAX_BATCH})</Text>
      </Pressable>

      {items.map((it) => (
        <ItemCard key={it.id} item={it} onChange={(k, v) => update(it.id, k, v)}
          onRemove={() => remove(it.id)} onToggle={() => toggle(it.id)} onScan={() => scanItem(it.id)} />
      ))}

      {!!items.length && (
        <>
          <Pressable style={[styles.checkBtn, busy && styles.checkBtnBusy]} onPress={checkAll} disabled={busy}>
            {busy
              ? <ActivityIndicator color="#fff" />
              : <Text style={styles.checkText}>Check {items.length} Label{items.length > 1 ? 's' : ''}</Text>}
          </Pressable>
          <Pressable onPress={startOver}><Text style={styles.clearLink}>Clear all</Text></Pressable>
        </>
      )}
      {!!error && <Text style={styles.error}>{error}</Text>}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

function ItemCard({ item, onChange, onRemove, onToggle, onScan }) {
  return (
    <View style={styles.itemCard}>
      <View style={styles.itemTop}>
        <Image source={{ uri: item.asset.uri }} style={styles.thumb} />
        <Text style={styles.itemName} numberOfLines={1}>{item.name}</Text>
        <Pressable onPress={onRemove} hitSlop={10}><Text style={styles.remove}>✕</Text></Pressable>
      </View>
      <Field label="Brand Name" required value={item.brand_name}
        onChangeText={(v) => onChange('brand_name', v)} placeholder="required" />
      <Pressable onPress={onToggle}>
        <Text style={styles.expandLink}>{item.expanded ? '▾ Hide details' : '▸ Add details (class, ABV, net, UPC)'}</Text>
      </Pressable>
      {item.expanded && (
        <View style={styles.details}>
          <Field label="Class / Type" value={item.class_type}
            onChangeText={(v) => onChange('class_type', v)} placeholder="e.g. Straight Rye Whiskey" autoCapitalize="words" />
          <Field label="Alcohol Content" value={item.alcohol_content}
            onChangeText={(v) => onChange('alcohol_content', v)} placeholder="e.g. 45% Alc./Vol." autoCapitalize="none" />
          <Field label="Net Contents" value={item.net_contents}
            onChangeText={(v) => onChange('net_contents', v)} placeholder="e.g. 750 mL" autoCapitalize="none" />
          <Field label="UPC / Barcode" optional value={item.upc}
            onChangeText={(v) => onChange('upc', v)} placeholder="0 12345 67890 5"
            autoCapitalize="none" keyboardType="number-pad">
            <Pressable style={styles.scanBtn} onPress={onScan}><Text style={styles.scanText}>📷  Scan</Text></Pressable>
          </Field>
        </View>
      )}
    </View>
  );
}

function BatchResults({ items, results, problemsOnly, onToggleFilter, onStartOver, onBack }) {
  const [open, setOpen] = useState({}); // key -> expanded
  const [sharing, setSharing] = useState(false);
  const itemByKey = Object.fromEntries(items.map((it) => [it.key, it]));
  const counts = { pass: 0, fail: 0, needs_review: 0, error: 0 };
  results.forEach((r) => { counts[r.ok ? r.result.overall : 'error']++; });
  const shown = problemsOnly ? results.filter((r) => !r.ok || r.result.overall !== 'pass') : results;

  async function share() {
    setSharing(true);
    try {
      await shareBatchCsv(results, itemByKey);
    } catch (e) {
      Alert.alert('Could not export', e.message || 'Sharing failed.');
    } finally { setSharing(false); }
  }

  return (
    <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
      <View style={styles.pills}>
        <Pill n={counts.pass} label="passed" color={colors.green} bg={colors.greenBg} />
        <Pill n={counts.fail} label="failed" color={colors.red} bg={colors.redBg} />
        <Pill n={counts.needs_review} label="review" color={colors.amber} bg={colors.amberBg} />
        <Pill n={counts.error} label="errors" color={colors.muted} bg="#e9edf2" />
      </View>

      <Pressable style={styles.shareBtn} onPress={share} disabled={sharing}>
        {sharing
          ? <ActivityIndicator color={colors.blue} />
          : <Text style={styles.shareText}>⬆  Share results as CSV</Text>}
      </Pressable>

      <View style={styles.resultTools}>
        <Pressable onPress={onToggleFilter} style={styles.checkboxRow}>
          <View style={[styles.checkbox, problemsOnly && styles.checkboxOn]}>
            {problemsOnly && <Text style={styles.checkboxMark}>✓</Text>}
          </View>
          <Text style={styles.checkboxLabel}>Show only problems</Text>
        </Pressable>
        <Pressable onPress={onBack}><Text style={styles.backLink}>Edit batch</Text></Pressable>
      </View>

      {shown.map((r) => {
        const it = itemByKey[r.filename];
        const name = it?.name || r.filename;
        const o = r.ok ? (OVERALL[r.result.overall] || OVERALL.needs_review) : null;
        const isOpen = open[r.filename];
        return (
          <View key={r.filename} style={styles.resultRow}>
            <Pressable style={styles.resultHead} onPress={() => setOpen((s) => ({ ...s, [r.filename]: !s[r.filename] }))}>
              {it && <Image source={{ uri: it.asset.uri }} style={styles.thumbSmall} />}
              <View style={{ flex: 1 }}>
                <Text style={styles.resultName} numberOfLines={1}>{name}</Text>
                {r.ok
                  ? <Text style={[styles.resultVerdict, { color: o.color }]}>{o.icon} {o.title}</Text>
                  : <Text style={[styles.resultVerdict, { color: colors.red }]}>✗ Error</Text>}
              </View>
              {r.ok && <Text style={styles.resultTime}>{r.result.processing_seconds}s</Text>}
              <Text style={styles.chevron}>{isOpen ? '▾' : '▸'}</Text>
            </Pressable>
            {isOpen && (
              <View style={styles.resultDetail}>
                {r.ok
                  ? r.result.fields.map((f) => <FieldCard key={f.field} field={f} />)
                  : <Text style={styles.errorText}>{r.error}</Text>}
              </View>
            )}
          </View>
        );
      })}

      <Pressable style={styles.resetBtn} onPress={onStartOver}>
        <Text style={styles.resetText}>Start a new batch</Text>
      </Pressable>
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

function Pill({ n, label, color, bg }) {
  if (!n) return null;
  return (
    <View style={[styles.pill, { backgroundColor: bg }]}>
      <Text style={[styles.pillNum, { color }]}>{n}</Text>
      <Text style={[styles.pillLabel, { color }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: colors.bg },
  content: { padding: 16, gap: 12 },

  dropzone: { borderWidth: 2, borderStyle: 'dashed', borderColor: colors.blueLight, borderRadius: 14,
    backgroundColor: '#f4f8fd', alignItems: 'center', justifyContent: 'center', paddingVertical: 22 },
  dropIcon: { fontSize: 34 },
  dropText: { fontSize: 16, fontWeight: '700', color: colors.blue, marginTop: 6 },
  dropSub: { fontSize: 13, color: colors.muted, marginTop: 2 },

  itemCard: { backgroundColor: colors.card, borderRadius: 12, padding: 14, borderWidth: 1, borderColor: colors.line },
  itemTop: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 10 },
  thumb: { width: 44, height: 44, borderRadius: 8, backgroundColor: '#eee' },
  itemName: { flex: 1, fontWeight: '700', color: colors.ink, fontSize: 15 },
  remove: { fontSize: 18, color: colors.muted, fontWeight: '800', paddingHorizontal: 4 },
  expandLink: { color: colors.blue, fontWeight: '700', fontSize: 14, paddingVertical: 4 },
  details: { marginTop: 6 },

  scanBtn: { backgroundColor: colors.blue, borderRadius: 9, paddingHorizontal: 16, justifyContent: 'center' },
  scanText: { color: '#fff', fontWeight: '800', fontSize: 15 },

  checkBtn: { backgroundColor: colors.green, borderRadius: 12, paddingVertical: 16, alignItems: 'center' },
  checkBtnBusy: { backgroundColor: '#8d949c' },
  checkText: { color: '#fff', fontWeight: '800', fontSize: 18 },
  clearLink: { color: colors.blue, fontWeight: '700', textAlign: 'center', paddingVertical: 6 },
  error: { color: colors.red, fontWeight: '600', fontSize: 14 },

  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, paddingVertical: 7, borderRadius: 999 },
  pillNum: { fontWeight: '900', fontSize: 16 },
  pillLabel: { fontWeight: '700', fontSize: 13 },

  shareBtn: { borderWidth: 1.5, borderColor: colors.blue, borderRadius: 10, paddingVertical: 12, alignItems: 'center' },
  shareText: { color: colors.blue, fontWeight: '800', fontSize: 15 },

  resultTools: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  checkboxRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  checkbox: { width: 22, height: 22, borderRadius: 5, borderWidth: 1.5, borderColor: colors.blue, alignItems: 'center', justifyContent: 'center' },
  checkboxOn: { backgroundColor: colors.blue },
  checkboxMark: { color: '#fff', fontWeight: '900', fontSize: 13 },
  checkboxLabel: { color: colors.ink, fontWeight: '600', fontSize: 14 },
  backLink: { color: colors.blue, fontWeight: '700', fontSize: 14 },

  resultRow: { backgroundColor: colors.card, borderRadius: 12, borderWidth: 1, borderColor: colors.line, overflow: 'hidden' },
  resultHead: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12 },
  thumbSmall: { width: 40, height: 40, borderRadius: 7, backgroundColor: '#eee' },
  resultName: { fontWeight: '700', color: colors.ink, fontSize: 14 },
  resultVerdict: { fontWeight: '800', fontSize: 14, marginTop: 2 },
  resultTime: { color: colors.muted, fontSize: 12 },
  chevron: { color: colors.muted, fontSize: 16, width: 16, textAlign: 'center' },
  resultDetail: { padding: 12, paddingTop: 0, gap: 10 },
  errorText: { color: colors.red, fontSize: 14, lineHeight: 19 },

  resetBtn: { borderWidth: 1.5, borderColor: colors.blue, borderRadius: 10, paddingVertical: 13, alignItems: 'center', marginTop: 4 },
  resetText: { color: colors.blue, fontWeight: '800', fontSize: 16 },
});
