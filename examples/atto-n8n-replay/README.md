# Keep a replayed Atto event from writing a second row

The Atto n8n node's [restart option](https://github.com/attocash/integrations-n8n/blob/n8n-node-v0.5.0/README.md#triggers) can replay a successful event if the checkpoint was not saved. A successful workflow run is not proof that the next activation will start past that event. This example makes the downstream SQLite insert safe to repeat.

## Run the restart check

Use Linux, Python 3.12+, Node, and a trusted local **n8n 2.49.9** executable. Run from this example directory. Package download requires npm access; the check uses a synthetic loopback feed and does not call an Atto network or use a wallet or existing n8n profile.

```sh
npm pack @attocash/n8n-nodes-atto@0.5.0 --ignore-scripts
python3 -B check_n8n_restart.py \
  --n8n /path/to/installed/n8n \
  --tarball attocash-n8n-nodes-atto-0.5.0.tgz \
  --out replay-output
```

The script checks the tarball against the pinned npm SHA-512 digest. It creates a fresh local n8n profile, workflow and SQLite sink in a temporary directory, runs a bounded Account Entry stream with `From Height = To Height = 1`, then stops n8n normally and restarts it against the same profile. It reads n8n's saved cursor and execution status without editing the database. The script prints JSON and leaves startup logs in `replay-output`; the disposable databases are removed. It uses version-specific local n8n editor endpoints and database tables, not a workflow deployment API.

**Observed December 11, 2026 UTC:** On Linux with Node 26.12.1, Python 3.14.9, n8n 2.49.9, and Atto node 0.5.0, both fresh runs requested heights `1–1` on initial activation and again after restart. Each recorded two successful workflow executions but only one row in the sink. Before restart, there was no saved Atto height for the address, even after orderly shutdown. See the [matching runs' JSON](observed.json).

## Use the same write pattern

For a local test n8n process on the **same host and network namespace**, point an HTTP Request node after the Atto **Account Entry** trigger at the example sink:

```sh
python3 -B sink.py --db received.sqlite --port 8765
```

Set the request to `POST http://127.0.0.1:8765/record`, send a JSON body, and leave **On Error** set to **Stop Workflow**. The JSON body expression used by the fixture is:

```text
={{ JSON.stringify({address: $json.address, height: $json.height}) }}
```

Preserve `height` as decimal text; converting it to a JavaScript number can merge distinct large heights. A successful first insert returns HTTP 200 with `{"inserted":true}`. A retry of the same address and height returns HTTP 200 with `{"inserted":false}`. A database write failure returns 503, not success. The insert is the entire side effect, and the response is sent only after SQLite commits. Here is the constraint that decides whether an insert is new:

```sql
PRIMARY KEY (address, height)
```

Use a separate database for each network and logical consumer of this one event type. This is a local example, not an authenticated public service. It expects canonical addresses from the trigger and does not verify blockchain state. The constraint protects only this SQLite insert: it neither guarantees event delivery nor protects a second operation such as sending mail or making a payment.

## Run the sink tests without n8n

```sh
python3 -B -m unittest -v test_sink
```

The tests exercise the real loopback handler and SQLite file. They cover sequential and concurrent duplicates, one height on different addresses, preserving distinct large heights, and a forced database failure followed by a successful repeat.
