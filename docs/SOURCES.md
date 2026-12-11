# Sources and distribution

| Component | Revision or version | Role |
|---|---|---|
| [Miners Haven Miningcore](https://github.com/minershaven/miningcore/tree/a39c58455daa447af0c539b6c2c32eff1fbae882) | `a39c58455daa447af0c539b6c2c32eff1fbae882` | Pool, payout processor, PROP and PostgreSQL repositories. The patches include upstream source context. [Upstream MIT license](../licenses/Miningcore-MIT.txt). |
| [Zebra](https://github.com/ZcashFoundation/zebra/tree/6d1e414d6f55e4180d0e47baaa934bf97d5b4fec) | `7.0.0-rc.0` | Supplied block templates, accepted the pool’s block and showed which transactions reached the mempool and chain. [Foundation mining-pool guide](https://zebra.zfnd.org/next/user/mining-pools.html). |
| [zecd](https://github.com/zecrocks/zecd/tree/3a8a2ef813206c159e289116ed25ae2c641a698d) | `0.10.0` | Pool and recipient wallets. [Async payout RPCs](https://zecd.org/rpc/async-operations.html). |
| [.NET SDK](https://dotnet.microsoft.com/en-us/download/dotnet/9.0) / [PostgreSQL](https://www.postgresql.org/docs/16/) | `9.0.321` / `16.10` | Windows x64 build and private ledger. The harness verifies its download checksums and [resolved NuGet package hashes](../harness/packages.json). |
| [Foundation s-nomp](https://github.com/ZcashFoundation/s-nomp/pull/18) / [Zallet](https://github.com/zcash/zallet/issues/644) | `33e8f547a21ab1f7eddee03ea5bcf0cab0c34eeb` / `fdf7dbe64e310ebb123f792cd9e4ec9b9117d20a` | Integration and operator requirements reviewed for comparison. |

## Release binaries

The separate Windows x64 ZIP contains the Zebra and zecd debug executables, their MIT and Apache notices, and zecd’s third-party notices. The original binaries contained local build paths. The release copies replace those path prefixes with equal-length strings in the read-only PE section (`.rdata`). The executable code has the same hash in both copies. The recorded hashes let you identify which build a run used. [Original, release and code-section SHA-256 values](../runtime.json)

The raw NU7 captures retain the original addresses, wallet RPC observations, shares, amounts, txids and database rows. `package-repeat/reconciliation.json` records the hash of an earlier evidence ZIP. Use [EVIDENCE.sha256](../EVIDENCE.sha256) for the files in this release. The private chains cannot be queried on a public block explorer.

