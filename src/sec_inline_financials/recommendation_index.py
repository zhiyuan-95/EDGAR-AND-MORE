"""Shared exact identity and request-local indexes used by the compiler and preflight."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from arelle.XmlValidateConst import VALID

from sec_inline_financials.evidence_models import (
    ConceptRecord,
    ContextRecord,
    ObservationRecord,
    SourceDocumentRecord,
)
from sec_inline_financials.mapping_rules import namespace_family
from sec_inline_financials.recommendation_models import (
    CandidateSelector,
    ContextBuildError,
    JsonObject,
    SnapshotEvidence,
)
from sec_inline_financials.storage.fingerprints import canonical_json, sha256_text

PROPERTY_FIELDS = (
    "data_type_namespace_uri",
    "data_type_local_name",
    "period_type",
    "balance",
    "is_numeric",
    "is_abstract",
)
ARCROLES = (
    "http://www.xbrl.org/2003/arcrole/summation-item",
    "https://xbrl.org/2023/arcrole/summation-item",
)


def scalar(value: object) -> tuple[int, object]:
    return (0, "") if value is None else (1, value)


def owned(document: SourceDocumentRecord, snapshot: SnapshotEvidence) -> bool:
    source = urlsplit(document.original_uri)
    filing = urlsplit(snapshot.bundle.filing.url)
    directory = filing.path.rsplit("/", 1)[0] + "/"
    return (
        source.scheme == filing.scheme
        and source.netloc.lower() == filing.netloc.lower()
        and source.path.startswith(directory)
        and not any(part in {".", ".."} for part in source.path.split("/"))
        and document.retention_kind == "retained_original"
    )


def standard_scope(namespace: str) -> str | None:
    family = namespace_family(namespace)
    if family:
        return family
    uri = urlsplit(namespace)
    if uri.scheme not in {"http", "https"} or uri.query or uri.fragment:
        return None
    host = uri.netloc.lower()
    path = uri.path.rstrip("/")
    if host == "xbrl.sec.gov" and re.fullmatch(r"/dei/[^/]+", path):
        return "dei"
    if host in {"fasb.org", "xbrl.sec.gov"} and re.fullmatch(r"/srt/[^/]+", path):
        return "srt"
    return None


def scope(concept: ConceptRecord, snapshot: SnapshotEvidence) -> str:
    family = standard_scope(concept.namespace_uri)
    if family:
        return family
    document = next(
        (d for d in snapshot.bundle.source_documents if d.key == concept.source_document_key), None
    )
    if document and document.document_kind.lower() == "schema" and owned(document, snapshot):
        return "company-extension"
    return "exact:" + concept.namespace_uri


@dataclass
class Group:
    key: JsonObject
    group_id: str
    sources: set[str] = field(default_factory=set)
    observations: dict[int, list[ObservationRecord]] = field(default_factory=dict)

    @property
    def selector(self) -> CandidateSelector:
        return CandidateSelector(self.key["concept_scope"], self.key["local_name"])

    @property
    def sort_key(self) -> tuple[object, ...]:
        return (
            self.key["concept_scope"],
            self.key["local_name"],
            *(scalar(self.key[name]) for name in PROPERTY_FIELDS),
            self.group_id,
        )

    def participant(self) -> JsonObject:
        return {
            "group_id": self.group_id,
            "concept_scope": self.key["concept_scope"],
            "local_name": self.key["local_name"],
            "concept_properties": {name: self.key[name] for name in PROPERTY_FIELDS},
            "source_concept_keys": sorted(self.sources),
        }


class EvidenceIndex:
    """All dictionaries are private request-local projections, never a context cache."""

    def __init__(self, company_id: int, snapshots: tuple[SnapshotEvidence, ...]) -> None:
        self.snapshots = {s.binding.snapshot_id: s for s in snapshots}
        self.concepts = {
            s.binding.snapshot_id: {c.key: c for c in s.bundle.concepts} for s in snapshots
        }
        self.contexts = {
            s.binding.snapshot_id: {c.key: c for c in s.bundle.contexts} for s in snapshots
        }
        self.units = {s.binding.snapshot_id: {u.key: u for u in s.bundle.units} for s in snapshots}
        self.statuses = {
            s.binding.snapshot_id: {v.fact_key: v for v in s.evaluation.statuses} for s in snapshots
        }
        self.conflicts = {
            s.binding.snapshot_id: {
                key
                for issue in s.evaluation.reconciliation_issues
                for key in issue.candidate_fact_keys
            }
            for s in snapshots
        }
        self.groups: dict[str, Group] = {}
        self.concept_groups: dict[tuple[int, str], str] = {}
        for snapshot in snapshots:
            sid = snapshot.binding.snapshot_id
            for concept in snapshot.bundle.concepts:
                key = {
                    "company_id": company_id,
                    "concept_scope": scope(concept, snapshot),
                    "local_name": concept.local_name,
                    **{name: getattr(concept, name) for name in PROPERTY_FIELDS},
                }
                gid = "cg_" + sha256_text(canonical_json(key))
                group = self.groups.setdefault(gid, Group(key, gid))
                group.sources.add(concept.key)
                self.concept_groups[sid, concept.key] = gid
            for observation in snapshot.bundle.observations:
                if (
                    observation.observation_origin != "recognized"
                    or observation.fact_kind != "item"
                ):
                    continue
                observed_gid = self.concept_groups.get((sid, observation.concept_key or ""))
                if observed_gid:
                    self.groups[observed_gid].observations.setdefault(sid, []).append(observation)

    def expand(
        self, selectors: tuple[CandidateSelector, ...]
    ) -> dict[CandidateSelector, tuple[str, ...]]:
        groups = sorted(self.groups.values(), key=lambda g: g.sort_key)
        return {
            selector: tuple(g.group_id for g in groups if g.selector == selector and g.observations)
            for selector in sorted(set(selectors))
        }

    def coverage(self, groups: tuple[Group, ...]) -> None:
        versions = {
            s.bundle.extraction_profile.serialization_version for s in self.snapshots.values()
        }
        if len(versions) != 1 or not versions <= {"evidence-v1", "evidence-v2", "evidence-v3"}:
            raise ContextBuildError(
                "context_coverage_unavailable", "Use comparable evidence versions."
            )
        for sid, snapshot in self.snapshots.items():
            for arcrole in ARCROLES:
                records = [
                    n for n in snapshot.bundle.calculation_networks if n.arcrole_uri == arcrole
                ]
                if len(records) != 1 or records[0].extraction_status not in {
                    "extracted",
                    "extracted_empty",
                }:
                    raise ContextBuildError(
                        "context_coverage_unavailable",
                        "Extract both registered calculation networks.",
                        snapshot_id=sid,
                        arcrole_uri=arcrole,
                    )
                count = sum(
                    a.arcrole_uri == arcrole for a in snapshot.bundle.calculation_relationships
                )
                if records[0].relationship_count != count or (
                    records[0].extraction_status == "extracted_empty" and count
                ):
                    raise ContextBuildError(
                        "context_coverage_unavailable",
                        "Repair inconsistent calculation coverage.",
                        snapshot_id=sid,
                    )
            for group in groups:
                for observation in group.observations.get(sid, []):
                    context = self.contexts[sid].get(observation.context_key or "")
                    if context is None:
                        raise ContextBuildError(
                            "context_coverage_unavailable",
                            "Retain a referenced fact context.",
                            snapshot_id=sid,
                            group_id=group.group_id,
                        )
                    for dimension in context.dimensions:
                        if dimension.member_kind == "unresolved":
                            raise ContextBuildError(
                                "context_coverage_unavailable",
                                "Resolve the dimensional member.",
                                snapshot_id=sid,
                                group_id=group.group_id,
                                context_key=context.key,
                                axis=f"{{{dimension.axis_namespace_uri}}}{dimension.axis_local_name}",
                                source_order=dimension.source_order,
                            )

    def usable(self, sid: int, observation: ObservationRecord, *, broader: bool = False) -> bool:
        status = self.statuses[sid].get(observation.key)
        if (
            observation.is_nil
            or observation.is_numeric is not True
            or observation.validity_code is None
            or observation.validity_code < VALID
            or observation.numeric_conversion_error
            or observation.key in self.conflicts[sid]
            or status is None
            or status.exclusion_reasons
            or status.evidence_role in {"excluded", "conflict_candidate"}
            or (broader and status.evidence_role != "selected_primary")
        ):
            return False
        try:
            return Decimal(observation.typed_value_text or "").is_finite()
        except InvalidOperation:
            return False

    def fact_scope(self, sid: int, fact: ObservationRecord) -> tuple[object, ...] | None:
        context = self.contexts[sid].get(fact.context_key or "")
        unit = self.units[sid].get(fact.unit_key or "")
        if (
            context is None
            or unit is None
            or not unit.measures
            or not context.entity_scheme
            or not context.entity_identifier
            or context.period_kind not in {"instant", "duration"}
            or context.period_end_date is None
            or (context.period_kind == "duration" and context.period_start_date is None)
        ):
            return None
        measures = tuple(sorted((m.side, m.namespace_uri, m.local_name) for m in unit.measures))
        return (
            context.entity_scheme,
            context.entity_identifier,
            context.period_kind,
            context.period_start_date,
            context.period_end_date,
            measures,
        )

    def dimension_tokens(self, sid: int, context: ContextRecord) -> dict[str, str]:
        def normalize(namespace: str, local: str, key: str | None) -> str:
            concept = self.concepts[sid].get(key or "")
            normalized = (
                scope(concept, self.snapshots[sid])
                if concept
                else (standard_scope(namespace) or "exact:" + namespace)
            )
            return normalized + ":" + local

        result: dict[str, str] = {}
        for d in context.dimensions:
            axis = normalize(d.axis_namespace_uri, d.axis_local_name, d.axis_concept_key)
            source_axis = f"{{{d.axis_namespace_uri}}}{d.axis_local_name}"
            if d.member_kind == "typed" and d.typed_hash:
                result[axis + "=typed:" + d.typed_hash] = source_axis + "=typed:" + d.typed_hash
            elif (
                d.member_kind == "explicit"
                and d.explicit_member_namespace_uri
                and d.explicit_member_local_name
            ):
                member = normalize(
                    d.explicit_member_namespace_uri,
                    d.explicit_member_local_name,
                    d.member_concept_key,
                )
                result[axis + "=" + member] = (
                    source_axis
                    + f"={{{d.explicit_member_namespace_uri}}}{d.explicit_member_local_name}"
                )
            else:
                raise ContextBuildError(
                    "context_coverage_unavailable",
                    "Resolve the complete dimension identity.",
                    snapshot_id=sid,
                    context_key=context.key,
                )
        return result
