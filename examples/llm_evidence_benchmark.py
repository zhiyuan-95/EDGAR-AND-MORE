"""Local warm-cache benchmark over an isolated complete GLD annual/quarterly replay."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import time
from dataclasses import replace
from pathlib import Path

from examples.llm_evidence_trial import replay, trial_requests
from sec_inline_financials.recommendation_compiler import compile_context
from sec_inline_financials.recommendation_index import EvidenceIndex
from sec_inline_financials.recommendation_models import (
    CandidateSelector,
    ScreeningPolicy,
    SnapshotEvidence,
)
from sec_inline_financials.storage.config import evidence_runtime_paths
from sec_inline_financials.storage.evidence_store import EvidenceStore


def peak_rss_bytes():
    if os.name == "nt":

        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak_working_set",
                    "working_set",
                    "peak_paged",
                    "paged",
                    "peak_nonpaged",
                    "nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        call = ctypes.windll.psapi.GetProcessMemoryInfo
        call.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_uint32)
        if not call(
            ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError()
        return int(counters.peak_working_set)
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value * (1 if platform.system() == "Darwin" else 1024))


class MeasuredStore(EvidenceStore):
    def reset_measurement(self):
        self.loaded = {}
        self.reports = {}
        self.load_seconds = 0.0
        self.load_count = 0

    def load_snapshot(self, sid):
        start = time.perf_counter()
        bundle = super().load_snapshot(sid)
        self.load_seconds += time.perf_counter() - start
        self.load_count += 1
        self.loaded[sid] = bundle
        return bundle

    def load_report_evaluation(self, eid):
        value = super().load_report_evaluation(eid)
        self.reports[eid] = value
        return value


def run():
    paths = evidence_runtime_paths(os.environ)
    root = Path(".cache/llm-evidence-benchmark").resolve()
    if root.is_relative_to(paths.root.resolve()) or paths.root.resolve().is_relative_to(root):
        raise ValueError("Benchmark root must be outside source evidence.")
    root.mkdir(parents=True, exist_ok=True)
    source = EvidenceStore(paths.database, paths.artifacts)
    store = MeasuredStore(root / "evidence.sqlite3", root)
    store.reset_measurement()
    store.initialize()
    preparation = time.perf_counter()
    recovered = replay(source, store, paths.root, ("annual", "quarterly"))
    preparation = time.perf_counter() - preparation
    service, request, policy, bindings = trial_requests(store, ("annual", "quarterly"))
    request = replace(request, targets=(replace(request.targets[0], screening=policy),))
    store.reset_measurement()
    start = time.perf_counter()
    result = service.recommend(request)[0]
    elapsed = time.perf_counter() - start
    initial_budget_failure = None
    if result.diagnostic and result.diagnostic.code == "context_too_large":
        initial_budget_failure = result.diagnostic.context
        request = replace(
            request,
            targets=(
                replace(
                    request.targets[0],
                    selectors=(CandidateSelector("us-gaap", "AssetsNet"),),
                    screening=ScreeningPolicy(),
                ),
            ),
        )
        store.reset_measurement()
        start = time.perf_counter()
        result = service.recommend(request)[0]
        elapsed = time.perf_counter() - start
    if result.diagnostic:
        raise RuntimeError(result.diagnostic.code + ": " + str(result.diagnostic.context))
    # Reuse the same detached inputs for an independently timed pure compile.
    start = time.perf_counter()
    index = EvidenceIndex(
        request.company_id,
        tuple(
            SnapshotEvidence(b, store.loaded[b.snapshot_id], store.reports[b.report_evaluation_id])
            for b in bindings
        ),
    )
    index_seconds = time.perf_counter() - start
    start = time.perf_counter()
    compiled = compile_context(
        index,
        request.targets[0],
        ticker=request.ticker,
        definition_version=request.target_definition_version,
        report_kinds=request.report_kinds,
        missing_lineage=tuple(result.context.packet()["missing_lineage"]),
    )
    compile_seconds = time.perf_counter() - start
    assert compiled.packet_bytes == result.context.packet_bytes
    connection = store.database.connect_read_only()
    facts = connection.execute("SELECT count(*) FROM facts").fetchone()[0]
    connection.close()
    rss = peak_rss_bytes()
    report = {
        "company": "GLD",
        "annual_snapshots": 5,
        "quarterly_snapshots": 12,
        "facts": facts,
        "snapshot_load_count": store.load_count,
        "unique_loaded_snapshots": len(store.loaded),
        "snapshot_load_seconds": store.load_seconds,
        "index_seconds": index_seconds,
        "pure_compile_seconds": compile_seconds,
        "company_request_seconds": elapsed,
        "preparation_seconds": preparation,
        "peak_rss_bytes": rss,
        "artifact_bytes": sum(
            p.stat().st_size for p in (root / "objects").rglob("*") if p.is_file()
        ),
        "database_bytes": (root / "evidence.sqlite3").stat().st_size,
        "packet_bytes": len(compiled.packet_bytes),
        "omissions": len(compiled.omissions),
        "qname_receipts": len(recovered),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "measurement": "warm filesystem cache; peak process RSS includes preparation and imports",
        "provider": "offline mock; no live provider latency or cost",
        "supplied_candidate_count": len(request.targets[0].selectors),
        "three_candidate_budget_failure": initial_budget_failure,
        "provisional_review_trigger_exceeded": rss > 1024**3
        or store.load_seconds + index_seconds + compile_seconds > 30,
    }
    (root / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    run()
