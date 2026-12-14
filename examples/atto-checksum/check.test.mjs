// Offline tests against the actual signed events retrieved with save.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { compare, load, report } from './check.mjs';
import { reference, verifyEnvelope } from './reference.mjs';

const pair = load('events.local.json');
const { events, pins } = reference(pair);
const a = load('3270.json', report), b = load('3277.json', report);
const arc = 'arc_paper.pdf';

test('original and correction authenticate; code points are not UTF-8 bytes', () => {
  assert.equal(events.length, 2);
  assert.ok(events.every(e => e.ed25519 && e.bip340));
  assert.deepEqual(events[0].content, { codePoints: 12205, utf8Bytes: 12232 });
  assert.deepEqual(events[0].idInput, { codePoints: 13293, utf8Bytes: 13320 });
  assert.equal(pins.get(arc).url, 'https://www.osti.gov/servlets/purl/17429990');
  assert.ok([...pins.values()].every(row => !Object.hasOwn(row, 'sha512')));
});
test('wrong pair or missing correction fails', () => {
  for (const bad of [pair.slice(0, 1), pair.toReversed(), [pair[0], pair[0]]]) {
    assert.throws(() => reference(bad));
  }
});
test('altered content fails ID verification, including one trailing space', () => {
  for (const i of [0, 1]) {
    const bad = structuredClone(pair);
    bad[i].content += ' ';
    assert.throws(() => reference(bad), /NIP-01/);
  }
});
test('the same ID can carry a broken Schnorr signature', () => {
  const bad = structuredClone(pair);
  bad[1].sig = '0'.repeat(128);
  assert.throws(() => reference(bad), /BIP340 signature/);
});
test('check both inner failure paths directly, independent of outer ID', () => {
  const p = JSON.parse(pair[0].content);
  assert.throws(() => verifyEnvelope({ ...p, payload: {} }), /payload ID/);
  assert.throws(() => verifyEnvelope({ ...p, ts: p.ts + 1 }), /Ed25519 signature/);
});
test('two reports cover five claims, but four comparable matches; order does not matter', () => {
  const { totals, files } = compare(pins, [a, b.toReversed()]);
  assert.deepEqual(totals, { signedFiles: 5, withMatchOrClaim: 5, withMatchingSizeAndSha256: 4, withDifference: 0 });
  assert.deepEqual(files.find(x => x.file === arc).results, ['BLOCKED', 'CLAIM_ONLY']);
  assert.equal(compare(pins, [a, a]).totals.withMatchingSizeAndSha256, 4);
  assert.equal(compare(pins, [b]).totals.withMatchingSizeAndSha256, 0);
});
test('a blocker is neither a mismatch nor a zero-byte measurement', () => {
  const { totals, files } = compare(pins, [[{ file: arc, blocked: true }]]);
  assert.deepEqual(totals, { signedFiles: 5, withMatchOrClaim: 0, withMatchingSizeAndSha256: 0, withDifference: 0 });
  assert.equal(files.filter(x => x.results[0] === 'NOT_LISTED').length, 4);
});
test('one conflicting observation stays visible even alongside a match', () => {
  const row = a[0], changed = { ...row, sha256: '0'.repeat(64) };
  const { totals, files } = compare(pins, [a, [changed], [{ ...row, bytes: 42 }],
    [{ ...changed, bytes: 42 }], [{ ...b[0], bytes: 42 }]]);
  assert.equal(totals.withDifference, 1);
  assert.deepEqual(files[0].results, ['MATCH', 'HASH_DIFFERS', 'SIZE_DIFFERS', 'BOTH_DIFFER', 'SIZE_DIFFERS']);
});
test('duplicate JSON keys and rounded numbers cannot silently change a measurement', () => {
  assert.throws(() => report('[{"blocked":false,"blocked":true}]'));
  assert.throws(() => report('[{"bytes":245130.000000000001}]'));
});
test('no inferred hash, unknown file, duplicate, extra field or blocker with numbers', () => {
  const r = a[0];
  for (const rows of [[], [r, r], [{ ...r, blocked: true }], [{ ...r, file: 'unknown' }],
    [{ ...r, sha256: r.sha256.slice(0, 8) }], [{ ...r, bytes: '245130' }], [{ ...r, bytes: 0 }],
    [{ ...r, private: true }], [{ file: arc, bytes: 1 }], [{ file: arc, blocked: false }]]) {
    assert.throws(() => compare(pins, [rows]));
  }
});
