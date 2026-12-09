# Value: protects=real-filing packet bytes and exact omission provenance;
# fails_when=the compiler changes canonical bytes or borrows an arc/fact from another filing;
# why_new=this is the first sealed real-company compiler fixture; seam=none;
# no_claim=live model quality or a multi-company false-omission rate.
from __future__ import annotations

import hashlib
import json
import zipfile
from decimal import Decimal
from pathlib import Path

from lxml import etree

from examples.llm_evidence_trial import trial_requests
from sec_inline_financials.storage.evidence_store import EvidenceStore
from sec_inline_financials.storage.fingerprints import canonical_json

FIXTURE = Path(__file__).parent / "fixtures" / "recommendation"


def unpack(tmp_path):
    manifest = json.loads((FIXTURE / "manifest.json").read_text())
    archive = FIXTURE / "gld-runtime.zip"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == manifest["archive_sha256"]
    with zipfile.ZipFile(archive) as zipped:
        assert all(
            (tmp_path / name).resolve().is_relative_to(tmp_path.resolve())
            for name in zipped.namelist()
        )
        zipped.extractall(tmp_path)
    return EvidenceStore(tmp_path / "evidence.sqlite3", tmp_path)


def test_real_gld_sealed_packet_messages_and_ledger(tmp_path):
    store = unpack(tmp_path)
    service, request, policy, _ = trial_requests(store)
    from dataclasses import replace

    raw = service.recommend(request)[0]
    result = service.recommend(
        replace(request, targets=(replace(request.targets[0], screening=policy),))
    )[0]
    assert raw.status == result.status == "recommend"
    assert raw.context.packet_bytes == (FIXTURE / "gld-unscreened.json").read_bytes()
    assert result.context.packet_bytes == (FIXTURE / "gld-screened.json").read_bytes()
    assert (
        canonical_json(result.context.omissions)
        == (FIXTURE / "gld-screened-ledger.json").read_text()
    )
    assert len(result.context.packet_bytes) == 32590
    assert [g["local_name"] for g in result.context.packet()["candidate_groups"]] == [
        "AssetsNet",
        "FairValueNetAssetLiability",
    ]
    assert b"/0" in result.context.packet_bytes


def test_real_gld_every_omission_matches_original_xml_and_selected_facts(tmp_path):
    store = unpack(tmp_path)
    ledger = json.loads((FIXTURE / "gld-screened-ledger.json").read_text())
    omission = ledger[0]
    assert len(ledger) == 1 and omission["source_selector"] == ["us-gaap", "Assets"]
    assert len(omission["matched_evidence"]) == 5
    observed = set()
    xlink = "{http://www.w3.org/1999/xlink}"
    for match in omission["matched_evidence"]:
        sid = match["snapshot_id"]
        bundle = store.load_snapshot(sid)
        assert bundle.filing.accession == match["accession"]
        binding = next(
            b
            for b in store.list_mapping_inputs("GLD", "annual", "report-v2")
            if b.snapshot_id == sid
        )
        statuses = {
            v.fact_key: v
            for v in store.load_report_evaluation(binding.report_evaluation_id).statuses
        }
        facts = {o.key: o for o in bundle.observations}
        child = facts[match["component_fact_key"]]
        broader = facts[match["broader_fact_key"]]
        assert statuses[broader.key].evidence_role == "selected_primary"
        assert not child.is_nil and not broader.is_nil and child.is_numeric and broader.is_numeric
        assert child.validity_code >= 4 and broader.validity_code >= 4
        assert (
            not statuses[child.key].exclusion_reasons
            and not statuses[broader.key].exclusion_reasons
        )
        contexts = {c.key: c for c in bundle.contexts}
        units = {u.key: u for u in bundle.units}
        c, b = contexts[child.context_key], contexts[broader.context_key]
        assert (
            c.entity_scheme,
            c.entity_identifier,
            c.period_kind,
            c.period_start_date,
            c.period_end_date,
        ) == (
            b.entity_scheme,
            b.entity_identifier,
            b.period_kind,
            b.period_start_date,
            b.period_end_date,
        )
        assert {
            (m.side, m.namespace_uri, m.local_name) for m in units[child.unit_key].measures
        } == {(m.side, m.namespace_uri, m.local_name) for m in units[broader.unit_key].measures}
        relationship = match["relationship"]
        arc = next(
            a
            for a in bundle.calculation_relationships
            if a.relationship_order == relationship["relationship_order"]
            and a.parent_concept_key == broader.concept_key
            and a.child_concept_key == child.concept_key
        )
        assert Decimal(arc.exact_weight_text) > 0
        document = next(
            d for d in bundle.source_documents if d.key == relationship["source_document_key"]
        )
        content = (tmp_path / document.captured_path).read_bytes()
        assert hashlib.sha256(content).hexdigest() == document.content_hash
        tree = etree.ElementTree(
            etree.fromstring(content, etree.XMLParser(resolve_entities=False, no_network=True))
        )
        (node,) = tree.xpath(
            relationship["source_locator"],
            namespaces={k: v for k, v in tree.getroot().nsmap.items() if k},
        )
        assert str(etree.QName(node)) == f"{{{arc.arc_namespace_uri}}}{arc.arc_local_name}"
        assert (
            str(etree.QName(node.getparent()))
            == f"{{{arc.link_namespace_uri}}}{arc.link_local_name}"
        )
        assert node.get(xlink + "arcrole") == arc.arcrole_uri
        assert node.getparent().get(xlink + "role") == arc.role_uri
        assert Decimal(node.get("weight")) == Decimal(arc.exact_weight_text)
        locators = {
            v.get(xlink + "label"): v.get(xlink + "href")
            for v in node.getparent()
            if v.get(xlink + "type") == "locator"
        }
        assert locators[node.get(xlink + "from")].endswith("_AssetsNet")
        assert locators[node.get(xlink + "to")].endswith("_Assets")
        observed.add((sid, child.key))
        # Independently audit every usable component occurrence, including unmatched-scope risk.
        eligible = {
            (sid, o.key)
            for o in bundle.observations
            if o.concept_key == child.concept_key
            and not o.is_nil
            and o.is_numeric
            and o.validity_code is not None
            and o.validity_code >= 4
            and statuses[o.key].evidence_role not in {"excluded", "conflict_candidate"}
            and not statuses[o.key].exclusion_reasons
        }
        assert eligible == {(sid, child.key)}
    assert len(observed) == 5


# Value: protects=offline fixture trial refuses a directory containing an existing database;
# fails_when=fixture extraction overwrites another evidence store before checking the marker;
# why_new=existing real-fixture tests unpack into fresh directories only; seam=none;
# no_claim=archive authenticity beyond the existing sealed digest check.
def test_fixture_trial_refuses_existing_database_without_replacing_it(tmp_path):
    import pytest

    from examples.llm_evidence_trial import fixture_trial

    database = tmp_path / "evidence.sqlite3"
    database.write_bytes(b"existing user evidence")
    with pytest.raises(FileExistsError, match="fresh directory"):
        fixture_trial(tmp_path)
    assert database.read_bytes() == b"existing user evidence"
    assert not (tmp_path / ".fixture-sha256").exists()
