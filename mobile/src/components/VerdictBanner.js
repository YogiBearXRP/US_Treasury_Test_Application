import { View, Text, StyleSheet } from 'react-native';
import { OVERALL, colors } from '../theme';

export default function VerdictBanner({ result }) {
  const o = OVERALL[result.overall] || OVERALL.needs_review;
  return (
    <View style={[styles.banner, { backgroundColor: o.color }]}>
      <Text style={styles.icon}>{o.icon}</Text>
      <View style={styles.textWrap}>
        <Text style={styles.title}>{o.title}</Text>
        <Text style={styles.sub}>{o.sub}</Text>
      </View>
      {result.processing_seconds != null && (
        <Text style={styles.time}>{result.processing_seconds}s</Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  banner: { flexDirection: 'row', alignItems: 'center', padding: 16, borderRadius: 12, gap: 12 },
  icon: { fontSize: 30, color: '#fff', fontWeight: '900' },
  textWrap: { flex: 1 },
  title: { color: '#fff', fontSize: 18, fontWeight: '800' },
  sub: { color: 'rgba(255,255,255,0.9)', fontSize: 13, marginTop: 2 },
  time: { color: 'rgba(255,255,255,0.9)', fontSize: 13, fontWeight: '600' },
});
