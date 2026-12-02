# SEC Inline Financial Evidence

This context defines the language used to distinguish filing evidence from the financial metrics and reports built from it.

## Language

**Target Metric**:
A conventional financial measure that the project attempts to populate from filing evidence for an exact company and period.
_Avoid_: Matrix, metrice

**Metric Set**:
The seven Target Metrics in the current project scope: Revenue, Operating Income, Net Income, Total Assets, Total Liabilities, Equity, and Operating Cash Flow.
_Avoid_: All metrics, full metric set

**Observed Filing Fact**:
One XBRL fact occurrence present in a selected filing, retained regardless of whether it qualifies for the current report.
_Avoid_: Report fact, extracted value

**Report-Eligible Fact**:
An Observed Filing Fact that satisfies the current report's period, numeric, context, and validity rules.
_Avoid_: Valid fact

**Showcase Report**:
A finished, human-readable inspection artifact generated only when the user explicitly requests it. It is neither generated automatically during ingestion or updates nor used as an authoritative input to storage.
_Avoid_: Source of truth, complete filing record

**Frontend**:
The planned production browser interface for viewing the seven Target Metrics and their evidence, requesting evidence downloads, reviewing Mapping Recommendations, and initiating refreshes through the local backend. The checked-in HTML is an interactive sample-data prototype, not a live client.
_Avoid_: Showcase Report, direct database client

**Frontend Prototype**:
The checked-in static HTML used to validate a selection-first filing and metric-lineage workflow with explicitly illustrative records. It has no local API or SQLite connection.
_Avoid_: Implemented frontend, live backend

**Filing Window**:
The latest five selected Inline XBRL 10-K filings and the latest twelve selected Inline XBRL 10-Q filings for a company. The quarterly portion contains filed 10-Q periods rather than inferred Q4 periods.
_Avoid_: Complete filing history, twelve consecutive fiscal quarters

**Direct Mapping**:
A mapping resolved by matching a configured XBRL concept name to a fact for a Target Metric and exact period, without LLM inference.
_Avoid_: Mapping Recommendation, inferred concept match

**Direct Mapping Rule Set**:
The frozen, versioned ordering of primary and alternative concepts used by Direct Mapping. The current `direct-mapping-v2` rules are paired with the seven `target-metrics-v1` definitions; prior versions remain audit identities.
_Avoid_: Runtime parsing of `docs/target_metrics.txt`, unversioned rules

**Metric Evaluation**:
An immutable annual or quarterly Direct Mapping run over one exact published filing/snapshot window. An unchanged window and rule identity reuse the existing evaluation.
_Avoid_: Mutable metric table, report output

**Metric Result**:
One persisted Target Metric outcome for one exact snapshot. It is either `reported`, linked to exactly one selected fact, or `missing`, with `mapping_not_found` or `no_selectable_fact_for_period` and a resolution trace.
_Avoid_: Guessed value, generated Q4, averaged conflict

**Reported Zero**:
An Observed Filing Fact whose reported numeric value is zero. It is a present value and does not trigger fallback to another concept.
_Avoid_: Missing value, empty value

**Mapping Recommendation**:
An LLM-proposed mapping produced when Direct Mapping cannot populate a Target Metric. It remains pending until a user approves it.
_Avoid_: Accepted mapping, final metric value
