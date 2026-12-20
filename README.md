<img src="assets/banner.png" width="100%" alt="condition-gates banner">

# condition-gates

<p align="center">
  <a href="https://github.com/open201miles/condition-gates"><img src="https://img.shields.io/badge/python-3.10%2B-blue.svg" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT"></a>
  <a href="https://github.com/open201miles/condition-gates/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-GitHub%20Actions-brightgreen.svg" alt="CI: GitHub Actions"></a>
  <a href="tests"><img src="https://img.shields.io/badge/tests-86%20passed%20%7C%20100%25%20green-brightgreen.svg" alt="Tests: 86 passed"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/code%20style-ruff-261230.svg" alt="Ruff"></a>
  <a href="#storage-detect-it-otherwise-create-it"><img src="https://img.shields.io/badge/architecture-USMC%20%7C%20SQLite%20Fallback-orange.svg" alt="Architecture: USMC | SQLite Fallback"></a>
  <a href="#append-only"><img src="https://img.shields.io/badge/storage-Append--Only%20Audit-purple.svg" alt="Storage: Append-Only Audit"></a>
  <a href="#governance-and-runtime-invariants"><img src="https://img.shields.io/badge/security-Zero%20Network%20Egress-blue.svg" alt="Security: Zero Network Egress"></a>
  <a href="#evidence-requirement"><img src="https://img.shields.io/badge/policy-Fail--Closed%20Proof-red.svg" alt="Policy: Fail-Closed Proof"></a>
  <a href="llms.txt"><img src="https://img.shields.io/badge/context-llms.txt%20ready-informational.svg" alt="llms.txt ready"></a>
  <a href="https://github.com/ellmos-ai"><img src="https://img.shields.io/badge/ecosystem-ellmos--ai-blue.svg" alt="Ecosystem: ellmos-ai"></a>
  <a href="https://github.com/open-bricks"><img src="https://img.shields.io/badge/umbrella-open--bricks-indigo.svg" alt="Umbrella: open-bricks"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/status-public-brightgreen.svg" alt="Status: Public"></a>
</p>

<p align="center"><strong>English</strong> · <a href="README_de.md">Deutsch</a></p>

Conditions as **gates**: a sub-step stays blocked until its condition is **proven** met by a
tool query. Gates survive the end of a session and an abort.

Family: `.ORCHESTRATION` · Type: `library` (CLI + Python API) · Consumer: Skill `condition`

Canonical source: `https://github.com/open201miles/condition-gates`.

---

### Quick Navigation

- [Purpose](#purpose)
- [System Architecture](#system-architecture)
- [Lifecycle Sequence](#lifecycle-sequence)
- [Storage: detect it, otherwise create it](#storage-detect-it-otherwise-create-it)
- [Append-only](#append-only)
- [CLI](#cli)
- [Machine-readable output](#machine-readable-output)
- [Python](#python)
- [Evidence requirement](#evidence-requirement)
- [Governance and Runtime Invariants](#governance-and-runtime-invariants)
- [Ecosystem and Sister Modules](#ecosystem-and-sister-modules)
- [Delimitation from the lock system](#delimitation-from-the-lock-system)
- [Limits](#limits)
- [Testing and Verification](#testing-and-verification)
- [Security and Governance](#security-and-governance)
- [License](#license)

---

## Purpose

Conditions written in prose get lost. "Only use swarm-ai from 6 a.m." sits on line 40 of an
assignment, the agent reads it at 3 a.m., starts working and remembers nothing of it at 6 a.m.
This module turns that into a named object with a lifecycle — and enforces a proof when it is
closed.

## System Architecture

```mermaid
flowchart TD
    Caller["Agent / Task Caller"] -->|"invoke (CLI or Python API)"| GateBook["GateBook Engine"]
    GateBook -->|"auto-detect backend"| StoreSelector{"Backend Detector"}

    StoreSelector -->|"USMC CLI installed & reachable"| USMCStore["USMC Shared Memory Store<br/><code>actor: condition-gates</code>"]
    StoreSelector -->|"fallback or USMC unreachable"| SQLiteStore["Standalone SQLite Store<br/><code>~/.condition-gates/gates.db</code>"]

    USMCStore --> RecordLog[("Append-Only Event Stream")]
    SQLiteStore --> RecordLog

    RecordLog --> StatusEval["Lifecycle Resolution<br/>(Latest event per Gate ID wins)"]
    StatusEval --> EvidenceCheck{"meet() Called?"}
    EvidenceCheck -->|"Evidence provided"| GateMet["Status: MET (Gate Cleared)"]
    EvidenceCheck -->|"Missing evidence"| GateBlocked["Fail-Closed Error (Blocked)"]
```

## Lifecycle Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Agent as "Autonomous Agent / Caller"
    participant Engine as "GateBook Core"
    participant Store as "Storage Backend (USMC / SQLite)"
    participant Verifier as "External Tool Probe (Time / File / Git)"

    Agent->>Engine: "open(condition, blocks, proof_path)"
    Engine->>Store: "append_event(status='OPEN', meta)"
    Store-->>Engine: "ack(gate_id)"
    Engine-->>Agent: "gate_object(status='OPEN')"

    Note over Agent: Sub-step remains strictly blocked until condition is proven

    Agent->>Verifier: "query_state() [e.g. fc_get_time, git diff]"
    Verifier-->>Agent: "raw_evidence_output"

    alt Attempt to meet without evidence
        Agent->>Engine: "meet(gate_id, evidence='')"
        Engine-->>Agent: "GateError: Gate cannot be met without evidence (fail-closed)"
    else Valid evidence supplied
        Agent->>Engine: "meet(gate_id, evidence=raw_evidence_output)"
        Engine->>Store: "append_event(status='MET', evidence=evidence)"
        Store-->>Engine: "ack(gate_id)"
        Engine-->>Agent: "gate_object(status='MET')"
        Note over Agent: Block lifted - downstream execution safely proceeds
    end
```

## Storage: detect it, otherwise create it

Two backends behind one interface, selected automatically:

| Backend | when | where |
|---|---|---|
| **USMC** | if the `usmc` CLI is present **and reachable** | shared working memory under the vendor-neutral default actor `condition-gates` |
| **SQLite** | otherwise — fallback without any foreign dependency | `~/.condition-gates/gates.db`, file and table are created on demand |

The fallback is silent on purpose: a missing USMC is not an error but a host without that
service. An unavailable USMC transport is reported on stderr before falling back to SQLite.
Recognized gate-record integrity errors (`GateIntegrityError`) stop loading fail-closed and never
select an empty SQLite store automatically. Every output states which backend won; `doctor` shows
it explicitly.

Anything can be forced:

```bash
CONDITION_GATES_BACKEND=sqlite
CONDITION_GATES_DB=<path>          # sqlite only
CONDITION_GATES_AGENT=<agent-id>   # USMC only; default: condition-gates
```

## Append-only

A status change appends a **new** record instead of altering the old one; per gate ID the most
recent one applies. State transitions are strictly terminal: only `OPEN` (`OFFEN`) gates can
transition once to `MET` (`ERFÜLLT`) or `DROPPED` (`VERWORFEN`), recorded with timezone-aware UTC
ISO-8601 timestamps. With USMC append-only is enforced, and with the SQLite backend it is
deliberately kept identical so the full audit lineage and evidence remain intact.

New USMC notes use `GATE g1 | format=json-v1 | status=OFFEN | ...` and execute `usmc` natively
with `shell=False`. Text fields are JSON strings; pipes (`\u007c`) and line breaks are escaped so
gate text and tool outputs round-trip literally and can never inject status fields. Unambiguous
legacy notes remain readable. Duplicate fields, unknown statuses or format versions, and malformed
records raise `GateIntegrityError` rather than guessing a gate state.

Update readers before enabling new writers in multi-host setups: older readers do not decode JSON
text values. Existing USMC notes are not rewritten automatically.

## CLI

```bash
python -m condition_gates doctor [--json]            # backend detection + inventory
python -m condition_gates list [--all] [--json]      # default: open ones only
python -m condition_gates open "<condition>" --blocks "<what is blocked>" --proof "<proof path>" [--json]
python -m condition_gates meet <id> --evidence "<proof text from the tool query>" [--json]
python -m condition_gates drop <id> --reason "<why it is moot>" [--json]
```

Exit codes: `0` ok · `1` domain error (e.g. missing evidence or invalid transition) · `2` gate not found.

## Machine-readable output

Every command accepts `--json`. Backend metadata always has the same separate location;
command data is stored under `gates`, `gate`, `diagnostics`, or `error`:

```json
{
  "meta": {
    "backend": "sqlite",
    "backend_description": "SQLite (<path>)"
  },
  "gates": []
}
```

Successful JSON is written to stdout; JSON errors are written to stderr and preserve the
documented exit codes.

## Python

```python
from condition_gates import GateBook
book = GateBook()                      # backend automatic
g = book.open("system time >= 06:00", blocks="report-job", proof="time-probe")
[x for x in book.list() if x.is_open]
book.meet(g["gate_id"], "time-probe: 06:16 Europe/Berlin")
```

## Evidence requirement

`meet()` without evidence fails — that is intentional and the actual value of the module. A gate
that counts as met without being checked is worse than no gate at all: it creates trust in an
order that was never kept. What qualifies as proof is decided by the caller (time via
`fc_get_time`, files via `fc_list_directory`, repository state via `git` …); the module only
enforces that one is named at all. Which time, file or version control tool delivers the proof
is decided by the respective agent or host.

## Governance and Runtime Invariants

The module guarantees the following deterministic runtime invariants across all platforms:

- **`INV-GATE-01` — Immutable Append-Only History**: Every state transition (`open`, `meet`, `drop`) appends a new event record. Prior states are never overwritten or deleted.
- **`INV-GATE-02` — Mandatory Empirical Evidence**: A gate cannot transition to `MET` without non-empty evidence provided by the caller. Closing a gate without proof fails closed.
- **`INV-GATE-03` — Resilient Dual-Backend Auto-Detection**: Uses USMC working memory when installed and responding; transparently falls back to local SQLite if USMC is missing or unreachable, while halting fail-closed on record integrity violations.
- **`INV-GATE-04` — Zero Network Egress**: The module is 100% local-first and self-contained; it never performs external network calls, telemetry, or remote state synchronizations.
- **`INV-GATE-05` — Deterministic CLI Exit Code Contract**: Strict exit codes (`0` = Success, `1` = Domain/Validation Error, `2` = Gate Not Found via `GateNotFoundError`).
- **`INV-GATE-06` — Dual-Stream Machine-Readable JSON Contract**: Standardized JSON envelope with segregated `meta` and command payload. Successful responses go to `stdout`, errors to `stderr`.
- **`INV-GATE-07` — Separation of Management vs. Evaluation**: Gates manage and audit precondition lifecycles, while the logic for condition evaluation is decoupled and owned by calling skills/agents.
- **`INV-GATE-08` — Open Source MIT Governance**: Licensed under the MIT License with zero external dependencies and full SBOM transparency.

## Ecosystem and Sister Modules

| Module / Repository | Responsibility | Integration with `condition-gates` |
|---|---|---|
| `open201miles/condition-gates` | Sub-step condition tracking & proof enforcement | **This module** (Core library & CLI) |
| `open201miles/lock-master` | Multi-agent file & directory lock coordinator (`LOCK.*`) | Complementary: locks hold **other** actors away; gates block **self** |
| `open201miles/hook-master` | Policy enforcement & agent consent gates | Cross-verifies system-wide governance hooks |
| `open201miles/usmc` | Universal Shared Memory Core | Primary backend for cross-agent condition visibility |
| `open201miles/memoryhooker` | Persistent context & memory retrieval | Contextual recall of gate histories and proofs |
| `open201miles/system-gap-master` | Gap analysis & system state validation | Evaluates prerequisite capabilities before setting gates |
| `open201miles/source-resolver` | Cross-host source of truth resolution | Validates canonical file paths used in proof paths |
| `open-bricks` | Umbrella organization & software distribution | Architectural umbrella for modular AI engineering |

## Delimitation from the lock system

`lock-master` already knows a **condition lock** (`lock_create.py --condition
--release-condition "…"`). That is something different, and the separation is intentional:

| | `lock-master --condition` | `condition-gates` |
|---|---|---|
| Whom does it hold up? | **other** agents and systems | **myself** — my own sub-step |
| Subject | a directory / work area | a sub-goal within an assignment |
| Condition | free text, read by humans | translated into checkable form, with a named proof path |
| Resolution | lock file is removed | `meet` with evidence from a tool query |

They complement each other: if a gate should additionally keep **others** away, `lock-master` is
called for that — it is not rebuilt here.

## Limits

- The module does **not check conditions itself**. It manages them. The checking and the behaviour
  on open gates (reordering, resolving blockers, putting them to sleep) is described by the skill `condition`.
- **Concurrency is not this module's business.** Two processes writing at the same time could
  advance the same gate twice. A dedicated locking mechanism, however, explicitly does **not** belong
  in an encapsulated module: on this system one has long been present and running with `lock-master`
  (`control.locks`) — if parallel operation becomes relevant, it is called directly
  (`lock_create.py <dir> --scope gates`), not rebuilt here. That is why `control.locks` is in the
  manifest under `optional`: a capability this module uses when it is there, and does not bring
  along itself.

  A stack composition is not needed for that on this system — both building blocks are installed.
  One would only make sense once somebody wants to rebuild the assembly **from the outside**, without
  existing memory and without a locker.

## Testing and Verification

```bash
# Run pytest test suite including contract, security & metadata tests
python -m pytest tests/ -v

# Code style and linting
python -m ruff check .

# Syntax check
python -m compileall -q .

# Mermaid diagram syntax check
python -m lint_mermaid .
```

## Security and Governance

- **Security Policy:** See [SECURITY.md](SECURITY.md) for bilingual vulnerability disclosure procedures, 48-hour acknowledgement / 5-business-day triage / 30-calendar-day remediation SLAs, and architectural invariants.
- **Third-Party Licenses & SBOM:** See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for the runtime dependency inventory (0 external dependencies, 100% Python Standard Library PSF-2.0), unprivileged `RunAsInvoker` execution model, and system invariants.
- **CI Automation:** Multi-OS CI matrix across Ubuntu and Windows on Python 3.10, 3.11, 3.12, and 3.13 (`.github/workflows/ci.yml`) plus weekly Dependabot monitoring (`.github/dependabot.yml`).

## License

MIT License — see [LICENSE](LICENSE) for details.
