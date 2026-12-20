# Third-Party Licenses & Software Inventory

- **Project:** `condition-gates`
- **License:** [MIT License](LICENSE)
- **Audit Date:** 2026-12-20
- **Repository:** [open201miles/condition-gates](https://github.com/open201miles/condition-gates)
- **Umbrella Collective:** [open-bricks](https://github.com/open-bricks)

---

## Runtime Architecture & Dependencies

`condition-gates` is engineered as a **zero-dependency, local-first gating library and CLI for autonomous AI agents and orchestration pipelines**. It enforces empirical proof paths before sub-steps can proceed, persisting gates across session lifecycles without any cloud dependencies.

### Mandatory Runtime Dependencies

`condition-gates` maintains a **zero external runtime dependency footprint** (`dependencies = []`). The entire runtime execution relies strictly on the official Python Standard Library:

| Package / Module | Version Spec | License | Type | Purpose |
|---|---|---|---|---|
| *Python Standard Library* | `>=3.10` | PSF-2.0 | Built-in | Core runtime: `argparse`, `datetime`, `json`, `math`, `os`, `pathlib`, `re`, `shutil`, `sqlite3`, `subprocess`, `sys` |

All state persistence is handled entirely via Python's built-in `sqlite3` driver (or USMC when present). Zero third-party telemetry, tracking, or external network egress calls are made.

### Development & Test Tooling

The following tools are utilized exclusively for offline automated testing, code quality auditing, packaging, and linting:

| Package / Tool | Version Spec | License | Scope | Purpose |
|---|---|---|---|---|
| [pytest](https://pytest.org/) | `>=8.0` | MIT | `[dev]` | Automated unit, contract, security, and metadata test runner |
| [ruff](https://github.com/astral-sh/ruff) | `>=0.1.0` | MIT OR Apache-2.0 | `[dev]` | High-performance Python code style and lint enforcement |
| [tomli](https://github.com/hukkin/tomli) | `>=2.0` (`python_version < '3.11'`) | MIT | `[dev]` | Backport TOML parser for contract tests on Python 3.10 |
| [setuptools](https://github.com/pypa/setuptools) | `>=77.0.3` | MIT | `[build-system]` | PEP 621 / PEP 639 packaging and build backend |
| [wheel](https://github.com/pypa/wheel) | `>=0.40` | MIT | `[build-system]` | Standard built-package distribution format |

---

## Zero-Copyleft Guarantee & Unprivileged Execution

- **Zero-Copyleft Guarantee:** All runtime code and development dependencies are governed strictly by permissive, business-friendly open-source licenses (MIT, Apache-2.0, PSF-2.0). The codebase contains **zero** GPL, AGPL, or viral copyleft components.
- **Unprivileged User-Mode Operation (`RunAsInvoker`):** All CLI commands, SQLite transactions, and state queries execute purely within unprivileged user space. No administrative rights, root elevation, sudo, or UAC prompts are ever required.

---

## Governance & Runtime Invariants

`condition-gates` strictly enforces domain-specific gating invariants and foundational system invariants:

### Gating Invariants (INV-GATE-01 .. INV-GATE-08)

| Invariant | Scope | Guarantee |
|---|---|---|
| `INV-GATE-01` | **Immutable Append-Only History** | Every state transition (`open`, `meet`, `drop`) appends a new event record; prior states are never overwritten or deleted. |
| `INV-GATE-02` | **Mandatory Empirical Evidence** | `meet()` and persisted `MET` records strictly require non-empty empirical proof text; missing evidence fails closed. |
| `INV-GATE-03` | **Resilient Dual-Backend Auto-Detection** | Uses USMC working memory when reachable; falls back to local SQLite on transport unavailability while halting fail-closed on integrity errors. |
| `INV-GATE-04` | **Zero Network Egress** | All persistence and querying remain 100% local; no external HTTP, SMB/UNC, telemetry, or cloud calls. |
| `INV-GATE-05` | **Deterministic CLI Exit Code Contract** | Strict exit codes (`0` = Success, `1` = Domain/Validation/Storage Error, `2` = Gate Not Found via `GateNotFoundError`). |
| `INV-GATE-06` | **Dual-Stream Machine-Readable JSON Contract** | CLI `--json` output cleanly separates backend diagnostics (`meta`) from payload (`gate`, `gates`, `diagnostics`, `error`), writing success to `stdout` and valid JSON errors to `stderr`. |
| `INV-GATE-07` | **Separation of Management vs. Evaluation** | Gates manage and audit precondition lifecycles under unprivileged `RunAsInvoker` execution while condition evaluation stays owned by calling agents/skills. |
| `INV-GATE-08` | **Open Source MIT Governance & Direct Portability** | MIT-licensed with zero external runtime dependencies, full SBOM transparency, and standalone `gates.py` launcher execution. |

### System & Governance Invariants (INV-LOCAL-01 .. INV-SLA-10)

| Invariant | Category | Description |
|---|---|---|
| `INV-LOCAL-01` | Local-First & Zero-Egress | 100% offline-ready operations persisting to local storage; zero telemetry or external network calls. |
| `INV-UNPRIV-02` | Unprivileged User Mode (`RunAsInvoker`) | All CLI commands, API calls, and background routines operate strictly in unprivileged user space. |
| `INV-SQLITE-03` | ACID Storage Resiliency | Resilient multi-session concurrency via SQLite transactions or USMC shared state with fail-closed integrity validation. |
| `INV-SCHEMA-04` | Backward-Compatible Evolution | Versioned USMC records (`format=json-v1`) with lossless text encoding and unambiguous legacy record read support. |
| `INV-BOUND-05` | Deterministic Memory Limits | Predictable event footprints, tag-filtered USMC queries (`--tags gate`), and bounded identifier lengths. |
| `INV-FILTER-06` | Fail-Closed Validation | Input sanitation rejecting blank conditions, empty evidence, terminal state reversals, delimiter injection, and symlink targets. |
| `INV-LANG-07` | Bilingual Documentation Parity | Complete 1:1 parity between English and German documentation, with stable English CLI tokens. |
| `INV-ISOL-08` | Strict State Isolation | Local state databases reside strictly in user-home app directories (`0700`/`0600`), isolated from git repos. |
| `INV-AUDIT-09` | Complete SPDX Audit Transparency | 100% Python standard library at runtime; zero mandatory external runtime dependencies and zero copyleft risks. |
| `INV-SLA-10` | Cross-Platform Parity & SLA | Consistent behavior across Windows, Linux, and macOS with committed 48h acknowledgement, 5-business-day triage, and 30-calendar-day remediation SLA. |

---

## License Texts & Attribution

### MIT License (`condition-gates`, `pytest`, `tomli`, `setuptools`, `wheel`)

```
MIT License

Copyright (c) 2026 Lukas Geiger / ellmos-ai

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Python Software Foundation License Version 2 (`Python Standard Library`)

```
1. This LICENSE AGREEMENT is between the Python Software Foundation ("PSF"), and
the Individual or Organization ("Licensee") accessing and otherwise using this
software ("Python") in source or binary form and its associated documentation.

2. Subject to the terms and conditions of this License Agreement, PSF hereby
grants Licensee a nonexclusive, royalty-free, world-wide license to reproduce,
analyze, test, perform and/or display publicly, prepare derivative works, distribute,
and otherwise use Python alone or in any derivative version, provided, however, that
PSF's License Agreement and PSF's notice of copyright, i.e., "Copyright (c) 2001-2026
Python Software Foundation; All Rights Reserved" are included in Python alone or in
any derivative version prepared by Licensee.
```

### Apache License Version 2.0 (`ruff`)

```
Copyright (c) Astral Software Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```
