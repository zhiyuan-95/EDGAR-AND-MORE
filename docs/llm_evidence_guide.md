# LLM concept evidence: backend guide

Direct Mapping runs first. Only target rows still marked `missing` can reach this recommendation service. A recommendation is advisory: it selects one retained group and cites that group's evidence, or abstains. It never supplies a financial value or approves a mapping.

## First offline result

From a checkout with `uv sync --link-mode copy` already completed, run this in PowerShell:

```powershell
$env:LLM_EVIDENCE_USE_FIXTURE = '1'
uv run --no-sync python examples/llm_evidence_trial.py
Remove-Item Env:LLM_EVIDENCE_USE_FIXTURE
```

This unpacks the hash-verified, real GLD fixture into `.cache/llm-evidence-fixture`, then runs Direct Mapping, the compiler, and an injected mock provider. It needs no network or model credential. To choose a different empty destination, set `LLM_EVIDENCE_PILOT_DIR` first. An existing unrelated database is rejected.

Expected stable output:

```json
{"status":"recommend","target_metric_key":"equity","packet_sha256":"aed6589ff3669c53dfe768af53b493ab5ca64bdc78121810cb22ffa82e79b999","packet_bytes":32590,"omissions":1,"candidate_group_id":"cg_3f2013ba7428798ea57154db1c282276c18a51a900684d82a0acbfde862beec0","provider":"offline mock"}
```

The script also prints elapsed time from the populated store. One observed run took 1.28 seconds; this is a local measurement, not a fresh-developer usability study. Installation, archive preparation, and ingestion are separate prerequisites. The mock intentionally chooses `AssetsNet`; it verifies orchestration and IDs, not model judgment.

## Use an existing store

The example's default mode reads `SEC_INLINE_FINANCIALS_DATA_DIR` and prepares a separate `.cache/llm-evidence-pilot` store. It replays five active GLD annual filings through the existing ingestion and publication pipeline. Missing calculation QNames are read from hash-verified retained XML at their original arc locators. It does not infer QNames from an arcrole, update the source database, or claim that Arelle validation ran again.

```powershell
Remove-Item Env:LLM_EVIDENCE_USE_FIXTURE -ErrorAction SilentlyContinue
uv run --no-sync python examples/llm_evidence_trial.py
```

The selected source window must contain five annual GLD filings and their retained original calculation linkbases. A current-schema database alone does not guarantee compatible evidence. For normal fresh extraction, `evidence-extractor-v4` records Arelle's public `linkQname` accessor. Older snapshots keep their original identity and fail closed if required QNames are absent.

The explicit trial writes its packets, omission ledger, and provenance audit into the pilot directory. The library itself creates no evidence cache, diagnostic table, or accepted-mapping store.

## Importable operation and exact selector preflight

`RecommendationRequest` explicitly binds the company, selected report kinds, current Direct Mapping references, ordered snapshot inputs, target candidates, and policy versions. Use the references from the just-completed strict Direct Mapping call:

```python
from sec_inline_financials.mapping_service import DirectMappingService
from sec_inline_financials.recommendation_models import (
    CandidateSelector, RecommendationRequest, TargetCandidates,
)
from sec_inline_financials.recommendation_service import RecommendationService

evaluation = DirectMappingService(store).evaluate_report_kind("GLD", "annual")
inputs = store.list_mapping_inputs("GLD", "annual", "report-v2")
request = RecommendationRequest(
    company_id=evaluation.company_id, ticker="GLD", report_kinds=("annual",),
    evaluations=(evaluation,), snapshot_inputs=(("annual", inputs),),
    targets=(TargetCandidates("equity", (
        CandidateSelector("us-gaap", "AssetsNet"),
        CandidateSelector("us-gaap", "Assets"),
        CandidateSelector("us-gaap", "FairValueNetAssetLiability"),
    )),),
)
service = RecommendationService(store, provider, provider_policy)
expanded = service.expand_selectors(request)
results = service.recommend(request)
```

`store`, `provider`, and `provider_policy` are explicit dependencies. The executable example supplies real instances. One selected kind requires exactly five annual or twelve quarterly filings; the other kind is not inspected. When both kinds are selected, pass both references and both input tuples. Their missing rows share one packet per target.

`expand_selectors` performs reads only. Its `groups` entries contain exact `group_id` and `group_key` values. The same canonical implementation creates the IDs later used by screening. A context-only axis/member does not expand to a concept group. A QName with independent recognized item facts can expand normally.

To authorize an omission, construct `ScreeningPolicy` with:

- The current target definition and screening versions.
- `single_concept_aggregate=True` and a supplied, vetted broader selector.
- An exact `(selector, group_id)` pair when the broader selector expands to multiple property variants.
- One `ComponentIntent(selector, group_id, 'screenable')` per reviewed component; use `protected` for standalone or required measures.
- `authority_reviewed=True` and a nonempty `authority_source` beginning with `target-definition:` or `reviewed-policy:`.

These are trusted integration inputs, not permissions inferred from labels. An unreviewed caller must leave authority disabled. Missing intent retains candidates. Duplicate, contradictory, or mismatched selector/group records produce `invalid_screening_policy` before a model call. The example's `trial_requests` function shows the full preflight-to-policy handoff with actual IDs.

Even reviewed intent is insufficient by itself. Every usable component occurrence must have a usable selected broader fact and direct positive calculation arc in the same immutable snapshot, with matching entity, period, unit and compatible dimension scope. Missing proof keeps the component. Negative children, cycles, unmatched observations and uncertain chains remain candidates.

A fully resolved target returns `status='resolved'`, with no packet or provider call. A concept mapped to another metric, or only reported periods of this metric, is not globally excluded. Reported numeric zero is resolved data.

## Provider integration and compatibility

Implement `RecommendationProvider`, or supply `ProviderAdapter(schema_probe, token_counter, completion)` callbacks. No vendor SDK is required by this increment. The callbacks receive the fixed schema and pinned `ProviderPolicy`.

- `schema_probe(schema, policy)` must establish support for the exact strict schema without a charged completion. Unknown support returns false. The approved schema has a root `oneOf`; providers requiring a root object will be disabled until a separate schema decision.
- `token_counter(messages, schema, policy)` counts the complete serialized request, including both messages, strict schema, and provider overhead, using the policy's pinned model, tokenizer and serializer. A character estimate is not a live token counter.
- `completion(messages, schema, policy)` makes one strict request, honors the finite transport timeout and output reserve, and performs no retries. Raise `ProviderRefusal` for an explicit refusal.

The local validator remains mandatory after provider validation. It rejects extra fields, duplicate JSON keys, invented or omitted candidate IDs, and citations outside the selected group. A structurally valid but semantically wrong selection remains possible and requires human review. The service checks current filing/evaluation bindings after assembly, immediately before the provider call, and after it returns.

A packet must be at most 65,536 UTF-8 bytes. The independent token gate requires `input_tokens + reserved_output_tokens <= model_context_limit`, with a configured reserve of at least 1,024. Oversized packets are rejected intact. The mock defines one UTF-8 byte per mock token for its own serializer; its counts do not estimate live-provider cost.

## Diagnostics

`RecommendationInputError.diagnostic` describes a whole-request failure. A per-target failure returns `TargetRecommendation(status='diagnostic', diagnostic=...)`. Both have stable codes, stage, safe context, a fix, recovery guidance, and a documentation pointer. Expected request diagnostics include required/observed selected-window counts and the affected report kind.

| Codes | Safe action | Side effects and retry |
| --- | --- | --- |
| `invalid_request`, `unsupported_version` | Correct selected kinds, distinct target keys, or pinned versions. | No model call; explicitly rebuild the request. |
| `selected_window_incomplete` | Ingest the required five annual or twelve quarterly filings for that selected kind. | No model call; refresh all bindings. |
| `direct_mapping_lineage_mismatch` | Reload the current references, full metric grid and ordered inputs. | A preceding Direct Mapping step may have published; do not reuse stale IDs. |
| `storage_or_mapping_unavailable` | Check database/artifact integrity and source report evaluations. | Treat publication state as reported by `direct_mapping_published`; inspect local storage logs. |
| `no_candidate_evidence`, `candidate_not_found` | Run exact selector preflight; correct a QName scope/local name. | No model call; no fabricated or fuzzy candidate. |
| `invalid_screening_policy` | Remove duplicate/conflicting intent and use observed preflight IDs. | No model call; unknown semantic intent should retain candidates. |
| `context_coverage_unavailable` | Re-extract incompatible or incomplete evidence, including unresolved dimensions. | No model call; absence is not inferred from unknown coverage. |
| `calculation_base_set_identity_unavailable` | Re-extract exact link/arc QNames or explicitly replay retained original XML. | No model call; never substitute a generic QName. |
| `calculation_numeric_invalid`, `calculation_numeric_out_of_bounds`, `calculation_weight_conflict` | Inspect the named field, accession, arc locator and bounded numeric diagnostic. | No model call; conflicting networks are not silently dropped. |
| `context_too_large`, `context_budget_unavailable` | Supply fewer candidates or a verified exact token counter. | No truncation or model call. |
| `provider_schema_unsupported` | Choose a compatible provider or review a schema revision. | No charged completion attempt. |
| `provider_busy` | Wait for in-flight transports to finish before explicitly retrying. | Four process-wide slots are occupied; this completion was not attempted. |
| `provider_timeout`, `provider_transport_error`, `provider_refusal`, `provider_error` | Reconcile the provider request before any explicit retry. | `provider_attempted` indicates possible charge; no automatic retry. A timed-out transport can still finish. |
| `compiler_error` | Inspect the safe source location; keep the target unresolved. | No provider call; no raw exception text is returned. |
| `invalid_model_output` | Keep the target unresolved and inspect the provider response locally. | A provider call may have been charged; no accepted mapping or value was created. |
| `stale_context` | Discard the result and rebuild from current evidence. | Reconcile any attempted provider request before retry. |

Example: passing an unobserved selector returns `no_candidate_evidence`; the model is not asked to invent one. An invalid schema capability returns `provider_schema_unsupported` with `provider_attempted=False`.

Diagnostics exclude raw filing labels, credentials, credential-bearing URLs and nested provider error text. Unexpected provider errors include only exception type and a safe source filename/line. `trace_id` identifies the returned diagnostic for optional caller logging; this library does not create persistent logs.

The context's `omissions` tuple lists omitted group IDs, retained broader IDs, each exact arc/fact pair and compared scope. `retention_trace` records retained groups and why screening did not authorize an omission. Both stay outside the model packet. An abstention returns that trace for explicit reconsideration; the library does not silently make a second call.

## Verification

```powershell
uv run --no-sync python -m pytest -q
uv run --no-sync ruff check src tests examples
uv run --no-sync ruff format --check src tests examples
uv run --no-sync python -m mypy src
```

The sealed fixture tests recompile exact bytes and independently check each omitted fact against its original XML arc. The synthetic tests cover missing/duplicate rows, selected-kind windows, property variants, coverage failures, exact decimal rules, packet/token boundaries, provider failures, wrong IDs, and races.

See [the pilot record](llm_evidence_pilot.md) for observed results and limits. Live model quality, a fresh-developer study, and accepted company-mapping reuse are separate work.


Provider calls share a process-wide limit of four in-flight transports. A local timeout keeps its slot until the callback exits. Python cannot cancel an arbitrary callback; adapters must configure a finite transport timeout. Saturation returns `provider_busy` without starting another completion.
