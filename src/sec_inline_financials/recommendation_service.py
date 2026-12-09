"""Company-scoped orchestration over existing evidence; recommendations are never published."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import replace

from sec_inline_financials.errors import EvidenceStorageError, MappingInputError
from sec_inline_financials.evidence_classification import REPORT_RULE_VERSION
from sec_inline_financials.evidence_models import ReportKind
from sec_inline_financials.mapping_models import (
    TARGET_METRIC_KEYS,
    MetricEvaluationRef,
    active_window_hash,
)
from sec_inline_financials.mapping_rules import DIRECT_MAPPING_RULES
from sec_inline_financials.mapping_service import DirectMappingService
from sec_inline_financials.recommendation_compiler import compile_context
from sec_inline_financials.recommendation_index import EvidenceIndex
from sec_inline_financials.recommendation_models import (
    CONTEXT_VERSION,
    ContextBuildError,
    Diagnostic,
    JsonObject,
    RecommendationInputError,
    RecommendationRequest,
    SnapshotEvidence,
    TargetRecommendation,
    safe_exception_context,
)
from sec_inline_financials.recommendation_provider import (
    ProviderPolicy,
    RecommendationProvider,
    request_recommendation,
)


def _identity(ref: MetricEvaluationRef) -> tuple[object, ...]:
    return (
        ref.evaluation_id,
        ref.company_id,
        ref.report_kind,
        ref.definition_version,
        ref.mapping_rule_version,
        ref.mapping_rule_hash,
        ref.source_report_rule_version,
        ref.active_window_hash,
        ref.stale,
    )


class RecommendationService:
    """One bounded company request, one bundle load per snapshot, one call per missing target."""

    def __init__(
        self, store: object, provider: RecommendationProvider, policy: ProviderPolicy
    ) -> None:
        from sec_inline_financials.storage.evidence_store import EvidenceStore

        if not isinstance(store, EvidenceStore):
            raise TypeError("RecommendationService requires an EvidenceStore.")
        self._store = store
        self._provider = provider
        self._policy = policy

    def _fail(self, code: str, fix: str, **context: object) -> RecommendationInputError:
        return RecommendationInputError(
            Diagnostic(
                code,
                "request",
                fix,
                dict(context),
                trace_id=uuid.uuid4().hex,
            )
        )

    def _validate(self, request: RecommendationRequest) -> None:
        if (
            type(request.company_id) is not int
            or request.company_id <= 0
            or not request.ticker.strip()
            or not request.report_kinds
            or len(set(request.report_kinds)) != len(request.report_kinds)
            or any(k not in {"annual", "quarterly"} for k in request.report_kinds)
        ):
            raise self._fail(
                "invalid_request", "Supply one company and distinct selected report kinds."
            )
        if (
            request.context_policy_version != CONTEXT_VERSION
            or request.target_definition_version != DIRECT_MAPPING_RULES.definition_version
            or request.provider_policy_version != self._policy.version
        ):
            raise self._fail(
                "unsupported_version",
                "Use matching context, target, and provider versions.",
                actual={
                    "context": request.context_policy_version,
                    "target": request.target_definition_version,
                    "provider": request.provider_policy_version,
                },
                expected={
                    "context": CONTEXT_VERSION,
                    "target": DIRECT_MAPPING_RULES.definition_version,
                    "provider": self._policy.version,
                },
            )
        keys = [t.target_metric_key for t in request.targets]
        if len(set(keys)) != len(keys) or not set(keys) <= set(TARGET_METRIC_KEYS):
            raise self._fail(
                "invalid_request", "Supply distinct keys from the seven target metrics."
            )
        for target in request.targets:
            for selector in target.selectors:
                if not selector.concept_scope or not selector.local_name:
                    raise self._fail(
                        "invalid_request", "Supply complete exact candidate selectors."
                    )
        refs = {r.report_kind: r for r in request.evaluations}
        inputs = dict(request.snapshot_inputs)
        if (
            len(refs) != len(request.evaluations)
            or len(inputs) != len(request.snapshot_inputs)
            or set(refs) != set(request.report_kinds)
            or set(inputs) != set(request.report_kinds)
        ):
            raise self._fail(
                "direct_mapping_lineage_mismatch", "Supply exactly the selected-kind bindings."
            )
        for kind, ref in refs.items():
            if (
                ref.company_id != request.company_id
                or ref.stale
                or ref.definition_version != DIRECT_MAPPING_RULES.definition_version
                or ref.mapping_rule_version != DIRECT_MAPPING_RULES.mapping_rule_version
                or ref.mapping_rule_hash != DIRECT_MAPPING_RULES.canonical_hash
                or ref.source_report_rule_version != REPORT_RULE_VERSION
                or active_window_hash(inputs[kind]) != ref.active_window_hash
            ):
                raise self._fail(
                    "direct_mapping_lineage_mismatch", "Refresh exact current evaluation bindings."
                )
        self._ensure_current(request)

    def _ensure_current(self, request: RecommendationRequest) -> None:
        refs = {r.report_kind: r for r in request.evaluations}
        inputs = dict(request.snapshot_inputs)
        for kind in request.report_kinds:
            current = self._store.get_published_metric_evaluation(request.ticker, kind)
            fresh = self._store.list_mapping_inputs(request.ticker, kind, REPORT_RULE_VERSION)
            required = 5 if kind == "annual" else 12
            if len(fresh) != required:
                raise self._fail(
                    "selected_window_incomplete",
                    "Ingest a complete selected filing window.",
                    report_kind=kind,
                    required=required,
                    observed=len(fresh),
                )
            if (
                current is None
                or _identity(current) != _identity(refs[kind])
                or tuple(fresh) != tuple(inputs[kind])
                or active_window_hash(fresh) != refs[kind].active_window_hash
            ):
                raise self._fail(
                    "direct_mapping_lineage_mismatch",
                    "Refresh current evaluation and snapshot bindings.",
                    report_kind=kind,
                )

    def _rows(self, request: RecommendationRequest) -> dict[str, tuple[JsonObject, ...]]:
        by_target: dict[str, list[tuple[tuple[int, int, int, int], JsonObject]]] = {
            key: [] for key in TARGET_METRIC_KEYS
        }
        inputs = dict(request.snapshot_inputs)
        for ref in request.evaluations:
            kind = ref.report_kind
            bindings = {s.snapshot_id: s for s in inputs[kind]}
            seen: set[tuple[str, int]] = set()
            result_ids: set[int] = set()
            for row in self._store.list_metric_results(ref.evaluation_id):
                key, sid = str(row.get("metric_key")), row.get("snapshot_id")
                if type(sid) is not int or sid not in bindings or key not in TARGET_METRIC_KEYS:
                    raise self._fail(
                        "direct_mapping_lineage_mismatch", "Refresh the complete metric grid."
                    )
                binding = bindings[sid]
                result_id = row.get("metric_result_id")
                status = row.get("status")
                if (
                    (key, sid) in seen
                    or type(result_id) is not int
                    or result_id in result_ids
                    or row.get("report_evaluation_id") != binding.report_evaluation_id
                    or row.get("accession") != binding.accession
                    or status not in {"reported", "missing"}
                    or (
                        status == "reported"
                        and (
                            type(row.get("fact_id")) is not int
                            or row.get("missing_reason") is not None
                        )
                    )
                    or (status == "missing" and row.get("fact_id") is not None)
                    or (
                        status == "missing"
                        and row.get("missing_reason")
                        not in {
                            "mapping_not_found",
                            "no_selectable_fact_for_period",
                        }
                    )
                ):
                    raise self._fail(
                        "direct_mapping_lineage_mismatch",
                        "Repair duplicate or mismatched metric rows.",
                    )
                seen.add((key, sid))
                result_ids.add(result_id)
                if status == "missing":
                    lineage = {
                        "report_kind": kind,
                        "metric_result_id": result_id,
                        "snapshot_id": sid,
                        "report_evaluation_id": binding.report_evaluation_id,
                        "accession": binding.accession,
                        "missing_reason": row["missing_reason"],
                    }
                    order = (
                        0 if kind == "annual" else 1,
                        binding.active_window_rank,
                        result_id,
                        sid,
                    )
                    by_target[key].append((order, lineage))
            if seen != {(key, sid) for key in TARGET_METRIC_KEYS for sid in bindings}:
                raise self._fail(
                    "direct_mapping_lineage_mismatch", "Refresh all seven target rows per snapshot."
                )
        return {key: tuple(row for _, row in sorted(rows)) for key, rows in by_target.items()}

    def _load(self, request: RecommendationRequest) -> EvidenceIndex:
        snapshots = []
        loaded: dict[int, SnapshotEvidence] = {}
        for _, inputs in request.snapshot_inputs:
            for binding in inputs:
                if binding.snapshot_id in loaded:
                    continue
                bundle = self._store.load_snapshot(binding.snapshot_id)
                evaluation = self._store.load_report_evaluation(binding.report_evaluation_id)
                expected_kind: ReportKind = "annual" if binding.form == "10-K" else "quarterly"
                if (
                    bundle.company.ticker.upper() != request.ticker.strip().upper()
                    or bundle.company.cik != binding.company_cik
                    or bundle.filing.accession != binding.accession
                    or evaluation.report_kind != expected_kind
                    or evaluation.rule_version not in {REPORT_RULE_VERSION, "report-v1"}
                    or evaluation.report_date != binding.report_date
                ):
                    raise self._fail(
                        "direct_mapping_lineage_mismatch",
                        "Use the bound immutable snapshot and report.",
                    )
                loaded[binding.snapshot_id] = SnapshotEvidence(binding, bundle, evaluation)
                snapshots.append(loaded[binding.snapshot_id])
        return EvidenceIndex(request.company_id, tuple(snapshots))

    def expand_selectors(self, request: RecommendationRequest) -> dict[str, list[JsonObject]]:
        """Return exact property-group IDs without publication or a model call."""
        self._validate(request)
        index = self._load(request)
        result = {}
        for target in request.targets:
            result[target.target_metric_key] = [
                {
                    "selector": [s.concept_scope, s.local_name],
                    "groups": [
                        {"group_id": gid, "group_key": dict(index.groups[gid].key)} for gid in gids
                    ],
                }
                for s, gids in index.expand(target.selectors).items()
            ]
        self._ensure_current(request)
        return result

    def recommend(self, request: RecommendationRequest) -> tuple[TargetRecommendation, ...]:
        """Run Direct Mapping first; keep every reported metric row resolved."""
        published = False
        try:
            self._validate(request)
            mapper = DirectMappingService(self._store)
            for kind in request.report_kinds:
                actual = mapper.evaluate_report_kind(request.ticker, kind)
                published = True
                expected = next(r for r in request.evaluations if r.report_kind == kind)
                if _identity(actual) != _identity(expected):
                    raise self._fail(
                        "direct_mapping_lineage_mismatch", "Refresh the just-published evaluation."
                    )
            self._ensure_current(request)
            missing = self._rows(request)
            index = (
                self._load(request)
                if any(missing[t.target_metric_key] for t in request.targets)
                else None
            )
        except RecommendationInputError as exc:
            raise RecommendationInputError(
                replace(
                    exc.diagnostic,
                    direct_mapping_published=published,
                )
            ) from exc
        except (EvidenceStorageError, MappingInputError, OSError, KeyError, sqlite3.Error) as exc:
            raise RecommendationInputError(
                Diagnostic(
                    "storage_or_mapping_unavailable",
                    "request",
                    "Check evidence integrity and selected windows; refresh bindings.",
                    safe_exception_context(exc),
                    direct_mapping_published=published,
                    trace_id=uuid.uuid4().hex,
                )
            ) from None
        results = []
        for target in request.targets:
            key = target.target_metric_key
            if not missing[key]:
                results.append(TargetRecommendation(key, "resolved"))
                continue
            assert index is not None
            try:
                context = compile_context(
                    index,
                    target,
                    ticker=request.ticker,
                    definition_version=request.target_definition_version,
                    report_kinds=tuple(
                        k for k in ("annual", "quarterly") if k in request.report_kinds
                    ),
                    missing_lineage=missing[key],
                )
            except ContextBuildError as exc:
                results.append(
                    TargetRecommendation(
                        key,
                        "diagnostic",
                        diagnostic=replace(
                            exc.diagnostic,
                            direct_mapping_published=published,
                        ),
                    )
                )
                continue
            except Exception as exc:
                results.append(
                    TargetRecommendation(
                        key,
                        "diagnostic",
                        diagnostic=Diagnostic(
                            "compiler_error",
                            "compile",
                            "Inspect the compiler at the returned safe source location.",
                            safe_exception_context(exc),
                            direct_mapping_published=published,
                            trace_id=uuid.uuid4().hex,
                        ),
                    )
                )
                continue
            result: TargetRecommendation | None = None
            try:
                self._ensure_current(request)
                result = request_recommendation(
                    context,
                    self._provider,
                    self._policy,
                    before_call=lambda: self._ensure_current(request),
                )
                self._ensure_current(request)
            except (
                RecommendationInputError,
                EvidenceStorageError,
                MappingInputError,
                OSError,
                KeyError,
                sqlite3.Error,
            ):
                result = TargetRecommendation(
                    key,
                    "diagnostic",
                    context=context,
                    diagnostic=Diagnostic(
                        "stale_context",
                        "currentness",
                        "Refresh the window; discard this output.",
                        direct_mapping_published=published,
                        provider_attempted=(
                            result is not None
                            and (
                                result.status in {"recommend", "abstain"}
                                or bool(result.diagnostic and result.diagnostic.provider_attempted)
                            )
                        ),
                        retry="Reconcile the provider request, then rebuild from current bindings.",
                    ),
                )
            if result.diagnostic:
                result = replace(
                    result,
                    diagnostic=replace(
                        result.diagnostic,
                        direct_mapping_published=published,
                    ),
                )
            results.append(result)
        return tuple(results)
