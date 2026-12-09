"""Request-local contracts for advisory concept recommendations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from sec_inline_financials.errors import ExplorerError
from sec_inline_financials.evidence_models import FilingEvidenceBundle, ReportEvaluation, ReportKind
from sec_inline_financials.mapping_models import MappingSnapshotInput, MetricEvaluationRef

JsonObject = dict[str, Any]
CONTEXT_VERSION = "mapping-context-v1"
SCREENING_VERSION = "candidate-screening-v1"


@dataclass(frozen=True, order=True)
class CandidateSelector:
    concept_scope: str
    local_name: str


@dataclass(frozen=True)
class ComponentIntent:
    selector: CandidateSelector
    group_id: str
    disposition: Literal["screenable", "protected"]


@dataclass(frozen=True)
class ScreeningPolicy:
    version: str = SCREENING_VERSION
    target_definition_version: str = "target-metrics-v1"
    single_concept_aggregate: bool = False
    vetted_broader_selectors: tuple[CandidateSelector, ...] = ()
    vetted_broader_groups: tuple[tuple[CandidateSelector, str], ...] = ()
    component_intent: tuple[ComponentIntent, ...] = ()
    # Omission authority must name a versioned definition or reviewed caller policy.
    authority_source: str | None = None
    authority_reviewed: bool = False


@dataclass(frozen=True)
class TargetCandidates:
    target_metric_key: str
    selectors: tuple[CandidateSelector, ...]
    screening: ScreeningPolicy = field(default_factory=ScreeningPolicy)


@dataclass(frozen=True)
class RecommendationRequest:
    company_id: int
    ticker: str
    report_kinds: tuple[ReportKind, ...]
    evaluations: tuple[MetricEvaluationRef, ...]
    snapshot_inputs: tuple[tuple[ReportKind, tuple[MappingSnapshotInput, ...]], ...]
    targets: tuple[TargetCandidates, ...]
    target_definition_version: str = "target-metrics-v1"
    context_policy_version: str = CONTEXT_VERSION
    provider_policy_version: str = "provider-v1"


@dataclass(frozen=True)
class SnapshotEvidence:
    binding: MappingSnapshotInput
    bundle: FilingEvidenceBundle
    evaluation: ReportEvaluation


@dataclass(frozen=True)
class Diagnostic:
    code: str
    stage: str
    fix: str
    context: JsonObject = field(default_factory=dict)
    direct_mapping_published: bool = False
    provider_attempted: bool = False
    retry: str = "Correct the input, then explicitly start a new request."
    trace_id: str | None = None

    @property
    def documentation(self) -> str:
        return "docs/llm_evidence_guide.md#diagnostics"


class RecommendationInputError(ExplorerError):
    """A whole request cannot establish its company, policy, or filing lineage."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(f"{diagnostic.code}: {diagnostic.fix}")


class ContextBuildError(Exception):
    """Internal typed compiler failure, converted to a per-target diagnostic."""

    def __init__(self, code: str, fix: str, **context: Any) -> None:
        self.diagnostic = Diagnostic(code, "compile", fix, context)
        super().__init__(code)


@dataclass(frozen=True)
class CompiledContext:
    packet_bytes: bytes
    fingerprint: str
    retained_group_ids: tuple[str, ...]
    original_selectors: tuple[CandidateSelector, ...]
    candidate_screening_policy_version: str
    omissions: tuple[JsonObject, ...]
    retention_trace: tuple[JsonObject, ...]

    def packet(self) -> JsonObject:
        import json

        value: JsonObject = json.loads(self.packet_bytes)
        return value


@dataclass(frozen=True)
class TargetRecommendation:
    target_metric_key: str
    status: Literal["resolved", "recommend", "abstain", "diagnostic"]
    context: CompiledContext | None = None
    recommendation: JsonObject | None = None
    diagnostic: Diagnostic | None = None


def safe_exception_context(exc: Exception) -> JsonObject:
    """Retain a usable code locator without raw messages, URLs or nested causes."""
    import traceback
    from pathlib import Path

    frames = traceback.extract_tb(exc.__traceback__)
    location = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
    return {"exception_type": type(exc).__name__, "source_location": location}
