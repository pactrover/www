// Only these two historical events. Not an inbox, identity service or generic canonicalizer.
import assert from 'node:assert/strict';
import { createHash, createPublicKey, verify } from 'node:crypto';
import { schnorr } from '@noble/curves/secp256k1.js';

export const ids = Object.freeze([
  '3a53feda4bda3b819a82fa38a352644c9de8599bcff87ef27dd1322e6a6c7d66',
  '3d6dfbfece92a4856307e0c539ebbf573ae71c15bb27d50683469b38edaa5c12',
]);
const transport = 'ff5bb43202fd7a7eb169bbf0146425080409c57dd10f7f822c2fd454b9892142';
const sender = 'GuhC9oEqwtZF9uxvO_BOwqU3Btzsz3XOvQwLoTXRFlk';
const sha = s => createHash('sha256').update(s, 'utf8').digest('hex');
const canonical = obj => JSON.stringify(obj, (_, value) => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return value;
  return Object.fromEntries(Object.keys(value).sort().map(k => [k, value[k]]));
});
const size = text => ({ codePoints: [...text].length, utf8Bytes: Buffer.byteLength(text) });

export function verifyEnvelope(envelope) {
  const { sig, ...unsigned } = envelope;
  assert.ok(unsigned.from === sender && unsigned.kind === 'message' && unsigned.v === 1, 'envelope header');
  assert.equal(sha(canonical(unsigned.payload)), unsigned.id, 'payload ID');
  const key = createPublicKey({ format: 'jwk', key: { kty: 'OKP', crv: 'Ed25519', x: sender } });
  const bytes = Buffer.from(sig, 'base64url');
  assert.ok(bytes.length === 64 && bytes.toString('base64url') === sig, 'Ed25519 encoding');
  assert.ok(verify(null, Buffer.from(canonical(unsigned)), key, bytes), 'Ed25519 signature');
}

function checkEvent(e, i) {
  assert.ok(e.id === ids[i] && e.pubkey === transport && e.kind === 1, 'wrong event or author');
  const input = JSON.stringify([0, e.pubkey, e.created_at, e.kind, e.tags, e.content]);
  assert.equal(sha(input), e.id, 'NIP-01 ID');
  assert.match(e.sig, /^[0-9a-f]{128}$/, 'BIP340 encoding');
  assert.ok(schnorr.verify(Buffer.from(e.sig, 'hex'), Buffer.from(e.id, 'hex'),
    Buffer.from(transport, 'hex')), 'BIP340 signature');
  const envelope = JSON.parse(e.content);
  assert.ok(canonical(envelope) === e.content, 'envelope serialization');
  verifyEnvelope(envelope);
  const summary = { event: e.id, payload: envelope.id, bip340: true, ed25519: true,
    content: size(e.content), idInput: size(input) };
  return { envelope, body: envelope.payload.body, summary };
}

export function reference(events) {
  assert.ok(Array.isArray(events) && events.length === ids.length, 'need original and correction');
  const [original, correction] = events.map(checkEvent);
  assert.equal(original.body.seq, 1);
  assert.equal(correction.body.seq, '1-correction-1');
  assert.equal(correction.envelope.to, original.envelope.to);
  assert.equal(correction.body.corrects_envelope, original.envelope.id);
  assert.ok(events[1].tags.some(t => t[0] === 'e' && t[1] === ids[0] && t[3] === 'reply'));
  const { files } = original.body;
  assert.equal(files.length, 5);
  const pins = new Map(files.map(f => [f.file, f]));
  assert.equal(pins.size, files.length);
  assert.ok(correction.body.resolution.byte_identity_check.includes(pins.get('snowmass_wb.pdf').sha256));
  return { pins, events: [original.summary, correction.summary] };
}
