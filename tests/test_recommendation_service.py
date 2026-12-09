# Value: protects=Direct Mapping first, exact current lineage and one-load company requests;
# fails_when=resolved zero reaches a model or a changed filing window hands off stale output;
# why_new=the recommendation coordinator is new; seam=none;
# no_claim=SEC ingestion or model quality (real SQLite, synthetic filings, mock provider).
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from recommendation_fixtures import stored_case

from sec_inline_financials.errors import MappingInputError
from sec_inline_financials.mapping_service import DirectMappingService
from sec_inline_financials.recommendation_models import RecommendationInputError, TargetCandidates
from sec_inline_financials.recommendation_provider import ProviderAdapter, ProviderPolicy
from sec_inline_financials.recommendation_service import RecommendationService

POLICY = ProviderPolicy("provider-v1", "mock", "counter-v1", "serializer-v1", 100000)


def provider(completion=None):
    calls = []

    def complete(messages, schema, policy):
        calls.append(messages)
        packet = json.loads(messages[1]["content"].split("\n", 1)[1].rsplit("\n", 1)[0])
        if completion:
            completion()
        group = packet["candidate_groups"][0]
        return json.dumps(
            {
                "target_metric_key": packet["target_metric_key"],
                "decision": "recommend",
                "candidate_group_id": group["group_id"],
                "evidence_ids": [group["properties_evidence_id"]],
            }
        )

    return ProviderAdapter(
        lambda schema, policy: True, lambda messages, schema, policy: 100, complete
    ), calls


def test_two_targets_load_each_snapshot_once_and_keep_target_lineage(tmp_path, monkeypatch):
    store, request = stored_case(tmp_path)
    request = replace(
        request,
        targets=(*request.targets, TargetCandidates("revenue", request.targets[0].selectors)),
    )
    loads = []
    original = store.load_snapshot

    def load(sid):
        loads.append(sid)
        return original(sid)

    monkeypatch.setattr(store, "load_snapshot", load)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)
    assert [r.status for r in result] == ["recommend", "recommend"]
    assert len(loads) == len(set(loads)) == 5
    assert len(calls) == 2
    assert all(len(r.context.packet()["missing_lineage"]) == 5 for r in result)


def test_resolved_reported_zero_never_builds_packet_or_calls_provider(tmp_path, monkeypatch):
    store, request = stored_case(tmp_path, reported_on=range(1, 6))

    def unexpected(sid):
        raise AssertionError("Resolved target must not load bundles.")

    monkeypatch.setattr(store, "load_snapshot", unexpected)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)
    assert result[0].status == "resolved" and result[0].context is None and calls == []


def test_partial_resolution_includes_only_missing_rows(tmp_path):
    store, request = stored_case(tmp_path, reported_on=(1,))
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.status == "recommend" and len(calls) == 1
    assert len(result.context.packet()["missing_lineage"]) == 4


@pytest.mark.parametrize("bad", ["company", "version", "stale", "short", "rows", "duplicate"])
def test_invalid_request_and_lineage_rejected_before_provider(tmp_path, monkeypatch, bad):
    store, request = stored_case(tmp_path)
    backend, calls = provider()
    if bad == "company":
        request = replace(request, company_id=99)
    elif bad == "version":
        request = replace(request, context_policy_version="future-v2")
    elif bad == "stale":
        request = replace(request, evaluations=(replace(request.evaluations[0], stale=True),))
    elif bad == "short":
        original = store.list_mapping_inputs
        monkeypatch.setattr(store, "list_mapping_inputs", lambda *args: original(*args)[:-1])
    else:
        original = store.list_metric_results
        monkeypatch.setattr(
            store,
            "list_metric_results",
            lambda eid: original(eid)[:-1] if bad == "rows" else (*original(eid), original(eid)[0]),
        )
    with pytest.raises(RecommendationInputError):
        RecommendationService(store, backend, POLICY).recommend(request)
    assert calls == []


def change_window(store):
    with store.database.write_transaction() as connection:
        connection.execute(
            "UPDATE filings SET active_window_rank=active_window_rank+1 WHERE is_active=1"
        )


def test_ingestion_after_packet_before_provider_discards_without_call(tmp_path, monkeypatch):
    import sec_inline_financials.recommendation_service as module

    store, request = stored_case(tmp_path)
    original = module.compile_context

    def compile_changed(*args, **kwargs):
        packet = original(*args, **kwargs)
        change_window(store)
        return packet

    monkeypatch.setattr(module, "compile_context", compile_changed)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.diagnostic.code == "stale_context"
    assert not result.diagnostic.provider_attempted and calls == []


def test_ingestion_after_paid_attempt_discards_stale_result_without_retry(tmp_path):
    store, request = stored_case(tmp_path)
    backend, calls = provider(lambda: change_window(store))
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.status == "diagnostic" and result.recommendation is None
    assert result.diagnostic.code == "stale_context" and result.diagnostic.provider_attempted
    assert len(calls) == 1


def test_same_company_concurrent_requests_have_independent_results(tmp_path):
    store, request = stored_case(tmp_path)
    backend, calls = provider()
    service = RecommendationService(store, backend, POLICY)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: service.recommend(request), range(2)))
    assert [r[0].status for r in results] == ["recommend", "recommend"]
    assert len(calls) == 2


def test_selected_kind_wrapper_rejects_short_window_without_inspecting_quarterly(
    tmp_path, monkeypatch
):
    store, _ = stored_case(tmp_path, annual_count=4)
    original = store.list_mapping_inputs
    kinds = []

    def read(ticker, kind, version):
        kinds.append(kind)
        return original(ticker, kind, version)

    monkeypatch.setattr(store, "list_mapping_inputs", read)
    with pytest.raises(MappingInputError, match="requires 5 active annual"):
        DirectMappingService(store).evaluate_report_kind("TEST", "annual")
    assert kinds == ["annual"]


def test_both_kinds_share_one_target_packet_with_all_missing_rows(tmp_path):
    store, request = stored_case(tmp_path, quarterly_count=12)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.status == "recommend" and len(calls) == 1
    lineage = result.context.packet()["missing_lineage"]
    assert [r["report_kind"] for r in lineage] == ["annual"] * 5 + ["quarterly"] * 12


def test_selector_preflight_has_no_publication_or_model_side_effect(tmp_path, monkeypatch):
    store, request = stored_case(tmp_path)

    def unexpected(*args, **kwargs):
        raise AssertionError("Preflight must not publish.")

    monkeypatch.setattr(store, "publish_metric_evaluation", unexpected)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).expand_selectors(request)
    assert len(result["operating_income"]) == 3
    assert result["operating_income"][0]["groups"][0]["group_id"].startswith("cg_")
    assert calls == []


def test_window_changes_during_provider_preflight_make_no_completion(tmp_path):
    store, request = stored_case(tmp_path)
    backend, calls = provider()

    def count(messages, schema, policy):
        change_window(store)
        return 100

    backend = replace(backend, token_counter=count)
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.diagnostic.code == "stale_context"
    assert not result.diagnostic.provider_attempted and calls == []


def test_reported_row_without_fact_link_is_not_treated_as_resolved(tmp_path, monkeypatch):
    store, request = stored_case(tmp_path, reported_on=range(1, 6))
    original = store.list_metric_results

    def rows(eid):
        return tuple(
            dict(row, fact_id=None) if row["metric_key"] == "operating_income" else row
            for row in original(eid)
        )

    monkeypatch.setattr(store, "list_metric_results", rows)
    backend, calls = provider()
    with pytest.raises(RecommendationInputError, match="direct_mapping_lineage_mismatch"):
        RecommendationService(store, backend, POLICY).recommend(request)
    assert calls == []


def test_unexpected_compiler_error_has_safe_diagnostic_and_no_provider(tmp_path, monkeypatch):
    import sec_inline_financials.recommendation_service as module

    store, request = stored_case(tmp_path)

    def failed(*args, **kwargs):
        raise ValueError("private adapter detail")

    monkeypatch.setattr(module, "compile_context", failed)
    backend, calls = provider()
    result = RecommendationService(store, backend, POLICY).recommend(request)[0]
    assert result.diagnostic.code == "compiler_error" and not calls
    assert "private adapter detail" not in repr(result.diagnostic)
    assert result.diagnostic.context["source_location"].startswith(
        "test_recommendation_service.py:"
    )


def test_storage_failure_is_typed_without_raw_cause_text(tmp_path, monkeypatch):
    store, request = stored_case(tmp_path)

    def failed(*args, **kwargs):
        raise OSError("private credential-bearing URL")

    monkeypatch.setattr(store, "load_snapshot", failed)
    backend, calls = provider()
    with pytest.raises(RecommendationInputError) as caught:
        RecommendationService(store, backend, POLICY).recommend(request)
    assert caught.value.diagnostic.code == "storage_or_mapping_unavailable"
    assert "private credential-bearing URL" not in str(caught.value)
    assert caught.value.__suppress_context__ and not calls
    assert caught.value.diagnostic.context["exception_type"] == "OSError"
    assert caught.value.diagnostic.context["source_location"].startswith(
        "test_recommendation_service.py:"
    )


def test_version_mismatch_reports_expected_and_actual_policy(tmp_path):
    store, request = stored_case(tmp_path)
    backend, calls = provider()
    with pytest.raises(RecommendationInputError) as caught:
        RecommendationService(store, backend, POLICY).recommend(
            replace(request, context_policy_version="future-v2")
        )
    diagnostic = caught.value.diagnostic
    assert diagnostic.code == "unsupported_version"
    assert diagnostic.context["actual"]["context"] == "future-v2"
    assert diagnostic.context["expected"]["context"] == "mapping-context-v1"
    assert not calls
