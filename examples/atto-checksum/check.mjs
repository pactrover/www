// Offline. Compare transcribed numbers, not PDF contents. No acceptance/payment logic.
import assert from 'node:assert/strict';
import { readFileSync, statSync } from 'node:fs';
import { reference } from './reference.mjs';

assert.ok(typeof import.meta.main === 'boolean', 'Use Node 24.2 or newer');

export function load(path, parse = JSON.parse) {
  const stat = statSync(path);
  assert.ok(stat.isFile() && stat.size <= 256 * 1024, 'need a small regular file');
  return parse(new TextDecoder('utf-8', { fatal: true }).decode(readFileSync(path)));
}

// The only allowed report strings are simple ASCII keys, file names and hex.
// Require plain integer notation and reject duplicate keys lost by JSON.parse.
export function report(text) {
  const rows = JSON.parse(text);
  assert.ok(text.replace(/[ \t\r\n]/g, '') === JSON.stringify(rows), 'noncanonical report');
  return rows;
}

function classify(row, pin) {
  const fields = Object.keys(row).sort().join(',');
  if (fields === 'blocked,file' && row.blocked === true) return 'BLOCKED';
  assert.ok(Number.isSafeInteger(row.bytes) && row.bytes > 0, 'need a positive byte count');
  if (fields === 'bytes,file,reportedMatch' && row.reportedMatch === true) {
    return row.bytes === pin.bytes ? 'CLAIM_ONLY' : 'SIZE_DIFFERS';
  }
  assert.equal(fields, 'bytes,file,sha256', 'need a digest, explicit match claim or blocker');
  assert.match(row.sha256, /^[0-9a-fA-F]{64}$/, 'need full SHA-256');
  const sameHash = row.sha256.toLowerCase() === pin.sha256;
  if (row.bytes !== pin.bytes) return sameHash ? 'SIZE_DIFFERS' : 'BOTH_DIFFER';
  return sameHash ? 'MATCH' : 'HASH_DIFFERS';
}

export function compare(pins, reports) {
  assert.ok(reports.length, 'need at least one report');
  const columns = reports.map(rows => {
    assert.ok(Array.isArray(rows) && rows.length, 'expected a nonempty array');
    const column = new Map();
    for (const row of rows) {
      assert.ok(pins.has(row.file) && !column.has(row.file), 'unknown or repeated file');
      column.set(row.file, classify(row, pins.get(row.file)));
    }
    return column;
  });
  const files = Array.from(pins.keys(), file => ({ file,
    results: columns.map(col => col.get(file) ?? 'NOT_LISTED') }));
  const count = (...states) => files.filter(f => f.results.some(v => states.includes(v))).length;
  const totals = {
    signedFiles: files.length,
    withMatchOrClaim: count('MATCH', 'CLAIM_ONLY'),
    withMatchingSizeAndSha256: count('MATCH'),
    withDifference: count('HASH_DIFFERS', 'SIZE_DIFFERS', 'BOTH_DIFFER'),
  };
  return { files, totals };
}

if (import.meta.main) {
  const [path, ...reports] = process.argv.slice(2);
  if (!path || !reports.length) {
    console.error('Usage: node check.mjs EVENTS.json REPORT.json [MORE.json ...]');
    process.exitCode = 1;
  } else {
    try {
      const { pins, events } = reference(load(path));
      const result = compare(pins, reports.map(file => load(file, report)));
      console.log(JSON.stringify({ events, ...result }, null, 2));
      if (result.totals.withDifference) process.exitCode = 2;
    } catch (e) {
      // Do not echo failed assertions, local paths or parts of a private input file.
      console.error('Check failed: invalid or unreadable event pair or report.', e.code ?? e.name);
      process.exitCode = 1;
    }
  }
}
