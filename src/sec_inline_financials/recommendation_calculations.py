"""Exact calculation networks, rendering, and nonselectable participant evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from sec_inline_financials.evidence_models import CalculationRelationshipRecord
from sec_inline_financials.recommendation_index import ARCROLES, EvidenceIndex, Group
from sec_inline_financials.recommendation_models import ContextBuildError, JsonObject
from sec_inline_financials.storage.fingerprints import canonical_json, sha256_text

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def decimal_text(text: str, field_name: str, accession: str, locator: str | None) -> str:
    context = dict(
        field_name=field_name,
        accession=accession,
        source_locator=locator,
        source_lexeme=(
            text
            if len(text) <= 128
            and (_NUMBER.fullmatch(text) or text.lower() in {"nan", "snan", "inf", "infinity"})
            else "[redacted]"
        ),
        source_lexeme_sha256=sha256_text(text),
    )
    if len(text) > 128:
        raise ContextBuildError(
            "calculation_numeric_out_of_bounds", "Re-extract bounded decimals.", **context
        )
    if not _NUMBER.fullmatch(text):
        raise ContextBuildError(
            "calculation_numeric_invalid", "Re-extract a finite ASCII decimal.", **context
        )
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ContextBuildError(
            "calculation_numeric_invalid", "Re-extract a finite ASCII decimal.", **context
        ) from exc
    sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int) or len(digits) > 128 or abs(exponent) > 512:
        raise ContextBuildError(
            "calculation_numeric_out_of_bounds", "Re-extract bounded decimals.", **context
        )
    if value == 0:
        return "0"
    significant = "".join(str(d) for d in digits).rstrip("0")
    adjusted = exponent + len(digits) - len(significant)
    position = len(significant) + adjusted
    length = (
        len(significant) + adjusted
        if adjusted >= 0
        else len(significant) + 1
        if position > 0
        else 2 - position + len(significant)
    ) + sign
    if length > 512:
        raise ContextBuildError(
            "calculation_numeric_out_of_bounds", "Re-extract bounded decimals.", **context
        )
    plain = format(value, "f")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain


def base_key(arc: CalculationRelationshipRecord) -> tuple[str, ...]:
    names = (
        arc.link_namespace_uri,
        arc.link_local_name,
        arc.arc_namespace_uri,
        arc.arc_local_name,
    )
    if not all(names):
        raise ContextBuildError(
            "calculation_base_set_identity_unavailable",
            "Re-extract exact link and arc QNames; do not infer them from the arcrole.",
            relationship_order=arc.relationship_order,
            source_locator=arc.source_locator,
        )
    return (arc.arcrole_uri, arc.role_uri, *(name or "" for name in names))


@dataclass
class Component:
    weights: set[str] = field(default_factory=set)
    orders: set[str] = field(default_factory=set)
    null_order: bool = False
    snapshots: set[int] = field(default_factory=set)


@dataclass
class Network:
    key: tuple[str, ...]
    components: dict[str, Component] = field(default_factory=dict)


class CalculationIndex:
    def __init__(self, index: EvidenceIndex) -> None:
        self.index = index
        self._cache: dict[str, tuple[Network, ...]] = {}

    def networks(self, group: Group) -> tuple[Network, ...]:
        if group.group_id in self._cache:
            return self._cache[group.group_id]
        relevant: set[tuple[str, ...]] = set()
        for sid in group.observations:
            for arc in self.index.snapshots[sid].bundle.calculation_relationships:
                if arc.arcrole_uri not in ARCROLES:
                    continue
                parent = self.index.concept_groups.get((sid, arc.parent_concept_key))
                child = self.index.concept_groups.get((sid, arc.child_concept_key))
                if group.group_id not in {parent, child}:
                    continue
                if parent is None or child is None:
                    raise ContextBuildError(
                        "context_coverage_unavailable", "Retain calculation endpoints."
                    )
                direction = "group-is-total" if parent == group.group_id else "group-is-component"
                relevant.add((*base_key(arc), direction, parent))
        networks = {key: Network(key) for key in relevant}
        for sid in group.observations:
            snapshot = self.index.snapshots[sid]
            for arc in snapshot.bundle.calculation_relationships:
                if arc.arcrole_uri not in ARCROLES:
                    continue
                parent = self.index.concept_groups.get((sid, arc.parent_concept_key))
                # Validate only networks participating in this candidate's evidence.
                for key, network in networks.items():
                    if parent != key[-1] or (arc.arcrole_uri, arc.role_uri) != key[:2]:
                        continue
                    if base_key(arc) != key[:6]:
                        continue
                    child = self.index.concept_groups.get((sid, arc.child_concept_key))
                    if child is None:
                        raise ContextBuildError(
                            "context_coverage_unavailable", "Retain calculation endpoints."
                        )
                    component = network.components.setdefault(child, Component())
                    component.weights.add(
                        decimal_text(
                            arc.exact_weight_text,
                            "exact_weight_text",
                            snapshot.binding.accession,
                            arc.source_locator,
                        )
                    )
                    if arc.exact_order_text is None:
                        component.null_order = True
                    else:
                        component.orders.add(
                            decimal_text(
                                arc.exact_order_text,
                                "exact_order_text",
                                snapshot.binding.accession,
                                arc.source_locator,
                            )
                        )
                    component.snapshots.add(sid)
        for network in networks.values():
            for gid, component in network.components.items():
                if len(component.weights) != 1:
                    raise ContextBuildError(
                        "calculation_weight_conflict",
                        "Review conflicting exact calculation weights.",
                        role_uri=network.key[1],
                        total_concept=network.key[-1],
                        component_concept=gid,
                        observed_weights=sorted(component.weights),
                        snapshot_accessions=sorted(
                            self.index.snapshots[sid].binding.accession
                            for sid in component.snapshots
                        ),
                    )
        result = tuple(
            sorted(
                networks.values(),
                key=lambda n: (
                    *n.key[:6],
                    0 if n.key[6] == "group-is-total" else 1,
                    self.index.groups[n.key[-1]].sort_key,
                ),
            )
        )
        self._cache[group.group_id] = result
        return result

    def render(self, group: Group) -> list[JsonObject]:
        rendered = []
        for network in self.networks(group):
            if not network.components:
                continue
            parts: list[JsonObject] = []
            for gid, component in network.components.items():
                orders = sorted(component.orders, key=Decimal)
                parts.append(
                    {
                        **self.index.groups[gid].participant(),
                        "weight": next(iter(component.weights)),
                        "order_values": orders,
                        "null_order_observed": component.null_order,
                        "display_order": orders[0] if orders else None,
                        "presence": "all"
                        if component.snapshots == set(group.observations)
                        else "some",
                    }
                )
            parts.sort(
                key=lambda p: (
                    p["display_order"] is None,
                    Decimal(p["display_order"]) if p["display_order"] is not None else Decimal(0),
                    self.index.groups[p["group_id"]].sort_key,
                    p["weight"],
                    p["source_concept_keys"][0],
                )
            )
            key = network.key
            total = self.index.groups[key[-1]].participant()
            preimage = {
                "arcrole_uri": key[0],
                "role_uri": key[1],
                "link_qname": {"namespace_uri": key[2], "local_name": key[3]},
                "arc_qname": {"namespace_uri": key[4], "local_name": key[5]},
                "direction": key[6],
                "total_group_id": key[-1],
                "components": [
                    {
                        name: part[name]
                        for name in (
                            "group_id",
                            "weight",
                            "order_values",
                            "null_order_observed",
                            "display_order",
                            "presence",
                        )
                    }
                    for part in parts
                ],
            }
            terms = [
                "("
                + p["weight"]
                + ("/0" if p["presence"] == "some" else "")
                + ") * "
                + p["local_name"]
                + "#"
                + p["group_id"]
                for p in parts
            ]
            rendered.append(
                {
                    "evidence_id": group.group_id
                    + ":calculation:"
                    + sha256_text(canonical_json(preimage)),
                    "arcrole_uri": key[0],
                    "role_uri": key[1],
                    "link_qname": f"{{{key[2]}}}{key[3]}",
                    "arc_qname": f"{{{key[4]}}}{key[5]}",
                    "direction": key[6],
                    "total": total,
                    "components": parts,
                    "display": total["local_name"]
                    + "#"
                    + total["group_id"]
                    + " = "
                    + " + ".join(terms),
                }
            )
        return rendered
