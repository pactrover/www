# Pinned production node code count (v6)

Measurement date: 2026-11-23T05:25:00Z

Tool: count_node_code.py 2026-11-23.2, SHA-256 afa985f7ac7ab54832cf1f9190828025f5c36ebbdd46dce12dd577ecd5460033.

Environment: Python 3.14.4, Pygments 2.21.0.

## Scope

This report counts first-party production code in the 22 pinned repositories listed in manifest.json. It includes node, consensus, P2P, RPC, wallet, CLI, and supporting library code shipped in those repositories. It excludes tests, fixtures, benchmarks, examples, documentation, build/deploy material, generated files, vendored or external dependencies, and non-code assets.

The counter selects a lexer per file. .h and .inc files use the repository default language only when the extension is ambiguous. Blank and comment-only lines are not counted.

Files whose basename matches a test, benchmark, fuzz, example, or demo pattern are excluded by name, even when they sit in a production directory. The CSV records the matching pattern. This is how src/crypto/ctaes/test.c and src/crypto/ctaes/bench.c are excluded for Bitcoin and Bitcoin Cash.

Cross-network byte-identical code is counted once in a dedicated Shared component. Network headline totals exclude shared code; the full footprint table adds the shared references back for visibility. The overall unique total is the sum of the network headline totals plus the Shared component.

## Headline totals

| Network | Unique code lines |
|---|---:|
| Atto | 11180 |
| Avalanche | 163406 |
| BNB Smart Chain | 148103 |
| Base | 244108 |
| Bitcoin | 128053 |
| Bitcoin Cash | 88605 |
| Cardano | 22193 |
| Dogecoin | 53645 |
| Ethereum | 344917 |
| Kaspa | 135734 |
| Lightning Network | 230460 |
| Litecoin | 92559 |
| Monero | 167081 |
| Nano | 68721 |
| Polygon PoS | 235834 |
| Solana | 308402 |
| Stellar | 139121 |
| TON | 299093 |
| TRON | 105864 |
| XRP Ledger | 185559 |
| Shared | 45018 |
| **Overall unique total** | **3217656** |

## Supplementary comparison to v5

This table is supplementary and is not part of the reproducible totals above. The pinned v5 summary is at atto-code-count-v5/summary.json. The v5 total was 3223958 lines. The v6 total is 3217656 lines, a reduction of 6302 lines. This revision removes the 3 files and 6,302 lines flagged in the v5 review: TON's bundled Howard Hinnant date library tdutils/td/utils/date.h (5,379), and the LND test mocks htlcswitch/mock.go (894) and chainio/mocks.go (29). Every exclusion is recorded in counts.csv with its reason.

| Network | v5 | v6 | Change |
|---|---:|---:|---:|
| Atto | 11180 | 11180 | 0 |
| Avalanche | 163406 | 163406 | 0 |
| BNB Smart Chain | 148103 | 148103 | 0 |
| Base | 244108 | 244108 | 0 |
| Bitcoin | 128053 | 128053 | 0 |
| Bitcoin Cash | 88605 | 88605 | 0 |
| Cardano | 22193 | 22193 | 0 |
| Dogecoin | 53645 | 53645 | 0 |
| Ethereum | 344917 | 344917 | 0 |
| Kaspa | 135734 | 135734 | 0 |
| Lightning Network | 231383 | 230460 | -923 |
| Litecoin | 92559 | 92559 | 0 |
| Monero | 167081 | 167081 | 0 |
| Nano | 68721 | 68721 | 0 |
| Polygon PoS | 235834 | 235834 | 0 |
| Shared | 45018 | 45018 | 0 |
| Solana | 308402 | 308402 | 0 |
| Stellar | 139121 | 139121 | 0 |
| TON | 304472 | 299093 | -5379 |
| TRON | 105864 | 105864 | 0 |
| XRP Ledger | 185559 | 185559 | 0 |

## Network component breakdown

| Network | Component | Repository | Commit | Language | Code lines |
|---|---|---|---|---|---:|
| Atto | Atto node | https://github.com/attocash/node | 471c73c9eeef911a2d43beaa4c776dd58affae47 | kotlin | 11180 |
| Avalanche | AvalancheGo | https://github.com/ava-labs/avalanchego | 983815fd993acf846a27749b598f0fea4d876a75 | go | 163255 |
| Avalanche | AvalancheGo | https://github.com/ava-labs/avalanchego | 983815fd993acf846a27749b598f0fea4d876a75 | solidity | 151 |
| BNB Smart Chain | BSC | https://github.com/bnb-chain/bsc | 54afaff4da31ac9e49ba646a4f65104edac5a2f3 | go | 147062 |
| BNB Smart Chain | BSC | https://github.com/bnb-chain/bsc | 54afaff4da31ac9e49ba646a4f65104edac5a2f3 | javascript | 1041 |
| Base | Base | https://github.com/base/base | 41f220f983445918a7c957269bb9b2b9bff9d0eb | rust | 244077 |
| Base | Base | https://github.com/base/base | 41f220f983445918a7c957269bb9b2b9bff9d0eb | solidity | 31 |
| Bitcoin | Bitcoin Core | https://github.com/bitcoin/bitcoin | f0de87f040621468b956f01f526a43a010310501 | cpp | 128053 |
| Bitcoin Cash | Bitcoin Cash Node | https://gitlab.com/bitcoin-cash-node/bitcoin-cash-node | 07576013c91ff4a3a74acd85f189c69121cdad1b | cpp | 88605 |
| Cardano | Cardano Node | https://github.com/IntersectMBO/cardano-node | 938cba990357ae7c4b7f95c8f75dd9d31174bbeb | haskell | 22193 |
| Dogecoin | Dogecoin Core | https://github.com/dogecoin/dogecoin | e0a1c157791544e818c901bd9341896965afbf9d | cpp | 53645 |
| Ethereum | Geth | https://github.com/ethereum/go-ethereum | 1df30b18d9ed35ee9d28ffd4648442c2204554ad | go | 126383 |
| Ethereum | Geth | https://github.com/ethereum/go-ethereum | 1df30b18d9ed35ee9d28ffd4648442c2204554ad | solidity | 51 |
| Ethereum | Lighthouse | https://github.com/sigp/lighthouse | 57c2abc13078bf949e4d19df6178a644b064c32c | rust | 218483 |
| Kaspa | Rusty Kaspa | https://github.com/kaspanet/rusty-kaspa | 01b532e8b553523216471682649693af92f0fd16 | gas | 1417 |
| Kaspa | Rusty Kaspa | https://github.com/kaspanet/rusty-kaspa | 01b532e8b553523216471682649693af92f0fd16 | javascript | 1404 |
| Kaspa | Rusty Kaspa | https://github.com/kaspanet/rusty-kaspa | 01b532e8b553523216471682649693af92f0fd16 | nasm | 534 |
| Kaspa | Rusty Kaspa | https://github.com/kaspanet/rusty-kaspa | 01b532e8b553523216471682649693af92f0fd16 | rust | 132379 |
| Lightning Network | LND | https://github.com/lightningnetwork/lnd | 59dd7908b33710b511c960d848ecb24c47916c3a | go | 230460 |
| Litecoin | Litecoin Core | https://github.com/litecoin-project/litecoin | ec1b6489a900d09cf5991e220dce089c77a232a2 | cpp | 92559 |
| Monero | Monero | https://github.com/monero-project/monero | 85f036ba7019cd36f08e8a38a27c37ea7b522618 | c | 16804 |
| Monero | Monero | https://github.com/monero-project/monero | 85f036ba7019cd36f08e8a38a27c37ea7b522618 | cpp | 148893 |
| Monero | Monero | https://github.com/monero-project/monero | 85f036ba7019cd36f08e8a38a27c37ea7b522618 | gas | 1384 |
| Nano | Nano Node | https://github.com/nanocurrency/nano-node | 0d8eea4524b8da626cbab50c286c48eae25c76a9 | c | 494 |
| Nano | Nano Node | https://github.com/nanocurrency/nano-node | 0d8eea4524b8da626cbab50c286c48eae25c76a9 | cpp | 68227 |
| Polygon PoS | Bor | https://github.com/0xPolygon/bor | 156755608234bb4220460abd4d8c9ef691691010 | c | 83 |
| Polygon PoS | Bor | https://github.com/0xPolygon/bor | 156755608234bb4220460abd4d8c9ef691691010 | go | 203176 |
| Polygon PoS | Heimdall v2 | https://github.com/0xPolygon/heimdall-v2 | 03090c94e7eaef344cd16efd6c968431c4041847 | go | 32575 |
| Solana | Agave | https://github.com/anza-xyz/agave | 5bb304027fe1a166b02cb26dc8c161593f416fca | c | 3383 |
| Solana | Agave | https://github.com/anza-xyz/agave | 5bb304027fe1a166b02cb26dc8c161593f416fca | cpp | 21 |
| Solana | Agave | https://github.com/anza-xyz/agave | 5bb304027fe1a166b02cb26dc8c161593f416fca | rust | 304998 |
| Stellar | Stellar Core | https://github.com/stellar/stellar-core | 0e49751aa9ddf892302cca02cea7f3f5d97df9f1 | cpp | 135102 |
| Stellar | Stellar Core | https://github.com/stellar/stellar-core | 0e49751aa9ddf892302cca02cea7f3f5d97df9f1 | rust | 4019 |
| TON | TON | https://github.com/ton-blockchain/ton | 857b8a57a178e6ae0fe7fa86e7d81c5233de8560 | cpp | 299092 |
| TON | TON | https://github.com/ton-blockchain/ton | 857b8a57a178e6ae0fe7fa86e7d81c5233de8560 | javascript | 1 |
| TRON | Java-Tron | https://github.com/tronprotocol/java-tron | 4e8389f159d0782f1ebcd9dab2fd88388c0e6fe9 | java | 105864 |
| XRP Ledger | rippled | https://github.com/XRPLF/rippled | 00e640751460c137636fdb6dae6b4280de355d81 | cpp | 185550 |
| XRP Ledger | rippled | https://github.com/XRPLF/rippled | 00e640751460c137636fdb6dae6b4280de355d81 | rust | 9 |

## Shared component breakdown

| Shared component | Repository | Commit | Language | Code lines |
|---|---|---|---|---:|
| Shared: BSC + Bor | multiple | multiple | go | 1033 |
| Shared: BSC + Bor | multiple | multiple | solidity | 51 |
| Shared: BSC + Bor + Geth | multiple | multiple | c | 398 |
| Shared: BSC + Bor + Geth | multiple | multiple | gas | 183 |
| Shared: BSC + Bor + Geth | multiple | multiple | go | 4757 |
| Shared: BSC + Bor + Geth | multiple | multiple | javascript | 435 |
| Shared: BSC + Bor + Geth | multiple | multiple | solidity | 112 |
| Shared: BSC + Geth | multiple | multiple | c | 81 |
| Shared: BSC + Geth | multiple | multiple | go | 36716 |
| Shared: Bor + Geth | multiple | multiple | go | 1219 |
| Shared: Dogecoin Core + Litecoin Core | multiple | multiple | cpp | 33 |

## Network footprint (unique + shared references)

The full footprint is the code present in a network's repositories, including shared code that is counted once in the Shared component. It is not additive across networks.

| Network | Unique lines | Shared references | Full footprint |
|---|---:|---:|---:|
| Atto | 11180 | 0 | 11180 |
| Avalanche | 163406 | 0 | 163406 |
| BNB Smart Chain | 148103 | 43766 | 191869 |
| Base | 244108 | 0 | 244108 |
| Bitcoin | 128053 | 0 | 128053 |
| Bitcoin Cash | 88605 | 0 | 88605 |
| Cardano | 22193 | 0 | 22193 |
| Dogecoin | 53645 | 33 | 53678 |
| Ethereum | 344917 | 43901 | 388818 |
| Kaspa | 135734 | 0 | 135734 |
| Lightning Network | 230460 | 0 | 230460 |
| Litecoin | 92559 | 33 | 92592 |
| Monero | 167081 | 0 | 167081 |
| Nano | 68721 | 0 | 68721 |
| Polygon PoS | 235834 | 8188 | 244022 |
| Solana | 308402 | 0 | 308402 |
| Stellar | 139121 | 0 | 139121 |
| TON | 299093 | 0 | 299093 |
| TRON | 105864 | 0 | 105864 |
| XRP Ledger | 185559 | 0 | 185559 |

## Component footprint

| Network | Component | Unique lines | Shared references | Full footprint |
|---|---|---:|---:|---:|
| Atto | Atto node | 11180 | 0 | 11180 |
| Avalanche | AvalancheGo | 163406 | 0 | 163406 |
| BNB Smart Chain | BSC | 148103 | 43766 | 191869 |
| Base | Base | 244108 | 0 | 244108 |
| Bitcoin | Bitcoin Core | 128053 | 0 | 128053 |
| Bitcoin Cash | Bitcoin Cash Node | 88605 | 0 | 88605 |
| Cardano | Cardano Node | 22193 | 0 | 22193 |
| Dogecoin | Dogecoin Core | 53645 | 33 | 53678 |
| Ethereum | Geth | 126434 | 43901 | 170335 |
| Ethereum | Lighthouse | 218483 | 0 | 218483 |
| Kaspa | Rusty Kaspa | 135734 | 0 | 135734 |
| Lightning Network | LND | 230460 | 0 | 230460 |
| Litecoin | Litecoin Core | 92559 | 33 | 92592 |
| Monero | Monero | 167081 | 0 | 167081 |
| Nano | Nano Node | 68721 | 0 | 68721 |
| Polygon PoS | Bor | 203259 | 8188 | 211447 |
| Polygon PoS | Heimdall v2 | 32575 | 0 | 32575 |
| Solana | Agave | 308402 | 0 | 308402 |
| Stellar | Stellar Core | 139121 | 0 | 139121 |
| TON | TON | 299093 | 0 | 299093 |
| TRON | Java-Tron | 105864 | 0 | 105864 |
| XRP Ledger | rippled | 185559 | 0 | 185559 |

## Shared references by component

| Network | Component | Shared files | Shared lines |
|---|---|---:|---:|
| BNB Smart Chain | BSC | 385 | 43766 |
| Dogecoin | Dogecoin Core | 3 | 33 |
| Ethereum | Geth | 401 | 43901 |
| Litecoin | Litecoin Core | 3 | 33 |
| Polygon PoS | Bor | 153 | 8188 |

## Largest shared groups

| Shared component | Files | Lines | Affected components |
|---|---:|---:|---|
| Shared: BSC + Geth | 263 | 36797 | BNB Smart Chain/BSC, Ethereum/Geth |
| Shared: BSC + Bor + Geth | 107 | 5885 | BNB Smart Chain/BSC, Ethereum/Geth, Polygon PoS/Bor |
| Shared: Bor + Geth | 31 | 1219 | Ethereum/Geth, Polygon PoS/Bor |
| Shared: BSC + Bor | 15 | 1084 | BNB Smart Chain/BSC, Polygon PoS/Bor |
| Shared: Dogecoin Core + Litecoin Core | 3 | 33 | Dogecoin/Dogecoin Core, Litecoin/Litecoin Core |

- 2 zero-line shared files are status counted but contribute 0 lines and are omitted from shared.csv.

## Test and benchmark exclusions

| Pattern | Files | Examples |
|---|---:|---|
| test*.* | 154 | Avalanche/AvalancheGo:chains/test_manager.go; Avalanche/AvalancheGo:graft/evm/rpc/testing.go; Avalanche/AvalancheGo:graft/evm/sync/client/test_client.go |
| *tests.* | 16 | Base/Base:crates/common/precompile-macros/src/storable_tests.rs; Ethereum/Lighthouse:validator_client/slashing_protection/src/attestation_tests.rs; Ethereum/Lighthouse:validator_client/slashing_protection/src/block_tests.rs |
| *_test_*.* | 8 | Ethereum/Lighthouse:consensus/proto_array/src/fork_choice_test_definition.rs; Lightning Network/LND:config_test_native_sql.go; Lightning Network/LND:contractcourt/chain_watcher_test_harness.go |
| logtestcmd_*.* | 6 | BNB Smart Chain/BSC:cmd/geth/logtestcmd_active.go; BNB Smart Chain/BSC:cmd/geth/logtestcmd_inactive.go; Ethereum/Geth:cmd/geth/logtestcmd_active.go |
| *_fuzz.* | 5 | BNB Smart Chain/BSC:crypto/signify/signify_fuzz.go; Ethereum/Geth:crypto/signify/signify_fuzz.go; Litecoin/Litecoin Core:src/Makefile.test_fuzz.include |
| runtest.* | 3 | BNB Smart Chain/BSC:cmd/devp2p/runtest.go; Ethereum/Geth:cmd/devp2p/runtest.go; Polygon PoS/Bor:cmd/devp2p/runtest.go |
| *_example.* | 3 | BNB Smart Chain/BSC:cmd/keeper/getpayload_example.go; Ethereum/Geth:cmd/keeper/getpayload_example.go; Polygon PoS/Bor:cmd/keeper/getpayload_example.go |
| *_testing.* | 3 | BNB Smart Chain/BSC:eth/catalyst/api_testing.go; Ethereum/Geth:eth/catalyst/api_testing.go; Solana/Agave:unified-scheduler-pool/src/sleepless_testing.rs |
| *.test.* | 2 | Dogecoin/Dogecoin Core:src/Makefile.test.include; Litecoin/Litecoin Core:src/Makefile.test.include |
| *stresstest.* | 1 | Avalanche/AvalancheGo:graft/subnet-evm/core/TrieStressTest.sol |
| example* | 1 | Avalanche/AvalancheGo:graft/subnet-evm/plugin/evm/ExampleWarp.sol |
| *_test.* | 1 | Avalanche/AvalancheGo:network/peer/8192RSA_test.pem |
| *_itest.* | 1 | Lightning Network/LND:lnwallet/revocation_producer_itest.go |
| *_testdata.* | 1 | Polygon PoS/Heimdall v2:bridge/processor/clerk_testdata.go |
| bench_* | 1 | Solana/Agave:programs/sbf/c/src/bench_alu/bench_alu.c |
| *-test-validator.* | 1 | Solana/Agave:validator/src/bin/solana-test-validator.rs |
| benchmark.* | 1 | TON/TON:tdutils/td/utils/benchmark.h |

## Mixed production/test exceptions

Rust `#[cfg(test)]` modules are stripped before counting. Other counted production files that still contain inline test markers are counted as production and labeled here; no line-level split was applied. The CSV marks them included.

| Language | Counted files with inline test markers | Examples |
|---|---:|---|
| go | 3 | BNB Smart Chain/BSC:common/bitutil/bitutil.go; Ethereum/Geth:common/bitutil/bitutil.go; Polygon PoS/Bor:common/bitutil/bitutil.go |
| javascript | 1 | BNB Smart Chain/BSC:cmd/jsutils/getchainstatus.js |
| rust | 188 | Base/Base:crates/batcher/service/src/lib.rs; Base/Base:crates/builder/metering/src/store.rs; Base/Base:crates/common/evm/src/beryl_metrics.rs |

## Test-only directory exclusions

| Directory pattern | Files | Examples |
|---|---:|---|
| test | 4772 | Atto/Atto node:src/test/kotlin/cash/atto/node/ApplicationTestConfiguration.kt; Atto/Atto node:src/test/kotlin/cash/atto/node/CgroupCpuMetricProviderTest.kt; Atto/Atto node:src/test/kotlin/cash/atto/node/CucumberConfiguration.kt |
| testdata | 3302 | Avalanche/AvalancheGo:graft/evm/rpc/testdata/internal-error.js; Avalanche/AvalancheGo:graft/evm/rpc/testdata/invalid-badid.js; Avalanche/AvalancheGo:graft/evm/rpc/testdata/invalid-badversion.js |
| tests | 1708 | Avalanche/AvalancheGo:graft/subnet-evm/tests/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/tests/README.md; Avalanche/AvalancheGo:graft/subnet-evm/tests/antithesis/BUILD.bazel |
| tolk-tester | 674 | TON/TON:tolk-tester/tests/a-tests.tolk; TON/TON:tolk-tester/tests/abi-tests.tolk; TON/TON:tolk-tester/tests/allow-post-modification.tolk |
| tracetest | 330 | BNB Smart Chain/BSC:eth/tracers/internal/tracetest/README.md; BNB Smart Chain/BSC:eth/tracers/internal/tracetest/calltrace_test.go; BNB Smart Chain/BSC:eth/tracers/internal/tracetest/erc7562_tracer_test.go |
| testing | 161 | Ethereum/Lighthouse:testing/ef_tests/.gitignore; Ethereum/Lighthouse:testing/ef_tests/Cargo.toml; Ethereum/Lighthouse:testing/ef_tests/Makefile |
| cardano-testnet | 127 | Cardano/Cardano Node:cardano-testnet/.changes/20260714_120000_fabrizio.ferrai_node_11_1_testnet_integration.md; Cardano/Cardano Node:cardano-testnet/.changes/20260903_release_11_1_1.yml; Cardano/Cardano Node:cardano-testnet/.changes/_TEMPLATE.yml |
| rpc-tests | 117 | Dogecoin/Dogecoin Core:qa/rpc-tests/.gitignore; Dogecoin/Dogecoin Core:qa/rpc-tests/README.md; Dogecoin/Dogecoin Core:qa/rpc-tests/abandonconflict.py |
| auto-tests | 105 | TON/TON:crypto/func/auto-tests/legacy_tester.js; TON/TON:crypto/func/auto-tests/legacy_tester.py; TON/TON:crypto/func/auto-tests/legacy_tests/bsc-bridge-collector/bridge-config.fc |
| itest | 89 | Lightning Network/LND:itest/README.md; Lightning Network/LND:itest/config.go; Lightning Network/LND:itest/flakes.go |
| core_test | 78 | Nano/Nano Node:nano/core_test/CMakeLists.txt; Nano/Nano Node:nano/core_test/active_elections.cpp; Nano/Nano Node:nano/core_test/assert.cpp |
| test_utils | 70 | Base/Base:crates/batcher/core/src/test_utils/builder.rs; Base/Base:crates/batcher/core/src/test_utils/mod.rs; Base/Base:crates/batcher/core/src/test_utils/pipeline.rs |
| load-tests | 67 | Base/Base:crates/infra/load-tests/Cargo.toml; Base/Base:crates/infra/load-tests/Justfile; Base/Base:crates/infra/load-tests/README.md |
| ethtest | 61 | BNB Smart Chain/BSC:cmd/devp2p/internal/ethtest/chain.go; BNB Smart Chain/BSC:cmd/devp2p/internal/ethtest/chain_test.go; BNB Smart Chain/BSC:cmd/devp2p/internal/ethtest/conn.go |
| lntest | 50 | Lightning Network/LND:lntest/README.md; Lightning Network/LND:lntest/bitcoind.go; Lightning Network/LND:lntest/bitcoind_common.go |
| test-utils | 30 | Base/Base:crates/utilities/test-utils/Cargo.toml; Base/Base:crates/utilities/test-utils/README.md; Base/Base:crates/utilities/test-utils/contracts/.gitignore |
| test_files | 20 | Polygon PoS/Bor:internal/cli/server/chains/test_files/chain_legacy_test.json; Polygon PoS/Bor:internal/cli/server/chains/test_files/chain_test.json; Polygon PoS/Bor:internal/cli/server/chains/test_files/wrong_chain.json |
| program-test | 20 | Solana/Agave:program-test/Cargo.toml; Solana/Agave:program-test/src/lib.rs; Solana/Agave:program-test/tests/bpf.rs |
| saetest | 17 | Avalanche/AvalancheGo:vms/saevm/saetest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/saetest/bytecode.go; Avalanche/AvalancheGo:vms/saevm/saetest/clock.go |
| test_common | 17 | Nano/Nano Node:nano/test_common/CMakeLists.txt; Nano/Nano Node:nano/test_common/chains.cpp; Nano/Nano Node:nano/test_common/chains.hpp |
| test_vectors | 16 | Ethereum/Lighthouse:validator_manager/test_vectors/.gitignore; Ethereum/Lighthouse:validator_manager/test_vectors/generate.py; Ethereum/Lighthouse:validator_manager/test_vectors/vectors/hoodi_first_0_count_1_prefix_0x00_eth1_false/validator_keys/deposit_data-1785211404.json |
| synctest | 13 | Avalanche/AvalancheGo:database/merkle/sync/synctest/BUILD.bazel; Avalanche/AvalancheGo:database/merkle/sync/synctest/handlers.go; Avalanche/AvalancheGo:graft/evm/sync/synctest/BUILD.bazel |
| unit_test | 12 | XRP Ledger/rippled:include/xrpl/beast/unit_test/amount.h; XRP Ledger/rippled:include/xrpl/beast/unit_test/detail/const_container.h; XRP Ledger/rippled:include/xrpl/beast/unit_test/global_suites.h |
| blocktest | 11 | Avalanche/AvalancheGo:graft/subnet-evm/internal/blocktest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/internal/blocktest/test_hash.go; Avalanche/AvalancheGo:snow/engine/snowman/block/blocktest/BUILD.bazel |
| allowlisttest | 10 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/allowlist/allowlisttest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/allowlist/allowlisttest/bindings/AllowListTest.sol; Avalanche/AvalancheGo:graft/subnet-evm/precompile/allowlist/allowlisttest/bindings/BUILD.bazel |
| rpc_test | 10 | Nano/Nano Node:nano/rpc_test/CMakeLists.txt; Nano/Nano Node:nano/rpc_test/common.cpp; Nano/Nano Node:nano/rpc_test/common.hpp |
| testutil | 9 | Polygon PoS/Heimdall v2:x/bor/testutil/expected_keepers_mocks.go; Polygon PoS/Heimdall v2:x/checkpoint/testutil/checkpoint.go; Polygon PoS/Heimdall v2:x/checkpoint/testutil/expected_keepers_mocks.go |
| dbtest | 8 | Avalanche/AvalancheGo:database/dbtest/BUILD.bazel; Avalanche/AvalancheGo:database/dbtest/benchmark.go; Avalanche/AvalancheGo:database/dbtest/dbtest.go |
| utilstest | 8 | Avalanche/AvalancheGo:graft/evm/utils/utilstest/BUILD.bazel; Avalanche/AvalancheGo:graft/evm/utils/utilstest/context.go; Avalanche/AvalancheGo:graft/evm/utils/utilstest/key.go |
| warptest | 8 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/warp/warptest/bindings/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/warp/warptest/bindings/WarpTest.sol; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/warp/warptest/bindings/compile.go |
| bw-compatibility-test | 8 | Lightning Network/LND:scripts/bw-compatibility-test/.env; Lightning Network/LND:scripts/bw-compatibility-test/README.md; Lightning Network/LND:scripts/bw-compatibility-test/compose.sh |
| slow_test | 8 | Nano/Nano Node:nano/slow_test/CMakeLists.txt; Nano/Nano Node:nano/slow_test/bootstrap.cpp; Nano/Nano Node:nano/slow_test/entry.cpp |
| test_elfs | 8 | Solana/Agave:programs/bpf_loader/test_elfs/makefile; Solana/Agave:programs/bpf_loader/test_elfs/out/noop_aligned.so; Solana/Agave:programs/bpf_loader/test_elfs/out/noop_unaligned.so |
| precompiletest | 7 | Avalanche/AvalancheGo:graft/coreth/precompile/precompiletest/BUILD.bazel; Avalanche/AvalancheGo:graft/coreth/precompile/precompiletest/test_precompile.go; Avalanche/AvalancheGo:graft/coreth/precompile/precompiletest/test_predicate.go |
| enginetest | 7 | Avalanche/AvalancheGo:snow/engine/enginetest/BUILD.bazel; Avalanche/AvalancheGo:snow/engine/enginetest/bootstrap_tracker.go; Avalanche/AvalancheGo:snow/engine/enginetest/bootstrapper.go |
| txstest | 7 | Avalanche/AvalancheGo:vms/avm/txs/txstest/BUILD.bazel; Avalanche/AvalancheGo:vms/avm/txs/txstest/builder.go; Avalanche/AvalancheGo:vms/avm/txs/txstest/context.go |
| vertextest | 6 | Avalanche/AvalancheGo:snow/engine/avalanche/vertex/vertextest/BUILD.bazel; Avalanche/AvalancheGo:snow/engine/avalanche/vertex/vertextest/builder.go; Avalanche/AvalancheGo:snow/engine/avalanche/vertex/vertextest/manager.go |
| v4test | 6 | BNB Smart Chain/BSC:cmd/devp2p/internal/v4test/discv4tests.go; BNB Smart Chain/BSC:cmd/devp2p/internal/v4test/framework.go; Ethereum/Geth:cmd/devp2p/internal/v4test/discv4tests.go |
| v5test | 6 | BNB Smart Chain/BSC:cmd/devp2p/internal/v5test/discv5tests.go; BNB Smart Chain/BSC:cmd/devp2p/internal/v5test/framework.go; Ethereum/Geth:cmd/devp2p/internal/v5test/discv5tests.go |
| testlog | 6 | BNB Smart Chain/BSC:internal/testlog/testlog.go; BNB Smart Chain/BSC:internal/testlog/testlog_test.go; Ethereum/Geth:internal/testlog/testlog.go |
| utesting | 6 | BNB Smart Chain/BSC:internal/utesting/utesting.go; BNB Smart Chain/BSC:internal/utesting/utesting_test.go; Ethereum/Geth:internal/utesting/utesting.go |
| systest | 6 | Nano/Nano Node:systest/RUNALL; Nano/Nano Node:systest/cli_wallet_create.sh; Nano/Nano Node:systest/daemon_interrupt.sh |
| feemanagertest | 5 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/feemanager/feemanagertest/bindings/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/feemanager/feemanagertest/bindings/FeeManagerTest.sol; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/feemanager/feemanagertest/bindings/compile.go |
| nativemintertest | 5 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/nativeminter/nativemintertest/bindings/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/nativeminter/nativemintertest/bindings/NativeMinterTest.sol; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/nativeminter/nativemintertest/bindings/compile.go |
| rewardmanagertest | 5 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/rewardmanager/rewardmanagertest/bindings/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/rewardmanager/rewardmanagertest/bindings/RewardManagerTest.sol; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/rewardmanager/rewardmanagertest/bindings/compile.go |
| txtest | 5 | Avalanche/AvalancheGo:vms/saevm/cchain/tx/txtest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/cchain/tx/txtest/cmp.go; Avalanche/AvalancheGo:vms/saevm/cchain/tx/txtest/fuzzer.go |
| fork_choice_test_definition | 5 | Ethereum/Lighthouse:consensus/proto_array/src/fork_choice_test_definition/execution_status.rs; Ethereum/Lighthouse:consensus/proto_array/src/fork_choice_test_definition/ffg_updates.rs; Ethereum/Lighthouse:consensus/proto_array/src/fork_choice_test_definition/gloas_payload.rs |
| local_testnet | 5 | Ethereum/Lighthouse:scripts/local_testnet/.gitignore; Ethereum/Lighthouse:scripts/local_testnet/README.md; Ethereum/Lighthouse:scripts/local_testnet/network_params.yaml |
| testutils | 5 | Kaspa/Rusty Kaspa:indexes/utxoindex/src/testutils/mod.rs; Kaspa/Rusty Kaspa:indexes/utxoindex/src/testutils/virtual_change_emulator.rs; Kaspa/Rusty Kaspa:mining/src/testutils/coinbase_mock.rs |
| snowmantest | 4 | Avalanche/AvalancheGo:snow/consensus/snowman/snowmantest/BUILD.bazel; Avalanche/AvalancheGo:snow/consensus/snowman/snowmantest/block.go; Avalanche/AvalancheGo:snow/consensus/snowman/snowmantest/engine.go |
| snowtest | 4 | Avalanche/AvalancheGo:snow/snowtest/BUILD.bazel; Avalanche/AvalancheGo:snow/snowtest/context.go; Avalanche/AvalancheGo:snow/snowtest/decidable.go |
| validatorstest | 4 | Avalanche/AvalancheGo:snow/validators/validatorstest/BUILD.bazel; Avalanche/AvalancheGo:snow/validators/validatorstest/state.go; Avalanche/AvalancheGo:snow/validators/validatorstest/warp.go |
| blockstest | 4 | Avalanche/AvalancheGo:vms/saevm/blocks/blockstest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/blocks/blockstest/blocks.go; Avalanche/AvalancheGo:vms/saevm/blocks/blockstest/blocks_test.go |
| load-tester | 4 | Base/Base:bin/load-tester/Cargo.toml; Base/Base:bin/load-tester/README.md; Base/Base:bin/load-tester/src/cli.rs |
| fuzzer_test | 4 | Nano/Nano Node:nano/fuzzer_test/CMakeLists.txt; Nano/Nano Node:nano/fuzzer_test/fuzz_bignum.cpp; Nano/Nano Node:nano/fuzzer_test/fuzz_buffer.cpp |
| client-test | 4 | Solana/Agave:client-test/.gitignore; Solana/Agave:client-test/Cargo.toml; Solana/Agave:client-test/tests/client.rs |
| bpf-loader-tests | 4 | Solana/Agave:programs/bpf-loader-tests/Cargo.toml; Solana/Agave:programs/bpf-loader-tests/noop.so; Solana/Agave:programs/bpf-loader-tests/tests/common.rs |
| serialize-tests | 4 | Stellar/Stellar Core:src/history/serialize-tests/stellar-history.livenet.15686975.json; Stellar/Stellar Core:src/history/serialize-tests/stellar-history.testnet.6714239.json; Stellar/Stellar Core:src/history/serialize-tests/stellar-history.testnet.6714239.networkPassphrase.json |
| templatetest | 3 | Avalanche/AvalancheGo:graft/subnet-evm/accounts/abi/bind/precompilebind/templatetest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/accounts/abi/bind/precompilebind/templatetest/precompile_config_test_template.go; Avalanche/AvalancheGo:graft/subnet-evm/accounts/abi/bind/precompilebind/templatetest/precompile_contract_test_template.go |
| gaspricemanagertest | 3 | Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/gaspricemanager/gaspricemanagertest/bindings/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/gaspricemanager/gaspricemanagertest/bindings/compile.go; Avalanche/AvalancheGo:graft/subnet-evm/precompile/contracts/gaspricemanager/gaspricemanagertest/bindings/gen_igaspricemanager_binding.go |
| p2ptest | 3 | Avalanche/AvalancheGo:network/p2p/p2ptest/BUILD.bazel; Avalanche/AvalancheGo:network/p2p/p2ptest/client.go; Avalanche/AvalancheGo:network/p2p/p2ptest/client_test.go |
| peertrackertest | 3 | Avalanche/AvalancheGo:network/p2p/peertracker/peertrackertest/BUILD.bazel; Avalanche/AvalancheGo:network/p2p/peertracker/peertrackertest/client.go; Avalanche/AvalancheGo:network/p2p/peertracker/peertrackertest/peer_tracker.go |
| upgradetest | 3 | Avalanche/AvalancheGo:upgrade/upgradetest/BUILD.bazel; Avalanche/AvalancheGo:upgrade/upgradetest/config.go; Avalanche/AvalancheGo:upgrade/upgradetest/fork.go |
| cchaintest | 3 | Avalanche/AvalancheGo:vms/saevm/cchain/cchaintest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/cchain/cchaintest/blocks.go; Avalanche/AvalancheGo:vms/saevm/cchain/cchaintest/config.go |
| synchronoustest | 3 | Avalanche/AvalancheGo:vms/saevm/cchain/synchronoustest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/cchain/synchronoustest/fixture.json; Avalanche/AvalancheGo:vms/saevm/cchain/synchronoustest/synchronoustest.go |
| hookstest | 3 | Avalanche/AvalancheGo:vms/saevm/hook/hookstest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/hook/hookstest/stub.canoto.go; Avalanche/AvalancheGo:vms/saevm/hook/hookstest/stub.go |
| eip3529tests | 3 | BNB Smart Chain/BSC:core/eip3529tests/eip3529_ethash_test.go; BNB Smart Chain/BSC:core/eip3529tests/eip3529_parlia_test.go; BNB Smart Chain/BSC:core/eip3529tests/eip3529_test_util.go |
| ancienttest | 3 | BNB Smart Chain/BSC:core/rawdb/ancienttest/testsuite.go; Ethereum/Geth:core/rawdb/ancienttest/testsuite.go; Polygon PoS/Bor:core/rawdb/ancienttest/testsuite.go |
| cmdtest | 3 | BNB Smart Chain/BSC:internal/cmdtest/test_cmd.go; Ethereum/Geth:internal/cmdtest/test_cmd.go; Polygon PoS/Bor:internal/cmdtest/test_cmd.go |
| testrand | 3 | BNB Smart Chain/BSC:internal/testrand/rand.go; Ethereum/Geth:internal/testrand/rand.go; Polygon PoS/Bor:internal/testrand/rand.go |
| pull-tester | 3 | Dogecoin/Dogecoin Core:qa/pull-tester/install-deps.sh; Dogecoin/Dogecoin Core:qa/pull-tester/rpc-tests.py; Dogecoin/Dogecoin Core:qa/pull-tester/tests_config.py.in |
| qt_test | 3 | Nano/Nano Node:nano/qt_test/QTest; Nano/Nano Node:nano/qt_test/entry.cpp; Nano/Nano Node:nano/qt_test/qt.cpp |
| rpc-test | 3 | Solana/Agave:rpc-test/.gitignore; Solana/Agave:rpc-test/Cargo.toml; Solana/Agave:rpc-test/tests/rpc.rs |
| cachetest | 2 | Avalanche/AvalancheGo:cache/cachetest/BUILD.bazel; Avalanche/AvalancheGo:cache/cachetest/cacher.go |
| atomictest | 2 | Avalanche/AvalancheGo:chains/atomic/atomictest/BUILD.bazel; Avalanche/AvalancheGo:chains/atomic/atomictest/shared_memory.go |
| codectest | 2 | Avalanche/AvalancheGo:codec/codectest/BUILD.bazel; Avalanche/AvalancheGo:codec/codectest/codectest.go |
| messagetest | 2 | Avalanche/AvalancheGo:graft/evm/message/messagetest/BUILD.bazel; Avalanche/AvalancheGo:graft/evm/message/messagetest/codec.go |
| statstest | 2 | Avalanche/AvalancheGo:graft/evm/sync/handlers/stats/statstest/BUILD.bazel; Avalanche/AvalancheGo:graft/evm/sync/handlers/stats/statstest/test_stats.go |
| coretest | 2 | Avalanche/AvalancheGo:graft/subnet-evm/core/coretest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/core/coretest/test_indices.go |
| peertest | 2 | Avalanche/AvalancheGo:graft/subnet-evm/network/peertest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/network/peertest/request_id.go |
| extrastest | 2 | Avalanche/AvalancheGo:graft/subnet-evm/params/extras/extrastest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/params/extras/extrastest/rules.go |
| paramstest | 2 | Avalanche/AvalancheGo:graft/subnet-evm/params/paramstest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/params/paramstest/forks.go |
| tempextrastest | 2 | Avalanche/AvalancheGo:graft/subnet-evm/plugin/evm/tempextrastest/BUILD.bazel; Avalanche/AvalancheGo:graft/subnet-evm/plugin/evm/tempextrastest/tempextras_test.go |
| idstest | 2 | Avalanche/AvalancheGo:ids/idstest/BUILD.bazel; Avalanche/AvalancheGo:ids/idstest/aliases.go |
| sendertest | 2 | Avalanche/AvalancheGo:snow/networking/sender/sendertest/BUILD.bazel; Avalanche/AvalancheGo:snow/networking/sender/sendertest/external.go |
| blstest | 2 | Avalanche/AvalancheGo:utils/crypto/bls/blstest/BUILD.bazel; Avalanche/AvalancheGo:utils/crypto/bls/blstest/benchmark.go |
| loggingtest | 2 | Avalanche/AvalancheGo:utils/logging/loggingtest/BUILD.bazel; Avalanche/AvalancheGo:utils/logging/loggingtest/logging.go |
| metricstest | 2 | Avalanche/AvalancheGo:vms/evm/metrics/metricstest/BUILD.bazel; Avalanche/AvalancheGo:vms/evm/metrics/metricstest/metrics.go |
| genesistest | 2 | Avalanche/AvalancheGo:vms/platformvm/genesis/genesistest/BUILD.bazel; Avalanche/AvalancheGo:vms/platformvm/genesis/genesistest/genesis.go |
| statetest | 2 | Avalanche/AvalancheGo:vms/platformvm/state/statetest/BUILD.bazel; Avalanche/AvalancheGo:vms/platformvm/state/statetest/state.go |
| signertest | 2 | Avalanche/AvalancheGo:vms/platformvm/warp/signertest/BUILD.bazel; Avalanche/AvalancheGo:vms/platformvm/warp/signertest/signertest.go |
| txgossiptest | 2 | Avalanche/AvalancheGo:vms/saevm/txgossip/txgossiptest/BUILD.bazel; Avalanche/AvalancheGo:vms/saevm/txgossip/txgossiptest/mempool.go |
| utxotest | 2 | Avalanche/AvalancheGo:wallet/subnet/primary/common/utxotest/BUILD.bazel; Avalanche/AvalancheGo:wallet/subnet/primary/common/utxotest/utxotest.go |
| obj-test | 2 | Bitcoin Cash/Bitcoin Cash Node:src/obj-test/.gitignore; Dogecoin/Dogecoin Core:src/obj-test/.gitignore |
| test-data | 2 | Kaspa/Rusty Kaspa:crypto/txscript/test-data/LICENSE; Kaspa/Rusty Kaspa:crypto/txscript/test-data/script_tests.json |
| migtest | 2 | Lightning Network/LND:channeldb/migtest/migtest.go; Lightning Network/LND:channeldb/migtest/raw_db.go |
| testconsensus | 2 | Litecoin/Litecoin Core:build_msvc/testconsensus/testconsensus.cpp; Litecoin/Litecoin Core:build_msvc/testconsensus/testconsensus.vcxproj |
| ipc_flatbuffers_test | 2 | Nano/Nano Node:nano/ipc_flatbuffers_test/CMakeLists.txt; Nano/Nano Node:nano/ipc_flatbuffers_test/entry.cpp |
| load_test | 2 | Nano/Nano Node:nano/load_test/CMakeLists.txt; Nano/Nano Node:nano/load_test/entry.cpp |
| ed25519-tests | 2 | Solana/Agave:programs/ed25519-tests/Cargo.toml; Solana/Agave:programs/ed25519-tests/tests/process_transaction.rs |
| zk-elgamal-proof-tests | 2 | Solana/Agave:programs/zk-elgamal-proof-tests/Cargo.toml; Solana/Agave:programs/zk-elgamal-proof-tests/tests/process_transaction.rs |
| test-validator | 2 | Solana/Agave:test-validator/Cargo.toml; Solana/Agave:test-validator/src/lib.rs |
| test_snapshots | 2 | Stellar/Stellar Core:scripts/apply_load/token/contracts/token/test_snapshots/test/initial_state.1.json; Stellar/Stellar Core:scripts/apply_load/token/contracts/token/test_snapshots/test/smoke_multi_mint_and_transfer.1.json |
| testnet | 1 | Cardano/Cardano Node:cardano-node/src/Cardano/Node/Testnet/Paths.hs |
| test-stake-cred-script | 1 | Cardano/Cardano Node:scripts/test-stake-cred-script/create-collateral.sh |
| migration-tests | 1 | Ethereum/Lighthouse:validator_client/slashing_protection/migration-tests/v0_no_enabled_column.sqlite |
| test_bitcoin | 1 | Litecoin/Litecoin Core:build_msvc/test_bitcoin/test_bitcoin.vcxproj |
| test_bitcoin-qt | 1 | Litecoin/Litecoin Core:build_msvc/test_bitcoin-qt/test_bitcoin-qt.vcxproj |
| adding-tests | 1 | Stellar/Stellar Core:.claude/skills/adding-tests/SKILL.md |
| running-tests | 1 | Stellar/Stellar Core:.claude/skills/running-tests/SKILL.md |
| subsystem-summary-of-test | 1 | Stellar/Stellar Core:.claude/skills/subsystem-summary-of-test/SKILL.md |

## Generated-file exclusions

| Rule | Files | Examples |
|---|---:|---|
| code_generated | 215 | Avalanche/AvalancheGo:chains/atomic/atomicmock/shared_memory.go; Avalanche/AvalancheGo:codec/codecmock/manager.go; Avalanche/AvalancheGo:database/databasemock/batch.go |
| autogenerated_hyphen | 113 | XRP Ledger/rippled:include/xrpl/protocol_autogen/ledger_entries/AMM.h; XRP Ledger/rippled:include/xrpl/protocol_autogen/ledger_entries/AccountRoot.h; XRP Ledger/rippled:include/xrpl/protocol_autogen/ledger_entries/Amendments.h |
| *.pb.go | 97 | Avalanche/AvalancheGo:connectproto/pb/proposervm/service.pb.go; Avalanche/AvalancheGo:connectproto/pb/xsvm/service.pb.go; BNB Smart Chain/BSC:accounts/usbwallet/trezor/messages-common.pb.go |
| *.pulsar.go | 33 | Polygon PoS/Heimdall v2:api/heimdallv2/bor/bor.pulsar.go; Polygon PoS/Heimdall v2:api/heimdallv2/bor/genesis.pulsar.go; Polygon PoS/Heimdall v2:api/heimdallv2/bor/query.pulsar.go |
| *.pb.gw.go | 23 | Lightning Network/LND:lnrpc/autopilotrpc/autopilot.pb.gw.go; Lightning Network/LND:lnrpc/chainrpc/chainkit.pb.gw.go; Lightning Network/LND:lnrpc/chainrpc/chainnotifier.pb.gw.go |
| *.pb.json.go | 16 | Lightning Network/LND:lnrpc/autopilotrpc/autopilot.pb.json.go; Lightning Network/LND:lnrpc/chainrpc/chainkit.pb.json.go; Lightning Network/LND:lnrpc/chainrpc/chainnotifier.pb.json.go |
| *.canoto.go | 10 | Avalanche/AvalancheGo:simplex/block.canoto.go; Avalanche/AvalancheGo:simplex/qc.canoto.go; Avalanche/AvalancheGo:simplex/storage.canoto.go |
| *.min.js | 9 | BNB Smart Chain/BSC:graphql/internal/graphiql/graphiql.min.js; BNB Smart Chain/BSC:graphql/internal/graphiql/react-dom.production.min.js; BNB Smart Chain/BSC:graphql/internal/graphiql/react.production.min.js |
| *.sql.go | 9 | Lightning Network/LND:graph/db/migration1/sqlc/graph.sql.go; Lightning Network/LND:payments/db/migration1/sqlc/payments.sql.go; Lightning Network/LND:sqldb/sqlc/amp_invoices.sql.go |
| *_generated.go | 4 | BNB Smart Chain/BSC:core/types/bal/bal_encoding_rlp_generated.go; Ethereum/Geth:core/types/bal/bal_encoding_rlp_generated.go; Lightning Network/LND:tlv/tlv_types_generated.go |
| autogenerated | 3 | Bitcoin/Bitcoin Core:src/chainparamsseeds.h; Dogecoin/Dogecoin Core:src/chainparamsseeds.h; Litecoin/Litecoin Core:src/chainparamsseeds.h |
| *.min.css | 3 | BNB Smart Chain/BSC:graphql/internal/graphiql/graphiql.min.css; Ethereum/Geth:graphql/internal/graphiql/graphiql.min.css; Polygon PoS/Bor:graphql/internal/graphiql/graphiql.min.css |
| *.connect.go | 2 | Avalanche/AvalancheGo:connectproto/pb/proposervm/proposervmconnect/service.connect.go; Avalanche/AvalancheGo:connectproto/pb/xsvm/xsvmconnect/service.connect.go |
| *_gen.go | 1 | Ethereum/Geth:core/vm/interpreter_gen.go |

## Bundled upstream library exclusions

| Rule | Files | Examples |
|---|---:|---|
| **/libsecp256k1/** | 416 | Avalanche/AvalancheGo:.bazel/patches/build_files/com_github_ava_labs_libevm/crypto/secp256k1/libsecp256k1/BUILD.bazel; BNB Smart Chain/BSC:crypto/secp256k1/libsecp256k1/.cirrus.yml; BNB Smart Chain/BSC:crypto/secp256k1/libsecp256k1/.gitattributes |
| **/secp256k1-zkp/** | 139 | Litecoin/Litecoin Core:src/secp256k1-zkp/.gitignore; Litecoin/Litecoin Core:src/secp256k1-zkp/.travis.yml; Litecoin/Litecoin Core:src/secp256k1-zkp/COPYING |
| crypto/blake2b/** | 36 | BNB Smart Chain/BSC:crypto/blake2b/blake2b.go; BNB Smart Chain/BSC:crypto/blake2b/blake2bAVX2_amd64.go; BNB Smart Chain/BSC:crypto/blake2b/blake2bAVX2_amd64.s |
| crypto/ed25519-donna/** | 31 | Nano/Nano Node:crypto/ed25519-donna/CMakeLists.txt; Nano/Nano Node:crypto/ed25519-donna/README.md; Nano/Nano Node:crypto/ed25519-donna/curve25519-donna-32bit.h |
| **/crypto/blake3/** | 28 | Litecoin/Litecoin Core:src/crypto/blake3/.gitignore; Litecoin/Litecoin Core:src/crypto/blake3/Makefile.testing; Litecoin/Litecoin Core:src/crypto/blake3/README.md |
| **/crypto/ctaes/** | 24 | Bitcoin/Bitcoin Core:src/crypto/ctaes/COPYING; Bitcoin/Bitcoin Core:src/crypto/ctaes/README.md; Bitcoin/Bitcoin Core:src/crypto/ctaes/bench.c |
| CL/** | 12 | Nano/Nano Node:CL/cl.h; Nano/Nano Node:CL/cl.hpp; Nano/Nano Node:CL/cl2.hpp |
| tdutils/td/utils/date.h | 1 | TON/TON:tdutils/td/utils/date.h |

## Coverage

| Network | Considered files | Counted | Skipped | Unique code lines |
|---|---:|---:|---:|---:|
| Atto | 316 | 155 | 161 | 11180 |
| Avalanche | 5131 | 1382 | 3749 | 163406 |
| BNB Smart Chain | 2417 | 557 | 1860 | 148103 |
| Base | 2545 | 1440 | 1105 | 244108 |
| Bitcoin | 3021 | 610 | 2411 | 128053 |
| Bitcoin Cash | 2837 | 414 | 2423 | 88605 |
| Cardano | 1143 | 129 | 1014 | 22193 |
| Dogecoin | 1586 | 230 | 1356 | 53645 |
| Ethereum | 3769 | 1221 | 2548 | 344917 |
| Kaspa | 1358 | 961 | 397 | 135734 |
| Lightning Network | 2262 | 1091 | 1171 | 230460 |
| Litecoin | 2427 | 519 | 1908 | 92559 |
| Monero | 1372 | 501 | 871 | 167081 |
| Nano | 875 | 522 | 353 | 68721 |
| Polygon PoS | 4306 | 1141 | 3165 | 235834 |
| Solana | 1845 | 1138 | 707 | 308402 |
| Stellar | 3035 | 586 | 2449 | 139121 |
| TON | 2790 | 1216 | 1574 | 299093 |
| TRON | 1657 | 991 | 666 | 105864 |
| XRP Ledger | 2086 | 1073 | 1013 | 185559 |
| Shared | 421 | 421 | 0 | 45018 |

## Language totals

| Language | Code lines |
|---|---:|
| c | 21243 |
| cpp | 1199780 |
| gas | 2984 |
| go | 946636 |
| haskell | 22193 |
| java | 105864 |
| javascript | 2881 |
| kotlin | 11180 |
| nasm | 534 |
| rust | 903965 |
| solidity | 396 |

## Shared code and reconciliation

A byte-identical file that appears in more than one component is counted once in a Shared component. Every copy is listed in shared.csv; the reference copies are shared_reference rows in counts.csv with code_lines 0. The network headline totals exclude shared code, so they do not double-count a shared group. The full footprint table adds the shared references back for each affected component, but those footprints are not additive across networks.

The overall unique total is sum(network headline totals) + Shared. The component rows also sum to the same overall unique total. For Ethereum, Geth and Lighthouse are separate components: Geth's unique lines plus Lighthouse's unique lines form the Ethereum headline, and Geth's shared references are shown in the full footprint. Polygon PoS is Bor plus Heimdall v2 under the same rule.

- Overall unique total: 3217656.
- Network unique total (excluding Shared): 3172638.
- Shared total: 45018.
- Byte-identical shared groups: 5.
- Duplicate/reference rows: 619.

## Classification gaps

- Test, benchmark, fuzz, example, and demo files are excluded by basename patterns; the CSV records the matching pattern.
- Rust `#[cfg(test)]` modules are stripped before counting. Other inline test blocks inside otherwise production files remain part of that file; separating them without language-specific parsers would be a guess.
- Generated, vendored, external, build, and documentation paths are excluded by directory and filename rules. The CSV records each exclusion reason.
- Files whose extension has no configured production lexer are marked unsupported_language and are not counted. They are listed in the CSV rather than estimated.
- A repository-level download or checkout failure is recorded as repository_error; it is never replaced by an estimate.

## Reconciliation

sum(network headline totals) + Shared = overall unique total. sum(component rows) = overall unique total. full footprint = unique + shared references and is not additive across networks.

- Overall unique total: 3217656.
- Sum of network headline totals: 3172638.
- Shared component: 45018.
- Sum check: 3217656.

## Reproduce

    python3 -m venv .venv
    .venv/bin/pip install -r atto-code-count-v6/requirements.txt
    .venv/bin/python atto-code-count-v6/count_node_code.py --manifest atto-code-count-v6/manifest.json --workdir tmp/node-code --out atto-code-count-v6 --jobs 4
    .venv/bin/python atto-code-count-v6/build_code_count_report.py --counts atto-code-count-v6/counts.csv --manifest atto-code-count-v6/manifest.json --out atto-code-count-v6 --tool atto-code-count-v6/count_node_code.py --workdir tmp/node-code --previous-summary atto-code-count-v5/summary.json --label v6 --previous-label v5

counts.csv records every considered file, its language, status, exclusion reason, content hash, and duplicate link. shared.csv records each shared group, its affected components, and every reference file.

## Attribution

The report and CSV may be quoted, shared, and reanalyzed with attribution to the independent performer. Upstream software remains under its own licenses.

