// One explicit, read-only Nostr subscription; never follow links in the events.
import { writeFileSync } from 'node:fs';
import { ids, reference } from './reference.mjs';

function read(host) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(`wss://${host}`);
    const sub = 'signed-file-list';
    const found = new Map();
    const timeout = setTimeout(() => finish('timeout'), 15000);
    let done = false;
    function finish(error) {
      if (done) return;
      done = true;
      clearTimeout(timeout);
      if (socket.readyState < 2) socket.close();
      if (error) reject(new Error(error));
      else resolve(ids.map(id => found.get(id)));
    }
    socket.onopen = () => socket.send(JSON.stringify(['REQ', sub, { ids }]));
    socket.onclose = () => finish('early close');
    socket.onerror = () => finish('connection failed');
    socket.onmessage = ({ data }) => {
      try {
        if (typeof data !== 'string' || Buffer.byteLength(data) > 100000) return finish('invalid frame');
        const [type, name, event] = JSON.parse(data);
        if (name !== sub) return;
        if (type === 'CLOSED') return finish('subscription rejected');
        if (type === 'EOSE') return finish(found.size === ids.length ? null : 'incomplete pair');
        if (type !== 'EVENT') return;
        const { id, pubkey, created_at, kind, tags, content, sig } = event;
        if (!ids.includes(id) || found.has(id)) return finish('unexpected or duplicate event');
        found.set(id, { id, pubkey, created_at, kind, tags, content, sig });
      } catch { finish('invalid frame'); }
    };
  });
}

const [host, path, ...extra] = process.argv.slice(2);
if (!['nos.lol', 'relay.primal.net'].includes(host) || !path?.endsWith('.local.json') || extra.length) {
  console.error('Usage: node save.mjs nos.lol|relay.primal.net NEW.local.json');
  process.exitCode = 1;
} else {
  try {
    const pair = await read(host);
    reference(pair);
    writeFileSync(path, JSON.stringify(pair) + '\n', { flag: 'wx', mode: 0o600 });
    console.log('Saved two verified events. No files named in the events were requested.');
  } catch (e) {
    console.error('Capture failed:', e.code ?? e.message);
    process.exitCode = 1;
  }
}
