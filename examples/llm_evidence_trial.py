"""Offline real-filing trial. Reads the source store and writes an isolated replay store."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

from lxml import etree

from sec_inline_financials.evidence_classification import REPORT_RULE_VERSION
from sec_inline_financials.evidence_ingestion import EvidenceIngestionService
from sec_inline_financials.mapping_service import DirectMappingService
from sec_inline_financials.recommendation_contracts import provider_messages, response_schema
from sec_inline_financials.recommendation_models import (
    CandidateSelector,
    ComponentIntent,
    RecommendationRequest,
    ScreeningPolicy,
    TargetCandidates,
)
from sec_inline_financials.recommendation_provider import ProviderAdapter, ProviderPolicy
from sec_inline_financials.recommendation_service import RecommendationService
from sec_inline_financials.storage.config import evidence_runtime_paths
from sec_inline_financials.storage.evidence_store import EvidenceStore
from sec_inline_financials.storage.fingerprints import canonical_json

MOCK_POLICY = ProviderPolicy(
    "provider-v1",
    "offline-mock",
    "one-utf8-byte-per-mock-token-v1",
    "mock-json-v1",
    1_000_000,
)


def mock_tokens(messages, schema, policy):
    """Exact for this offline mock serializer; these are not a live model's token counts."""
    request = {
        "messages": list(messages),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"strict": True, "schema": schema},
        },
        "model": policy.model_id,
        "max_output_tokens": policy.reserved_output_tokens,
    }
    return len(canonical_json(request).encode("utf-8"))


def mock_provider():
    def complete(messages, schema, policy):
        packet = json.loads(messages[1]["content"].split("\n", 1)[1].rsplit("\n", 1)[0])
        selected = next(
            (g for g in packet["candidate_groups"] if g["local_name"] == "AssetsNet"), None
        )
        if selected is None:
            return canonical_json(
                {
                    "target_metric_key": packet["target_metric_key"],
                    "decision": "abstain",
                    "candidate_group_id": None,
                    "evidence_ids": [],
                    "abstention_code": "no_supported_candidate",
                }
            )
        return canonical_json(
            {
                "target_metric_key": packet["target_metric_key"],
                "decision": "recommend",
                "candidate_group_id": selected["group_id"],
                "evidence_ids": [selected["properties_evidence_id"]],
            }
        )

    return ProviderAdapter(lambda schema, policy: True, mock_tokens, complete)


class OfflineGateway:
    def resolve_company(self, *args, **kwargs):
        raise RuntimeError("Offline trial does not discover filings.")

    def discover_annual_inline_filings(self, *args, **kwargs):
        raise RuntimeError("Offline only.")

    def discover_quarterly_inline_filings(self, *args, **kwargs):
        raise RuntimeError("Offline only.")


def replay(
    source: EvidenceStore,
    destination: EvidenceStore,
    source_root: Path,
    report_kinds=("annual",),
):
    """Recover exact QNames from hash-verified original XML, never from arcrole guesses."""
    inputs = ()
    for kind in report_kinds:
        selected = source.list_mapping_inputs("GLD", kind, REPORT_RULE_VERSION)
        if len(selected) != (5 if kind == "annual" else 12):
            raise RuntimeError("The GLD pilot requires complete selected filing windows.")
        inputs += selected
    originals = {s.accession: source.load_snapshot(s.snapshot_id) for s in inputs}
    first = next(iter(originals.values()))
    profile = replace(
        first.extraction_profile, extractor_version="retained-calculation-qname-replay-v1"
    )
    recovered = []

    class Processor:
        def extraction_profile(self):
            return profile

        def extract_evidence(self, company, filing, capture_area):
            old = originals[filing.accession]
            documents = {}
            trees = {}
            for document in old.source_documents:
                if document.captured_path:
                    path = (source_root / document.captured_path).resolve()
                    if not path.is_relative_to(source_root.resolve()):
                        raise RuntimeError("Retained source path escaped its root.")
                    content = path.read_bytes()
                    if hashlib.sha256(content).hexdigest() != document.content_hash:
                        raise RuntimeError("Retained source hash mismatch.")
                    output = Path(capture_area) / document.key
                    output.write_bytes(content)
                    documents[document.key] = replace(document, captured_path=str(output))
                    if document.document_kind.lower() == "linkbase":
                        trees[document.key] = etree.ElementTree(
                            etree.fromstring(
                                content, etree.XMLParser(resolve_entities=False, no_network=True)
                            )
                        )
                else:
                    documents[document.key] = document
            arcs = []
            for arc in old.calculation_relationships:
                tree = trees.get(arc.source_document_key)
                if tree is None or not arc.source_locator:
                    raise RuntimeError("A calculation arc lacks its retained original XML locator.")
                namespaces = {k: v for k, v in tree.getroot().nsmap.items() if k}
                nodes = tree.xpath(arc.source_locator, namespaces=namespaces)
                if len(nodes) != 1 or not isinstance(nodes[0], etree._Element):
                    raise RuntimeError("A calculation arc locator is not unambiguous.")
                node = nodes[0]
                link = node.getparent()
                if link is None or link.get("{http://www.w3.org/1999/xlink}role") != arc.role_uri:
                    raise RuntimeError(
                        "Retained extended-link role differs from stored provenance."
                    )
                if node.get("{http://www.w3.org/1999/xlink}arcrole") != arc.arcrole_uri:
                    raise RuntimeError(
                        "Retained calculation arcrole differs from stored provenance."
                    )
                link_name, arc_name = etree.QName(link), etree.QName(node)
                if arc.arc_namespace_uri and (
                    arc.arc_namespace_uri != arc_name.namespace
                    or arc.arc_local_name != arc_name.localname
                ):
                    raise RuntimeError("Retained arc QName contradicts stored evidence.")
                arcs.append(
                    replace(
                        arc,
                        link_namespace_uri=link_name.namespace,
                        link_local_name=link_name.localname,
                        arc_namespace_uri=arc_name.namespace,
                        arc_local_name=arc_name.localname,
                    )
                )
                recovered.append(
                    {
                        "accession": filing.accession,
                        "source_document_key": arc.source_document_key,
                        "source_locator": arc.source_locator,
                        "source_sha256": documents[arc.source_document_key].content_hash,
                        "relationship_order": arc.relationship_order,
                        "link_qname": str(link_name),
                        "arc_qname": str(arc_name),
                    }
                )
            return replace(
                old,
                source_documents=tuple(documents.values()),
                calculation_relationships=tuple(arcs),
                extraction_profile=profile,
            )

    outcome = EvidenceIngestionService(
        sec_client=OfflineGateway(),
        processor=Processor(),
        store=destination,
    ).ingest_selected_window(
        first.company,
        annual=[b.filing for b in originals.values() if b.filing.form == "10-K"],
        quarterly=[b.filing for b in originals.values() if b.filing.form == "10-Q"],
    )
    failed = [o for o in outcome.filings if o.status == "failed"]
    if failed:
        raise RuntimeError(str(failed))
    destination.publish_filing_window(
        first.company,
        annual=[b.filing for b in originals.values() if b.filing.form == "10-K"],
        quarterly=[b.filing for b in originals.values() if b.filing.form == "10-Q"],
        snapshot_ids={o.accession: o.snapshot_id for o in outcome.filings},
        next_check_date_10k=date(2030, 1, 1),
        next_check_date_10q=date(2030, 1, 1),
    )
    if not recovered:
        # Reused ingestion skips extraction; recheck the source XML for this audit report.
        processor = Processor()
        for old in originals.values():
            identity = "verify-qnames-" + old.filing.accession
            capture = destination.artifacts.stage_directory(identity)
            try:
                processor.extract_evidence(old.company, old.filing, capture)
            finally:
                destination.artifacts.cleanup_staging(identity)
    return recovered


def trial_requests(store, report_kinds=("annual",)):
    evaluations = tuple(
        DirectMappingService(store).evaluate_report_kind("GLD", kind) for kind in report_kinds
    )
    selected_inputs = tuple(
        (kind, store.list_mapping_inputs("GLD", kind, REPORT_RULE_VERSION)) for kind in report_kinds
    )
    bindings = tuple(b for _, items in selected_inputs for b in items)
    names = ("AssetsNet", "Assets", "FairValueNetAssetLiability")
    selectors = tuple(CandidateSelector("us-gaap", n) for n in names)
    request = RecommendationRequest(
        evaluations[0].company_id,
        "GLD",
        report_kinds,
        evaluations,
        selected_inputs,
        (TargetCandidates("equity", selectors),),
    )
    service = RecommendationService(store, mock_provider(), MOCK_POLICY)
    expanded = service.expand_selectors(request)["equity"]
    by_name = {v["selector"][1]: v["groups"] for v in expanded}
    broad = CandidateSelector("us-gaap", "AssetsNet")
    child = CandidateSelector("us-gaap", "Assets")
    policy = ScreeningPolicy(
        single_concept_aggregate=True,
        vetted_broader_selectors=(broad,),
        vetted_broader_groups=tuple((broad, g["group_id"]) for g in by_name["AssetsNet"]),
        component_intent=tuple(
            ComponentIntent(child, g["group_id"], "screenable") for g in by_name["Assets"]
        ),
        authority_source="reviewed-policy:GLD-equity-AssetsNet-v1",
        authority_reviewed=True,
    )
    return service, request, policy, bindings


def run(source_root: Path, pilot_root: Path):
    source_root = source_root.resolve()
    pilot_root = pilot_root.resolve()
    if (
        source_root == pilot_root
        or pilot_root.is_relative_to(source_root)
        or source_root.is_relative_to(pilot_root)
    ):
        raise ValueError("Choose a separate pilot root outside the source evidence tree.")
    pilot_root.mkdir(parents=True, exist_ok=True)
    source = EvidenceStore(source_root / "evidence.sqlite3", source_root)
    destination = EvidenceStore(pilot_root / "evidence.sqlite3", pilot_root)
    destination.initialize()
    start = time.perf_counter()
    recovered = replay(source, destination, source_root)
    preparation = time.perf_counter() - start
    service, request, policy, bindings = trial_requests(destination)
    start = time.perf_counter()
    unscreened = service.recommend(request)[0]
    screened = service.recommend(
        replace(request, targets=(replace(request.targets[0], screening=policy),))
    )[0]
    elapsed = time.perf_counter() - start
    for name, result in (("unscreened", unscreened), ("screened", screened)):
        if result.diagnostic:
            raise RuntimeError(f"{name}: {result.diagnostic.code}: {result.diagnostic.context}")
        (pilot_root / (name + ".json")).write_bytes(result.context.packet_bytes)
        (pilot_root / (name + "-ledger.json")).write_text(
            canonical_json(result.context.omissions), encoding="utf-8"
        )
    report = {
        "company": "GLD",
        "target": "equity",
        "source_accessions": [b.accession for b in bindings],
        "source_preparation_seconds": preparation,
        "two_trials_seconds": elapsed,
        "provider": "offline mock; no paid request or semantic-quality claim",
        "unscreened_bytes": len(unscreened.context.packet_bytes),
        "screened_bytes": len(screened.context.packet_bytes),
        "unscreened_mock_tokens": mock_tokens(
            provider_messages(unscreened.context.packet_bytes), response_schema(), MOCK_POLICY
        ),
        "screened_mock_tokens": mock_tokens(
            provider_messages(screened.context.packet_bytes), response_schema(), MOCK_POLICY
        ),
        "omissions": len(screened.context.omissions),
        "recommendation": screened.recommendation,
        "intermittent_marker_present": b"/0" in screened.context.packet_bytes,
        "retained_qname_provenance": recovered,
    }
    (pilot_root / "trial-report.json").write_text(canonical_json(report), encoding="utf-8")
    print(
        json.dumps({k: v for k, v in report.items() if k != "retained_qname_provenance"}, indent=2)
    )
    return report


def fixture_trial(pilot_root: Path):
    """A complete first result using the bundled real-data fixture, offline."""
    import zipfile

    fixture = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "recommendation"
    manifest = json.loads((fixture / "manifest.json").read_text(encoding="utf-8"))
    archive = fixture / "gld-runtime.zip"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != manifest["archive_sha256"]:
        raise RuntimeError("The sealed real-data fixture hash does not match.")
    pilot_root = pilot_root.resolve()
    marker = pilot_root / ".fixture-sha256"
    if not marker.exists():
        if (pilot_root / "evidence.sqlite3").exists():
            raise FileExistsError("Use a fresh directory for the fixture trial.")
        pilot_root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zipped:
            for name in zipped.namelist():
                if not (pilot_root / name).resolve().is_relative_to(pilot_root):
                    raise ValueError("Fixture path escapes its destination.")
            zipped.extractall(pilot_root)
        marker.write_text(digest, encoding="ascii")
    elif marker.read_text(encoding="ascii") != digest:
        raise RuntimeError("This pilot directory contains a different fixture.")
    store = EvidenceStore(pilot_root / "evidence.sqlite3", pilot_root)
    service, request, policy, _ = trial_requests(store)
    started = time.perf_counter()
    result = service.recommend(
        replace(request, targets=(replace(request.targets[0], screening=policy),))
    )[0]
    if result.diagnostic:
        raise RuntimeError(result.diagnostic.code)
    expected = (fixture / "gld-screened.json").read_bytes()
    if result.context.packet_bytes != expected:
        raise RuntimeError("Trial output differs from the sealed real-filing packet.")
    summary = {
        "status": result.status,
        "target_metric_key": result.target_metric_key,
        "packet_sha256": result.context.fingerprint,
        "packet_bytes": len(result.context.packet_bytes),
        "omissions": len(result.context.omissions),
        "candidate_group_id": result.recommendation["candidate_group_id"],
        "seconds_from_populated_store": time.perf_counter() - started,
        "provider": "offline mock",
    }
    print(json.dumps(summary, indent=2))
    return result


if __name__ == "__main__":
    paths = evidence_runtime_paths(os.environ)
    root = Path(os.environ.get("LLM_EVIDENCE_PILOT_DIR", ".cache/llm-evidence-pilot"))
    if os.environ.get("LLM_EVIDENCE_USE_FIXTURE") == "1":
        fixture_trial(Path(os.environ.get("LLM_EVIDENCE_PILOT_DIR", ".cache/llm-evidence-fixture")))
    else:
        run(paths.root, root)
