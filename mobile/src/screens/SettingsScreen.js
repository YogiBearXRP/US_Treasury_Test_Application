import { useState, useEffect } from 'react';
import { View, Text, TextInput, StyleSheet, Pressable, ScrollView, ActivityIndicator } from 'react-native';
import { getBaseUrl, setBaseUrl, defaultBaseUrl, health } from '../api';
import { colors } from '../theme';

export default function SettingsScreen({ onClose }) {
  const [url, setUrl] = useState('');
  const [test, setTest] = useState(null); // {ok, msg}
  const [testing, setTesting] = useState(false);

  useEffect(() => { getBaseUrl().then((u) => setUrl(u || defaultBaseUrl())); }, []);

  async function save() {
    await setBaseUrl(url);
    onClose();
  }

  async function testConnection() {
    setTesting(true); setTest(null);
    try {
      await setBaseUrl(url);
      const h = await health();
      setTest({ ok: true, msg: `Connected — ${h.extractor === 'mock' ? 'demo mode' : 'live'}, v${h.version}.` });
    } catch (e) {
      setTest({ ok: false, msg: e.message });
    } finally { setTesting(false); }
  }

  return (
    <ScrollView style={styles.fill} contentContainerStyle={styles.content}>
      <Text style={styles.h1}>Server settings</Text>
      <Text style={styles.body}>
        The app talks to the TTB Label Verifier backend. On the same Wi-Fi as the
        computer running it, the address below is detected automatically — change
        it only if needed (e.g. a deployed URL).
      </Text>

      <Text style={styles.label}>Server URL</Text>
      <TextInput
        style={styles.input}
        value={url}
        onChangeText={setUrl}
        placeholder="http://192.168.1.20:8000"
        placeholderTextColor={colors.muted}
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType="url"
        inputMode="url"
      />

      <Pressable style={styles.testBtn} onPress={testConnection} disabled={testing}>
        {testing ? <ActivityIndicator color={colors.blue} /> : <Text style={styles.testText}>Test connection</Text>}
      </Pressable>
      {test && (
        <Text style={[styles.testResult, { color: test.ok ? colors.green : colors.red }]}>
          {test.ok ? '✓ ' : '✗ '}{test.msg}
        </Text>
      )}

      <View style={styles.actions}>
        <Pressable style={styles.saveBtn} onPress={save}>
          <Text style={styles.saveText}>Save</Text>
        </Pressable>
        <Pressable style={styles.cancelBtn} onPress={onClose}>
          <Text style={styles.cancelText}>Cancel</Text>
        </Pressable>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: colors.bg },
  content: { padding: 20, gap: 6 },
  h1: { fontSize: 22, fontWeight: '800', color: colors.blue, marginBottom: 4 },
  body: { color: '#444', fontSize: 14, lineHeight: 20, marginBottom: 12 },
  label: { fontSize: 14, fontWeight: '700', color: '#333', marginBottom: 6 },
  input: { borderWidth: 1.5, borderColor: colors.line, borderRadius: 9, paddingHorizontal: 14,
    paddingVertical: 12, fontSize: 16, color: colors.ink, backgroundColor: '#fff' },
  testBtn: { alignSelf: 'flex-start', marginTop: 12, borderWidth: 1.5, borderColor: colors.blue,
    borderRadius: 8, paddingHorizontal: 16, paddingVertical: 9 },
  testText: { color: colors.blue, fontWeight: '700', fontSize: 15 },
  testResult: { marginTop: 10, fontSize: 14, fontWeight: '600' },
  actions: { flexDirection: 'row', gap: 12, marginTop: 24 },
  saveBtn: { flex: 1, backgroundColor: colors.green, borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  saveText: { color: '#fff', fontWeight: '800', fontSize: 16 },
  cancelBtn: { paddingHorizontal: 20, paddingVertical: 14, alignItems: 'center', justifyContent: 'center' },
  cancelText: { color: colors.blue, fontWeight: '700', fontSize: 16 },
});
