import { useState, useRef } from 'react';
import { StyleSheet, View, Text, Pressable, Modal, SafeAreaView } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import VerifyScreen from './src/screens/VerifyScreen';
import BatchScreen from './src/screens/BatchScreen';
import ScannerScreen from './src/screens/ScannerScreen';
import SettingsScreen from './src/screens/SettingsScreen';
import { colors } from './src/theme';

export default function App() {
  const [mode, setMode] = useState('single'); // 'single' | 'batch'
  const [scanning, setScanning] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // Any screen can request a scan; the callback receives the scanned digits.
  // A ref avoids stale closures and lets a per-item handler be swapped in.
  const scanCb = useRef(null);

  const requestScan = (cb) => { scanCb.current = cb; setScanning(true); };
  const onDetected = (digits) => { const cb = scanCb.current; scanCb.current = null; setScanning(false); cb?.(digits); };
  const onCancelScan = () => { scanCb.current = null; setScanning(false); };

  return (
    <SafeAreaView style={styles.root}>
      <StatusBar style="dark" />

      {/* Shared header */}
      <View style={styles.header}>
        <View style={styles.seal}><Text style={styles.sealText}>TTB</Text></View>
        <View style={{ flex: 1 }}>
          <Text style={styles.title}>Label Verifier</Text>
          <Text style={styles.subtitle}>Check artwork against the application</Text>
        </View>
        <Pressable onPress={() => setSettingsOpen(true)} hitSlop={12}>
          <Text style={styles.gear}>⚙</Text>
        </Pressable>
      </View>

      {/* Single / Batch tabs */}
      <View style={styles.tabs}>
        <Tab label="One Label" active={mode === 'single'} onPress={() => setMode('single')} />
        <Tab label="Many Labels" active={mode === 'batch'} onPress={() => setMode('batch')} />
      </View>

      <View style={styles.body}>
        {mode === 'single'
          ? <VerifyScreen requestScan={requestScan} />
          : <BatchScreen requestScan={requestScan} />}
      </View>

      {/* Full-screen native barcode scanner */}
      <Modal visible={scanning} animationType="slide" onRequestClose={onCancelScan}>
        <ScannerScreen onDetected={onDetected} onCancel={onCancelScan} />
      </Modal>

      {/* Server settings */}
      <Modal visible={settingsOpen} animationType="slide" onRequestClose={() => setSettingsOpen(false)}>
        <SafeAreaView style={styles.modalSafe}>
          <SettingsScreen onClose={() => setSettingsOpen(false)} />
        </SafeAreaView>
      </Modal>
    </SafeAreaView>
  );
}

function Tab({ label, active, onPress }) {
  return (
    <Pressable style={[styles.tab, active && styles.tabActive]} onPress={onPress}>
      <Text style={[styles.tabText, active && styles.tabTextActive]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  body: { flex: 1 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingVertical: 10 },
  seal: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.blue, alignItems: 'center', justifyContent: 'center' },
  sealText: { color: '#fff', fontWeight: '900', fontSize: 14 },
  title: { fontSize: 22, fontWeight: '800', color: colors.blue },
  subtitle: { fontSize: 13, color: colors.muted },
  gear: { fontSize: 24, color: colors.blue },

  tabs: { flexDirection: 'row', paddingHorizontal: 16, gap: 8, paddingBottom: 8 },
  tab: { flex: 1, paddingVertical: 10, borderRadius: 9, backgroundColor: '#e2e7ee', alignItems: 'center' },
  tabActive: { backgroundColor: colors.blue },
  tabText: { fontWeight: '800', fontSize: 15, color: colors.blueDark },
  tabTextActive: { color: '#fff' },

  modalSafe: { flex: 1, backgroundColor: colors.bg },
});
