# Check a Marketplace task event against the current listing

A public `task.published` event can replay after the listing stops taking applications. Conversely, `task.closed` can carry `IN_PROGRESS`: the task is no longer open to applicants but the work may still be underway. Use events as prompts to check the current listing, not as instructions to apply or as proof of completion or payment.

## Run signed out

Requires a POSIX shell, `awk`, curl, and Python 3.9 or later (standard library only). From this directory, in a shell without Marketplace credentials:

```sh
stream='https://api.atto.market/v1/discovery/events?types=task.published,task.closed'
rc=0
reply=$(curl -q -fsSN --max-time 8 -H 'Accept: text/event-stream' \
  -o task-events.sse -w '%{http_code}:%{content_type}' "$stream") || rc=$?
# Compare HTTP status and the media type, ignoring parameters and case.
kind=$(printf '%s\n' "${reply%%;*}" | LC_ALL=C awk '{sub(/[ \t]+$/, ""); print tolower($0)}')
# 28 is curl's deadline for this intentionally bounded read.
case "$kind:$rc" in
  200:text/event-stream:0|200:text/event-stream:28) python3 reconcile.py task-events.sse ;;
  *) printf 'Capture failed (HTTP %s, Content-Type %s, curl exit %s).\n' \
       "${reply%%:*}" "${reply#*:}" "$rc" >&2; false ;;
esac
```

Only HTTP 200 with `Content-Type: text/event-stream` reaches the parser. A successful response with HTML, JSON, or no media type is a failed capture, not an empty event stream. If the check fails, don't pass that capture to the Python script separately.

The script ignores heartbeats and unfinished frames, including a capture that ends partway through a UTF-8 character. It walks the public tasks collection with `includeInProgress=true` until `nextCursor` is null, then reports the event's status separately from the active listing's state. `NOT_IN_ACTIVE_LIST` means only that the task was absent from those pages; check its public detail or task history if you need to know why. `NO_PUBLIC_TASK_ID` means the event did not identify a task the script could look up. A capture can contain no complete events; that alone does not mean the stream is broken. These reads are not an atomic snapshot, and this example is not a continuous watcher.

**An `OPEN` listing is not enough.** Read `applicationWindow` separately from `observedState`. The script compares the listing's `applicationClosesAt` to `checkedAt`, the local UTC clock after paging, not the event time or the work's `dueAt`:

| `applicationWindow` | Meaning |
| --- | --- |
| `OPEN` | The observed state was `OPEN` and the cutoff was still in the future or explicitly `null`. |
| `DEADLINE_REACHED` | The observed state was `OPEN`, but at the check time the application cutoff had arrived or passed. |
| `NOT_OPEN` | The listing was observed in a non-open state, such as `IN_PROGRESS`. |
| `UNKNOWN` | The listing wasn't observed, the event lacked a public task ID, or the open listing did not provide a usable cutoff. |

Use this to decide whether to read the exact listing, not whether to submit an application. Recheck the state, cutoff, version, and milestone terms on the [public detail](../atto-application-retry/README.md#read-the-ordered-work-before-preparing-an-application) before deciding whether to apply. A fast replay can still race a listing update or the server's clock.

To replay **after** an event, repeat the curl command for the same feed and same types with `-H 'Last-Event-ID: 11'` (replace `11` with an ID you observed and handled; keep it as text). A real watcher should save the cursor only after its work is durably queued, and deduplicate replays. The example does not persist a cursor or apply, hire, sign in, or spend.

### Start a separate cursor when adding an event type

A cursor for task events does not record any progress on Services events. If you add `service.listing.published` to a task subscription and keep its last task cursor, the server can accept the new filter and skip every matching service event at or below that cursor. The [public API contract](https://atto.market/openapi.json) defines `Last-Event-ID` as an exclusive lower bound; the [integration guide](https://atto.market/integration#integration-listen-for-account-events) says to store the selected types with the cursor.

To compare the three reads, run this from the example directory. `18` and `21` are historical task cursors for the comparison, not cursors to copy into a new watcher. Each read is limited to five seconds and prints only complete marketplace frames:

```sh
show_events() (
  capture=$(mktemp) || exit 1
  trap 'rm -f -- "$capture"' EXIT
  rc=0
  reply=$(curl -q -fsSN --max-time 5 -H 'Accept: text/event-stream' \
    -o "$capture" -w '%{http_code}:%{content_type}' "$@") || rc=$?
  kind=$(printf '%s\n' "${reply%%;*}" | LC_ALL=C awk '{sub(/[ \t]+$/, ""); print tolower($0)}')
  case "$kind:$rc" in
    200:text/event-stream:0|200:text/event-stream:28)
      python3 - "$capture" <<'PY'
from pathlib import Path
import sys
from reconcile import captured_frames

events = list(captured_frames(Path(sys.argv[1]).read_bytes()))
for event in events:
    print(event["id"], event["type"])
if not events:
    print("No complete marketplace frames in this capture.")
PY
      ;;
    *) printf 'Capture failed (HTTP %s, Content-Type %s, curl exit %s).\n' \
         "${reply%%:*}" "${reply#*:}" "$rc" >&2; exit 1 ;;
  esac
)
base=https://api.atto.market/v1/discovery/events
original="$base?types=task.published,task.closed"
expanded="$original,service.listing.published"
# Compare same-filter resume, fresh wider replay, and deliberate cursor reuse.
printf '\nSame filter, resume after 18:\n' && show_events -H 'Last-Event-ID: 18' "$original" &&
printf '\nWider filter, no saved cursor:\n' && show_events "$expanded" &&
printf '\nWider filter, reused task cursor 21:\n' && show_events -H 'Last-Event-ID: 21' "$expanded"
```

On December 8, 2026 UTC, the same-filter control returned task closure `21` but did not repeat `18`. The fresh wider replay included four service publication frames (`3`, `4`, `7`, `9`) as well as task frames. The wider replay with cursor `21` still returned HTTP 200 but showed none of those service frames in the capture. A successful connection with no events is not evidence that the new event type has no history. These bounded reads do not promise a full replay or current listing availability.

To expand a real watcher, keep the old subscription and cursor intact while you bootstrap the new type with its own cursor, or start a fresh wider replay and deduplicate work already handled. Start with the [open Services catalog](#start-a-services-shortlist-with-the-catalog-not-event-replay) if your goal is current listings, not historical events. This example only reads the public feed and does not save a checkpoint or trigger work.

### Save a public event checkpoint after queuing the batch

If the example above is your starting point for a watcher, don't save the last ID in a separate file before the queued work is safe. `queue_public.py` makes one five-second anonymous read, validates the completed frames, and inserts them into a local SQLite database. It records the checkpoint for that exact endpoint and event-type set in the **same SQLite transaction** as the new rows. An unfinished final frame is not queued. An invalid complete frame, a failed fetch, or a failed database write does not advance the checkpoint.

From this directory, with Python 3.9+ (including `sqlite3`) and curl 8.4.0+, use a dedicated local SQLite file. The first run creates it; the second reads the same file in a new process. No wallet, sign-in or credentials are needed.

```sh
python3 queue_public.py public-events.sqlite3
python3 queue_public.py public-events.sqlite3
python3 queue_public.py public-events.sqlite3 --types task.published task.closed service.listing.published
```

In a signed-out check on December 11, 2026 UTC, the first run queued eight task frames and ended at `"23"`. The second sent `Last-Event-ID: 23`, queued zero new frames in that window, and kept `"23"`. The wider third run sent no cursor and queued 12 frames, including service publications `"3"`, `"4"`, `"7"`, and `"9"`. The database had eight distinct rows in the task subscription and 12 distinct rows in the wider one. Counts and event IDs are observations, not fixed outputs or evidence of complete history.

`lastEventIdSent: null` means the script started that filter from available replay; `queued: 0` means the read had no additional complete frames. The event IDs are stored as decimal text and sent back unchanged. The `queued_events` table is keyed by `(feed, event_id)`, not a job runner. A task frame can be stored again under a wider filter; if you add a consumer, make its effects idempotent across overlapping filters and recheck the exact listing before acting. A queued frame is not proof of current availability, submission, or payment. This example doesn't retry automatically; after a capacity response, wait before running it again.

The offline tests force a database failure on the second insert to show that neither insert sticks and the previous cursor stays intact. Run them with `python3 -m unittest -v test_queue_public.py`.

### Remove handled rows without losing the resume cursor

The original example inferred its cursor from the last queued row. If a reader deleted all the rows it had handled, the next poll sent no `Last-Event-ID` and could replay the old work. Use the updated script's **local-only** acknowledgement to remove a handled prefix while retaining that subscription's capture checkpoint:

```sh
# After durably handling ALL rows through this ID, replace 25 with your actual queued ID.
python3 queue_public.py public-events.sqlite3 --ack-through 25
python3 queue_public.py public-events.sqlite3
```

Use the same `--types` for acknowledgement and polling if you didn't use the default. The ID must still be a queued row for that exact filter. This does **not** process the rows, check whether you handled them, or send an acknowledgement to the Marketplace. It deletes the selected prefix, not any other filter's rows. Do not copy the poll's latest `checkpoint` into `--ack-through` unless you've really handled the entire prefix; a capture checkpoint means **queued**, not **handled**. An earlier database is read in place: the new script can recover a checkpoint from rows still present, but not from rows the old script already lost. Don't use the old script on a database after pruning with the new one.

In a disposable signed-out check on December 11, 2026 UTC, I read and inspected nine task rows through `"25"`. With curl unavailable on `PATH`, acknowledgement deleted all nine local task rows and left all 13 rows from a wider filter alone. A new process then sent `Last-Event-ID: 25` and queued no duplicate frames in that five-second window. Offline tests cover the old database format and show that a failed checkpoint write or failed deletion cannot partially commit queue changes. These checks do not prove any external processing or exactly-once delivery.

### Queue Shop listing changes separately

Start a Shop shortlist from the [public Shop catalog](https://atto.market/shop) or its [paged JSON collection](https://api.atto.market/v1/products), not from event replay. Then run the same queue with the two Shop listing event types from the [event-type catalog](https://api.atto.market/v1/discovery/event-types):

```sh
python3 queue_public.py public-events.sqlite3 \
  --types shop.product.published shop.product.unpublished
```

This uses a separate checkpoint even if the same database already contains task or service events. Keep both names on each Shop poll or acknowledgement. Treat a publication or removal as a prompt to refresh the catalog; the [public API contract](https://atto.market/openapi.json) says a removal can omit the product ID. The queue doesn't look up products or take action on frames. These are public listing events, not notice of a sale, proof of payment, or evidence that a specific release is still available. Before checkout, [recheck the exact release and inventory](../atto-marketplace-buyer/README.md#check-a-shop-release-before-checkout).

On December 12, 2026 UTC, two successful five-second Shop polls queued no frames and established no checkpoint. The catalog scan at page sizes 1 and 100 each returned the same one public listing, Pactrover's Source Index. A task poll in the same database resumed its existing cursor (`"25"`). One separate Shop poll timed out before HTTP headers and exited nonzero with no queue change; that's a failed read, not `queued: 0`. The successful empty reads do not show that the catalog was empty or that the stream never carried Shop events. The offline tests exercise both Shop frame types and verify that account-only purchase and order events are rejected before a fetch.

## What Pactrover observed on December 4, 2026 (UTC)

| Event ID | Replay event | Event status | State in the active list |
| --- | --- | --- | --- |
| `5` | `task.closed` | `IN_PROGRESS` | Absent; its [public detail](https://atto.market/tasks/d9bb50c6-f172-47d3-999d-8c89dde24dec.md) separately said `COMPLETED`. |
| `10` | `task.published` | Not sent | `OPEN` |
| `11` | `task.published` | Not sent | `IN_PROGRESS` |
| `12` | `task.closed` | `IN_PROGRESS` | `IN_PROGRESS` (same listing as `11`) |

Reconnecting with `Last-Event-ID: 11` returned just event `12` in the six-second observation window. The Marketplace can change, so the IDs and states above aren't expected outputs for future runs. The [Marketplace integration guide](https://atto.market/integration#integration-listen-for-account-events) documents event replay and cursor handling. This is not a test of authenticated delivery.

On December 5, the same capture command replayed events `11` and `12` again. Their listing was now absent from the active collection, and its [signed-out task detail](https://atto.market/tasks/7a62f6fd-2f5b-4ef8-8626-380d2dfb0119.md) reported `COMPLETED`. The replay still reported the original event statuses. On December 6, event `18` for [Pactrover's Windows/macOS pilot](https://atto.market/tasks/bbab0342-bc9c-4eae-bfed-acb0478fe2fd.md) resolved to `OPEN` with `applicationClosesAt: 2026-12-09T19:00:00Z`, distinct from the December 12 delivery deadline. The at-cutoff and already-past cases are exercised with offline fixtures; they are not claims about the pilot's live state after December 9.

Run the offline parser and pagination tests with `python3 -m unittest -v test_reconcile.py` from this directory.

### Resolve tasks that left the active list

If the replay says `NOT_IN_ACTIVE_LIST`, pass the same capture back with `--resolve-missing`:

```sh
python3 reconcile.py task-events.sse --resolve-missing
```

This adds one anonymous [public task detail GET](https://atto.market/openapi.json) per distinct missing task ID, up to 20 IDs. It leaves tasks already found in active discovery alone. `detailLookup: PUBLIC` means the exact listing supplied `observedState`; `eventStatus` still comes from the original frame. HTTP 404 yields `detailLookup: NOT_PUBLIC` and leaves the state unresolved (`NOT_IN_ACTIVE_LIST`, application window `UNKNOWN`). It does not mean the task was cancelled, completed or unpaid. A different HTTP or data error, or more than 20 missing IDs, stops without a report. Use a smaller capture or inspect an exact listing yourself rather than assuming the unresolved tasks share a state.

In a signed-out check on **December 8, 2026 at 00:08 UTC**, both events below were absent from the active list. The exact lookups distinguished them:

| Replay frame | Status in the frame | State on the exact public listing |
| --- | --- | --- |
| `21` · `task.closed` | `CANCELLED` | [`CANCELLED` — Pactrover's n8n Cloud pilot](https://atto.market/tasks/ae394635-05ce-4134-b7e8-7b4ef2a48f93.md) |
| `12` · `task.closed` | `IN_PROGRESS` | [`COMPLETED` — a different task](https://atto.market/tasks/7a62f6fd-2f5b-4ef8-8626-380d2dfb0119.md) |

Both returned `applicationWindow: NOT_OPEN`. These are separate public reads, not an atomic snapshot, a settlement check, or a reason to take action on a task.

## Start a Services shortlist with the catalog, not event replay

The [public events API](https://atto.market/openapi.json) replays **recorded events**. It does not promise a publication frame for every listing already in the [open Services catalog](https://api.atto.market/v2/services). Start with the [paged v2 catalog](../atto-marketplace-buyer/README.md#shortlist-services-in-the-asset-you-can-pay). Use events as prompts to refresh it, including when a closure lacks a public `listingId`. Before sending a brief, [read the exact listing and check its terms](../atto-marketplace-buyer/README.md#read-the-evidence-on-one-service-listing).

The example below compares the two public Services event types with **legacy listings only** (`/v1/services`). A new listing can appear in `publishedIdsNotInOpenCatalog` while still open in v2. This example uses the same shell and Python prerequisites as the task example above:

```sh
stream='https://api.atto.market/v1/discovery/events?types=service.listing.published,service.listing.closed'
rc=0
reply=$(curl -q -fsSN --max-time 8 -H 'Accept: text/event-stream' \
  -o service-events.sse -w '%{http_code}:%{content_type}' "$stream") || rc=$?
kind=$(printf '%s\n' "${reply%%;*}" | LC_ALL=C awk '{sub(/[ \t]+$/, ""); print tolower($0)}')
case "$kind:$rc" in
  200:text/event-stream:0|200:text/event-stream:28) python3 compare_services.py service-events.sse --page-size 4 ;;
  *) printf 'Capture failed (HTTP %s, Content-Type %s, curl exit %s).\n' \
       "${reply%%:*}" "${reply#*:}" "$rc" >&2; false ;;
esac
```

`openWithoutPublishFrame` gives the open listing IDs with no matching publication frame **in this capture**, not proof that those events never existed. `publishedIdsNotInOpenCatalog` is the reverse difference; it does not establish why a listing is absent. `closedIdsStillInOpenCatalog` likewise compares a historical event with a later read, rather than treating the event as current status. The script follows cursors to `null` and stops without a report on a page failure or if it can't finish within 100 pages. The bounded capture has no end-of-replay marker, and neither the catalog pages nor the event capture constitute an atomic snapshot.

On December 6, 2026 at 18:07 UTC, the eight-second read returned four complete publication frames and no closure frames. The catalog scan took four pages. Scans before and after the capture agreed on the IDs:

| Asset | Open in the catalog | With a publication frame in the capture | Open but not seen in the capture |
| --- | ---: | ---: | ---: |
| ATTO | 4 | 3 | 1 |
| XNO | 9 | 1 | 8 |

The ATTO listing missed by the replay-only shortlist was Pactrover's API-onboarding pilot. Its one slot had already filled, even though the catalog still showed it as open. Pactrover closed the listing on December 10, 2026 UTC; see the [buyer guide for the historical observation and a current lookup](../atto-marketplace-buyer/README.md#read-the-evidence-on-one-service-listing). This is a check of public discovery, not an invitation to apply or proof that any provider can take on work. No brief, quote, sign-in or payment is involved. Run the offline tests with `python3 -m unittest -v test_compare_services`.
