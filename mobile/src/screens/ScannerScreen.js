import { useState, useRef } from 'react';
import { View, Text, StyleSheet, Pressable, SafeAreaView } from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { colors } from '../theme';

// 1-D product symbologies an alcohol label carries.
const BARCODE_TYPES = ['upc_a', 'upc_e', 'ean13', 'ean8'];

export default function ScannerScreen({ onDetected, onCancel }) {
  const [permission, requestPermission] = useCameraPermissions();
  const [scanned, setScanned] = useState(false);
  const lockRef = useRef(false); // guards against the rapid repeat callbacks

  function handleScan({ data }) {
    if (lockRef.current) return;
    const digits = String(data || '').replace(/\D/g, '');
    if (!digits) return;
    lockRef.current = true;
    setScanned(true);
    onDetected(digits);
  }

  if (!permission) {
    return <View style={styles.fill} />; // permissions still loading
  }

  if (!permission.granted) {
    return (
      <SafeAreaView style={[styles.fill, styles.center]}>
        <Text style={styles.permTitle}>Camera access needed</Text>
        <Text style={styles.permBody}>
          To scan a barcode, allow camera access. You can also type the UPC in by hand.
        </Text>
        <Pressable style={styles.primaryBtn} onPress={requestPermission}>
          <Text style={styles.primaryBtnText}>Allow camera</Text>
        </Pressable>
        <Pressable style={styles.ghostBtn} onPress={onCancel}>
          <Text style={styles.ghostBtnText}>Enter it by hand</Text>
        </Pressable>
      </SafeAreaView>
    );
  }

  return (
    <View style={styles.fill}>
      <CameraView
        style={StyleSheet.absoluteFill}
        facing="back"
        barcodeScannerSettings={{ barcodeTypes: BARCODE_TYPES }}
        onBarcodeScanned={scanned ? undefined : handleScan}
      />
      {/* Dim overlay with a clear aiming window in the middle. */}
      <View style={styles.overlay}>
        <View style={styles.dim} />
        <View style={styles.middleRow}>
          <View style={styles.dim} />
          <View style={styles.window}>
            <View style={[styles.corner, styles.tl]} />
            <View style={[styles.corner, styles.tr]} />
            <View style={[styles.corner, styles.bl]} />
            <View style={[styles.corner, styles.br]} />
          </View>
          <View style={styles.dim} />
        </View>
        <View style={[styles.dim, styles.bottom]}>
          <Text style={styles.hint}>Line the barcode up inside the box</Text>
        </View>
      </View>
      <SafeAreaView style={styles.topBar}>
        <Pressable style={styles.cancelBtn} onPress={onCancel} hitSlop={12}>
          <Text style={styles.cancelText}>✕  Cancel</Text>
        </Pressable>
        <Text style={styles.topTitle}>Scan barcode</Text>
        <View style={{ width: 80 }} />
      </SafeAreaView>
    </View>
  );
}

const WINDOW_H = 150;
const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: '#000' },
  center: { alignItems: 'center', justifyContent: 'center', padding: 28, gap: 14 },
  permTitle: { color: '#fff', fontSize: 20, fontWeight: '800' },
  permBody: { color: '#cdd5e0', fontSize: 15, textAlign: 'center', lineHeight: 21 },
  primaryBtn: { backgroundColor: colors.blue, paddingHorizontal: 22, paddingVertical: 13, borderRadius: 10, marginTop: 6 },
  primaryBtnText: { color: '#fff', fontWeight: '800', fontSize: 16 },
  ghostBtn: { paddingHorizontal: 22, paddingVertical: 11 },
  ghostBtnText: { color: '#9fb0c6', fontWeight: '700', fontSize: 15 },

  overlay: { ...StyleSheet.absoluteFillObject },
  dim: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)' },
  middleRow: { height: WINDOW_H, flexDirection: 'row' },
  window: { width: '78%', borderRadius: 10 },
  bottom: { alignItems: 'center', paddingTop: 18 },
  hint: { color: '#fff', fontSize: 15, fontWeight: '600' },
  corner: { position: 'absolute', width: 26, height: 26, borderColor: '#fff' },
  tl: { top: 0, left: 0, borderTopWidth: 3, borderLeftWidth: 3, borderTopLeftRadius: 10 },
  tr: { top: 0, right: 0, borderTopWidth: 3, borderRightWidth: 3, borderTopRightRadius: 10 },
  bl: { bottom: 0, left: 0, borderBottomWidth: 3, borderLeftWidth: 3, borderBottomLeftRadius: 10 },
  br: { bottom: 0, right: 0, borderBottomWidth: 3, borderRightWidth: 3, borderBottomRightRadius: 10 },

  topBar: { position: 'absolute', top: 0, left: 0, right: 0, flexDirection: 'row',
    alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 14, paddingTop: 8 },
  cancelBtn: { width: 80 },
  cancelText: { color: '#fff', fontSize: 16, fontWeight: '700' },
  topTitle: { color: '#fff', fontSize: 16, fontWeight: '800' },
});
