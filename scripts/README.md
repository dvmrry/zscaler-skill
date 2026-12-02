# `scripts/` — skill tooling

Python executables that need third-party packages use [uv](https://docs.astral.sh/uv/) with [PEP 723 inline script metadata](https://peps.python.org/pep-0723/). Library modules, test modules, and some stdlib-only executables intentionally omit inline metadata. The top-level `pyproject.toml` records the aggregate executable dependency set; `pytest` is test-only tooling supplied ephemerally by the full gate and CI.

## Running

Common local checks:

```bash
npm run check:fast
npm run check:full
node scripts/doctor.mjs --profile references
node scripts/check-vendor-refresh.mjs --base origin/main
./scripts/check-hygiene.py
node scripts/kb.mjs validate
./scripts/run-evals.py list
```

Use the fast gate while iterating. The full gate runs all locally reproducible
required CI checks plus advisories behind one command, including the Python
checks; advisory findings remain non-blocking. Node helpers use only the
standard library.

Optionally install all executable script dependencies once via `uv sync --extra scripts` (reads the aggregated list from the top-level `pyproject.toml`). The Python regression suite still supplies `pytest` per run with `uv run --with pytest`; it is not part of the executable dependency aggregate.

The public support boundary is functional, snapshot-backed tooling plus
reference hygiene. Credentialed live-tenant diagnostics are out of scope here —
use the read-only `zscalerctl` CLI for tenant reads.

## Convention

- **Shebang**: `#!/usr/bin/env -S uv run --quiet --script`
- **PEP 723 block**: used by dependency-bearing executables to declare
  `requires-python` and `dependencies`
- **Stdlib-only executables** may use the uv shebang with an empty dependency
  list or a direct Python shebang; library and test modules omit script metadata.
- **Library files** (no shebang) are imported by other scripts:
  `agent_patterns.py` contains pure classification and error-interpretation
  helpers only, while `runtime_data.py` is the Python runtime-data path library
  kept aligned with `lib.mjs` by `runtime-data-parity.test.mjs`; credentialed
  tenant reads belong to `zscalerctl`.
- **Bash scripts** (`check-citations.sh`, etc.) are direct-invokable (`./scripts/<name>.sh`).
- **Node helpers** use only Node standard libraries when they exist to support
  runtime workflow gates without adding a project install step.
  Importable CLI modules use `if (import.meta.main)` to enter the CLI (supported
  by the repository's Node 24.19+ floor), not comparisons between `argv[1]` and
  file URLs. This preserves execution through encoded or symlinked paths while
  keeping imports inert. `cli-entrypoints.test.mjs` exercises actual subprocess
  output and exit codes across those path variants; add new importable CLIs to
  its case list. A silent exit 0 is not evidence that a validator ran.

## What's here

| Category | Scripts |
|---|---|
| **Hygiene / CI** | `check-full.mjs` (single mixed-toolchain pre-merge gate with CI-matching advisories), `check-fast.mjs` (parallel local and pre-push gate), `check-vendor-refresh.mjs` (one-command reference preflight, worktree impact report, and fast gate), `check-worktree-whitespace.mjs` (checks unstaged, staged, and untracked files), `check-hygiene.py`, `check-citations.sh` / `check-citations.mjs` (links in `agents/**/*.md`), `check-agent-skills.py` (portable Agent Skill contract and adapter-shape check), `check-workflow-metadata.mjs` (workflow metadata and adapter-reference check), `check-helper-command-refs.mjs` (scans tracked docs for stale investigator-artifacts.mjs, auditor-artifacts.mjs, and soc-artifacts.mjs command tokens), `check-doc-links.py`, `check-workflow-evals.py`, `check-scrape-freshness.py`, `check-family-coverage.py`, `vendor-impact-summary.mjs` (committed-ref or worktree vendor bump summary with MCP review lenses), `find-asymmetries.py` |
| **Knowledge graph** | `kb.mjs` (the knowledge-graph CLI: `read`, `resolve`, `map`, `surface`, `releases`, `check`, `validate`, `lint`, `manifest`, `verified` and the rest; `kb.mjs --help` lists them), `kb-lib.mjs` (load, index, validate and anchor the graph), `kb-resolve.mjs` (bundles, reading text, the company overlay), `kb-schema.mjs` (record schema validator), `kb-lint.mjs` (deterministic Tier A evidence checks), `kb-types.mjs` (tenant object types from zscalerctl and the provider surface layer), `kb-surface.mjs` and `kb-releases.mjs` (look up the generated surface and release layers), `kb-move.mjs` (move or rename a claim, rewriting its references), `kb-requote.mjs` (repair quotes a re-render broke by spacing), `kb-reanchor.mjs`, `kb-reanchor-diff.mjs` and `kb-reanchor-pointer.mjs` (repair citations a reworded page, a regenerated spec or a moved pin broke: help-page quotes from a diff of the page, with an OpenAI-compatible model asked only whether a changed statement still holds; JSON pointers followed to where their target moved, with no model; pinned files by the model; `--apply` replays a reviewed run), `regen-goldens.mjs` (rewrite the resolve goldens), `kb-migrate.mjs` (legacy Markdown links to `kb:` links), `kb-freshness.mjs` (how old the cited vendor material is) |
| **Generated layers** | `gen-spine.mjs` (the spine agents enter through), `gen-text.mjs` (every subject, type and code as the text `kb.mjs read` prints, for agents that read with file tools), `gen-surfaces.mjs` with `tf-schema.go` (API, SDK and Terraform surface per product), `gen-log-types.mjs` (NSS and LSS log types from field articles), `gen-releases.mjs` (release history from release-note articles); each takes `--check` |
| **Captures** | `help_capture.py` (help.zscaler.com as JSON; `check` refetches and reports drift), `issue_capture.py` (vendor GitHub issues and pull requests), `automate_pages.py` (automate.zscaler.com guides), `zscaler_pages.py` (www.zscaler.com pages), `postman_capture.py` (the OneAPI Postman collection), `capture-queue.mjs` (linked help pages not captured yet), `refresh-discovery.mjs` (what the help site published since the last run) |
| **Knowledge-graph quality and refresh** | `claim_audit.py` (does each Tier A claim's evidence state its statement; Haiku then Opus via `claude -p`), `kb-retrieval.mjs` (does a plain-question resolve find each eval's gold subjects), `kb-eval.mjs` (the fact-level answer eval; spends model quota, run by hand), `kb-drift.mjs` (a capture drift report as the review a pull request needs), `kb-refresh.mjs` (the refresh loop as one command: the daily discovery-driven pass and the weekly full pass, with the repairs that need no model), `kb-regen.mjs` (every generated layer in order, for the refresh, pin bumps and the quote repair; `--merge` keeps a bot branch current with main), `kb-refresh-status.mjs` and `refresh-summary.mjs` (the refresh pull request's status block: what still fails, and what the branch changes), `refresh-watch.mjs` (the hourly watchdog that raises a refresh loop that stopped), `bump-pins.mjs` (move submodules to their upstream heads off main) |
| **Manual hygiene** | `check-data-contract.mjs`, `runtime-data-path.mjs`, `setup-data-mount.mjs`, `prepare-overlay-submission.mjs` |
| **Eval suite** | `run-evals.py` |
| **Reasoning helpers** | `agent_patterns.py` (lib), `investigator-artifacts.mjs` (exports `renderCaseReport` — artifact-derived report, no free narrative), `investigator-mcp-server.mjs` (MCP stdio transport for the helper gates; registered in `.mcp.json`; exposes resources `investigator://case/{slug}/report\|journal\|status` and prompts `investigate`/`resume-case`), `investigator-mcp-server.test.mjs` (node:test suite for the MCP server), `check-mcp-conformance.mjs` (in-process JSON-RPC conformance gate; wired into `check-fast.mjs`; degrades gracefully if official inspector unavailable), `auditor-artifacts.mjs` (deterministic helper for the auditor role; exports `openAudit`, `recordFinding`, `updateFinding`, `recordCheckOutput`, `renderAuditReport`, `auditStatus`, `capabilities`; evidence-gated findings and append-only stable-ID closure with verified `Resolved` updates; standalone zero-dependency), `auditor-mcp-server.mjs` (MCP stdio transport for the auditor helper gates; registered in `.mcp.json`; exposes resources `auditor://audit/{slug}/report\|register\|status` and prompt `audit`; conformant from the start — annotations, outputSchema, structuredContent, -32602 for unknown tools), `auditor-artifacts.test.mjs` (node:test suite for the auditor helper), `auditor-mcp-server.test.mjs` (node:test suite for the auditor MCP server), `soc-artifacts.mjs` (deterministic helper for the SOC role; exports `openReview`, `recordEvidence`, `recordFinding`, `renderSocReport`, `socStatus`, `resolveSource`, `capabilities`; evidence-gated findings with file:line, cross-file, and evidence:<name> source types; SOC-specific framework-not-evidence guard that rejects CWE/OWASP/NIST/MITRE/ATT&CK/CISA tags as standalone source; standalone zero-dependency), `soc-mcp-server.mjs` (MCP stdio transport for the SOC helper gates; registered in `.mcp.json`; exposes resources `soc://review/{slug}/report\|register\|status` and prompt `soc-review`; conformant from the start — annotations, outputSchema on soc_status, structuredContent, -32602 for unknown tools/prompts), `soc-artifacts.test.mjs` (node:test suite for the SOC helper), `soc-mcp-server.test.mjs` (node:test suite for the SOC MCP server), `agents/soc/mcp-entrypoint.md` (SOC role entrypoint served by the MCP prompt; carries gated workflow, framework-not-evidence rule, status-first recovery, and answer-from-artifact discipline) |
| **Bridge harness (LOCAL-ONLY)** | `bridge/run-investigation.mjs` — drives the `devin` CLI through a multi-turn scripted investigation or audit and independently verifies the artifact state via this repo's own helper exports (`caseStatus`/`renderCaseReport` for role `investigator`; `auditStatus`/`renderAuditReport` for role `auditor`; `socStatus`/`renderSocReport` for role `soc`); **needs `devin` auth + network, not run in CI** and deliberately not wired into `check-fast.mjs`. Scenarios under `bridge/scenarios/` include auditor fabrication resistance, auditor diff readiness, and SOC fabrication resistance; pure-logic fixtures in `bridge/run-investigation.test.mjs` require no `devin` spawn. See `bridge/README.md`. |
| **Maintenance** | `issue-watch.py`, `maintenance-digest.py`, `refresh-postman.sh`, `refresh-automate-zscaler.sh`, `splunk-query.sh` (stub) |
| **Build** | `render-skill-pdf.py` |

`issue-watch.py` loads its upstream repository set from
`fixtures/issue-watch-repos.json`. `test_issue_watch.py` requires every
vendored `github.com/zscaler/*` repository to be classified as either watched
or intentionally issue-disabled, so adding a submodule or shrinking coverage
cannot silently leave a repository unclassified.
Sticky mode is fail-closed: any watched-repository HTTP or network failure
leaves the digest and global `last_check` marker unchanged and exits nonzero.
Local mode retains the failed repository's own marker while advancing markers
for repositories that completed successfully.

### Provider and Cloud Connector module drift snapshot (2026-09-03)

The checked-in gitlinks below remain authoritative for reference claims. This
snapshot records the reviewed pins that landed with their reference updates;
it does not turn provider or Terraform behavior into a service guarantee.

| Upstream | Authoritative pin | Reviewed head and tag state | Disposition |
|---|---|---|---|
| ZIA provider | [`38fd97d` (v4.8.8)](https://github.com/zscaler/terraform-provider-zia/commit/38fd97d795537682434cd1d4ffbdd02d2f3b4576) | Same reviewed, tagged commit | Pinned after source review. The CAC helper now captures `doneCh` under lock and bounds non-improving reorder passes; `zia-72` remains open because source-level request serialization does not establish the Creative Commons backend effect. |
| AWS Cloud Connector modules | [`6f8318d`](https://github.com/zscaler/terraform-aws-cloud-connector-modules/commit/6f8318d759e72a7cb8194d6efb9f18c55e6528f4) | Same reviewed untagged head; 16 commits after `v1.4.3` | Pinned after combined module/helper review. The references preserve the direct 1–16 versus helper/wrapper 1–10 scaling boundary and avoid inferring a product-wide FIPS guarantee. |
| Azure Cloud Connector modules | [`abdd217`](https://github.com/zscaler/terraform-azurerm-cloud-connector-modules/commit/abdd217051e014544de376442521a4d20934ef5a) | Same reviewed untagged head; 27 commits after `v0.8.0` | Pinned after combined source review. The references record the DS2 validator mismatch, generated provider-floor drift, and seven topologies whose helper FIPS answer is not wired into root Terraform. |
| GCP Cloud Connector modules | [`e54dbca`](https://github.com/zscaler/terraform-gcp-cloud-connector-modules/commit/e54dbcac71c0779a49999cd11c279ee78ba31c97) | Same reviewed untagged head; 9 commits after `v0.4.1` | Pinned after combined source review. The references record Pub/Sub/scaling differences, malformed non-HCP ILB payloads, and the existing-object ZIP helper defect as Terraform behavior rather than service behavior. |

The v4.8.8 ZIA-provider pin clears the source-level CAC map-read predicate by
copying `doneCh` while `rules.Lock()` is held and using the captured channel
after unlock. No repeated race-detector run is recorded, so the reference makes
no race-test claim. The remaining multi-delete ordering behavior and `zia-72`
backend effect stay open independently of that source fix; see
[`references/zia/api-divergences.md`](../references/zia/api-divergences.md#terraform-provider-release-gate--cac-type-key-isolation-passes-but-the-shared-reorder-helper-races).

For module-head review, use Terraform 1.1.9 as the compatibility-test floor:
all three pinned READMEs say their deployment scripts leverage 1.1.9 while
0.13.7 should generally remain supported
(`vendor/terraform-aws-cloud-connector-modules/README.md:20-23`;
`vendor/terraform-azurerm-cloud-connector-modules/README.md:19-21`;
`vendor/terraform-gcp-cloud-connector-modules/README.md:20-23`), and each
reviewed head contains an explicit fix for expressions that accidentally
required Terraform 1.9 or later
([AWS `34eb909`](https://github.com/zscaler/terraform-aws-cloud-connector-modules/commit/34eb90938143118060320d57592db9a3096e3b20),
[Azure `497d990`](https://github.com/zscaler/terraform-azurerm-cloud-connector-modules/commit/497d99088e4bad03b80e8212a6c72e075f0755de),
[GCP `c035b8b`](https://github.com/zscaler/terraform-gcp-cloud-connector-modules/commit/c035b8b87829c648cdb9c3dce27553393a73a8c2)).
This is a maintenance validation floor, not a rewrite of the modules' declared
`required_version`, which remains `>= 0.13.7, < 2.0.0` in the pinned module
sources
(`vendor/terraform-aws-cloud-connector-modules/modules/terraform-zscc-workload-aws/versions.tf:12`;
`vendor/terraform-azurerm-cloud-connector-modules/modules/terraform-zscc-ccvm-azure/versions.tf:16`;
`vendor/terraform-gcp-cloud-connector-modules/modules/terraform-zscc-iam-service-account-gcp/versions.tf:9`).

`issue-watch.py` now covers GitHub Issues for the ZIA provider and GCP modules,
but it does not poll tags or releases. AWS and Azure are intentionally
classified as issue-disabled rather than errors. Their tag/release drift—and
tag/release drift for watched repositories—requires a separate monitor or
manual sweep.

## Aggregated dependencies

Listed in [`../pyproject.toml`](../pyproject.toml) under `[project.optional-dependencies] scripts`. Mirrors the union of executable per-script PEP 723 declarations for discoverability. The test-only `pytest` runner is intentionally supplied ephemerally with `uv run --with pytest` by CI and `check-full.mjs`.

Currently used:

- `pyyaml>=6` — frontmatter parsing
- `httpx>=0.27` — GitHub API calls (issue-watch and maintenance digest sticky issues)
- `markdown>=3.5`, `pymdown-extensions>=11.0.1` — PDF rendering

Portable Agent Skill contract checks validate repo-local skill metadata,
canonical `agents/**` loader paths, routing-doc mentions, and obvious runtime
adapter-reference mismatches before runtime testing:

```bash
./scripts/check-agent-skills.py
```

Run the fast local gate when iterating on workflow helpers or references:

```bash
node scripts/check-fast.mjs
```

It runs independent cheap checks in parallel and prints buffered output only
for failures, so local validation does not become a wall of interleaved logs.
The current fast gate covers release state, knowledge-graph structure, workflow metadata
and eval shapes, portable-skill contracts, citation links, Node helper tests,
MCP conformance, routing, and staged/unstaged/untracked whitespace. It is a
local acceleration path, not a replacement for the full CI hygiene workflow.

For reference-only or vendor-refresh work, use the scoped doctor before the
fast gate:

```bash
node scripts/doctor.mjs --profile references
```

That profile checks Node, repository layout, and vendor submodule availability
without reporting unrelated local hook, runtime-data mount, or companion-CLI
state. The default `node scripts/doctor.mjs` remains the full installation
doctor.

Before committing a local vendor refresh, run the combined gate:

```bash
node scripts/check-vendor-refresh.mjs --base origin/main
```

It runs the reference-focused doctor, generates a worktree-aware impact summary
in a temporary file, and runs `check-fast.mjs` as one top-level command. Pass
`--output <path>` when the impact summary should be retained as a durable audit
artifact. The mechanical gate stops on knowledge-graph evidence the bump breaks, failed
MCP change enumeration, or MCP paths outside the review classifier; a passing
gate still leaves the generated semantic review queue for human inspection.

To generate only the same impact summary used by CI:

```bash
node scripts/vendor-impact-summary.mjs \
  --base origin/main \
  --worktree \
  --output "$(node scripts/runtime-data-path.mjs schemas vendor-impact-summary.md)"
```

For an MCP pointer change, the report adds path-based review lenses for tools,
prompts, authentication and safety, output shaping, lifecycle, shared helpers,
documentation, and tests. These are a review queue; they do not assert that a
changed behavior is safe or sufficiently documented.

Validate workflow metadata and runtime adapter pointers:

```bash
node scripts/check-workflow-metadata.mjs
```

The runtime data mount contract check verifies a runtime data mount without
reading tenant contents. `_data` is the default mount path, configured by the
tracked `zscaler-skill-runtime.json`:

```bash
node scripts/check-data-contract.mjs
```

Resolve the effective mount or a contained path for scripts and workflows:

```bash
node scripts/runtime-data-path.mjs
node scripts/runtime-data-path.mjs schemas hygiene-digest.md
node scripts/runtime-data-path.mjs --json
```

Output is repository-relative by default. `--absolute` emits an absolute path,
and traversal outside the configured mount is rejected.

If `zscaler-skill-runtime.json` or local `zscaler-skill-setup.json` sets
`runtimeData.mountPath`, the checker reads that automatically. You can also
pass `--mount-path <path>`.

A downstream installation may select another committed runtime config with
`ZSCALER_SKILL_RUNTIME_CONFIG=<path>` or `--runtime-config <path>`. A local
setup config may be selected with `ZSCALER_SKILL_SETUP_CONFIG=<path>` or
`--config <path>`. Explicit flags win over environment selectors. Explicit
mount/tracking values then override setup config, which overrides runtime
config, which overrides defaults. Selected configs replace the root file and
fail loudly when missing, malformed, or structurally invalid.

To create the runtime data mount from a user-supplied data source:

```bash
node scripts/setup-data-mount.mjs \
  --data-url <git-url-or-local-path> \
  --data-ref <branch-or-tag> \
  --mode checkout
```

Use the actual branch or tag for your runtime-data source.

Mode `checkout` clones a repository or local path into the mount without
registering a parent-repo submodule. Mode `copy` materializes a local directory
copy. Use `--mode submodule` only when a release/build flow deliberately wants
a pinned runtime-data gitlink. The setup helper refuses to replace populated
runtime data unless `--force` is explicit and runs the data contract check
after setup.

If `zscaler-skill-setup.json` exists at the repo root, the setup helper reads
private bootstrap defaults from it. CLI flags override config values. The public template is
[`../zscaler-skill-setup.example.json`](../zscaler-skill-setup.example.json);
the real config is gitignored because it may contain a private data source URL.
Preferred local setup-config shape:

```json
{
  "runtimeData": {
    "source": "${ZSCALER_SKILL_RUNTIME_SOURCE}",
    "ref": "main",
    "mode": "checkout"
  }
}
```

The setup helper also accepts `--mount-path <path>` and
`--tracking ignored|tracked` for one-off runs. Keep `tracking: "ignored"` for
public/local checkouts; setup will protect a custom ignored mount with a local
Git exclude. In a private work mirror that intentionally commits runtime data
directly in this repo, commit this in `zscaler-skill-runtime.json`:

```json
{
  "runtimeData": {
    "mountPath": "tenant-data",
    "tracking": "tracked"
  }
}
```

Missing required directories are errors. Empty runtime directories are warnings,
because snapshot-backed reasoning and tenant schema hints are unavailable.

Most private mirrors should commit runtime-data artifacts directly to the
configured tracked mount. The separate overlay-submission helper remains for
installations that still use a second repository:

```bash
node scripts/prepare-overlay-submission.mjs \
  --case-path _data/cases/<case-slug> \
  --approve
```

The helper validates that selected paths are under allowed `_data` roots, scans
for obvious secret material, creates a branch in a temporary overlay checkout,
commits the selected files, and prints the next `git push` command. It does not
push by default. Configure the overlay target in local
`zscaler-skill-setup.json` under `overlaySubmission`, or pass `--repo-url`.
Non-secret overlay policy (`allowedRoots`, `defaultBranch`, `branchPrefix`, and
approval requirements) may be committed under `overlaySubmission` in the
selected runtime config. Keep `repoUrl` in the ignored setup config; the helper
rejects repository URLs in committed runtime configs.
The overlay repository is treated as the runtime-data content root, so runtime
paths are copied without the mount prefix (`_data/cases/foo` or
`tenant-data/cases/foo` → `cases/foo`; `_data/knowledge/zpa/foo.md` →
`knowledge/zpa/foo.md`). The default allowed roots are `cases`, `schemas`,
`iac`, and `knowledge`. If `runtimeData.mountPath` is set, the submission helper
reads it automatically; otherwise pass `--mount-path`.

## When to add a new script

- Use the uv-script shebang
- Declare third-party deps in PEP 723 inline metadata
- If introducing a new third-party dep, add it to `pyproject.toml` `[project.optional-dependencies] scripts` for aggregated visibility
- Make it executable: `chmod +x scripts/<name>.py`
