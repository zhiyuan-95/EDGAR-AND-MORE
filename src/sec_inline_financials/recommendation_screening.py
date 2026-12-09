"""Conservative target-specific screening; relationships alone never authorize omission."""

from __future__ import annotations

from decimal import Decimal

from sec_inline_financials.evidence_models import CalculationRelationshipRecord
from sec_inline_financials.recommendation_calculations import (
    CalculationIndex,
    base_key,
    decimal_text,
)
from sec_inline_financials.recommendation_index import ARCROLES, EvidenceIndex, Group
from sec_inline_financials.recommendation_models import (
    SCREENING_VERSION,
    CandidateSelector,
    ContextBuildError,
    JsonObject,
    ScreeningPolicy,
)
from sec_inline_financials.storage.fingerprints import canonical_json


def _policy(
    policy: ScreeningPolicy,
    expanded: dict[CandidateSelector, tuple[str, ...]],
    definition_version: str,
) -> tuple[set[str], set[str]]:
    if (
        policy.version != SCREENING_VERSION
        or policy.target_definition_version != definition_version
    ):
        raise ContextBuildError(
            "unsupported_version", "Use the current screening and target versions."
        )
    if len(set(policy.vetted_broader_selectors)) != len(policy.vetted_broader_selectors):
        raise ContextBuildError("invalid_screening_policy", "Remove duplicate vetted selectors.")
    if any(s not in expanded for s in policy.vetted_broader_selectors):
        raise ContextBuildError(
            "invalid_screening_policy", "Supply every vetted selector as a candidate."
        )
    pairs = policy.vetted_broader_groups
    if len(set(pairs)) != len(pairs):
        raise ContextBuildError("invalid_screening_policy", "Remove duplicate broader-group pairs.")
    vetted = {expanded[s][0] for s in policy.vetted_broader_selectors if len(expanded[s]) == 1}
    for selector, gid in pairs:
        if selector not in policy.vetted_broader_selectors or gid not in expanded.get(selector, ()):
            raise ContextBuildError(
                "invalid_screening_policy",
                "Use a group returned by this selector's preflight.",
                group_id=gid,
            )
        vetted.add(gid)
    intents: dict[str, str] = {}
    for intent in policy.component_intent:
        if (
            intent.group_id not in expanded.get(intent.selector, ())
            or intent.group_id in intents
            or intent.disposition not in {"screenable", "protected"}
        ):
            raise ContextBuildError(
                "invalid_screening_policy",
                "Supply one consistent intent per observed group.",
                group_id=intent.group_id,
            )
        intents[intent.group_id] = intent.disposition
    trusted = (
        policy.authority_reviewed is True
        and policy.authority_source is not None
        and policy.authority_source.startswith(("target-definition:", "reviewed-policy:"))
    )
    if not trusted or policy.single_concept_aggregate is not True:
        return set(), set()
    return vetted, {gid for gid, disposition in intents.items() if disposition == "screenable"}


def _positive_cycle(index: EvidenceIndex, sid: int, start: str, network: tuple[str, ...]) -> bool:
    """Check the complete same-snapshot base set, independently of omission policy."""
    snapshot = index.snapshots[sid]
    outgoing: dict[str, list[CalculationRelationshipRecord]] = {}
    for arc in snapshot.bundle.calculation_relationships:
        identity = (
            arc.arcrole_uri,
            arc.role_uri,
            arc.link_namespace_uri,
            arc.link_local_name,
            arc.arc_namespace_uri,
            arc.arc_local_name,
        )
        if identity == network:
            outgoing.setdefault(arc.parent_concept_key, []).append(arc)
    pending = [start]
    visited = set()
    while pending:
        parent = pending.pop()
        if parent in visited:
            continue
        visited.add(parent)
        for arc in outgoing.get(parent, []):
            weight = decimal_text(
                arc.exact_weight_text,
                "exact_weight_text",
                snapshot.binding.accession,
                arc.source_locator,
            )
            if Decimal(weight) <= 0:
                continue
            if arc.child_concept_key == start:
                return True
            pending.append(arc.child_concept_key)
    return False


def _proof(index: EvidenceIndex, component: Group, broader: Group) -> list[JsonObject] | None:
    proof: list[JsonObject] = []
    cycle_checks: dict[tuple[int, str, tuple[str, ...]], bool] = {}
    for sid, observations in sorted(component.observations.items()):
        snapshot = index.snapshots[sid]
        usable = sorted((o for o in observations if index.usable(sid, o)), key=lambda o: o.key)
        broader_facts = sorted(
            (o for o in broader.observations.get(sid, []) if index.usable(sid, o, broader=True)),
            key=lambda o: o.key,
        )
        for fact in usable:
            component_scope = index.fact_scope(sid, fact)
            if component_scope is None:
                return None
            component_context = index.contexts[sid][fact.context_key or ""]
            component_dimensions = index.dimension_tokens(sid, component_context)
            candidates = []
            for total in broader_facts:
                if component_scope != index.fact_scope(sid, total):
                    continue
                total_context = index.contexts[sid][total.context_key or ""]
                total_dimensions = index.dimension_tokens(sid, total_context)
                if total_dimensions and total_dimensions != component_dimensions:
                    continue
                for arc in snapshot.bundle.calculation_relationships:
                    if (
                        arc.arcrole_uri not in ARCROLES
                        or arc.child_concept_key != fact.concept_key
                        or arc.parent_concept_key != total.concept_key
                    ):
                        continue
                    weight = decimal_text(
                        arc.exact_weight_text,
                        "exact_weight_text",
                        snapshot.binding.accession,
                        arc.source_locator,
                    )
                    if Decimal(weight) <= 0:
                        continue
                    network = base_key(arc)
                    cycle_key = (sid, arc.child_concept_key, network)
                    if cycle_key not in cycle_checks:
                        cycle_checks[cycle_key] = _positive_cycle(
                            index, sid, arc.child_concept_key, network
                        )
                    if cycle_checks[cycle_key]:
                        return None
                    candidates.append(
                        {
                            "snapshot_id": sid,
                            "accession": snapshot.binding.accession,
                            "component_fact_key": fact.key,
                            "broader_fact_key": total.key,
                            "relationship": {
                                "network_identity": list(network),
                                "relationship_order": arc.relationship_order,
                                "parent_concept_key": arc.parent_concept_key,
                                "child_concept_key": arc.child_concept_key,
                                "source_document_key": arc.source_document_key,
                                "source_locator": arc.source_locator,
                            },
                            "compared_scope": {
                                "entity_scheme": component_scope[0],
                                "entity_identifier": component_scope[1],
                                "period_kind": component_scope[2],
                                "period_start_date": component_scope[3],
                                "period_end_date": component_scope[4],
                                "unit_measures": component_scope[5],
                                "component_dimensions": sorted(component_dimensions),
                                "broader_dimensions": sorted(total_dimensions),
                            },
                        }
                    )
            if not candidates:
                return None
            proof.append(min(candidates, key=canonical_json))
    return proof or None


def screen_groups(
    index: EvidenceIndex,
    calculations: CalculationIndex,
    expanded: dict[CandidateSelector, tuple[str, ...]],
    policy: ScreeningPolicy,
    definition_version: str,
) -> tuple[tuple[Group, ...], tuple[JsonObject, ...], tuple[JsonObject, ...]]:
    candidates = tuple(
        sorted(
            (index.groups[gid] for gids in expanded.values() for gid in gids),
            key=lambda g: g.sort_key,
        )
    )
    vetted, screenable = _policy(policy, expanded, definition_version)
    # Validate conflicts before a positive arc can be used as omission evidence.
    for group in candidates:
        calculations.networks(group)
    eligible: dict[str, dict[str, list[JsonObject]]] = {}
    for component in candidates:
        if component.group_id not in screenable:
            continue
        for broader in candidates:
            if broader.group_id not in vetted or broader is component:
                continue
            proof = _proof(index, component, broader)
            if proof:
                eligible.setdefault(component.group_id, {})[broader.group_id] = proof
    omissions = []
    retained = []
    trace = []
    for group in candidates:
        choices = eligible.get(group.group_id, {})
        # A candidate that is itself omitted cannot justify a further omission.
        safe = [gid for gid in choices if gid not in eligible]
        if len(choices) == 1 and len(safe) == 1:
            gid = safe[0]
            matches = choices[gid]
            omissions.append(
                {
                    "group_id": group.group_id,
                    "source_selector": [group.selector.concept_scope, group.selector.local_name],
                    "reason_code": "evidenced_breakdown",
                    "broader_group_id": gid,
                    "supporting_snapshot_ids": sorted({m["snapshot_id"] for m in matches}),
                    "matched_evidence": sorted(matches, key=canonical_json),
                    "authority_source": policy.authority_source,
                    "candidate_screening_policy_version": policy.version,
                }
            )
        else:
            retained.append(group)
            trace.append(
                {
                    "group_id": group.group_id,
                    "reason_code": (
                        "ambiguous_chain"
                        if choices
                        else "unknown_or_protected_intent"
                        if group.group_id not in screenable
                        else "breakdown_not_proven"
                    ),
                }
            )
    return tuple(retained), tuple(omissions), tuple(trace)
