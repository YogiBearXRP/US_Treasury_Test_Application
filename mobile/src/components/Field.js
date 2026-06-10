import { View, Text, TextInput, StyleSheet } from 'react-native';
import { colors } from '../theme';

export default function Field({ label, required, optional, children, ...inputProps }) {
  return (
    <View style={styles.wrap}>
      <Text style={styles.label}>
        {label}
        {required && <Text style={styles.req}>  REQUIRED</Text>}
        {optional && <Text style={styles.opt}>  OPTIONAL</Text>}
      </Text>
      <View style={styles.inputRow}>
        <TextInput
          style={[styles.input, children && styles.inputFlex]}
          placeholderTextColor={colors.muted}
          autoCapitalize="characters"
          autoCorrect={false}
          {...inputProps}
        />
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginBottom: 14 },
  label: { fontSize: 14, fontWeight: '700', color: '#333', marginBottom: 6 },
  req: { color: colors.red, fontSize: 11, fontWeight: '800' },
  opt: { color: colors.muted, fontSize: 11, fontWeight: '800' },
  inputRow: { flexDirection: 'row', gap: 10, alignItems: 'stretch' },
  input: { borderWidth: 1.5, borderColor: colors.line, borderRadius: 9, paddingHorizontal: 14,
    paddingVertical: 12, fontSize: 16, color: colors.ink, backgroundColor: '#fff' },
  inputFlex: { flex: 1 },
});
