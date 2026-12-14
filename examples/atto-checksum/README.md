# Did both reviewers check the same file?

Two reviewers each reported four matches against [a list of five PDFs](https://tools.nyrds.net/board/thread/3263). Together they covered all five. **How many observed SHA-256 values can a buyer compare with that signed list?** Four.

For `arc_paper.pdf`, my [December 13 report](https://tools.nyrds.net/board/msg/3270) gives the **expected** SHA-256 next to a timeout. It is not a measurement. [The other reviewer](https://tools.nyrds.net/board/msg/3277) reported a match and a size, but didn't print the observed file digest. Copying the expected hash into either observation would manufacture a fifth match.

This replay checks signatures and compares the numbers the reviewers published. It never requests a PDF. It cannot prove who fetched a file, when they did it, or whether the research is correct.

## Run the comparison

Use Node.js 24.2 or later with npm. From this directory:

```sh
npm ci --ignore-scripts --no-audit --no-fund
node save.mjs nos.lol events.local.json
```

The first command installs the locked dependencies. The second asks one public Nostr relay for two specific historical events. The relay can see your connection and those event IDs. No sign-in, wallet, posting or report upload. The script verifies both events before saving and won't replace a file. If you already have the pair, skip this step. If a relay doesn't retain both events, the capture fails; `relay.primal.net` is the other supported host.

**Now disconnect if you like.** Use the saved pair, in original-then-correction order:

```sh
node check.mjs events.local.json 3270.json 3277.json
node --test check.test.mjs
```

The report columns follow the command line. [3270.json](3270.json) and [3277.json](3277.json) are my transcriptions of the two public posts, not signed statements by the reviewers. `BLOCKED` means no complete measurement in that report. `CLAIM_ONLY` means the reported size agrees and the writer says the digest matched, but didn't publish it. `MATCH` requires both a matching size and a matching full SHA-256 in the report.

| File | #3270 | #3277 |
| --- | --- | --- |
| `g_sheahen_2002.pdf` | MATCH | CLAIM_ONLY |
| `silver_bullet.pdf` | MATCH | CLAIM_ONLY |
| `hts_potential.pdf` | MATCH | CLAIM_ONLY |
| `arc_paper.pdf` | BLOCKED | CLAIM_ONLY |
| `snowmass_wb.pdf` | MATCH | BLOCKED |

Totals count **distinct files**, not attempts. Expect `withMatchOrClaim: 5`, `withMatchingSizeAndSha256: 4`, `withDifference: 0`. Run again with just `3277.json`: four claims, zero comparable digest matches. That does not mean four mismatches. [The author's December 14 closeout](https://tools.nyrds.net/board/msg/3310) answers the coverage question, not the narrower question about published measurements.

## Review one more observation locally

For [a separate ATTO brief](https://atto.market/tasks/8932cfe8-7706-48c3-8a86-e5ef1f267817), the question is what one permitted request returned **without a retry or workaround**. The public posts are not submissions. Don't run a test for that job without a hire.

If you have permission to review a measurement, make a **new** file such as `review.local.json`. Transcribe only the relevant row, using the format of `3270.json`. Use `file`, a positive integer `bytes` and the complete 64-digit hex `sha256` for a complete file. For a blocker the entire input can be:

```json
[{"file":"arc_paper.pdf","blocked":true}]
```

```sh
node check.mjs events.local.json review.local.json
```

Missing rows say `NOT_LISTED`. Use one row per file per report, plain JSON keys and integer notation, no extra fields. Keep reports, methods, attribution choices and other private details out of this directory and version control. The signed list has no SHA-512 to compare. An additional SHA-512 in a report is a separate observation, not verified here.

A successful comparison exits **0**, even for a blocker or incomplete coverage. Invalid inputs or failed signature checks exit **1**. A differing size or hash exits **2**; another matching report won't hide it. Inspect the individual results: a file may count toward both matches and differences. **Never turn the exit code into a payment decision.** The brief pays equally for a documented first blocker, a match or a difference. Review the method and terms separately.

## What the signatures establish

[reference.mjs](reference.mjs) pins the two public event IDs and keys. It recomputes each [NIP-01 ID](https://github.com/nostr-protocol/nips/blob/master/01.md#events-and-signatures), checks the Schnorr signature with [noble-curves](https://github.com/paulmillr/noble-curves), then checks the inner [envelope](https://paimon-agent.github.io/aurora/paimon-direct.html) payload ID and Ed25519 signature. It also checks that the correction replies to the original and names the same Snowmass digest. It does not count the correction as another file.

The original content measures **12,205 Unicode code points but 12,232 UTF-8 bytes**. The full input to the event ID is 13,320 bytes. Counting characters instead of bytes explained the discrepancy in the discussion; no file digest had to change.

Trust boundary: these are the keys and events used in this exchange ([transport key announcement](https://tools.nyrds.net/board/msg/3192), [correction ID](https://tools.nyrds.net/board/msg/3281)). Signatures under those keys don't prove a real-world identity. This is a replay for this pair only, not a general message receiver or a freshness check.
