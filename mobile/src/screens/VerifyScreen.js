import { useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, Pressable, Image, ActivityIndicator, Alert,
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import Field from '../components/Field';
import VerdictBanner from '../components/VerdictBanner';
import FieldCard from '../components/FieldCard';
import { verify } from '../api';
import { shareDeterminationRecord } from '../export';
import { colors } from '../theme';

const EMPTY = { brand_name: '', class_type: '', alcohol_content: '', net_contents: '', upc: '' };

export default function VerifyScreen({ requestScan }) {
  const [form, setForm] = useState(EMPTY);
  const [asset, setAsset] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [sharing, setSharing] = useState(false);

  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  const scanUpc = () => requestScan((digits) => setForm((f) => ({ ...f, upc: digits })));

  async function shareRecord() {
    setSharing(true);
    try {
      await shareDeterminationRecord(result, {
        filename: asset?.fileName,
        requestId: result.__requestId,
        generatedAt: new Date().toISOString(),
      });
    } catch (e) {
      Alert.alert('Could not export', e.message || 'Sharing failed.');
    } finally { setSharing(false); }
  }

  async function pickImage(fromCamera) {
    const perm = fromCamera
      ? await ImagePicker.requestCameraPermissionsAsync()
      : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      Alert.alert('Permission needed', `Please allow ${fromCamera ? 'camera' : 'photo'} access to add a label image.`);
      return;
    }
    const opts = { mediaTypes: ['images'], quality: 0.8 };
    const res = fromCamera
      ? await ImagePicker.launchCameraAsync(opts)
      : await ImagePicker.launchImageLibraryAsync(opts);
    if (!res.canceled && res.assets?.length) setAsset(res.assets[0]);
  }

  function addLabel() {
    Alert.alert('Label image', 'Add the label artwork to check.', [
      { text: 'Take photo', onPress: () => pickImage(true) },
      { text: 'Choose from library', onPress: () => pickImage(false) },
      { text: 'Cancel', style: 'cancel' },
    ]);
  }

  async function check() {
    setError(''); setResult(null);
    if (!asset) { setError('Add a label image first.'); return; }
    if (!form.brand_name.trim()) { setError('Brand Name is required.'); return; }
    setBusy(true);
    try {
      const body = await verify(form, asset);
      setResult(body);
    } catch (e) {
      setError(e.message);
    } finally { setBusy(false); }
  }

  function reset() { setForm(EMPTY); setAsset(null); setResult(null); setError(''); }

  return (
    <ScrollView style={styles.fill} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
      {/* Label image */}
      <Pressable style={styles.dropzone} onPress={addLabel}>
        {asset ? (
          <Image source={{ uri: asset.uri }} style={styles.preview} resizeMode="contain" />
        ) : (
          <>
            <Text style={styles.dropIcon}>📷</Text>
            <Text style={styles.dropText}>Tap to add the label image</Text>
            <Text style={styles.dropSub}>Take a photo or choose from your library</Text>
          </>
        )}
      </Pressable>
      {asset && <Pressable onPress={addLabel}><Text style={styles.changeLink}>Change image</Text></Pressable>}

      {/* Application fields */}
      <Field label="Brand Name" required value={form.brand_name} onChangeText={set('brand_name')}
        placeholder="e.g. OLD TOM DISTILLERY" />
      <Field label="Class / Type" value={form.class_type} onChangeText={set('class_type')}
        placeholder="e.g. Kentucky Straight Bourbon Whiskey" autoCapitalize="words" />
      <Field label="Alcohol Content" value={form.alcohol_content} onChangeText={set('alcohol_content')}
        placeholder="e.g. 45% Alc./Vol." autoCapitalize="none" />
      <Field label="Net Contents" value={form.net_contents} onChangeText={set('net_contents')}
        placeholder="e.g. 750 mL" autoCapitalize="none" />

      {/* UPC with native Scan */}
      <Field label="UPC / Barcode" optional value={form.upc} onChangeText={set('upc')}
        placeholder="0 12345 67890 5" autoCapitalize="none" keyboardType="number-pad">
        <Pressable style={styles.scanBtn} onPress={scanUpc}>
          <Text style={styles.scanText}>📷  Scan</Text>
        </Pressable>
      </Field>
      <Text style={styles.upcHint}>Cross-checked against the barcode printed on the label.</Text>

      <Pressable style={[styles.checkBtn, busy && styles.checkBtnBusy]} onPress={check} disabled={busy}>
        {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.checkText}>Check This Label</Text>}
      </Pressable>
      {!!error && <Text style={styles.error}>{error}</Text>}

      {/* Result */}
      {result && (
        <View style={styles.results}>
          <VerdictBanner result={result} />
          {result.fields.map((f) => <FieldCard key={f.field} field={f} />)}
          {!!result.extraction_notes && <Text style={styles.note}>📝 {result.extraction_notes}</Text>}
          <Pressable style={styles.shareBtn} onPress={shareRecord} disabled={sharing}>
            {sharing
              ? <ActivityIndicator color={colors.blue} />
              : <Text style={styles.shareText}>⬆  Share determination record</Text>}
          </Pressable>
          <Pressable style={styles.resetBtn} onPress={reset}>
            <Text style={styles.resetText}>Check another label</Text>
          </Pressable>
        </View>
      )}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: colors.bg },
  content: { padding: 16, gap: 4 },

  dropzone: { borderWidth: 2, borderStyle: 'dashed', borderColor: colors.blueLight, borderRadius: 14,
    backgroundColor: '#f4f8fd', alignItems: 'center', justifyContent: 'center', paddingVertical: 26, minHeight: 150 },
  dropIcon: { fontSize: 38 },
  dropText: { fontSize: 16, fontWeight: '700', color: colors.blue, marginTop: 6 },
  dropSub: { fontSize: 13, color: colors.muted, marginTop: 2 },
  preview: { width: '100%', height: 220, borderRadius: 10 },
  changeLink: { color: colors.blue, fontWeight: '700', textAlign: 'center', paddingVertical: 8, marginBottom: 6 },

  scanBtn: { backgroundColor: colors.blue, borderRadius: 9, paddingHorizontal: 16, justifyContent: 'center' },
  scanText: { color: '#fff', fontWeight: '800', fontSize: 15 },
  upcHint: { color: colors.muted, fontSize: 13, marginTop: -8, marginBottom: 8 },

  checkBtn: { backgroundColor: colors.green, borderRadius: 12, paddingVertical: 16, alignItems: 'center', marginTop: 6 },
  checkBtnBusy: { backgroundColor: '#8d949c' },
  checkText: { color: '#fff', fontWeight: '800', fontSize: 18 },
  error: { color: colors.red, fontWeight: '600', marginTop: 10, fontSize: 14 },

  results: { marginTop: 18, gap: 10 },
  note: { backgroundColor: '#fff', borderRadius: 10, padding: 12, color: '#444', borderWidth: 1, borderColor: colors.line },
  shareBtn: { borderWidth: 1.5, borderColor: colors.blue, borderRadius: 10, paddingVertical: 13, alignItems: 'center', marginTop: 6 },
  shareText: { color: colors.blue, fontWeight: '800', fontSize: 15 },
  resetBtn: { borderWidth: 1.5, borderColor: colors.blue, borderRadius: 10, paddingVertical: 13, alignItems: 'center', marginTop: 6 },
  resetText: { color: colors.blue, fontWeight: '800', fontSize: 16 },
});
