import { FULL_BACKUP_MAX_BYTES, FULL_BACKUP_SCHEMA } from './storage.js';

export const ENCRYPTED_BACKUP_SCHEMA = 'learnforge/encrypted-v1';
export const ENCRYPTED_BACKUP_MAX_BYTES = 4 * Math.ceil((FULL_BACKUP_MAX_BYTES + 16) / 3) + 1024;
const ITERATIONS = 600000;
const encoder = new TextEncoder();

function encode(bytes) {
  let binary = '';
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
  }
  return btoa(binary);
}

function decode(value, max, exact) {
  if (typeof value !== 'string' || value.length > 4 * Math.ceil(max / 3)) throw new Error('加密備份格式無效');
  const binary = atob(value);
  if (binary.length > max || (exact && binary.length !== max) || btoa(binary) !== value) throw new Error('加密備份格式無效');
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

function header(salt, nonce) {
  return { schema: ENCRYPTED_BACKUP_SCHEMA, content: FULL_BACKUP_SCHEMA, cipher: 'AES-256-GCM', kdf: 'PBKDF2-SHA-256', iterations: ITERATIONS, salt, nonce };
}

async function derive(password, salt) {
  if (typeof password !== 'string' || !password.length || password.length > 1024) throw new Error('請輸入有效備份密碼');
  const secret = await crypto.subtle.importKey('raw', encoder.encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: ITERATIONS }, secret, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
}

export async function encryptBackup(backup, password) {
  if (typeof password !== 'string' || password.length < 12) throw new Error('加密備份密碼至少 12 字元');
  if (backup?.schema !== FULL_BACKUP_SCHEMA) throw new Error('完整備份格式無效');
  const data = encoder.encode(JSON.stringify(backup));
  if (data.length > FULL_BACKUP_MAX_BYTES) throw new Error('完整備份上限為 32 MB');
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const meta = header(encode(salt), encode(nonce));
  const key = await derive(password, salt);
  const ciphertext = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce, additionalData: encoder.encode(JSON.stringify(meta)) }, key, data);
  return { ...meta, ciphertext: encode(new Uint8Array(ciphertext)) };
}

export async function decryptBackup(envelope, password) {
  const meta = header(envelope?.salt, envelope?.nonce);
  if (!envelope || Object.keys(envelope).length !== Object.keys(meta).length + 1 || Object.entries(meta).some(([key, value]) => envelope[key] !== value)) throw new Error('加密備份格式無效');
  const salt = decode(meta.salt, 16, true);
  const nonce = decode(meta.nonce, 12, true);
  const ciphertext = decode(envelope.ciphertext, FULL_BACKUP_MAX_BYTES + 16, false);
  if (ciphertext.length <= 16) throw new Error('加密備份格式無效');
  const key = await derive(password, salt);
  let plaintext;
  try {
    plaintext = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: nonce, additionalData: encoder.encode(JSON.stringify(meta)) }, key, ciphertext);
  } catch {
    throw new Error('密碼錯誤或備份已損毀');
  }
  const backup = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(plaintext));
  if (backup?.schema !== FULL_BACKUP_SCHEMA) throw new Error('完整備份格式無效');
  return backup;
}
