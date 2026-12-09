"""Pure mapping-context-v1 compiler. This module performs no IO or model calls."""

from __future__ import annotations

from collections import defaultdict

from sec_inline_financials.recommendation_calculations import CalculationIndex
from sec_inline_financials.recommendation_index import EvidenceIndex, Group, owned, standard_scope
from sec_inline_financials.recommendation_models import (
    CONTEXT_VERSION,
    CompiledContext,
    ContextBuildError,
    JsonObject,
    TargetCandidates,
)
from sec_inline_financials.recommendation_screening import screen_groups
from sec_inline_financials.storage.fingerprints import canonical_json, sha256_text

LABEL_ROLES = {
    "standard": "http://www.xbrl.org/2003/role/label",
    "total": "http://www.xbrl.org/2003/role/totalLabel",
    "documentation": "http://www.xbrl.org/2003/role/documentation",
}


def _labels(index: EvidenceIndex, group: Group) -> JsonObject:
    result: JsonObject = {role: None for role in LABEL_ROLES}
    snapshots = sorted(
        (index.snapshots[sid] for sid in group.observations),
        key=lambda s: (s.bundle.filing.filing_date, s.binding.accession.encode("utf-8")),
        reverse=True,
    )
    for snapshot in snapshots:
        sid = snapshot.binding.snapshot_id
        documents = {d.key: d for d in snapshot.bundle.source_documents}
        for name, uri in LABEL_ROLES.items():
            if result[name] is not None:
                continue
            eligible = []
            for label in snapshot.bundle.concept_labels:
                if label.role_uri != uri or not label.label_text.strip():
                    continue
                if index.concept_groups.get((sid, label.concept_key)) != group.group_id:
                    continue
                language = label.language.strip().lower()
                document = documents.get(label.source_document_key or "")
                if language not in {"en-us", "en"} or document is None:
                    continue
                is_owned = owned(document, snapshot)
                concept = index.concepts[sid][label.concept_key]
                external_standard = (
                    document.retention_kind == "external_dependency_reference"
                    and standard_scope(concept.namespace_uri) is not None
                )
                if not is_owned and not external_standard:
                    continue
                eligible.append(
                    (
                        0 if is_owned else 1,
                        0 if language == "en-us" else 1,
                        label.source_order,
                        document.key.encode("utf-8"),
                        label.label_text.strip().encode("utf-8"),
                        label.label_text.strip(),
                    )
                )
            if eligible:
                result[name] = {
                    "evidence_id": group.group_id + ":label:" + name,
                    "text": min(eligible)[-1],
                }
    return result


def _dimensions(index: EvidenceIndex, group: Group) -> list[JsonObject]:
    sources: dict[str, set[str]] = defaultdict(set)
    presence: dict[str, set[int]] = defaultdict(set)
    for sid, observations in group.observations.items():
        for observation in observations:
            context = index.contexts[sid][observation.context_key or ""]
            for token, source in index.dimension_tokens(sid, context).items():
                sources[token].add(source)
                presence[token].add(sid)
    return [
        {
            "evidence_id": group.group_id + ":dimension:" + sha256_text(token),
            "display": ("" if presence[token] == set(group.observations) else "(1/0) ") + token,
            "source_dimension_keys": sorted(sources[token]),
        }
        for token in sorted(sources)
    ]


def compile_context(
    index: EvidenceIndex,
    target: TargetCandidates,
    *,
    ticker: str,
    definition_version: str,
    report_kinds: tuple[str, ...],
    missing_lineage: tuple[JsonObject, ...],
) -> CompiledContext:
    """Compile supplied selectors only; omit only a proven target-specific breakdown."""
    expanded = index.expand(target.selectors)
    observed = tuple(index.groups[gid] for gids in expanded.values() for gid in gids)
    if not observed:
        raise ContextBuildError(
            "no_candidate_evidence", "Supply selectors with recognized item facts."
        )
    unmatched = [s for s, groups in expanded.items() if not groups]
    if unmatched:
        raise ContextBuildError(
            "candidate_not_found",
            "Use the selector-expansion preflight to correct the selector.",
            selectors=[[s.concept_scope, s.local_name] for s in unmatched],
        )
    index.coverage(observed)
    calculations = CalculationIndex(index)
    retained, omissions, trace = screen_groups(
        index,
        calculations,
        expanded,
        target.screening,
        definition_version,
    )
    groups = []
    for group in retained:
        groups.append(
            {
                **group.participant(),
                "properties_evidence_id": group.group_id + ":properties",
                "labels": _labels(index, group),
                "dimensions": _dimensions(index, group),
                "calculation_relationships": calculations.render(group),
            }
        )
    packet = {
        "schema_version": CONTEXT_VERSION,
        "company_id": observed[0].key["company_id"],
        "ticker": ticker.strip().upper(),
        "target_metric_key": target.target_metric_key,
        "target_definition_version": definition_version,
        "report_kinds": list(report_kinds),
        "missing_lineage": list(missing_lineage),
        "candidate_groups": groups,
    }
    text = canonical_json(packet)
    encoded = text.encode("utf-8")
    if len(encoded) > 65_536:
        raise ContextBuildError(
            "context_too_large",
            "Supply fewer candidates; never truncate a packet.",
            actual_bytes=len(encoded),
            maximum_bytes=65_536,
        )
    return CompiledContext(
        packet_bytes=encoded,
        fingerprint=sha256_text(text),
        retained_group_ids=tuple(g.group_id for g in retained),
        original_selectors=tuple(expanded),
        candidate_screening_policy_version=target.screening.version,
        omissions=omissions,
        retention_trace=trace,
    )
