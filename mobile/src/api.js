// API client for the TTB Label Verifier backend (the existing FastAPI app).
// The base URL is configurable and persisted; by default we derive the dev
// machine's IP from Metro's hostUri so a phone on the same Wi-Fi reaches the
// backend with no setup. A native app isn't subject to CORS, so no server
// change is needed beyond binding uvicorn to 0.0.0.0.
import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';

const KEY = 'ttb_api_base_url';
const PORT = 8000;

export function defaultBaseUrl() {
  const hostUri =
    Constants.expoConfig?.hostUri ||
    Constants.expoGoConfig?.debuggerHost ||
    Constants.manifest2?.extra?.expoGo?.debuggerHost ||
    '';
  const host = String(hostUri).split(':')[0];
  if (host && host !== 'localhost' && host !== '127.0.0.1') return `http://${host}:${PORT}`;
  return '';
}

let cached = null;

export async function getBaseUrl() {
  if (cached !== null) return cached;
  const stored = await AsyncStorage.getItem(KEY);
  cached = (stored && stored.trim()) || defaultBaseUrl();
  return cached;
}

export async function setBaseUrl(url) {
  cached = String(url || '').trim().replace(/\/+$/, '');
  await AsyncStorage.setItem(KEY, cached);
  return cached;
}

async function request(path, options = {}, timeoutMs = 25000) {
  const base = await getBaseUrl();
  if (!base) {
    throw new Error('No server address set. Tap the gear icon and enter your server URL (e.g. http://192.168.1.20:8000).');
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let resp;
  try {
    resp = await fetch(base + path, { ...options, signal: controller.signal });
  } catch (err) {
    if (err.name === 'AbortError') throw new Error('The server took too long to respond. Check the connection and try again.');
    throw new Error(`Could not reach the server at ${base}. Confirm it's running and reachable from this phone.`);
  } finally {
    clearTimeout(timer);
  }
  const text = await resp.text();
  let body;
  try { body = text ? JSON.parse(text) : {}; } catch { body = { detail: text }; }
  if (!resp.ok) throw new Error(body.detail || `Request failed (${resp.status}).`);
  // Stash the audit request id for the determination record, non-enumerably so
  // it never leaks into rendering or the exported JSON's fields.
  if (body && typeof body === 'object' && !Array.isArray(body)) {
    Object.defineProperty(body, '__requestId', {
      value: resp.headers.get('X-Request-ID') || null, enumerable: false,
    });
  }
  return body;
}

export async function health() {
  return request('/api/health', { method: 'GET' }, 8000);
}

// asset: an expo-image-picker asset { uri, fileName, mimeType }
export async function verify(form, asset) {
  const fd = new FormData();
  fd.append('image', {
    uri: asset.uri,
    name: asset.fileName || 'label.jpg',
    type: asset.mimeType || 'image/jpeg',
  });
  fd.append('brand_name', form.brand_name);
  for (const k of ['class_type', 'alcohol_content', 'net_contents', 'upc']) {
    if (form[k] && form[k].trim()) fd.append(k, form[k].trim());
  }
  return request('/api/verify', { method: 'POST', body: fd }, 30000);
}

// items: [{ key, asset, brand_name, class_type, alcohol_content, net_contents, upc }]
// `key` is the per-item filename the backend uses to match an image to its
// application data; we generate stable keys so picker-supplied names (often
// null or duplicated) can't collide. Returns the raw [{filename, ok, error,
// result}] array, where `filename` is each item's `key`.
export async function verifyBatch(items) {
  const fd = new FormData();
  const applications = {};
  for (const it of items) {
    fd.append('images', {
      uri: it.asset.uri,
      name: it.key,
      type: it.asset.mimeType || 'image/jpeg',
    });
    applications[it.key] = {
      brand_name: (it.brand_name || '').trim(),
      class_type: (it.class_type || '').trim() || null,
      alcohol_content: (it.alcohol_content || '').trim() || null,
      net_contents: (it.net_contents || '').trim() || null,
      upc: (it.upc || '').trim() || null,
    };
  }
  fd.append('applications', JSON.stringify(applications));
  // Allow generous time: the backend processes BATCH_CONCURRENCY at a time.
  return request('/api/verify-batch', { method: 'POST', body: fd }, 90000);
}
