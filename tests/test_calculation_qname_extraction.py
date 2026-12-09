# Value: protects=exact link QName retention from Arelle's relationship API;
# fails_when=the extractor reads nonexistent modelLink instead of linkQname;
# why_new=legacy snapshots lack this identity; seam=none;
# no_claim=live SEC ingestion (uses the installed API's public accessor shape).
from types import SimpleNamespace

from arelle.ModelValue import QName

from sec_inline_financials.evidence_extraction import _detach_calculations
from sec_inline_financials.recommendation_index import ARCROLES


def test_calculation_extraction_uses_real_arelle_link_qname_accessor():
    namespace = "http://www.xbrl.org/2003/linkbase"
    relationship = SimpleNamespace(
        linkQname=QName("link", namespace, "calculationLink"),
        qname=QName("link", namespace, "calculationArc"),
        fromModelObject=SimpleNamespace(qname=QName("ex", "https://example.test", "Total")),
        toModelObject=SimpleNamespace(qname=QName("ex", "https://example.test", "Component")),
        linkrole="https://example.test/role",
        weight=1,
        order=1,
        objectIndex=1,
    )
    model = SimpleNamespace(
        relationshipSet=lambda role: SimpleNamespace(
            modelRelationships=[relationship] if role == ARCROLES[0] else []
        )
    )
    _, relationships, _ = _detach_calculations(model, {})
    assert relationships[0].link_namespace_uri == namespace
    assert relationships[0].link_local_name == "calculationLink"
    assert relationships[0].arc_local_name == "calculationArc"
