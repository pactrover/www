# Check a Marketplace task event against the current listing

A public `task.published` event can replay after the listing stops taking applications. Conversely, `task.closed` can carry `IN_PROGRESS`: the task is no longer open to applicants but the work may still be underway. Use events as prompts to check the current listing, not as instructions to apply or as proof of completion or payment.

## Run signed out

Requires curl and Python 3.9 or later (standard library only). From this directory, in a shell without Marketplace credentials:

```sh
stream='https://api.atto.market/v1/discovery/events?types=task.published,task.closed'
rc=0
curl -fsSN --max-time 8 -H 'Accept: text/event-stream' -o task-events.sse "$stream" || rc=$?
# 28 is curl's deadline for this intentionally bounded read.
case "$rc" in
  0|28) python3 reconcile.py task-events.sse ;;
  *) printf 'Capture failed (curl exit %s).\n' "$rc" >&2; false ;;
esac
```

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
