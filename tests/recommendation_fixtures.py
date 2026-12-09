from __future__ import annotations

from dataclasses import replace
from datetime import date

from arelle.XmlValidateConst import VALID

from sec_inline_financials.evidence_models import (
    CalculationNetworkRecord,
    CalculationRelationshipRecord,
    ConceptLabelRecord,
    ConceptRecord,
    ContextDimensionRecord,
    ContextRecord,
    CoverageManifest,
    ExtractionProfile,
    FactReportStatus,
    FilingEvidenceBundle,
    ObservationRecord,
    ReportEvaluation,
    SourceDocumentRecord,
    UnitMeasureRecord,
    UnitRecord,
)
from sec_inline_financials.mapping_models import MappingSnapshotInput
from sec_inline_financials.models import Company, Filing
from sec_inline_financials.recommendation_index import ARCROLES, EvidenceIndex
from sec_inline_financials.recommendation_models import (
    CandidateSelector,
    ComponentIntent,
    ScreeningPolicy,
    SnapshotEvidence,
    TargetCandidates,
)

COMPANY = Company("TEST", "0000000001", "Fixture Company")
NS = "https://example.test/2025"
LINK = "http://www.xbrl.org/2003/linkbase"
NAMES = ("Aggregate", "Breakdown", "Independent")
SELECTORS = tuple(CandidateSelector("company-extension", n) for n in NAMES)


def snapshot(sid: int = 1, *, dimension: bool = True) -> SnapshotEvidence:
    year = 2026 - sid
    end = date(year, 12, 31)
    filing = Filing(
        f"0000000001-{year % 100:02}-000001",
        date(year + 1, 2, 1),
        end,
        "10-K",
        "annual.htm",
        "https://example.test/filing/annual.htm",
        COMPANY.cik,
        COMPANY.cik,
    )
    concepts = tuple(
        ConceptRecord(
            f"{{{NS}}}{name}",
            NS,
            name,
            "ex:" + name,
            "defined",
            "http://www.xbrl.org/2003/instance",
            "monetaryItemType",
            "duration",
            "credit",
            True,
            False,
            "schema",
        )
        for name in NAMES
    )
    dimensions = (
        (
            ContextDimensionRecord(
                1,
                "http://fasb.org/us-gaap/2025",
                "ProductAxis",
                "explicit",
                "segment",
                explicit_member_namespace_uri="http://fasb.org/us-gaap/2025",
                explicit_member_local_name="ProductMember",
            ),
        )
        if dimension
        else ()
    )
    contexts = tuple(
        ContextRecord(
            name,
            i,
            "instance",
            "/" + name,
            "<context/>",
            "duration",
            entity_scheme="https://www.sec.gov/CIK",
            entity_identifier=COMPANY.cik,
            period_start_date=date(year, 1, 1),
            period_end_date=end,
            dimensions=dimensions if name == "Breakdown" else (),
        )
        for i, name in enumerate(NAMES)
    )
    observations = tuple(
        ObservationRecord(
            name,
            i,
            "recognized",
            "item",
            "instance",
            "/" + name,
            False,
            VALID,
            "valid",
            concept_key=concept.key,
            context_key=name,
            unit_key="USD",
            top_level_order=i,
            typed_value_kind="decimal",
            typed_value_text="0" if name == "Independent" else "100",
            is_numeric=True,
        )
        for i, (name, concept) in enumerate(zip(NAMES, concepts, strict=True))
    )
    arcs = tuple(
        CalculationRelationshipRecord(
            ARCROLES[0],
            "https://example.test/role",
            i,
            concepts[0].key,
            concepts[i + 1].key,
            weight,
            str(i + 1),
            link_namespace_uri=LINK,
            link_local_name="calculationLink",
            arc_namespace_uri=LINK,
            arc_local_name="calculationArc",
            source_document_key="calculation",
            source_locator="/arc/" + str(i),
        )
        for i, weight in enumerate(("1", "-1"))
    )
    bundle = FilingEvidenceBundle(
        COMPANY,
        filing,
        COMPANY.name,
        COMPANY.ticker,
        year,
        "FY",
        None,
        None,
        (
            SourceDocumentRecord(
                "schema", "https://example.test/filing/company.xsd", "schema", "retained_original"
            ),
            SourceDocumentRecord(
                "labels", "https://example.test/filing/labels.xml", "linkbase", "retained_original"
            ),
        ),
        concepts,
        tuple(
            ConceptLabelRecord(
                c.key, LINK.replace("linkbase", "role/label"), "en-US", c.local_name, i, "labels"
            )
            for i, c in enumerate(concepts)
        ),
        contexts,
        (
            UnitRecord(
                "USD",
                1,
                "instance",
                "/unit",
                "<unit/>",
                measures=(
                    UnitMeasureRecord(
                        "numerator", 1, "http://www.xbrl.org/2003/iso4217", "USD", "iso:USD"
                    ),
                ),
            ),
        ),
        observations,
        (),
        (),
        tuple(
            CalculationNetworkRecord(
                role, "extracted" if i == 0 else "extracted_empty", len(arcs) if i == 0 else 0
            )
            for i, role in enumerate(ARCROLES)
        ),
        arcs,
        ExtractionProfile("0.1.0", "fixture", "2.41", (), "fixture", (), "evidence-v3"),
        CoverageManifest(3, 0, 3, 0, 0, 0, 3, 1, 0, len(arcs), 2),
        "{}",
    )
    binding = MappingSnapshotInput(
        sid,
        sid,
        filing.accession,
        "10-K",
        end,
        sid,
        "payload-" + str(sid),
        sid,
        "report-v2",
        COMPANY.cik,
    )
    evaluation = ReportEvaluation(
        "annual",
        "report-v2",
        end,
        tuple(
            FactReportStatus(
                n, "dimensional" if n == "Breakdown" and dimension else "selected_primary"
            )
            for n in NAMES
        ),
    )
    return SnapshotEvidence(binding, bundle, evaluation)


def target(index: EvidenceIndex, *, screened: bool = True) -> TargetCandidates:
    expanded = index.expand(SELECTORS)
    policy = ScreeningPolicy(
        single_concept_aggregate=screened,
        vetted_broader_selectors=(SELECTORS[0],),
        component_intent=(
            ComponentIntent(SELECTORS[1], expanded[SELECTORS[1]][0], "screenable"),
            ComponentIntent(SELECTORS[2], expanded[SELECTORS[2]][0], "protected"),
        ),
        authority_source="reviewed-policy:fixture-v1",
        authority_reviewed=True,
    )
    return TargetCandidates("operating_income", SELECTORS, policy)


def altered(s: SnapshotEvidence, **kwargs: object) -> SnapshotEvidence:
    return replace(s, bundle=replace(s.bundle, **kwargs))


def stored_case(tmp_path, *, annual_count=5, quarterly_count=0, reported_on=()):
    """Use the real ingestion, artifact, classification, SQLite and Direct Mapping paths."""
    import hashlib
    from datetime import timedelta
    from pathlib import Path

    from sec_inline_financials.evidence_ingestion import EvidenceIngestionService
    from sec_inline_financials.mapping_service import DirectMappingService
    from sec_inline_financials.recommendation_models import RecommendationRequest
    from sec_inline_financials.storage.evidence_store import EvidenceStore

    samples = []
    for i in range(annual_count + quarterly_count):
        sample = snapshot(i + 1, dimension=False)
        bundle = sample.bundle
        if i >= annual_count:
            q = i - annual_count
            year = 2025 - q // 3
            month = 3 * (q % 3 + 1)
            end = date(year, month, 30 if month in {6, 9} else 31)
            filing = replace(
                bundle.filing,
                form="10-Q",
                report_date=end,
                filing_date=end + timedelta(days=30),
                accession=f"0000000001-{year % 100:02}-000{q + 100:03}",
            )
            bundle = replace(
                bundle,
                filing=filing,
                fiscal_year=year,
                fiscal_period="Q" + str(q % 3 + 1),
                contexts=tuple(
                    replace(c, period_start_date=date(year, month - 2, 1), period_end_date=end)
                    for c in bundle.contexts
                ),
            )
        if i + 1 in reported_on:
            concept = replace(
                bundle.concepts[0],
                key="{http://fasb.org/us-gaap/2025}OperatingIncomeLoss",
                namespace_uri="http://fasb.org/us-gaap/2025",
                local_name="OperatingIncomeLoss",
            )
            observation = replace(
                bundle.observations[0],
                key="direct-zero",
                source_order=10,
                concept_key=concept.key,
                typed_value_text="0",
                context_key="Aggregate",
            )
            bundle = replace(
                bundle,
                concepts=(*bundle.concepts, concept),
                observations=(*bundle.observations, observation),
                coverage_manifest=replace(
                    bundle.coverage_manifest, recognized_fact_count=4, numeric_count=4
                ),
            )
        samples.append(bundle)
    store = EvidenceStore(tmp_path / "evidence.sqlite3", tmp_path / "artifacts")
    store.initialize()
    profile = samples[0].extraction_profile

    class Processor:
        def extraction_profile(self):
            return profile

        def extract_evidence(self, company, filing, capture_area):
            bundle = next(b for b in samples if b.filing == filing)
            docs = (
                *bundle.source_documents,
                SourceDocumentRecord("instance", filing.url, "inlineXBRL", "retained_original"),
                SourceDocumentRecord(
                    "calculation",
                    "https://example.test/filing/calc.xml",
                    "linkbase",
                    "retained_original",
                ),
            )
            captured = []
            for doc in docs:
                content = ("<fixture kind='" + doc.key + "'/>").encode()
                path = Path(capture_area) / (doc.key + ".xml")
                path.write_bytes(content)
                captured.append(
                    replace(
                        doc,
                        captured_path=str(path),
                        content_hash=hashlib.sha256(content).hexdigest(),
                        byte_size=len(content),
                    )
                )
            return replace(
                bundle,
                source_documents=tuple(captured),
                coverage_manifest=replace(
                    bundle.coverage_manifest, source_document_count=len(captured)
                ),
            )

    service = EvidenceIngestionService(sec_client=object(), processor=Processor(), store=store)
    annual = [b.filing for b in samples if b.filing.form == "10-K"]
    quarterly = [b.filing for b in samples if b.filing.form == "10-Q"]
    outcome = service.ingest_selected_window(COMPANY, annual=annual, quarterly=quarterly)
    assert all(o.status == "stored" for o in outcome.filings), outcome
    store.publish_filing_window(
        COMPANY,
        annual=annual,
        quarterly=quarterly,
        snapshot_ids={o.accession: o.snapshot_id for o in outcome.filings},
        next_check_date_10k=date(2030, 1, 1),
        next_check_date_10q=date(2030, 1, 1),
    )
    kinds = tuple(k for k, filings in (("annual", annual), ("quarterly", quarterly)) if filings)
    refs = (
        tuple(DirectMappingService(store).evaluate_report_kind(COMPANY.ticker, k) for k in kinds)
        if annual_count == 5
        else ()
    )
    bindings = tuple((k, store.list_mapping_inputs(COMPANY.ticker, k, "report-v2")) for k in kinds)
    request = RecommendationRequest(
        1, COMPANY.ticker, kinds, refs, bindings, (TargetCandidates("operating_income", SELECTORS),)
    )
    return store, request
