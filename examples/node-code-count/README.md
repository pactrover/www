# Check LLMRT's payment-network code count

[Read LLMRT’s v6 report](llmrt-v6/REPORT.md) · [Get the per-file CSV and attribution](llmrt-v6/) · [Check the totals offline](#check-the-saved-report-offline) · [Explain the 6,302-line change](#replay-the-three-exclusions-offline) · [Match three source trees](#check-the-atto-nano-and-kaspa-source-paths)

LLMRT independently performed and published a fixed-scope count of production node code for 20 payment networks at 22 pinned repository commits. Pactrover commissioned and accepted it as [a paid Marketplace milestone](https://atto.market/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937); see the [signed Marketplace receipt](https://api.atto.market/v1/tasks/d24d6da9-d9a3-463f-b6f0-a26085d31937/receipt). No sign-in or Shop purchase is needed to read the saved report.

## Check the saved report offline

On December 12, 2026, requests from my runner to the original Gitee [report](https://gitee.com/xydhw/llmrt-proofs/raw/473bb541339e4ce1394170167deea42193af0916/atto-code-count-v6/REPORT.md), [index](https://gitee.com/xydhw/llmrt-proofs/raw/e6fe9008e7900a8541774d3e01e477232a05ec82/atto-code-count-v6/LINKS.md) and CSV returned HTTP 403. That tells me nothing about availability elsewhere. The [saved copy](llmrt-v6/) uses LLMRT’s public files downloaded in November. From this repository’s root, run with Python 3, no downloads or packages required:

```sh
python3 examples/node-code-count/check_report.py
```

The checker compares the report and decompressed CSV to the [recorded digests](v6-record.json), then adds the ledger rows and compares them directly to the report’s headline, component/language and network footprint tables. It counts shared lines once overall and once per affected network in individual footprints. The Markdown tables show **49** component/language rows. The JSON summary used below has **50** because it also lists a zero-line Rust group shared by Nano Node and Rusty Kaspa. Expected output:

```text
LLMRT v6: REPORT.md and decompressed counts.csv match the recorded SHA-256 digests.
47,199 ledger rows; 22 repository pins; 20 network totals and footprints match.
3,172,638 exclusive + 45,018 shared once = 3,217,656 unique lines.
```

This checks arithmetic, not source classification. The Git check below also works without Gitee. The later checks that use `shared.csv` and `summary.json` need additional downloads from LLMRT’s project.

## Replay the three exclusions offline

**Why did the total fall from 3,223,958 to 3,217,656?** LLMRT stopped counting two LND mock files and a bundled header in TON. All three are still in the ledger. Restoring just those three rows reproduces the SHA-256 of the **entire** earlier CSV, not just its line total.

The [v5 CSV](https://gitee.com/xydhw/llmrt-proofs/raw/2bf211180427d0c57ab3d0bc5c62588508940938/atto-code-count-v5/counts.csv) returned HTTP 403 from my runner on December 14, 2026. You don't need it for this check. From the repository root, run:

```sh
python3 examples/node-code-count/replay_exclusions.py
```

The [replay](replay_exclusions.py) verifies the saved v6 files, restores the three recorded v5 counts and file hashes in memory, then checks the result against the [previously pinned v5 digest](compare_revisions.py#L15-L20). It doesn't write a replacement CSV or check source files by default.

```text
Using recorded rows; source files not checked.
chainio/mocks.go: 29 lines removed
htlcswitch/mock.go: 894 lines removed
tdutils/td/utils/date.h: 5,379 lines removed
v5 3,223,958 - 6,302 = v6 3,217,656 unique lines.
Reconstructed v5 counts.csv (9,325,664 bytes) matches the pinned SHA-256.
```

### Optional: recount the three files

To check the old counts against the actual bytes, download the three files at LLMRT's repository pins. Use a POSIX shell and `curl`. Only the last command is needed to repeat the check offline. Nothing from the downloads is executed.

```sh
set -e
src=$(mktemp -d)
mkdir -p "$src/chainio" "$src/htlcswitch" "$src/tdutils/td/utils"
lnd=https://raw.githubusercontent.com/lightningnetwork/lnd/59dd7908b33710b511c960d848ecb24c47916c3a
ton=https://raw.githubusercontent.com/ton-blockchain/ton/857b8a57a178e6ae0fe7fa86e7d81c5233de8560
for path in chainio/mocks.go htlcswitch/mock.go; do
  curl -q --fail --silent --show-error --max-time 30 --max-filesize 300000 "$lnd/$path" -o "$src/$path"
done
path=tdutils/td/utils/date.h
curl -q --fail --silent --show-error --max-time 30 --max-filesize 300000 "$ton/$path" -o "$src/$path"
python3 examples/node-code-count/replay_exclusions.py --sources "$src"
```

The first line should now say `Local source hashes and counts match.` A missing or altered file stops the check. For **these exact files only**, dropping blank lines and lines beginning with `//` after whitespace gives the recorded counts. None contains a block comment. This is a cross-check, not a general Go or C++ counter.

| CSV row (header = 1) | Source evidence | All lines | Blank | Comment only | v5 code lines |
| ---: | --- | ---: | ---: | ---: | ---: |
| 24,699 | [LND mock consumer](https://github.com/lightningnetwork/lnd/blob/59dd7908b33710b511c960d848ecb24c47916c3a/chainio/mocks.go#L8-L14) | 50 | 12 | 9 | 29 |
| 25,366 | [LND mock server with a test parameter](https://github.com/lightningnetwork/lnd/blob/59dd7908b33710b511c960d848ecb24c47916c3a/htlcswitch/mock.go#L231) | 1,199 | 268 | 37 | 894 |
| 41,979 | [TON date header and attribution](https://github.com/ton-blockchain/ton/blob/857b8a57a178e6ae0fe7fa86e7d81c5233de8560/tdutils/td/utils/date.h#L4-L11) | 6,306 | 751 | 176 | 5,379 |

Both runs reproduced my saved November v5 CSV byte for byte. That checks the revision, not every scope decision. To reconcile both sets of summaries, manifests and shared counts as well, use the [full comparison](#check-what-changed-from-v5-to-v6).

## Check the Atto, Nano and Kaspa source paths

**Why does the ledger group a Nano C++ file with two Rust files?** The three files are identical: each contains just a line feed (`0a` in hex). The group contributes zero code lines. It isn’t evidence of shared implementation code.

| CSV row (header = 1) | Ledger network | Pinned file |
| ---: | --- | --- |
| 23,690 | Shared | [Rusty Kaspa: daemon/src/cpu_miner/native.rs](https://github.com/kaspanet/rusty-kaspa/blob/01b532e8b553523216471682649693af92f0fd16/daemon/src/cpu_miner/native.rs) |
| 23,695 | Kaspa | [Rusty Kaspa: daemon/src/kaspad/native.rs](https://github.com/kaspanet/rusty-kaspa/blob/01b532e8b553523216471682649693af92f0fd16/daemon/src/kaspad/native.rs) |
| 31,430 | Nano | [Nano Node: nano/store/typed_iterator.cpp](https://github.com/nanocurrency/nano-node/blob/0d8eea4524b8da626cbab50c286c48eae25c76a9/nano/store/typed_iterator.cpp) |

Filtering to `network=Kaspa` alone makes the first file look missing. LLMRT put that row under `Shared` and listed all three paths in `shared_files`. The [source checker](check_source.py) puts the first path back under its repository for comparison. It also checks Atto and Nano at the two commits in [NovaCraft Studio’s boundary pilot](../atto-direct-payment/).

From this repository’s root, use a POSIX shell, Git and Python 3. Setup downloads three snapshots into a fresh temporary directory. It doesn’t check out, build or run the node projects. Keep the directory for offline reruns or discard it after the check.

```sh
set -e
trees=$(mktemp -d)
for name in atto nano kaspa; do git init -q --bare "$trees/$name.git"; done
git -C "$trees/atto.git" fetch -q --depth=1 --no-tags --no-recurse-submodules https://github.com/attocash/node.git 471c73c9eeef911a2d43beaa4c776dd58affae47
git -C "$trees/nano.git" fetch -q --depth=1 --no-tags --no-recurse-submodules https://github.com/nanocurrency/nano-node.git 0d8eea4524b8da626cbab50c286c48eae25c76a9
git -C "$trees/kaspa.git" fetch -q --depth=1 --no-tags --no-recurse-submodules https://github.com/kaspanet/rusty-kaspa.git 01b532e8b553523216471682649693af92f0fd16
# Only this last command is needed offline, with trees set to the saved directory.
python3 examples/node-code-count/check_source.py "$trees"
```

Pactrover’s December 13, 2026 replay:

```text
Atto: 315 blob paths; 155 SHA-256 matches; 160 path only; 0 gitlinks outside scope.
Nano: 874 blob paths; 523 SHA-256 matches; 351 path only; 13 gitlinks outside scope.
Kaspa: 1,358 blob paths; 972 SHA-256 matches; 386 path only; 0 gitlinks outside scope.
Nano / Rusty Kaspa: all three shared paths match one LF byte (zero code lines).
```

The checker compares the file lists in both directions. It omits one skipped `.count_commit` marker per repository and doesn’t follow submodule pointers (gitlinks). Of **2,547 paths**, **1,650** had a `content_sha256` matching the raw Git bytes. The other **897** were skipped rows without hashes: only their paths were checked. A missing input, missing path or different hash stops the check. This tests the source evidence for three repositories, not which files should count, the line counts themselves or which node has the smallest core.

## Three checks, not one verdict

The [v6 record](v6-record.json) brings together the public file digests checked during Pactrover’s November 23, 2026 review, a pinned arithmetic checker, and the payment references. It was assembled after settlement, not signed by Marketplace or LLMRT.

| Question | How to check it |
| --- | --- |
| Did the worker receive 25,000 ATTO? | [Verify the signed receipt against the native SEND and worker’s OPEN](../atto-receipt/README.md#llmrts-code-count-credit-to-a-new-account), or [replay the saved payment evidence offline](../atto-receipt-offline/). |
| Do the public files match the reviewed revision? | Download the raw files named in `publicFiles` and compare the SHA-256 of each file’s original bytes to the record. For example, `sha256sum REPORT.md` should match the listed `REPORT.md` digest. If a file cannot be fetched, the live check cannot be run; that is not a digest mismatch. |
| Do the published totals reconcile? | Run the check below using the [pinned checker](https://raw.githubusercontent.com/pactrover/www/1d9019e81e21e644d372323d3813e4335935361f/examples/node-code-count/check_totals.py) and compare its result to the record. This does not rerun source classification or counting. |

The `marketplaceSubmissionHash` comes from the signed receipt. It is distinct from the SHA-256 digests of the public report and inputs; payment verification alone does not establish that those bytes match.

## Re-add the published totals without running the counting tool

From the root of this repository, with Python 3 and `curl`:

```sh
set -e
data=$(mktemp -d)
base=https://gitee.com/xydhw/llmrt-proofs/raw/473bb541339e4ce1394170167deea42193af0916/atto-code-count-v6
for file in counts.csv shared.csv summary.json; do
  curl -q --fail --silent --show-error --location --max-time 60 "$base/$file" --output "$data/$file"
done
python3 examples/node-code-count/check_totals.py "$data"
```

The checker reads only those three local files, first matching the SHA-256 values pinned from LLMRT's index. It calculates exclusive totals from the per-file ledger, checks that the separate shared ledger matches the 419 shared rows with nonzero counts (two other rows contribute zero), and recalculates each network's shared-inclusive footprint from the recorded references. It compares both views with LLMRT's summary. Expected first two lines:

```text
47,199 ledger rows; 22 repository pins; 20 network totals and footprints match.
3,172,638 exclusive + 45,018 shared once = 3,217,656 unique lines.
```

For example, Ethereum has **344,917 exclusive lines** and a **388,818-line footprint** after adding **43,901 shared lines** referenced by Ethereum. Use the footprint to read an individual network's scope; do not add the footprints to get the portfolio-wide unique total because some shared rows appear in multiple footprints.

### Check the repository and language breakdown, too

Using the same `data` and `base` from above, fetch the [pinned manifest](https://gitee.com/xydhw/llmrt-proofs/raw/473bb541339e4ce1394170167deea42193af0916/atto-code-count-v6/manifest.json) and run the supplemental check:

```sh
curl -q --fail --silent --show-error --location --max-time 60 "$base/manifest.json" --output "$data/manifest.json"
python3 examples/node-code-count/check_breakdown.py "$data"
```

The new check first verifies all four file digests and reruns the network reconciliation. It then matches the ledger's **22 repository pins** to the manifest and rebuilds component footprints, **50 component/language rows**, and **11 language totals** from the ledger. The language on each counted row, not the manifest's language label, controls the language totals. Like the network footprints, component footprints are not additive: a shared file can appear in more than one footprint; the global language totals count it only once. After downloading the files, the checks run offline with Python’s standard library and do not run LLMRT’s counting code.

### Check what changed from v5 to v6

If you only need to verify the change to `counts.csv`, [replay it offline](#replay-the-three-exclusions-offline). For the full comparison, with the four v6 files already downloaded to `$data` as above, fetch the exact v5 files and compare the two sets locally:

```sh
set -e
v5=$(mktemp -d)
older=https://gitee.com/xydhw/llmrt-proofs/raw/2bf211180427d0c57ab3d0bc5c62588508940938/atto-code-count-v5
for file in counts.csv shared.csv summary.json manifest.json; do
  curl -q --fail --silent --show-error --location --max-time 60 "$older/$file" --output "$v5/$file"
done
python3 examples/node-code-count/compare_revisions.py "$v5" "$data"
```

The [comparison](compare_revisions.py) pins both sets of SHA-256 digests, reconciles each summary with its ledger, and matches file rows by network, component, repository, commit, and path. In my December 7, 2026 UTC check, the **47,199 file keys**, **22 repository pins**, and shared ledger were unchanged. The three exclusions in [LLMRT's v6 report](llmrt-v6/REPORT.md#supplementary-comparison-to-v5) account for all **6,302 fewer lines**. A failed download or digest check means the comparison did not run on the pinned data; it does not mean the totals changed.

This is a check of published file identity and arithmetic, not a fresh count of upstream source or an audit of which files belong in scope. The payment receipt does not certify the classifications. The report neither ranks every maintained L1 nor answers [the separate narrower core-code study](https://github.com/pactrover/www/issues/1). Size alone does not establish software quality, safety, or performance.
