// Shared palette + spacing, mirroring the web app's federal look.
export const colors = {
  blue: '#1a4480',
  blueDark: '#112c54',
  blueLight: '#2b5797',
  green: '#2e8540',
  greenDark: '#166a2e',
  red: '#d83933',
  redBg: '#fde0e0',
  amber: '#bb8b00',
  amberBg: '#fbeec2',
  greenBg: '#e3f2e7',
  ink: '#1b1b1b',
  muted: '#5b616b',
  line: '#d6dae0',
  bg: '#eef1f5',
  card: '#ffffff',
  cream: '#f5eedc',
};

// Per-verdict color + label + glyph, matching app.js.
export const VERDICT = {
  match: { color: colors.green, bg: colors.greenBg, label: 'Match', icon: '✓' },
  mismatch: { color: colors.red, bg: colors.redBg, label: 'Mismatch', icon: '✗' },
  missing: { color: colors.red, bg: colors.redBg, label: 'Not Found', icon: '✗' },
  needs_review: { color: colors.amber, bg: colors.amberBg, label: 'Needs Review', icon: '⚠' },
  not_checked: { color: colors.muted, bg: '#eef1f5', label: 'Not Checked', icon: '–' },
};

export const OVERALL = {
  pass: { color: colors.green, title: 'All checks passed', sub: 'Every provided field matches the application.', icon: '✓' },
  fail: { color: colors.red, title: 'Problems found', sub: 'One or more fields need to be corrected.', icon: '✗' },
  needs_review: { color: colors.amber, title: 'Needs human review', sub: 'An agent should take a closer look.', icon: '⚠' },
};

export const FIELD_LABELS = {
  brand_name: 'Brand Name',
  class_type: 'Class / Type',
  alcohol_content: 'Alcohol Content',
  net_contents: 'Net Contents',
  barcode: 'UPC / Barcode',
  government_warning: 'Government Warning',
};
