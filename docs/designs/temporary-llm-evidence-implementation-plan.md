<!-- /autoplan restore point: "C:\\Users\\johnk\\OneDrive\\Desktop\\projects\\Arelle\\.gstack\\tmp\\autoplan\\matt-autoplan-restore-20261124-01.md" -->
# Temporary LLM Evidence Context: Implementation Plan

Status: DRAFT FOR AUTOPLAN  
Source: `docs/designs/temporary-llm-evidence-context.md` (approved 2026-11-24)  
Implementation repository: Arelle, branch `matt`  
Scope: backend only; this plan implements the request-scoped context compiler and validated recommendation boundary described by the approved design.

## Implementation plan

### Outcome and invariants

After Direct Mapping, a caller supplies candidate selectors for unresolved target metrics. The service reads selected active filing evidence once, builds temporary company-and-concept groups, and emits one deterministic evidence packet per unresolved target. The model may recommend a supplied group with packet-local evidence IDs or abstain. The LLM context and recommendation stages do not change values or stored Direct Mapping results; a prerequisite selected-kind Direct Mapping evaluation retains its existing publication behavior. There is no new database table, persisted concept-series entity, context cache, UI, candidate-discovery engine, or approval/reuse workflow in this feature.

The approved design is the behavioral contract, including the owner decisions: different names stay separate; the five exact concept properties split variants; latest labels only; unioned dimensions with `(1/0)` for intermittent use; one aggregated formula per calculation base set with `(<weight>/0)` for intermittent components; and no inference that missing means financial zero. This plan does not relax the approved contract. Its review appendix records two cap fixes that were applied but not independently re-reviewed and two minor findings; those receive explicit tests before implementation is considered done.

### Existing code to reuse

| Responsibility | Existing seam |
| --- | --- |
| Active annual/quarterly window and exact report bindings | `EvidenceStore.list_mapping_inputs` in `storage/evidence_store.py` |
| Published evaluation pointer and metric rows | `get_published_metric_evaluation`, `list_metric_results` |
| Immutable detached filing evidence | `load_snapshot`, `FilingEvidenceBundle`, and records in `evidence_models.py` |
| Direct Mapping policy and per-kind evaluation kernel | `mapping_rules.py`, `DirectMappingService._evaluate_kind` |
| Canonical JSON | `storage/fingerprints.py::canonical_json` |
| Target definitions and active-window hash | `mapping_models.py` |

Use the standard library for URI parsing, `Decimal`, hashing, and JSON. Do not add a dependency for those operations.

### Work sequence

1. Add a strict public `DirectMappingService.evaluate_report_kind(ticker, report_kind)` method. It checks exactly five annual or twelve quarterly active snapshots for the selected kind and reuses the existing `_evaluate_kind` kernel. Keep `evaluate_company` prevalidation, short-window behavior, and publication order unchanged. Test annual-only/quarterly-only success, short selected windows, and short unselected windows.
2. Add a bounded read adapter that takes a current `MetricEvaluationRef` per selected report kind. Verify company, kind, target and rule versions, publication pointer, `stale=False`, `active_window_hash`, exact ordered `MappingSnapshotInput` bindings, and every metric row's snapshot/report-evaluation link. Build the missing set by kind; combine missing lineage once per company target. Reject stale, cross-company, duplicate, absent, or mismatched rows before an LLM call. Preserve reported zero and mixed reported/missing rows.
3. Implement pure temporary grouping from the loaded bundles. Scope identities using the approved standard-family registry, proven filing-owned extension schemas, or exact namespace fallback. Key groups by company, scope, local name, and exact expanded property tuple. Keep exact source keys as provenance. Expand caller-supplied selectors to every property variant, with deterministic not-found behavior. Never fuzzy-discover candidates in this compiler.
4. Select one latest eligible standard, total, and documentation label per group from the approved observation-denominator snapshots. Use stored document provenance and the frozen English/tie-break rules. Exclude extractor fallbacks; include no label history or change signal.
5. Build each group's simple dimensional union. Normalize supported axis/member namespace versions while retaining exact source names. Union contexts within a snapshot; use each eligible snapshot once in the denominator. Emit `(1/0)` only for a token observed in some but not all eligible snapshots. An unresolved member or unavailable context fails closed as coverage unavailable.
6. Build calculation unions separately for the 2003 and 2023 summation-item arcroles and the complete base-set identity: arcrole, role, expanded link QName, expanded arc QName, direction, and total group. Resolve structured total/component identities. Parse bounded Decimal order and weight strings exactly, collapse equivalent lexemes, choose deterministic display order, and render the approved formula grammar. Missing/failed arcrole coverage, missing base-set identity, invalid numerics, or weight conflicts fail closed with transient diagnostics. An extracted-empty arcrole contributes observed absence, never a financial zero.
7. Freeze the canonical packet schema and strict output JSON Schema. Use existing `canonical_json` and the approved complete array orders, group/evidence ID hash preimages, exact system message, user envelope, and provider policy hash inputs. Enforce 65,536 UTF-8 packet bytes and full provider-serialized token budget using the configured output reserve. Treat filing strings as untrusted data. Validate that a recommendation selects a top-level group and cites only its own evidence IDs; abstention and invalid/provider-failed responses leave the target unresolved.
8. Wire one orchestration entry point over the read adapter, compiler, and injected provider adapter. Load selected snapshots once per company request and reuse only in memory across targets. Return validated recommendations or per-target diagnostics to the caller without DB writes or publication. Keep provider choice/configuration explicit; do not require a live API key for deterministic tests.
9. Document the request, output, failure, and provider-policy contracts next to the code. Run focused tests, then the repository's pytest, Ruff check/format check, and mypy. Inspect the final diff for accidental schema or persistence changes. No live SEC or paid LLM request is required for the deterministic acceptance suite.

### Verification matrix

| Path | Acceptance evidence |
| --- | --- |
| Direct Mapping boundary | Selected-kind cardinality; unchanged `evaluate_company`; current pointer and active-window bindings; mixed reported/missing lineage; reported numeric zero |
| Concept identity | Different names separate; exact property split; standard namespace-version grouping; proven extension and ambiguous external namespace separation; exact source provenance |
| Latest labels | One latest label per role; observed snapshot only; retained filing source preferred; external standard source allowed; generated fallback excluded; stable ties |
| Dimensions | Duplicate facts and contexts count once per snapshot; namespace-version churn stable; true intermittence renders `(1/0)`; unresolved member fails coverage |
| Calculations | 2003-only and 2023-only arcs; base-set/role separation; intermittent positive/negative/non-unit weights; numeric-equivalent lexemes; multiple order values; invalid/excessive Decimal; conflicting values; absent/failed/empty network coverage; exact display grammar |
| Packet and output | Sealed canonical UTF-8 bytes/IDs; oversized byte and token boundaries; prompt-injection strings confined to data; unknown group/evidence rejected; abstention/provider failure unchanged target |

Use a hand-built fixture from one real company's stored evidence before a live model trial, including a true intermittent dimension or component. Check that a reviewer can identify the candidate and that `(1/0)` is understood as intermittent evidence. This manual fixture is a validation task, not an invitation to invent a concept or metric value.

### Scope boundary and delivery

Candidate discovery is a separate upstream dependency: the compiler's API requires selectors. Human review and accepted company mappings are separate downstream dependencies. The first delivery is an importable backend service with deterministic fixtures and a documented provider adapter, not a user-visible end-to-end review flow. Do not describe accepted mappings as reusable until the later approval subsystem exists.

### Known review issues to settle in engineering review

The approved design's final two blocking findings were edited at the office-hours convergence cap, with deterministic presence checks but no later independent reviewer pass: explicit `total-token = participant-token`, and the 2023 calculation arcrole alongside the 2003 one. Two minor findings were recorded. This plan resolves zero-versus-nonzero calculation weights as `calculation_weight_conflict` for the affected target; engineering must test that behavior. The remaining compatibility concern is that the new selected-kind method must preserve the current `evaluate_company` prevalidation, partial-window behavior, and publication order.


<!-- autoplan-accepted:ceo -->
- Preserve every owner-approved invariant and the implementation plan's explicit tests. No new CEO expansion accepted; candidate discovery, durable review, and UI remain outside this increment.
- Require at least one packet-local evidence citation for a recommendation and return `no_candidate_evidence` without an LLM call for an unresolved target with no supplied selector.
- Fail the whole request on invalid Direct Mapping evaluation/row lineage; isolate candidate, context, calculation, provider, and output failures to the affected target.
- Treat unequal Decimal weights, including zero versus nonzero, as a calculation conflict that blocks the affected target.
- Verify a real intermittent filing-evidence fixture exists before claiming that acceptance gate; report missing qualifying data rather than inventing an example.
- Replace the historical appendix sentence that calls the zero/nonzero behavior undecided; the CEO obligation now settles it. Preserve the separate `evaluate_company` compatibility concern.
- State that the first caller supplies exact selectors manually from stored raw concepts and is a backend trial, then verify the request-to-packet handoff with a real company example. Do not claim candidate discovery or an operator interface exists.
- Recheck the active evaluation pointer and window hash before returning a model recommendation. If ingestion changed them during the provider call, return a stale-context diagnostic for that target and never present the recommendation as current.
- Give the provider adapter a finite configurable timeout and a distinct timeout diagnostic; validate this with a deterministic simulated timeout. Do not silently retry a paid model call.
- Measure how many stored companies currently satisfy the strict selected-kind window before interpreting pilot coverage. Report the count and denominator, or state that the evidence store lacks data for the measurement.
<!-- /autoplan-accepted:ceo -->

<!-- autoplan-accepted:dx -->
- Name the public selected-kind argument `report_kind` consistently with existing types and the approved design; update all examples and compatibility tests.
- Add a README-linked, copyable Python guide from a populated current-schema evidence store to a deterministic packet and validated result, including how to obtain an exact manual selector, an injected mock provider, expected output, and abstention. Measure a fresh developer's time from this documented start; target under five minutes, report observed time rather than assuming it.
- Define an agent-ready typed failure contract: whole-request exceptions versus discriminated per-target diagnostics, stable codes, safe actual/expected context, a safe fix or human action, retry and side-effect guidance, compact unexpected-failure trace, redaction, and a failure channel that cannot be mistaken for a recommendation.
- Give short-window, lineage, no/unmatched selector, coverage, calculation, packet-limit, timeout, transport, refusal, malformed-response, invalid-ID, and stale-context paths their distinct applicable error fields. Never automatically retry a potentially charged provider call.
- Document the provider adapter protocol, mock implementation, packet/schema version compatibility, and explicit unsupported-version handling without adding a new public CLI or provider dependency.
<!-- /autoplan-accepted:dx -->

<!-- autoplan-accepted:eng -->
- Clarify that the LLM context and recommendation stages never mutate stored Direct Mapping results; the prerequisite selected-kind Direct Mapping method may publish or reuse an evaluation under its existing contract.
- Recheck the current published evaluation, active-window hash, and exact snapshot/report-evaluation bindings after packet assembly and before the provider call. Retain the post-provider check. Test ingestion changes at both boundaries.
- Compile equivalent evidence in shuffled snapshot, row, label-tie, dimension, and calculation-component orders and assert identical group IDs, evidence IDs, and sealed packet bytes.
- Return `context_budget_unavailable` for the affected target without a provider call if the configured model policy cannot count all serialized request tokens.
- Measure full snapshot loading and packet compilation on the largest available real selected window, recording machine, evidence size, peak RSS, and elapsed time. Treat 1 GiB RSS or 30 seconds load plus compile as provisional trial stop gates. If exceeded, review a selective read-only projection as a separate amendment to the approved `load_snapshot` path. If no qualifying evidence exists, mark this gate unverified.
<!-- /autoplan-accepted:eng -->
## Review record

Autoplan CEO scope: SELECTIVE EXPANSION. The approved design fixes the temporary-context boundary; candidate discovery and durable human review remain separate. No new expansion is accepted. An operator entry point is rejected for this increment; manually supplied selectors define the first backend trial. UI scope is absent; developer experience scope is present. The base branch is `origin/master`.

<!-- autoplan-accepted:ceo -->
- Preserve every owner-approved invariant and the implementation plan's explicit tests. No new CEO expansion accepted; candidate discovery, durable review, and UI remain outside this increment.
- Require at least one packet-local evidence citation for a recommendation and return `no_candidate_evidence` without an LLM call for an unresolved target with no supplied selector.
- Fail the whole request on invalid Direct Mapping evaluation/row lineage; isolate candidate, context, calculation, provider, and output failures to the affected target.
- Treat unequal Decimal weights, including zero versus nonzero, as a calculation conflict that blocks the affected target.
- Verify a real intermittent filing-evidence fixture exists before claiming that acceptance gate; report missing qualifying data rather than inventing an example.
- Replace the historical appendix sentence that calls the zero/nonzero behavior undecided; the CEO obligation now settles it. Preserve the separate `evaluate_company` compatibility concern.
- State that the first caller supplies exact selectors manually from stored raw concepts and is a backend trial, then verify the request-to-packet handoff with a real company example. Do not claim candidate discovery or an operator interface exists.
- Recheck the active evaluation pointer and window hash before returning a model recommendation. If ingestion changed them during the provider call, return a stale-context diagnostic for that target and never present the recommendation as current.
- Give the provider adapter a finite configurable timeout and a distinct timeout diagnostic; validate this with a deterministic simulated timeout. Do not silently retry a paid model call.
- Measure how many stored companies currently satisfy the strict selected-kind window before interpreting pilot coverage. Report the count and denominator, or state that the evidence store lacks data for the measurement.
<!-- /autoplan-accepted:ceo -->

<!-- autoplan-baseline-edits:ceo {"sourceSha256":"625467e4d6dc9a21cf75bbacc81671603c9aed2c512a084551ee628d3896dced","replacements":[{"oldText":"Two minor findings remain: zero-versus-nonzero calculation weight conflict behavior, and a warning that `evaluate_company` delegation must preserve its current behavior. The engineering review should decide and test the two minor cases without changing the owner's selected product behavior.","newText":"Two minor findings were recorded. This plan resolves zero-versus-nonzero calculation weights as `calculation_weight_conflict` for the affected target; engineering must test that behavior. The remaining compatibility concern is that the new selected-kind method must preserve the current `evaluate_company` prevalidation, partial-window behavior, and publication order."}]} -->

The initial CEO scope summary is at `.gstack/tmp/autoplan/ceo-scope-20261124.md`. The prior office-hours review reached convergence after two rounds; two cap edits were verified by presence only and two minor points remain for engineering review.

Native CEO review: completed on snapshot `53c150bfabe214038ad3cef7c878ca7da54d79fce95f85d0223780ec5c6ea8ef` with three concerns for reconciliation.

### CEO review: scope and decisions

Mode: SELECTIVE EXPANSION. This is an implementation-ready plan for the approved temporary compiler, not a new product scope. The owner explicitly deferred discovery and durable review; the first caller will supply selectors manually from stored raw concepts for a backend trial. The possible operator UI/CLI entry point is rejected for this increment because it would change that boundary. The first delivery must be described as a trial, not an end-to-end mapping workflow.

| ID | Finding or proposal | Disposition | Basis and verification |
| --- | --- | --- | --- |
| CEO-01 | Unidentified selector source | Accepted clarification | Manual exact selectors from stored concepts; show a real request-to-packet handoff. No hidden discovery. |
| CEO-02 | Quality across companies unknown | Deferred validation | A later adjudicated multi-company pilot should count available candidates, correct/false recommendations, abstentions, and reviewer effort against Direct Mapping alone. One real fixture remains this increment's readability gate; no quality or impact claim follows from it. |
| CEO-03 | Strict-window reach unknown | Accepted measurement | Count eligible stored companies for each kind and give the denominator before generalizing the trial. The approved 5/12 rule does not change. |
| CEO-04 | Evidence may go stale during an LLM call | Accepted safety fix | Recheck active evaluation/window before returning a recommendation; stale output becomes a target diagnostic. |
| CEO-05 | Unbounded provider wait | Accepted safety fix | A finite configured timeout yields a distinct diagnostic, with a simulated-timeout test and no automatic paid retry. |
| CEO-06 | Operator entry point | Rejected expansion | No UI/CLI was approved; the manual backend trial is the explicit first handoff. |

Native CEO voice found CEO-01/02/03 (high, high, medium). The host review added CEO-04/05 as safety checks. Claude Code outside voice was unavailable because its CLI was absent; the six cross-voice consensus dimensions are N/A. There is no claim of two-model agreement. The accepted fixes preserve the owner-approved concept grouping, latest-label, dimension, and calculation presentation rules.

### CEO Section 1 — Architecture

The dependency direction is `DirectMappingService / EvidenceStore -> read adapter -> pure temporary compiler -> provider adapter -> validated result`. The only persistent operation added by this increment is the selected-kind Direct Mapping evaluation, which reuses the current publication kernel. The context compiler and provider result do not write to the evidence store. A caller must supply an exact company, report kind, target, and raw-concept selectors; absence of selectors follows the explicit `no_candidate_evidence` path.

```text
happy: exact selector + current missing row -> 5/12 snapshots -> group -> packet -> model -> checked recommendation/abstention
nil:   missing selector -> no_candidate_evidence -> no model call
empty: selector present, no matching group -> candidate_not_found -> no model call
error: invalid Direct Mapping lineage -> whole request fails; evidence/provider failure -> affected target diagnostic
```

No durable concept-series state machine is introduced. The transient target result has states `unresolved -> packet-ready -> recommended | abstained | diagnostic`; it cannot become an accepted mapping in this feature. The main coupling is to published Direct Mapping lineage and the stored Arelle bundle schema. Reusing exact bindings is justified because loose company/year matching would admit stale or cross-company evidence. At 10x targets, packet compilation and provider calls dominate; at 100x, provider rate/cost and memory pressure become rollout constraints. The selected-kind wrapper and provider adapter are the two single points of failure. A broken rollout is reversed by removing the new caller invocation; the existing Direct Mapping path remains available.

### CEO Section 2 — Error and rescue

| Codepath | Failure | Rescue and visible result |
| --- | --- | --- |
| Selected-kind Direct Mapping | Short window, invalid snapshot/report binding | Raise `MappingInputError` before publishing a new result. |
| Read adapter | Stale/mismatched pointer, company, kind, row, or hash | Fail the whole request with explicit lineage error; no model call. |
| Selector/group compiler | No selector or no matching group | `no_candidate_evidence` or `candidate_not_found` for target; no model call. |
| Label/dimension/calculation compiler | Missing coverage, unresolved dimension, invalid Decimal, conflicting weight | Target diagnostic with relevant evidence locator; no fabricated token or numeric zero. |
| Packet serializer | Byte or token budget exceeded | Target diagnostic with actual limit and measured size; no truncated evidence. |
| Provider adapter | Timeout, transport error, refusal, empty/malformed JSON | Distinct target diagnostic; preserve unresolved metric. No implicit paid retry. |
| Output validator | Unknown group/evidence ID or unsupported code | Reject response for target and keep unresolved. |
| Final currentness check | Active evaluation or window changed during provider call | Stale-context target diagnostic; suppress recommendation. |

No catch-all should convert bad lineage or a provider error into abstention. The diagnostic is returned to the caller, which is the only user-visible surface in this backend increment. Raw filing labels and prompt text should not be logged by default.

### CEO Section 3 — Security

The new attack surface is filing-authored text inside a model prompt and caller supplied identifiers; there is no new HTTP endpoint or user role. The packet places filing text only in data fields and uses an exact system instruction and strict response schema. The compiler must validate selector types, lengths, namespace URI syntax, and target keys before lookup, and scope every read to the requested company. Unknown source strings are never executed as code or used to form SQL. Provider credentials belong in the caller's provider configuration, outside packets and diagnostics. The threat most likely to affect correctness is prompt injection in labels/documentation; its impact is an unsupported recommendation, mitigated by response ID validation and a hostile-string fixture. The design does not claim that schema validation alone proves semantic correctness.

### CEO Section 4 — Data flow and edge cases

```text
caller -> validate request -> verify current missing lineage -> load exact snapshots
       -> group supplied candidates -> sealed packet -> provider -> validate output
       -> recheck currentness -> target result (no recommendation DB write)
          wrong company/hash: whole request error
          empty selector/match: target diagnostic, no provider
          partial evidence/invalid weight: target diagnostic, no provider
          timeout/refusal/bad ID: target diagnostic, metric unresolved
          concurrent ingestion: stale-context diagnostic after recheck
```

The concurrency invariant is that a recommendation returned as current refers to the active evaluation/window. A competing ingestion may publish a new snapshot while the provider is running; testing both `ingest before provider return` and `provider return before ingest` distinguishes current from stale output. There is no persistent recommendation state or async job in this increment. A repeated identical call may invoke the provider again; that cost is visible to the caller, and no cache is introduced under the approved temporary-context rule.

### CEO Section 5 — Code quality

The plan reuses `DirectMappingService._evaluate_kind`, `EvidenceStore` reads, and `canonical_json` rather than duplicating their policies. Keep the read adapter, pure compiler, and provider boundary separately testable; avoid a large orchestration method that mixes SQL, taxonomy normalization, formula rendering, and API calls. The real compatibility risk is making `evaluate_company` delegate to a selected-kind method in a way that changes its strict two-window prevalidation or relaxed partial-window behavior. The existing service should keep its current public behavior, with a focused regression for both report kinds.

### CEO Section 6 — Tests

The verification matrix covers the deterministic compiler, Direct Mapping lineage, prompt injection, exact packet bytes, abstention, and provider failures. Add a controlled concurrent-ingestion check for CEO-04 and simulated provider timeout for CEO-05. A Friday-night shipping test is a real stored-evidence packet with a true intermittent token, reviewed alongside the deterministic fixture suite; it proves readability, not recommendation precision. A hostile QA test supplies cross-company/stale lineage and a fabricated evidence ID. A chaos test fails the provider after packet construction and confirms the target stays unresolved. Unit tests dominate; a few SQLite integration tests verify lineage and currentness; no paid live model call is required for these acceptance checks.

### CEO Section 7 — Performance

The read adapter is bounded by the selected active window (5 annual or 12 quarterly snapshots), and each company request should load those bundles once for all targets. Per-target packets are capped at 65,536 UTF-8 bytes and at the provider's full serialized token budget. This bounds provider payload, but bundle loading and formula traversal may still be the slow path; measure their peak memory and elapsed time on the real fixture. Three likely p99 contributors are snapshot reconstruction, calculation grouping, and provider latency. No new DB index or cache is justified until measurements show a problem; adding a cross-request cache would violate the temporary-context choice.

### CEO Section 8 — Observability

The backend caller needs result diagnostics by target: no candidate, coverage unavailable, calculation conflict, packet too large, provider timeout/failure, invalid response, and stale context. Count packet construction attempts, model calls, recommendations, abstentions, and each diagnostic without logging full filing strings or credentials. Include company, target, report kind, evaluation/window fingerprints, and packet hash in a returned trace record so a later review can reproduce the exact read context while it is still stored. There is no day-one dashboard or alerting surface in this standalone backend delivery; the future operator workflow will decide how to present those counters.

### CEO Section 9 — Deployment

No migration, new table, or cache invalidation is required. Ship the selected-kind method and deterministic compiler before any real provider caller is enabled; verify the fixture suite and CLI/module import in the target environment. Rollback is to stop invoking the new service and leave existing Direct Mapping unchanged. The first live model trial requires an explicit provider configuration, finite timeout, and manually supplied selectors. A post-deploy check should confirm current lineage, packet creation, abstention, and a simulated provider failure without writing a recommendation.

### CEO Section 10 — Trajectory

Reversibility is 4/5 because the compiler is request scoped and no data migration is involved. The debt is a manual selector handoff and no measured recommendation quality; both are made explicit rather than hidden behind a polished packet format. Candidate discovery can later supply the same selector contract, and review/reuse can consume validated recommendations with provenance. The 12-month goal is a company mapping workflow with candidate discovery, human acceptance, period reuse, and drift checks; this increment only establishes its evidence and recommendation boundary. Section 11 is SKIPPED (no UI scope).

### CEO reality checks

| Premise | Claim | Receipt | Verdict |
| --- | --- | --- | --- |
| Direct Mapping currently needs both windows in strict company evaluation | `evaluate_company` prevalidates annual and quarterly counts before evaluating either | `src/sec_inline_financials/mapping_service.py:32-63` | Verified |
| Strict selected-kind wrapper is needed | Approved design names that seam and the unselected-kind behavior | `docs/designs/temporary-llm-evidence-context.md:39` | Verified requirement |
| Caller supplied candidates are required | Approved design explicitly excludes discovery | `docs/designs/temporary-llm-evidence-context.md:45-48` | Verified requirement; actual caller missing |
| Existing evidence can support the packet | Bundle has stored concept, label, dimension, and calculation records | `src/sec_inline_financials/evidence_models.py:60-88`, `src/sec_inline_financials/evidence_models.py:216-287` | Verified schema, live fixture still to prove |
| Recommendation quality improves mapping | No adjudicated pilot yet | `docs/designs/temporary-llm-evidence-context.md:762` | Unverified; make no impact claim |

REALITY: premise-table finding The main missing empirical premise is recommendation quality; it is deferred to an adjudicated pilot. docs/designs/temporary-llm-evidence-context.md:762
REALITY: already-done pass Fetched origin/master; no matching recent base-branch commits in named files or mapping/evidence subject search since the request. 5e12eb0
REALITY: surface-check pass Existing `evaluate_company` and `_evaluate_kind` names and arguments were checked against source; proposed method is new and explicitly unimplemented. src/sec_inline_financials/mapping_service.py:32-85
REALITY: binding-decisions pass The approved design's explicit selector and selected-kind decisions outrank any generic workflow default. docs/designs/temporary-llm-evidence-context.md:39-48
REALITY: numbers finding The strict 5/12 windows and 65,536-byte packet cap are specified in the approved design; eligible-company count and provider latency remain to be measured. docs/designs/temporary-llm-evidence-context.md:39
REALITY: deferred-asks pass Candidate discovery and approval/reuse are expressly separate, and the multi-company impact pilot is not this increment's acceptance test. docs/designs/temporary-llm-evidence-context.md:37-48
REALITY: pr-count pass No split is proposed; the default is one PR for the implementation wave. 5e12eb0
PLAN_REALITY: phase=ceo rows=7/7 missing=none verdict=complete

### NOT in scope

- Deferred by owner: candidate discovery and accepted company mapping reuse. The future discovery layer will supply the exact selector contract, and the future review layer will consume validated recommendations.
- Deferred validation: a multi-company adjudicated model-quality pilot. It requires reviewed labels and coverage data, so this increment must not claim improved precision or reviewer productivity.
- Rejected for this increment: an operator UI/CLI and a persistent company-concept series. The approved deliverable is a request-scoped backend compiler.

### What already exists

- `DirectMappingService._evaluate_kind` supplies the per-kind evaluation and publication kernel; the new public strict wrapper should call it without changing `evaluate_company`.
- `EvidenceStore.list_mapping_inputs` retrieves exact active filing/report bindings; the adapter must compare them with the published metric evaluation and rows.
- `FilingEvidenceBundle` and related records carry the Arelle evidence needed for grouping and formulas.
- `canonical_json` already defines canonical serialization; use it for sealed packet and ID preimages.

### Dream state delta and temporal sequence

The increment ends at a verified recommendation/abstention boundary. The 12-month ideal adds candidate discovery, human review, acceptance, period reuse, and drift detection. Hour 1 needs the selector caller, currentness contract, and exact lineage proof. Hours 2–3 need grouping, labels, dimensions, formula semantics, and deterministic IDs. Hours 4–5 need provider timeout, response validation, and stale-window handling. Later work needs real stored-evidence readability, eligibility measurement, and a separate adjudicated quality pilot. These are work-order estimates, not measured implementation durations.

### Failure modes registry

| Codepath | Failure mode | Rescued? | Test? | Caller sees? | Logged? |
| --- | --- | --- | --- | --- | --- |
| Direct Mapping wrapper | Short selected window | Yes, explicit error | Planned | Whole-request error | Existing service path |
| Read adapter | Stale/cross-company or mismatched row | Yes, fail request | Planned | Lineage error | Diagnostic only |
| Candidate compiler | No selector or match | Yes, no model call | Planned | Target diagnostic | Counter only |
| Dimension compiler | Unresolved member or missing coverage | Yes, fail closed | Planned | Target diagnostic | Counter only |
| Calculation compiler | Invalid or conflicting weight | Yes, fail closed | Planned | Target diagnostic | Counter only |
| Packet builder | Byte/token budget exceeded | Yes, fail closed | Planned | Target diagnostic | Counter only |
| Provider adapter | Timeout/refusal/malformed output | Yes, no recommendation | Planned | Distinct target diagnostic | Counter only |
| Output validator | Invented group/evidence ID | Yes, reject output | Planned | Invalid-output diagnostic | Counter only |
| Currentness recheck | Ingestion changed active window | Yes, suppress result | Planned | Stale-context diagnostic | Counter only |

These are planned rescues, not implemented behavior. No row is marked silently successful or untested by design. The original Direct Mapping evaluation retains its existing storage errors and logging; the new service must document its own diagnostic fields.

### Diagram audit and rollout

The architecture and data-flow diagrams above describe planned paths, not implemented behavior. Existing diagrams in the approved design were reviewed for the manual-selector and no-persistence boundary; none needs modification for this implementation plan. The deployment sequence is `add strict wrapper -> add pure compiler and tests -> add provider adapter -> enable a manual caller trial`. The rollback flow is `disable new caller -> retain existing Direct Mapping -> investigate packet/diagnostic using evaluation and window hashes`; no schema rollback exists.

### CEO implementation tasks

- [ ] **T1 (P1, human: ~3h / Codex: ~30min)** — Request boundary: document and test manual exact-selector handoff with a real stored company; verify no-selector and no-match paths make no model call. Files: new service and focused tests, exact paths to be set during implementation.
- [ ] **T2 (P1, human: ~3h / Codex: ~30min)** — Currentness: recheck evaluation pointer and active-window hash after provider response; controlled ingestion race must suppress a stale recommendation. Files: new service and storage adapter tests.
- [ ] **T3 (P1, human: ~2h / Codex: ~20min)** — Provider failure: finite configured timeout and distinct diagnostic, tested with an injected timeout, without automatic retry. Files: provider adapter and tests.
- [ ] **T4 (P2, human: ~2h / Codex: ~40min)** — Eligibility: count stored companies meeting each strict window and report numerator/denominator, or missing local data. Files: review artifact or implementation notes.

### CEO completion summary

| Field | Result |
| --- | --- |
| Mode | SELECTIVE EXPANSION; no new feature scope accepted |
| System audit | Current selected-kind seam verified; no installed candidate-selector caller found |
| Section 1 Architecture | 1 handoff issue; currentness fix accepted |
| Section 2 Errors | 9 paths mapped; 0 critical gaps after accepted obligations |
| Section 3 Security | Prompt injection and input-scope risks covered by planned validation |
| Section 4 Data/UX | Concurrent ingestion edge accepted for regression proof |
| Section 5 Quality | Preserve current `evaluate_company` behavior |
| Section 6 Tests | Added race and timeout proof; live model precision remains unknown |
| Section 7 Performance | 3 likely slow paths identified; empirical latency pending |
| Section 8 Observability | Returned diagnostics and counters are the first surface |
| Section 9 Deployment | No migration; manual caller trial and stop-invoking rollback |
| Section 10 Future | Reversibility 4/5; selector handoff and quality pilot are debt |
| Section 11 Design | SKIPPED (no UI scope) |
| Outside voice | Claude Code unavailable; native CEO review completed |
| Scope proposals | 1 operator entry point rejected; 1 quality pilot deferred |
| Unresolved decisions | 0 after preserving approved scope |
| Approval readiness | PASS: CEO-01 through CEO-06 reconciled with approved design or accepted safety obligations |

### DX review: developer handoff

The primary persona is a Python developer maintaining or integrating this local evidence service. The first useful result is a deterministic packet and validated result from an already populated, current-schema evidence store. Full SEC ingestion is a separate prerequisite and cannot be folded into a five-minute claim. A fresh developer should be able to follow a README-linked example from that documented start to a packet in under five minutes; no observed time is claimed before implementation. The lowest-effort delivery vehicle is a complete importable-service example with an injected mock provider, not a new CLI or UI.

The current README documents `uv sync --link-mode copy` and `sec-inline-financials-map`, and `pyproject.toml` registers that CLI. The new service does not yet exist, so the example and timing remain planned. Arelle's official CLI documentation offers a terse `--help` discovery path, but its file-processing endpoint is different from this stored-evidence recommendation flow; this is a DX-choice comparison, not a time benchmark. Current README links to `docs/evidence_storage_runbook.md`, `docs/designs/project_proposal.txt`, and `docs/designs/ingestAndUpdate.txt` do not resolve in this checkout. Those are pre-existing documentation issues, with the runbook also deleted in the dirty worktree; this review does not overwrite that user work.

| Stage | Developer action | Friction and disposition |
| --- | --- | --- |
| Discover | Read README metric workflow | LLM layer marked planned; link a short guide when implemented. |
| Install | Run documented `uv sync --link-mode copy` | Existing path; no new dependency proposed. |
| Hello World | Use populated store, exact selector, mock provider | No complete example yet; add one and measure from documented start. |
| Real usage | Supply current evaluation and manual selectors | Explain exact selector provenance and request/result types. |
| Debug | Read whole-request error or target diagnostic | Add stable code, safe fix, recovery, side-effect, and trace contract. |
| Upgrade | Move to later packet/schema version | State explicit compatibility and unsupported-version handling. |

First-person developer perspective: I can install the project and run Direct Mapping from the README, but I cannot yet see how to take one missing target to a packet. I need to know which stored concept supplies the exact selector, whether a provider key is required, and what a failed call returns. I expect an offline example I can copy, then I will use my own stored company. If I see `context_coverage_unavailable`, I need a source locator and a safe next step; if a provider times out, I need to know whether retrying can incur another charge. The proposed guide and typed diagnostics are what make this backend trial approachable without inventing an operator interface.

| DX pass | Initial / planned score | Finding and disposition |
| --- | --- | --- |
| 1 Getting started | 3 / 7 | No complete first packet example; add guide, measure actual time later. |
| 2 API/CLI/SDK | 5 / 8 | Use `report_kind` consistently; document exact selector and adapter protocol. |
| 3 Error messages | 4 / 7 | CAP6 fix/recovery gaps; add typed agent-ready contract. No CAP4 leak or false-success evidence. |
| 4 Documentation | 4 / 8 | README-linked copyable backend example and expected packet/result. |
| 5 Upgrade | 5 / 7 | Document version compatibility and unsupported-version response. |
| 6 Dev environment | 7 / 8 | Existing uv/tests and mock provider allow offline development. |
| 7 Community | 5 / 5 | Local single-user tool; no new community surface in this increment. |
| 8 DX measurement | 3 / 6 | Fresh-developer TTHW measurement pending implementation; no invented baseline. |

DX overall is a plan assessment of 5/10 initially and 7/10 after the accepted requirements, not a measured user outcome. TTHW is unmeasured today; target is under five minutes from a documented populated-store start, with full ingestion time reported separately. Outside Claude Code review is unavailable; the six dual-voice consensus cells are N/A.

**Error-path matrix (agent-ready-v1):** Whole-request failures use typed exceptions and a non-success channel; per-target failures use discriminated diagnostics that cannot be read as recommendations. Short windows and invalid Direct Mapping lineage need actual expected/observed binding information, stable code, safe remediation, and a statement of publication side effects. No/unmatched selectors, coverage gaps, conflicts, and packet limits need the selector/source locator or actual limit, safe fix, and retry rule. Provider timeout, transport failure, refusal, invalid JSON, and fabricated IDs need distinct codes and caller-safe context. A timeout may have incurred provider cost even though no recommendation was stored; retry guidance must say so. Unexpected failures need a compact trace locator. All paths redact credentials and raw filing text from generic logs.

**DX implementation checklist:** freeze public request/result and provider-adapter protocol; use `report_kind` consistently; add an offline mock-provider example linked from README; document each stable diagnostic's fix, side effects and retry rule; include packet/schema version negotiation; test the example and error paths; measure TTHW with a fresh developer after implementation. No new CLI, UI, provider dependency, or persistent context is authorized by this review.

PLAN_REALITY: phase=dx rows=7/7 missing=none verdict=complete. The current TTHW is unmeasured, not a quoted baseline. Existing CLI names were checked against `pyproject.toml:15-20`; the new service and its guide are planned, not claimed as present.

**DX implementation tasks:**

- [ ] **DX1 (P1, human: ~3h / Codex: ~30min)** — Write and execute a README-linked offline example from populated store to packet/result and abstention; verify a fresh developer can follow it without a live model key.
- [ ] **DX2 (P1, human: ~4h / Codex: ~40min)** — Specify typed whole-request and target diagnostic contracts with stable code, safe fix, recovery, side effects, trace, and redaction; test representative error paths.
- [ ] **DX3 (P2, human: ~2h / Codex: ~20min)** — Align `report_kind` public naming, document mock provider protocol and packet version compatibility, and test unsupported-version handling.

<!-- autoplan-accepted:dx -->
- Name the public selected-kind argument `report_kind` consistently with existing types and the approved design; update all examples and compatibility tests.
- Add a README-linked, copyable Python guide from a populated current-schema evidence store to a deterministic packet and validated result, including how to obtain an exact manual selector, an injected mock provider, expected output, and abstention. Measure a fresh developer's time from this documented start; target under five minutes, report observed time rather than assuming it.
- Define an agent-ready typed failure contract: whole-request exceptions versus discriminated per-target diagnostics, stable codes, safe actual/expected context, a safe fix or human action, retry and side-effect guidance, compact unexpected-failure trace, redaction, and a failure channel that cannot be mistaken for a recommendation.
- Give short-window, lineage, no/unmatched selector, coverage, calculation, packet-limit, timeout, transport, refusal, malformed-response, invalid-ID, and stale-context paths their distinct applicable error fields. Never automatically retry a potentially charged provider call.
- Document the provider adapter protocol, mock implementation, packet/schema version compatibility, and explicit unsupported-version handling without adding a new public CLI or provider dependency.
<!-- /autoplan-accepted:dx -->

<!-- autoplan-baseline-edits:dx {"sourceSha256":"aa8817346163953ed33479f114bd39de2a5c68a47090741906000485b03074ea","replacements":[{"oldText":"DirectMappingService.evaluate_report_kind(ticker, kind)","newText":"DirectMappingService.evaluate_report_kind(ticker, report_kind)"}]} -->

### Engineering review: architecture and code quality

The scope remains the approved temporary backend compiler. One public recommendation operation should own request validation, evidence currentness, and target results; grouping and packet formatting can be private pure helpers. An alternative public shape would expose `load_context`, `group_concepts`, `render_packet`, and `call_model` separately. That makes every caller responsible for sequencing and coverage, so the single deep operation is the better interface. It must not duplicate selector, sorting, or version policy across modules.

```text
manual/backend caller
  -> DirectMappingService.evaluate_report_kind(report_kind) [may publish Direct Mapping]
  -> temporary recommendation service [never publishes a recommendation]
      -> EvidenceStore current pointer + rows + exact mapping inputs
      -> EvidenceStore.load_snapshot for selected immutable snapshot IDs
      -> pure concept grouping + latest labels + dimension/calculation unions
      -> sealed packet + provider budget check
      -> injected provider adapter -> strict response validation
      -> current pointer/window recheck -> typed result or diagnostic
```

The existing `evaluate_company` prevalidates both report kinds before calling `_evaluate_kind`; its strict and relaxed behavior must remain unchanged. `get_published_metric_evaluation`, `list_metric_results`, `list_mapping_inputs`, and `load_snapshot` are separate store calls, so a post-provider check alone cannot prove assembly consistency. Recheck the pointer, window hash, and snapshot/report-evaluation bindings after assembly, before sending data to the model. The full bundle loader is mandated by the approved design and reconstructs observations, sections, diagnostics, and raw logs before the packet size cap applies. A selective projection remains a possible later amendment if measured memory or time exceeds the trial budget; do not silently substitute it now.

| Finding | Severity | Resolution |
| --- | --- | --- |
| Full bundle reconstruction is not bounded by packet bytes | High | Benchmark the largest available real window; stop and review the approved read shape if provisional RSS/time gates are exceeded. |
| Initial assembly crosses several store calls | Medium | Add a pre-provider binding check and controlled ingestion race test. |
| “Stored Direct Mapping results untouched” obscures prerequisite publication | Medium | Clarify the LLM stage's no-write boundary and preserve Direct Mapping publication. |
| Sorting instructions do not prove order independence | Medium | Add shuffled-input byte/ID golden assertions. |
| Provider token counting may be unavailable | Medium | Fail the affected target with `context_budget_unavailable` and no model request. |

No new shared helper is justified solely by similar code: the present first-party callers are the existing Direct Mapping service and the planned recommendation service, with different responsibilities. Keep parser, namespace normalization, formula rendering, and ID preimages in focused internal functions. The architecture's main risk is an importable intermediate path that lets a caller skip coverage or currentness checks; expose one documented entry point and keep internal functions private by convention. No migration or persistent recommendation state is planned.

### Engineering test review

The repository uses pytest (`pyproject.toml`, `tests/`). Existing tests cover Direct Mapping and storage; no test can yet execute the unimplemented context service. Extend `tests/test_partial_filing_windows.py` and `tests/test_direct_mapping.py` for the selected-kind wrapper and unchanged company behavior. Use storage integration fixtures for lineage and currentness, and focused new context tests for pure aggregation and sealed bytes. The following diagram maps planned branches to proof; every line marked planned is a required assertion, not a claim that a test already ran.

```text
CODE PATH                                      CALLER FLOW / PROOF
selected-kind Direct Mapping                  exact 5/12 selected; short selected/unselected; old company behavior [integration]
published evaluation read                     current/stale/wrong company-kind-version; duplicate row [SQLite integration]
snapshot assembly                             stable bindings; ingestion during assembly; missing bundle [controlled integration]
selector expansion                            exact/no selector/not found/property split/namespace ambiguity [unit]
latest labels                                 each role, latest observed, ties, fallback exclusion [unit]
dimensions                                    union, duplicate context, intermittent (1/0), unresolved member [unit]
calculations                                  both arcroles, base sets, weights, conflict, missing coverage [unit]
packet                                        canonical IDs and bytes, shuffled traversal, byte/token cap, no tokenizer [golden/unit]
provider result                               own evidence, abstain, refusal, timeout, malformed JSON, invented ID [mock adapter]
return                                        same window; ingestion during provider; target vs whole-request failure [integration]
manual trial                                  stored selector -> packet -> mock result [copyable example]
model quality                                 adjudicated multi-company pilot [future eval, separate from compiler acceptance]
```

Three shipping assertions have especially high value: a reported numeric zero never enters the missing-target model path; a changed active window at either boundary never yields a current recommendation; and semantically equivalent evidence in different traversal orders yields byte-identical packets. A mock-provider green suite does not prove live provider acceptance or recommendation precision. The approved real-company intermittent fixture is still required for readability. No AGENTS.md prompt/eval suite was found in this checkout; deterministic prompt-byte/schema tests are required for the compiler, while the later adjudicated pilot is needed before claiming model quality. No existing test is proposed for retirement.

### Engineering performance and failure review

`load_snapshot` reconstructs a full bundle, so the 65,536-byte packet cap does not limit input memory. The selected window is at most five annual or twelve quarterly snapshots and should be loaded once per company request, then reused in memory across targets; no per-target snapshot query loop or cross-request cache is approved. Measure peak RSS, evidence row/byte counts, load time, and compile time on the largest qualifying stored window. The provisional trial stop gates are 1 GiB peak RSS and 30 seconds for load plus compile on the measured machine; these are engineering thresholds, not observed baseline results. Provider latency has a separate finite timeout. No qualifying local SQLite database was found in the checkout, so the real-window benchmark is currently unverified.

| Failure path | Planned rescue | Test and caller result |
| --- | --- | --- |
| Invalid evaluation or metric-row lineage | Fail whole request before provider | SQLite mismatch fixture; typed request error |
| No/unmatched selector | No provider call | Target diagnostic with safe fix |
| Missing dimension/calculation coverage or weight conflict | Fail affected target | Unit fixture; no invented zero |
| Packet byte/token limit or no tokenizer | No provider call | Boundary fixtures; target diagnostic |
| Provider timeout/refusal/malformed output/invalid IDs | Keep metric unresolved | Mock adapter; distinct typed diagnostic |
| Active window changes during assembly or provider call | Suppress recommendation | Controlled races at both boundaries |

These rescues are planned, not implemented. The terminal report must not call the feature shipped or cleared by tests. Outside Claude Code engineering review was unavailable; native engineering review completed, so six cross-voice consensus dimensions remain N/A.

PLAN_REALITY: phase=eng rows=7/7 missing=none verdict=complete. Existing public method and storage seams were checked against `src/sec_inline_financials/mapping_service.py:32-105` and `src/sec_inline_financials/storage/evidence_store.py:1372-1403`; the memory/time gates above are provisional estimates pending a real-window benchmark.

**NOT in scope:** candidate discovery, durable mapping approval/reuse, UI/CLI, cross-request cache, and an unapproved selective loader. **What already exists:** exact active inputs, published metric rows, full immutable snapshot reconstruction, and canonical JSON. The QA test plan is [saved here](C:/Users/johnk/.gstack/projects/zhiyuan-95-EDGAR-AND-MORE/johnk-matt-eng-review-test-plan-20261124-2115.md).

**Engineering implementation tasks:**

- [ ] **ENG1 (P1, human: ~4h / Codex: ~40min)** — Recheck published pointer/window/bindings after assembly and after provider response; test ingestion at both boundaries.
- [ ] **ENG2 (P1, human: ~3h / Codex: ~30min)** — Shuffle equivalent evidence inputs and assert identical group IDs, evidence IDs, and packet bytes.
- [ ] **ENG3 (P1, human: ~3h / Codex: ~1h)** — Benchmark the largest available real selected window, recording peak RSS, evidence size, and load/compile time; stop for design review if the provisional gate is exceeded.
- [ ] **ENG4 (P1, human: ~2h / Codex: ~20min)** — Return `context_budget_unavailable` without calling the provider when full request token counting is unavailable.

**Engineering completion summary:** Scope accepted as the approved temporary compiler. Architecture: one deep public operation, 1 full-loader risk. Code quality: preserve `evaluate_company` and keep compiler helpers private. Tests: 12 planned branches in the diagram, including 2 ingestion timing boundaries, with 0 new tests implemented yet. Performance: provisional 1 GiB/30-second trial gate; no measurement currently. Failure modes: 6 classes mapped, 0 accepted silent-success paths. Outside review: unavailable; native review: completed with findings. Unresolved owner decisions: 0 now; a projection choice arises only if the measured gate fails. Implementation and real-company validation remain outstanding.

<!-- autoplan-accepted:eng -->
- Clarify that the LLM context and recommendation stages never mutate stored Direct Mapping results; the prerequisite selected-kind Direct Mapping method may publish or reuse an evaluation under its existing contract.
- Recheck the current published evaluation, active-window hash, and exact snapshot/report-evaluation bindings after packet assembly and before the provider call. Retain the post-provider check. Test ingestion changes at both boundaries.
- Compile equivalent evidence in shuffled snapshot, row, label-tie, dimension, and calculation-component orders and assert identical group IDs, evidence IDs, and sealed packet bytes.
- Return `context_budget_unavailable` for the affected target without a provider call if the configured model policy cannot count all serialized request tokens.
- Measure full snapshot loading and packet compilation on the largest available real selected window, recording machine, evidence size, peak RSS, and elapsed time. Treat 1 GiB RSS or 30 seconds load plus compile as provisional trial stop gates. If exceeded, review a selective read-only projection as a separate amendment to the approved `load_snapshot` path. If no qualifying evidence exists, mark this gate unverified.
<!-- /autoplan-accepted:eng -->

<!-- autoplan-baseline-edits:eng {"sourceSha256":"087181fbb63a81051c6c9e3e31a9779728e244d66f3de1c2afa783bd1717a52f","replacements":[{"oldText":"All values and stored Direct Mapping results remain untouched.","newText":"The LLM context and recommendation stages do not change values or stored Direct Mapping results; a prerequisite selected-kind Direct Mapping evaluation retains its existing publication behavior."}]} -->

<!-- AUTONOMOUS DECISION LOG -->
## Decision Audit Trail

| # | Phase | Decision | Classification | Principle | Rationale | Rejected |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | CEO | Use manual exact selectors for the first backend trial | Auto, clarification | Preserve approved scope | No selector discovery caller exists yet | Implicit discovery |
| 2 | CEO | Defer an adjudicated multi-company quality pilot | Auto, defer | Do not claim unmeasured quality | Requires reviewed company examples beyond this compiler | Claiming the first fixture proves quality |
| 3 | CEO | Count eligible strict-window company/kind pairs | Auto, measurement | Report the trial denominator | The approved 5/12 rule may limit reach | Relaxing the rule silently |
| 4 | CEO | Recheck currentness after the provider response | Auto, safety | Suppress stale recommendations | Ingestion can change the active window during a call | Returning stale output |
| 5 | CEO | Require a finite provider timeout and distinct diagnostic | Auto, safety | Keep failure explicit | An unbounded wait has no usable recovery | Silent indefinite wait or automatic paid retry |
| 6 | CEO | Keep an operator UI/CLI out of this increment | Auto, scope | Respect the approved backend boundary | The user approved a temporary context, not an operator workflow | Adding a new entry point |
| 7 | DX | Add a README-linked offline Python example | Auto, usability | Make the first packet reproducible | The current README ends at Direct Mapping | Claiming measured time before implementation |
| 8 | DX | Define typed request errors and target diagnostics | Auto, usability | Make failure actionable and unambiguous | A failed provider call must not look like a recommendation | Generic success-shaped errors |
| 9 | DX | Use `report_kind` for the public selected-kind argument | Auto, compatibility | Match current naming | Existing types and design use this name | Introducing `kind` in one public seam |
| 10 | DX | Document provider protocol and version handling | Auto, compatibility | State caller contract | The guide needs a mock and unsupported-version path | Adding a provider dependency or new CLI |
| 11 | Eng | Keep Direct Mapping publication behavior in its prerequisite | Auto, compatibility | Preserve existing behavior | Only the LLM context and recommendation stages are read-only | Changing Direct Mapping publication semantics |
| 12 | Eng | Recheck exact bindings after packet assembly | Auto, consistency | Fail closed on races | Multiple store reads may cross an ingestion update | Calling provider with mixed-window evidence |
| 13 | Eng | Test packet bytes and IDs after shuffling equivalent inputs | Auto, determinism | Same evidence yields same packet | Traversal order must not change recommendations | Order-dependent IDs |
| 14 | Eng | Stop the trial at provisional full-load memory/time gates | Auto, performance | Measure before scaling | `load_snapshot` reconstructs the full bundle | Silent loader redesign or unmeasured scale claim |
| 15 | Eng | Return `context_budget_unavailable` if token counting is unavailable | Auto, budget | Do not send unbounded prompts | The byte cap alone cannot enforce model context | Provider call without a full count |

### Cross-voice consensus

Claude Code was unavailable in all applicable phases. Native findings are recorded above; none of these cells claims two-voice agreement.

| Phase | Dimension | Codex in-host | Claude Code | Consensus |
| --- | --- | --- | --- | --- |
| CEO | Premises valid? | Reviewed; selector source clarified | Unavailable | N/A |
| CEO | Right problem to solve? | Reviewed; temporary compiler retained | Unavailable | N/A |
| CEO | Scope calibration correct? | Reviewed; operator entry rejected | Unavailable | N/A |
| CEO | Alternatives sufficiently explored? | Reviewed; manual trial chosen | Unavailable | N/A |
| CEO | Competitive/market risks covered? | Quality pilot deferred | Unavailable | N/A |
| CEO | 6-month trajectory sound? | Review/reuse stays later | Unavailable | N/A |
| DX | Getting started < 5 min? | Target set; unmeasured | Unavailable | N/A |
| DX | API/CLI naming guessable? | `report_kind` chosen | Unavailable | N/A |
| DX | Error messages actionable? | Typed contract planned | Unavailable | N/A |
| DX | Docs findable and complete? | README guide planned | Unavailable | N/A |
| DX | Upgrade path safe? | Version handling planned | Unavailable | N/A |
| DX | Dev environment friction-free? | Mock provider planned | Unavailable | N/A |
| Eng | Architecture sound? | Full-loader risk recorded | Unavailable | N/A |
| Eng | Test coverage sufficient? | QA plan written; tests pending | Unavailable | N/A |
| Eng | Performance risks named? | Provisional gates recorded | Unavailable | N/A |
| Eng | Security threats covered? | Prompt/selector validation planned | Unavailable | N/A |
| Eng | Error paths handled? | Fail-closed diagnostics planned | Unavailable | N/A |
| Eng | Deployment risk manageable? | Backend trial and rollback scoped | Unavailable | N/A |

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
| --- | --- | --- | ---: | --- | --- |
| CEO Review | `/plan-ceo-review` via `/autoplan` | Scope and strategy | 1 | CLEAR WITH CONCERNS | 3 native concerns; manual selector, eligibility, and deferred quality pilot recorded |
| Outside Review | Claude Code outside voices | Independent second opinion | 0 | UNAVAILABLE | CLI absent in CEO, DX, and Eng phases; no cross-model conclusion |
| Eng Review | `/autoplan` | Architecture and tests | 1 | ISSUES OPEN | Full-loader performance, assembly consistency, deterministic bytes, token counter |
| Design Review | `/plan-design-review` | UI/UX | 0 | SKIPPED | No UI scope |
| DX Review | `/plan-devex-review` | Developer handoff | 1 | ISSUES OPEN | Error contract and first example planned; observed TTHW pending |

**OUTSIDE COVERAGE:** Claude Code CEO, DX, and Eng voices unavailable because its CLI is absent. All three native reviews completed; each phase has single-voice coverage.

**VERDICT:** CEO, DX, and engineering plan reviews completed. DX and engineering findings are recorded as implementation requirements; the plan is not a claim that code, tests, real-company evidence, or model quality have been verified.

NO UNRESOLVED DECISIONS
