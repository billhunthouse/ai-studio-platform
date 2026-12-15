# Automation Engine — ADDED Requirements

> 状态：JEV 任务级授权技术评审 APPROVE，可继续 apply；仅技术范围获批，不代表功能或业务验收通过。原待评审业务用例保持不变；独立合成验收契约须标注authorized_fixture并绑定批准fixture的ID、版本和hash。

## ADDED Requirements

### Requirement: Versioned reusable assets
The platform SHALL derive project-scoped page, API and business assets from frozen source evidence, retain immutable content versions and dependencies, and mark VERIFIED only from a real verification run bound to the source, asset and environment.

#### Scenario: Unchanged source reuse
- WHEN the same case is mapped against unchanged source and asset versions
- THEN the platform reuses assets and deterministic IR without a full rescan or unnecessary model call

#### Scenario: Changed locator invalidates dependents
- WHEN a referenced source element changes or is deleted
- THEN dependent assets and IR become STALE and cannot execute as VERIFIED until a new version passes real verification

### Requirement: Strict Test IR and independent Oracle
The platform SHALL preserve every required original test action and assertion in validated Test IR. Expected values SHALL come from an approved case/rule or an explicitly authorized synthetic fixture, not from implementation or observed responses.

#### Scenario: Missing expected basis
- WHEN a necessary assertion lacks an Oracle or a step cannot resolve an asset
- THEN generation returns NEEDS_REVIEW with concrete gaps and does not emit an executable placeholder or permit PASS

#### Scenario: Ambiguous locator
- WHEN an action locator resolves to multiple elements without an explicit scope
- THEN validation blocks that action rather than silently selecting the first element

### Requirement: Governed real execution
The platform SHALL reuse the existing Runtime task, approval, Worker and Docker boundary. The manifest SHALL freeze script, IR, Oracle, assets, compiler/Runner, source and environment identities. No endpoint SHALL create a successful execution without executing the approved artifact.

#### Scenario: Changed approved input
- WHEN any frozen input changes after approval
- THEN execution is refused and a new run/approval is required

#### Scenario: Worker lease loss
- WHEN execution lease expires with uncertain side effects
- THEN the run terminates without automatic business-step replay

### Requirement: Independent deterministic verdict
The platform SHALL calculate PASS, FAIL, BLOCKED or INCONCLUSIVE outside the test process from the approved Oracle and complete raw evidence. Runner self-reported pass and HTTP success alone SHALL NOT establish PASS.

#### Scenario: Valid pass
- WHEN all required assertions are observed and independently pass, evidence hashes and identities match, and the runner exit is successful
- THEN the verdict is PASS

#### Scenario: Required assertion fails
- WHEN trustworthy observation differs from the approved required expectation
- THEN the verdict is FAIL and expected/actual evidence is retained

#### Scenario: Environment unavailable
- WHEN environment or dependency availability prevents execution
- THEN the verdict is BLOCKED and no unexecuted assertion is counted as passed

#### Scenario: Missing or forged evidence
- WHEN required assertion records are missing, duplicated, unknown, tampered or inconsistent with the manifest
- THEN the verdict is INCONCLUSIVE and cannot be PASS

### Requirement: Stage evidence and Token accounting
Every phase SHALL publish actual command/exit/test/run evidence and observed model usage. Missing usage SHALL be unknown rather than zero. Deterministic stages with no model call SHALL report zero application-model tokens.

#### Scenario: Reuse cost comparison
- WHEN cold, reuse and incremental runs are compared
- THEN the same case set and actual provider token counters are used, failed calls are included, and unobservable developer-assistant usage is separately marked unavailable

### Requirement: Real order pilot
The MVP SHALL execute the real isolated order list/detail application using synthetic data, not mocked business responses, and verify UI and independent business data.

#### Scenario: End-to-end acceptance set
- WHEN the acceptance script runs the approved order scenarios
- THEN it produces normal, unauthenticated, business-state, locator-change, environment-failure and wrong-expected/missing-evidence results with screenshots, trace, logs, JUnit, assertion details and hashes

### Requirement: Source-safe fixed-version case drafts
For the existing published-requirement-version generation path, the platform SHALL consume only approved claims in the immutable version document, preserve requirement/version/claim/evidence/test-point provenance, and create review-required drafts without calling a target application. The current claim format has no explicit test-point grouping: generation SHALL therefore require one unambiguous behavior, trigger and expected claim; missing or multiple candidates SHALL return missingInputs rather than pairing by index or selecting the first. Rule/expected claims SHALL NOT also be counted as behavior.

#### Scenario: Current scanner does not invent missing semantics
- WHEN the current scanner publishes only title/interfaces/actor/businessValue/nfr claims without behavior/trigger/expected
- THEN generation reports missingInputs with zero cases; it SHALL NOT supplement semantics from source code, PRD templates or observed responses

#### Scenario: Ambiguous approved claims
- WHEN a version has multiple behavior, trigger or expected candidates without an explicit pairing relation, or the trigger contains only a precondition and no explicit action
- THEN no case is persisted and the response identifies the missing/ambiguous fields; roles are recognized exactly, not by overlapping substrings, and no arbitrary claim pair is labeled approved_version

#### Scenario: Repeated generation is non-destructive
- WHEN the same project, immutable version and source test-point are generated more than once
- THEN the existing draft/case is reused without overwriting review state or edits; identities are globally collision-resistant and project-scoped, not project-local TC maxima

#### Scenario: Retry preserves the generation contract
- WHEN a task created from requirementVersionId is retried
- THEN it uses the same version-aware dispatcher and cannot fall back to PRD/template generation; unsupported Agent generation entry points explicitly reject a supplied version ID instead of silently ignoring it

#### Scenario: Requirement-linked case visibility
- WHEN a version-backed case is listed under its source requirement or descendant scope
- THEN it is included with its immutable source references; cross-project or mismatched requirement/version input is rejected

### Requirement: Preserve existing-case source and expectations
The platform SHALL preserve ordinary case `precondition`, `expected`, source requirement/version, claim/evidence refs and source test-point identity without changing the original case. Every non-empty original expected item SHALL have explicit coverage to existing required assertions backed by approved Oracles. Declaring unrelated, optional-only, unknown or incomplete coverage SHALL NOT yield an executable script.

#### Scenario: Ordinary expected is not silently lost
- WHEN an approved case contains `expected` but the mapping covers only `assertions`
- THEN compilation returns NEEDS_REVIEW until every expected item has a non-empty required-assertion binding; multiple source fields are all checked, not treated as replacements

#### Scenario: Approved but unrelated Oracle is rejected
- WHEN expected coverage points to an approved Oracle from another case/version/hash, or the Oracle.expected canonical JSON hash differs from the original expected item
- THEN preparation returns NEEDS_REVIEW even if the assertion is required and the coverage is syntactically complete
- AND ordinary expected items require an integrity-checked registered approved_case Oracle tied to the original case identity; confirmed_rule is unsupported, and authorized_fixture remains bound to its separate frozen fixture contract

#### Scenario: Preconditions and provenance survive preparation
- WHEN a case uses singular `precondition` and source requirement/version/claim/evidence/test-point fields
- THEN IR preconditions retain the original condition, and the frozen case snapshot and preparation preview retain the source fields and original case hash

### Requirement: Read-only preparation preview and deterministic script access
The platform SHALL expose a project-scoped preparation preview using the same mapper/compiler gate as persisted preparation. Preview SHALL perform no model calls, business-data writes, execution, approval or Oracle creation. Only the existing request audit log MAY be appended; all case/version/Oracle/asset/PREPARED/Task/Run/model-usage records SHALL remain unchanged (JEV clarification APPROVE, 2026-12-12). A ready preview SHALL include IR, script and hashes; NEEDS_REVIEW SHALL include concrete gaps and no executable script. Existing frozen scripts SHALL be downloadable only after current case, asset and Oracle identity checks.

#### Scenario: Unreviewed ordinary case
- WHEN an unreviewed case is previewed or prepared
- THEN it remains unreviewed, no prepared record or script is created, and the response identifies the approval gap

#### Scenario: Preview and prepare consistency
- WHEN identical approved case/package/Oracle/parameter/intent inputs are previewed and prepared
- THEN IR/script hashes are identical, source inputs remain unchanged, and no execution is submitted

#### Scenario: Existing case user path
- WHEN a project user selects an existing case, frozen source asset package and approved Oracle bindings on the script page
- THEN the page displays provenance, missing inputs and preview, permits project editors to freeze valid preparation, and permits authorized project readers to inspect/download a valid frozen script; lifecycle READY is never shown as PASS

### Requirement: Observable single-case UI execution
On the existing case-list UI execution entry, starting a permitted run SHALL immediately display a process view in the dialog. The view SHALL show backend lifecycle, current step, completed step outcomes/durations, latest signed screenshot, chronological step logs and final result. Only actual executor callbacks SHALL advance steps; elapsed time SHALL NOT fabricate progress. The existing executor verdict SHALL be labeled as such, not an independent governed-runtime verdict.

#### Scenario: Starting and receiving real progress
- WHEN the user clicks Start on an executable UI case
- THEN the dialog switches to starting without waiting for final completion, displays queued/running states and real pending/running/passed/failed/blocked/unexecuted steps as reported by the backend, and exposes video only after finalization

#### Scenario: Failure and blocking remain visible
- WHEN admission is rejected, browser launch fails, a step fails or execution is interrupted
- THEN an inline error/current failing step is retained and no unexecuted step is shown passed; terminal result is never inferred from percentage or HTTP success

#### Scenario: Idempotency and close/reopen
- WHEN Start is clicked twice, a response is lost, or the dialog is closed and reopened
- THEN no automatic replay occurs; repeated submission uses the same idempotency key, an existing active run for the case is reused, and read-only status queries recover that exact key/run without new execution; an unrelated previous terminal run is not mistaken for the current attempt

#### Scenario: Scoped status and existing governance
- WHEN a user starts or reads a single-case run
- THEN start requires project-editor permission and existing write-flow confirmation/compilation gates, status and signed media remain project-scoped, and governed asset cases cannot bypass the trusted Runtime path

#### Scenario: Poll failure or backend restart
- WHEN observation cannot reach the backend or the owning background task is interrupted
- THEN the dialog marks the last snapshot stale or interrupted, allows observation retry without resubmission, and does not auto-repeat browser actions
