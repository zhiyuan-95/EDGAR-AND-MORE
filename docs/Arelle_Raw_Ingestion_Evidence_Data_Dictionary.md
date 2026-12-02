# Arelle Raw Ingestion Evidence: Complete Data Dictionary

Date verified: 2026-11-18  
Implementation: `sec_inline_financials` evidence profile `evidence-v3`  
Current local Arelle version observed in stored snapshots: `2.41.7`

## Purpose

This document describes the complete Arelle-derived evidence captured during ingestion, before report rendering or metric selection. It explains the detached in-memory `FilingEvidenceBundle`, the immutable files retained beside it, and the normalized SQLite records used to reconstruct that bundle after Arelle closes.

The files under `output/` are **not** the raw ingestion result. They are later projections that select and format stored evidence.

## Exact scope

### Included

- SEC company and filing identity used for the ingestion.
- Every fact or unresolved observation exposed by Arelle.
- Concepts and filing-specific concept metadata and labels.
- Contexts, periods, entity identifiers, segment/scenario XML, and dimensions.
- Units and numerator/denominator measures.
- Raw and Arelle-typed values, Inline XBRL attributes, validity, and source locations.
- Extraction diagnostics.
- Raw Arelle warning-level JSON logs, parsed validation messages, and references.
- Effective Calculation 1.0 and 1.1 summation-item networks and arcs.
- Loaded-document inventory and retained source bytes.
- Extraction software/version metadata, coverage counts, and semantic fingerprints.
- Filing narrative sections extracted from the retained primary document.
- Processing-run, attempt, snapshot, artifact, and filing-provenance metadata required to audit ingestion.

### Excluded from the raw-evidence definition

These records may live in the same database, but they are downstream decisions rather than raw Arelle evidence:

| Downstream layer | Tables / output | Why it is separate |
| --- | --- | --- |
| Report classification | `report_evaluations`, `fact_report_status`, `fact_exclusion_reasons`, `reconciliation_issues`, `reconciliation_issue_facts` | Applies versioned annual/quarterly eligibility and selection rules to immutable observations. A new evaluation can be created without rerunning Arelle. |
| Active filing publication | `active_filing_snapshots` | Chooses which stored snapshot currently represents a filing. It does not change the snapshot. |
| Direct Mapping | `target_metrics`, `metric_evaluations`, `metric_results`, `metric_result_facts`, `published_metric_evaluations` | Selects facts for seven product metrics after report evaluation. |
| Inspection exports | Files under `output/` | Human-readable and JSON projections retrieved from stored evidence. |
| Cleanup journal | `pending_file_deletions` | Operational deletion recovery, not filing evidence. |

## Ingestion flow

```text
SEC discovery metadata
        │
        ▼
Arelle Session
  - loads Inline XBRL and its discoverable taxonomy set
  - validates facts
  - checks duplicate facts
  - processes Calculation 1.0/1.1 relationships
  - emits warning-level JSON logs
        │
        ▼
detach_filing_evidence()
  - copies every Arelle-exposed observation into immutable Python records
  - captures concepts, labels, contexts, dimensions, units and relationships
  - captures required source documents before the session closes
  - creates coverage and extraction-profile metadata
        │
        ▼
FilingEvidenceBundle
        │
        ├── exact retained files → content-addressed artifact store
        │
        └── normalized records → SQLite evidence snapshot
                                  │
                                  ▼
                     later queries, evaluations and reports
```

The ingestion service does not create TXT or JSON inspection reports. It commits one complete evidence snapshot or no snapshot. Failed-attempt metadata and a captured failure log may remain, but partial fact/context/unit rows do not become a completed snapshot.

## Evidence vocabulary

| Term | Meaning |
| --- | --- |
| Filing | One SEC submission identified by accession number. |
| Snapshot | One immutable, complete extraction of one filing under one extraction profile and source manifest. |
| Source document | A document loaded by Arelle, such as an Inline XBRL document, schema, or linkbase. |
| Concept | The taxonomy-defined meaning of a fact, identified by namespace URI plus local name. |
| Observation / fact occurrence | One source fact object exposed by Arelle. Exact duplicates remain separate occurrences. |
| Context | The entity, period, and dimensional scope attached to a fact. |
| Dimension | An axis/member or typed qualifier stored on a context. Facts inherit dimensions through their context. |
| Unit | The measure attached to a numeric fact, including ordered numerator and denominator measures. |
| Validation message | A warning/inconsistency record emitted by the configured Arelle run. |
| Calculation relationship | An effective taxonomy summation-item relationship between parent and child concepts. |
| Artifact | Immutable bytes stored by SHA-256, such as a filing document, Arelle log, or source manifest. |
| Evidence key | Deterministic extraction key such as `fact:<sha256>`, distinct from a SQLite integer ID. |

## Core invariants

1. Every fact object exposed by Arelle is retained once by object identity, including duplicates, nested tuple facts, nonnumeric facts, nil facts, invalid facts, and unresolved observations.
2. Report filtering never deletes an observation from the raw snapshot.
3. Zero, nil, empty text, an invalid value, and an absent fact are different states.
4. Exact values and calculation weights are stored as text, not SQLite floating-point numbers.
5. Facts can retain unresolved concept, context, or unit references; the system does not fabricate a replacement.
6. Dimensions belong to contexts. They are not copied onto each fact row.
7. All evidence links are snapshot-scoped so a fact cannot accidentally reference another filing snapshot's context, unit, concept, or source document.
8. A completed snapshot is immutable. A new extraction profile creates a new snapshot instead of rewriting old evidence.
9. Required retained files are verified by both SHA-256 and byte size.
10. Arelle validity, report eligibility, conflict selection, and metric acceptance are separate concepts.

## `FilingEvidenceBundle` overview

`FilingEvidenceBundle` is the complete detached result returned while the Arelle session is still open. It contains primitive values and immutable tuples, not live Arelle objects.

| Bundle attribute | Type | Meaning / persistence |
| --- | --- | --- |
| `company` | `Company` | Company identity used for ingestion; persisted in `companies` and lineage tables. |
| `filing` | `Filing` | SEC filing identity and provenance; persisted in `filings`, `filing_provenance`, and captured snapshot metadata. |
| `captured_company_name` | String | Company name frozen at extraction time in `evidence_snapshots`. |
| `captured_company_ticker` | String or null | Ticker frozen at extraction time. Later company renames do not alter the snapshot. |
| `fiscal_year` | Integer or null | Fiscal year obtained from `dei:DocumentFiscalYearFocus`; falls back to the report-date year. |
| `fiscal_period` | String or null | `FY`, `Q1`, `Q2`, or `Q3` from `dei:DocumentFiscalPeriodFocus`; falls back to `ended-YYYY-MM-DD`. |
| `fiscal_year_source` | Fact key or `filing-report-date` | Records the exact observation or fallback that supplied `fiscal_year`. |
| `fiscal_period_source` | Fact key or `filing-report-date` | Records the exact observation or fallback that supplied `fiscal_period`. |
| `source_documents` | Tuple of `SourceDocumentRecord` | Complete inventory of Arelle-loaded documents. |
| `concepts` | Tuple of `ConceptRecord` | Concepts used by facts, dimensions, or calculation endpoints. |
| `concept_labels` | Tuple of `ConceptLabelRecord` | Filing-specific labels and their roles/languages. |
| `contexts` | Tuple of `ContextRecord` | All inventoried or referenced contexts. |
| `units` | Tuple of `UnitRecord` | All inventoried or referenced units. |
| `observations` | Tuple of `ObservationRecord` | Every Arelle-exposed fact occurrence. |
| `diagnostics` | Tuple of `ExtractionDiagnosticRecord` | Problems encountered while converting Arelle values to detached records. |
| `validation_messages` | Tuple of `ValidationRecord` | Parsed records from the raw Arelle log. |
| `calculation_networks` | Tuple of `CalculationNetworkRecord` | Extraction outcome for each supported summation-item arcrole. |
| `calculation_relationships` | Tuple of `CalculationRelationshipRecord` | Effective calculation arcs returned by Arelle. |
| `extraction_profile` | `ExtractionProfile` | Exact software and validation configuration that produced the evidence. |
| `coverage_manifest` | `CoverageManifest` | Counts used to detect incomplete or silently shortened extraction. |
| `raw_log_json` | String | Exact JSON returned by `session.get_logs("json")`; stored as an immutable `arelle-log` artifact. |
| `filing_sections` | Tuple of `FilingSectionRecord` | Required 10-K/10-Q narrative sections parsed from the retained primary document. This is project-derived, not an Arelle object. |

## Entity and attribute dictionary

### 1. Company

Logical source: SEC discovery metadata.  
Primary storage: `companies`, `company_ciks`, and `company_cik_transitions`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `companies.id` | Integer primary key | Database-local company identity. |
| `companies.cik` | 10-character text, required and unique | Current canonical SEC Central Index Key. Stored as text to preserve leading zeroes. |
| `companies.ticker` | Text or null | Current ticker. A case-insensitive unique index prevents one ticker from owning two companies. |
| `companies.current_name` | Text, required | Current company/legal display name from discovery. |
| `companies.created_at` | UTC ISO timestamp | First insertion time. Operational metadata; excluded from semantic evidence hashes. |
| `companies.updated_at` | UTC ISO timestamp | Last current-metadata update. |
| `companies.latest_10k_filing_date` | ISO date or null | Latest locally published annual filing date. Refresh metadata, not raw XBRL. |
| `companies.latest_10q_filing_date` | ISO date or null | Latest locally published quarterly filing date. |
| `companies.next_check_date_10k` | ISO date or null | Earliest planned annual refresh date. |
| `companies.next_check_date_10q` | ISO date or null | Earliest planned quarterly refresh date. |
| `company_ciks.company_id` | Foreign key | Canonical company that owns the historical/current CIK. |
| `company_ciks.cik` | 10-character text | One CIK belonging to the company lineage. Globally unique in the database. |
| `company_ciks.legal_name` | Text | Legal name associated with that CIK. |
| `company_ciks.associated_at` | UTC ISO timestamp | When the CIK was added to the lineage. |
| `company_ciks.updated_at` | UTC ISO timestamp | Last identity update. |
| `company_cik_transitions.predecessor_cik` | 10-character text | Earlier registrant CIK. |
| `company_cik_transitions.successor_cik` | 10-character text | Later registrant CIK. |
| `company_cik_transitions.effective_date` | ISO date or null | Verified reporting transition date used by lineage-aware report rules. |
| `company_cik_transitions.created_at` | UTC ISO timestamp | When the relationship was recorded. |

### 2. Filing and filing provenance

Logical source: SEC submissions discovery, not Arelle facts.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `filings.id` | Integer primary key | Database-local filing identity. |
| `filings.company_id` | Foreign key, required | Canonical company owner. |
| `filings.accession` | Text, required and unique | SEC accession number; the portable filing identifier. |
| `filings.form` | Text, required | SEC form such as `10-K` or `10-Q`. |
| `filings.filing_date` | ISO date text | SEC filing/acceptance date. |
| `filings.report_date` | ISO date text | Filing period-of-report date. |
| `filings.primary_document` | Text | SEC primary-document filename. |
| `filings.source_url` | Text | Exact entry-point URL passed to Arelle. |
| `filings.is_active` | Integer boolean | Whether the filing currently belongs to the published 5-annual/12-quarter window. This is selection state, not raw evidence. |
| `filings.active_window_rank` | Positive integer or null | Position within the active filing window. |
| `filing_provenance.filing_id` | Primary/foreign key | Filing whose ownership is described. |
| `filing_provenance.company_id` | Foreign key | Company-scoped ownership guard. |
| `filing_provenance.registrant_cik` | 10-character text | CIK legally reporting in the filing. |
| `filing_provenance.archive_owner_cik` | 10-character text | CIK whose SEC archive path owns the accession. It can differ during a corporate transition. |
| `filing_provenance.recorded_at` | UTC ISO timestamp | When provenance was persisted. |

The snapshot also freezes a versioned `captured_filing_metadata_json` object with:

| JSON field | Meaning |
| --- | --- |
| `version` | Currently `filing-metadata-v2`. |
| `accession` | SEC accession. |
| `filing_date` | SEC filing date. |
| `report_date` | Period-of-report date. |
| `form` | SEC form. |
| `primary_document` | Primary filing filename. |
| `source_url` | Entry-point URL used by Arelle. |
| `company_cik` | Canonical company CIK at capture time. |
| `registrant_cik` | Exact filing registrant CIK. |
| `archive_owner_cik` | Exact SEC archive-owner CIK. |

### 3. Processing run and filing attempt

These entities explain how ingestion ran. They are operational provenance, not financial facts.

#### `processing_runs`

| Column | Type / nullability | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | One ingestion run. |
| `company_id` | Foreign key | Company being processed. |
| `purpose` | Text | Operation name, such as `explicit-filing-ingest` or `explicit-company-window-ingest`. |
| `requested_window_json` | JSON text | Requested annual/quarterly counts and/or accession list. |
| `owner_pid` | Positive integer | Process ID used for interruption recovery. |
| `owner_process_start_identity` | Text | PID plus process-start identity, preventing a reused PID from looking alive. |
| `started_at` | UTC ISO timestamp | Start time. |
| `completed_at` | UTC ISO timestamp or null | Completion time. |
| `error_summary` | Text or null | Run-level failure summary when present. |
| `status` | Controlled text | `running`, `succeeded`, `partial`, `failed`, or `interrupted`. |

#### `processing_run_filings`

| Column | Type / nullability | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | One attempt to process one filing in a run. Also names the private staging directory. |
| `run_id` | Foreign key | Parent run. |
| `filing_id` | Foreign key | Filing being processed. |
| `status` | Controlled text | `pending`, `processing`, `stored`, `reused`, `failed`, or `interrupted`. |
| `started_at` | UTC ISO timestamp | Attempt start. |
| `completed_at` | UTC ISO timestamp or null | Attempt finish. |
| `snapshot_id` | Foreign key or null | Completed or reused snapshot. Null before commit or on failure. |
| `error_code` | Text or null | Exception class or machine-oriented error code. |
| `error_text` | Text or null | Human-readable failure detail. |

### 4. Evidence snapshot

Table: `evidence_snapshots`. One row means a complete immutable extraction exists.

| Column | Type / nullability | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | Database-local snapshot identity used to scope every child row. |
| `filing_id` | Foreign key | Filing represented by this snapshot. |
| `completed_by_attempt_id` | Foreign key | Attempt that atomically committed the snapshot. |
| `captured_company_name` | Text | Historical company name frozen at capture time. |
| `captured_company_ticker` | Text or null | Historical ticker frozen at capture time. |
| `captured_filing_metadata_json` | Versioned canonical JSON | Immutable filing/provenance metadata described above. |
| `fiscal_year` | Integer or null | DEI-derived year or report-date fallback. |
| `fiscal_period` | Text or null | `FY`, `Q1`, `Q2`, `Q3`, or ended-date fallback. |
| `fiscal_year_source` | Fact key or fallback marker | Provenance for fiscal year. |
| `fiscal_period_source` | Fact key or fallback marker | Provenance for fiscal period. |
| `source_manifest_hash` | 64-character SHA-256 | Hash of versioned canonical source-document inventory. |
| `extraction_profile_hash` | 64-character SHA-256 | Hash of canonical extraction-profile JSON. |
| `extraction_profile_json` | Canonical JSON | Software versions, validation settings, plug-in revision/hashes, and serialization version. |
| `payload_hash` | 64-character SHA-256 | Hash of the detached semantic evidence payload, excluding downstream report evaluations and operational IDs/timestamps. |
| `coverage_manifest_json` | Canonical JSON | Extraction counts described later. |
| `captured_at` | UTC ISO timestamp | Snapshot commit time; excluded from semantic identity. |

Snapshot reuse identity is `(filing_id, source_manifest_hash, extraction_profile_hash)`. If that identity already exists with a different `payload_hash`, storage raises an integrity error rather than overwriting data.

### 5. Source document

Logical record: `SourceDocumentRecord`.  
Primary table: `source_documents`; retained bytes are linked through `artifacts`.

| Bundle attribute / SQLite column | Type / nullability | Explanation |
| --- | --- | --- |
| `key` / `document_key` | 64-character SHA-256 | Deterministic SHA-256 of the original URI. Used to link concepts, facts, contexts, units, and arcs back to a document. |
| `original_uri` | Text | URI exposed by Arelle for the loaded document. |
| `document_kind` | Text | Arelle document type name, such as `inline XBRL instance`, `schema`, or `linkbase`. |
| `retention_kind` | Controlled text | `retained_original`, `external_dependency_reference`, or `generated_document`. |
| `captured_path` / `artifact_id` | Path before install; foreign key after install | Staged path exists only during extraction. Stored snapshots point to immutable artifact bytes. |
| `content_hash` | SHA-256 or null | Hash of captured source bytes. Required retained originals have one. |
| `byte_size` | Nonnegative integer or null | Obtained from the linked artifact when reloading the bundle. |
| `media_type` | Text or null | Derived from filename: HTML, XHTML, XML, or `application/octet-stream`. |
| `parent_uri` | Text or null | First deterministic parent document that referenced this document. |
| `source_reference` | Canonical JSON or null | Reference types, referring node locator, and referring XLink role. |

Retention behavior:

- The exact primary Inline XBRL document is required.
- Every loaded Inline document is retained.
- Filing-owned schemas, linkbases, and instances are retained.
- External taxonomy dependencies are inventoried as references but are not promised as a complete offline archive.
- Arelle-generated documents are identified as generated rather than mislabeled as original SEC bytes.

### 6. Filing section

Logical record: `FilingSectionRecord`; table: `filing_sections`. This data is derived by the project from retained primary-document bytes, not returned by Arelle.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `section_key` | Text | Stable project key such as `item_1a` or `part_i_item_2`. |
| `section_order` | Nonnegative integer | Required display/order position. |
| `part` | Text or null | 10-Q part (`I` or `II`); null for 10-K sections. |
| `item` | Text | SEC item identifier such as `1A` or `7`. |
| `title` | Text | Normalized project title. |
| `extraction_status` | Controlled text | `extracted`, `not_found`, or `parse_error`. |
| `source_document_key` / `source_document_id` | Required link | Retained primary document used for extraction. |
| `heading_text` | Text or null | Heading text found in the filing. |
| `source_locator_start` | XPath-like text or null | First source block. Required for `extracted`. |
| `source_locator_end` | XPath-like text or null | End boundary when available. |
| `content_text` | Text or null | Normalized visible text. Required for `extracted`; absent for unavailable sections. |
| `content_sha256` | SHA-256 or null | Hash of normalized `content_text`, not of original HTML bytes. |
| `diagnostic` | Text or null | Reason a section was missing or could not be parsed. |

The required 10-K set is Items 1, 1A, 3, 7, 7A, and 8. The required 10-Q set is Part I Items 1–4 and Part II Items 1 and 1A.

### 7. Concept

Logical record: `ConceptRecord`. Global identity is stored in `concepts`; snapshot-specific metadata is stored in `snapshot_concepts`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `concepts.id` | Integer primary key | Database identity shared by the same expanded name across snapshots. |
| `namespace_uri` | Text, required | Canonical namespace, such as a year-specific US GAAP, DEI, or company-extension URI. |
| `local_name` | Text, required | Local taxonomy name such as `Assets`. Together with namespace URI it forms the stable concept identity. |
| `key` / `concept_key` | Text, required per snapshot | Clark notation: `{namespace_uri}local_name`. |
| `display_qname` | Text | Human-readable QName such as `us-gaap:Assets`. Prefixes are display aliases and are not canonical identity. |
| `definition_status` | Text | Currently `resolved` for detached Arelle concepts. |
| `data_type_namespace_uri` | Text or null | Namespace of the concept's XBRL data type. |
| `data_type_local_name` | Text or null | Local data-type name. |
| `period_type` | Text or null | Usually `instant` or `duration`; describes the context period a concept expects. |
| `balance` | Text or null | Accounting balance attribute, commonly `debit`, `credit`, or absent. |
| `is_numeric` | Boolean or unknown | Taxonomy/Arelle numeric classification. Stored as `1`, `0`, or SQL null. |
| `is_abstract` | Boolean or unknown | Whether the concept is abstract and therefore not normally used as a fact. |
| `source_document_key` / `source_document_id` | Link or null | Schema document defining the concept. |
| `source_locator` | XPath-like text or null | Node path of the concept declaration. |

Concepts are collected from facts, context axes/members, and calculation endpoints. A concept does not need a reported fact to be present in the snapshot catalog.

### 8. Concept label

Logical record: `ConceptLabelRecord`; table: `concept_labels`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `concept_key` / `concept_id` | Required link | Concept receiving the label. |
| `role_uri` | Text | Label role, such as standard, terse, verbose, period-start, or period-end label. |
| `language` | Text | XML language, commonly `en-US` or `en`. |
| `label_text` | Text | Exact label resource text exposed by Arelle. |
| `source_order` | Nonnegative integer | Deterministic order among label resources. |
| `source_document_key` / `source_document_id` | Link or null | Linkbase or schema containing the resource. |
| `source_locator` | XPath-like text or null | Source node path. |

If Arelle exposes no concept-label relationship set, the extractor creates a standard English fallback label from `concept.label(...)` or the QName.

### 9. Context

Logical record: `ContextRecord`; table: `contexts`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `key` / `context_key` | `context:<sha256>` | Deterministic key based on document key, node path, and fallback order. |
| `source_order` | Nonnegative integer | Deterministic order within the snapshot. |
| `source_document_key` / `source_document_id` | Link or null | Document containing the context. |
| `source_locator` | Text, required | XML node path. Pair it with the source-document link to locate the original node. |
| `raw_xml` | Text, required | Namespace-aware serialized context element. This preserves details beyond normalized columns. |
| `period_kind` | Controlled text | `instant`, `duration`, `forever`, or `unknown`. |
| `xml_id` | Text or null | Filing-local context `id`. It is not globally unique and is deliberately not the database key. |
| `entity_scheme` | Text or null | Identifier scheme, usually `http://www.sec.gov/CIK`. |
| `entity_identifier` | Text or null | Entity identifier, usually a CIK. This is needed to distinguish consolidated, predecessor, subsidiary, or other entity scopes. |
| `raw_start` | ISO datetime text or null | Arelle start datetime before date normalization. |
| `raw_end` | ISO datetime text or null | Arelle end datetime. XBRL end dates are represented as exclusive endpoints by Arelle. |
| `raw_instant` | ISO datetime text or null | Arelle instant datetime. |
| `period_start_date` | ISO date or null | Report-facing inclusive start date for duration contexts. |
| `period_end_date` | ISO date or null | Report-facing inclusive end date. The extractor subtracts one day from Arelle's exclusive end datetime. |
| `exclusive_end` | ISO datetime text or null | Original exclusive endpoint preserved separately. |
| `segment_xml` | XML text or null | Raw entity-segment content, including dimensions or other content. |
| `scenario_xml` | XML text or null | Raw scenario content. |
| `canonical_hash` | SHA-256 or null | Hash of serialized `raw_xml`; useful for comparison, not a replacement for occurrence identity. |
| `legacy_report_dimensions` / `legacy_report_dimensions_json` | Ordered strings / JSON | Exact display strings captured for report compatibility. Structured dimensions remain authoritative for semantic queries. |
| `dimensions` | Tuple / child rows | Ordered `ContextDimensionRecord` values stored in `context_dimensions`. |

Contexts include both the Arelle context inventory and contexts referenced by observations. Distinct occurrences are not merged merely because their XML IDs match.

### 10. Context dimension

Logical record: `ContextDimensionRecord`; table: `context_dimensions`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `source_order` | Nonnegative integer | Deterministic order within one context. |
| `axis_namespace_uri` | Text | Expanded-name namespace of the dimension axis. |
| `axis_local_name` | Text | Axis local name. |
| `member_kind` | Controlled text | `explicit`, `typed`, or `unresolved`. |
| `context_element` | Text | Whether Arelle reports the dimension in `segment`, `scenario`, or another/unknown location. |
| `axis_concept_key` / `axis_concept_id` | Link or null | Resolved taxonomy concept for the axis. |
| `member_concept_key` / `member_concept_id` | Link or null | Resolved taxonomy concept for an explicit member. |
| `explicit_member_namespace_uri` | Text or null | Explicit-member namespace. Required with explicit local name when `member_kind=explicit`. |
| `explicit_member_local_name` | Text or null | Explicit-member local name. |
| `typed_xml` | XML text or null | Namespace-aware typed-member XML. Required when `member_kind=typed`. |
| `typed_text` | Text or null | Concatenated human-readable typed-member text. |
| `typed_hash` | SHA-256 or null | Hash of `typed_xml`. |

Explicit-member and typed-member fields are mutually exclusive by database constraint. Taxonomy dimension defaults are not inserted as though the filing explicitly reported them.

### 11. Unit

Logical record: `UnitRecord`; table: `units`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `key` / `unit_key` | `unit:<sha256>` | Deterministic occurrence key based on document key, node path, and fallback order. |
| `source_order` | Nonnegative integer | Deterministic order within the snapshot. |
| `source_document_key` / `source_document_id` | Link or null | Document containing the unit. |
| `source_locator` | Text | XML node path. |
| `raw_xml` | Text | Exact serialized unit element. |
| `xml_id` | Text or null | Filing-local unit `id`. |
| `legacy_report_unit_text` | Text or null | Display form such as `iso4217:USD`, `xbrli:shares`, `xbrli:pure`, or `iso4217:USD/xbrli:shares`. |
| `canonical_hash` | SHA-256 or null | Hash of serialized unit XML. |
| `measures` | Tuple / child rows | Ordered numerator and denominator `UnitMeasureRecord` values. |

### 12. Unit measure

Logical record: `UnitMeasureRecord`; table: `unit_measures`.

| Attribute / column | Type | Explanation |
| --- | --- | --- |
| `side` | `numerator` or `denominator` | Position in a simple or divided unit. |
| `measure_order` | Nonnegative integer | Order among measures on the same side. |
| `namespace_uri` | Text | Canonical measure namespace, such as the ISO 4217 or XBRL instance namespace. |
| `local_name` | Text | Measure local name, such as `USD`, `shares`, or `pure`. |
| `display_qname` | Text | Readable QName used by the source model. |

Compound measures remain ordered; the database does not flatten them into an imprecise string for semantic use.

### 13. Observation / fact occurrence

Logical record: `ObservationRecord`; table: `facts`. This is the central raw Arelle evidence entity.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | Permanent database-local fact ID. Used for pagination and joins after storage. |
| `key` / `observation_key` | `fact:<sha256>` | Deterministic extraction key based on document key, node path, and fallback order. Not a concept ID and not SEC-issued. |
| `source_order` | Nonnegative integer | Deterministic observation order within the snapshot. |
| `observation_origin` | `recognized` or `undefined` | `recognized` comes from Arelle facts/facts-in-instance; `undefined` comes from `undefinedFacts`. |
| `fact_kind` | `item`, `tuple`, or `unresolved` | XBRL fact shape. Undefined facts or missing concepts are `unresolved`. |
| `source_document_key` / `source_document_id` | Link or null | Document containing the fact. |
| `source_locator` | Text | XML node path or fallback `object[...]` locator. |
| `is_nil` | Boolean | Whether the source reports `xsi:nil=true`. Nil is distinct from absence or empty text. |
| `validity_code` | Integer or null | Arelle `xValid` numeric state. |
| `validity_name` | Text | Mapped state: `unvalidated`, `unknown`, `invalid`, `none`, `valid`, `valid-id`, `valid-no-content`, or `code-N`. |
| `concept_key` / `concept_id` | Link or null | Resolved concept. Can be null for unresolved observations. |
| `display_qname` | Text or null | Readable source QName retained even when the concept link cannot be resolved. |
| `context_key` / `context_id` | Link or null | Resolved context. |
| `unit_key` / `unit_id` | Link or null | Resolved unit. Normal for nonnumeric facts to have no unit. |
| `raw_context_ref` | Text or null | Original `contextRef`, retained even if resolution fails. |
| `raw_unit_ref` | Text or null | Original `unitRef`, retained even if resolution fails. |
| `parent_fact_key` / `parent_fact_id` | Self-link or null | Parent tuple fact for nested facts. |
| `xml_id` | Text or null | Source fact `id`; not required or globally unique. |
| `source_line` | Integer or null | Parser-reported source line when available. |
| `top_level_order` | Integer or null | Original order in `model.facts`; null for nested/additional/undefined observations. Preserved separately from deterministic `source_order`. |
| `raw_value_text` | Text or null | Arelle's lexical/source value. It is not guaranteed to be the original HTML byte sequence. |
| `raw_value_payload_sha256` | SHA-256 or null | Content-addressed compressed payload used instead of inline `raw_value_text` for large compressible nonnumeric strings. The two columns are mutually exclusive. |
| `typed_value_kind` | Controlled text or null | `boolean`, `decimal`, `integer`, `float`, `datetime`, `date`, `string`, `qname`, `xml`, or `unsupported`. Null for nil/untyped values. |
| `typed_value_text` | Text or null | Exact project serialization of Arelle's typed `xValue`. For strings identical to raw text, storage may omit this column and reconstruct it on load. |
| `is_numeric` | Boolean or unknown | Arelle/taxonomy numeric classification, independent of whether conversion succeeded. |
| `numeric_conversion_error` | Text or null | Why an Arelle typed value could not be represented by a supported converter. |
| `decimals` | Text or null | XBRL accuracy declaration. Can be a signed integer or `INF`; never coerce blindly to a float. |
| `precision` | Text or null | Legacy XBRL precision declaration when present. |
| `language` | Text or null | `xml:lang` for text facts. |
| `inline_metadata_json` | Canonical JSON or null | Captured Inline XBRL attributes described below. |
| `legacy_report_label_text` | Text or null | Exact Arelle-selected English label captured while the live model is available. Compatibility data, not canonical concept identity. |

#### Raw versus typed value

- `raw_value_text` is Arelle's source/lexical representation.
- `typed_value_text` is the normalized typed value after Arelle validation and Inline XBRL transformation processing.
- `scale`, `sign`, and `format` can make a numeric typed value differ from the visible lexical value.
- For numeric analysis, use `typed_value_text` together with concept, context, unit, validity, and nil state.
- For source proof, use the retained source artifact and source locator.

#### Inline metadata JSON

| Key | Meaning |
| --- | --- |
| `scale` | Power-of-ten scaling applied to an Inline XBRL numeric value. |
| `sign` | Explicit sign metadata, commonly `-`. |
| `format` | Inline transformation QName used to convert displayed text into a typed value. |
| `escape` | Whether markup in a nonnumeric fact is escaped. |
| `continuedAt` | ID of a continuation element containing additional text. |
| `footnoteRefs` | Space-separated footnote reference IDs when present. |

#### Large text storage

Large nonnumeric string facts are losslessly compressed only when all of the following are true:

1. `is_numeric` is explicitly false;
2. `typed_value_kind` is `string`;
3. UTF-8 length is at least 1,024 bytes; and
4. zlib level-6 output is smaller than the original bytes.

The SHA-256 of the uncompressed UTF-8 bytes becomes `raw_value_payload_sha256`. `EvidenceStore` verifies codec, byte sizes, decompression, SHA-256, and UTF-8 decoding before returning the reconstructed value.

### 14. Compressed text payload

Table: `text_payloads`. These rows deduplicate large text bytes without merging fact occurrences.

| Column | Type | Explanation |
| --- | --- | --- |
| `sha256` | 64-character primary key | Hash of original uncompressed UTF-8 bytes. |
| `text_encoding` | Fixed `utf-8` | Required decoder. |
| `compression_codec` | Fixed `zlib` | Required codec. |
| `original_byte_size` | Nonnegative integer | Uncompressed byte length. |
| `compressed_byte_size` | Nonnegative integer | Stored BLOB length. Must equal `length(compressed_bytes)`. |
| `compressed_bytes` | BLOB | zlib-compressed content. |
| `created_at` | UTC ISO timestamp | First storage time; not semantic filing data. |

### 15. Extraction diagnostic

Logical record: `ExtractionDiagnosticRecord`; table: `extraction_diagnostics`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `code` | Text | Machine-oriented diagnostic code. The current implementation emits `TYPED_VALUE_SERIALIZATION_FAILED` for unsupported Arelle typed values. |
| `severity` | Text | Severity such as `error`. |
| `message` | Text | Detailed conversion/extraction explanation. |
| `source_order` | Nonnegative integer | Stable ordering. |
| `fact_key` / `fact_id` | Link or null | Affected observation. |
| `context_key` / `context_id` | Link or null | Affected context. |
| `unit_key` / `unit_id` | Link or null | Affected unit. |
| `source_document_key` / `source_document_id` | Link or null | Affected source document. |
| `raw_details_json` | JSON text or null | Additional machine-readable details when available. |

An unsupported typed value preserves its source representation, sets `typed_value_kind=unsupported`, records a conversion error, and produces a diagnostic. It is not silently discarded.

### 16. Validation message

Logical record: `ValidationRecord`; table: `validation_messages`.

| Attribute / column | Type | Explanation |
| --- | --- | --- |
| `message_order` | Nonnegative integer | Original position in the Arelle log. |
| `level` | Text | Arelle log level. The current database contains `warning` and `inconsistency`; the field is not limited to those values. |
| `code` | Text | Arelle, XBRL, SEC, taxonomy, or plug-in message code. |
| `message_text` | Text | Whitespace-normalized human-readable message. |
| `raw_record_json` | Canonical JSON | Complete original Arelle log record, retained even after simplified fields are extracted. |
| `references` | Tuple / child rows | Ordered `ValidationReferenceRecord` values. |

The complete `raw_log_json` is stored separately as an artifact. Parsed messages provide queryable fields; they do not replace the raw log.

The configured profile captures `WARNING` and above, uses `logTextMaxLength=10000`, and does not claim complete SEC EDGAR Filer Manual validation.

### 17. Validation reference

Logical record: `ValidationReferenceRecord`; table: `validation_references`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `reference_order` | Nonnegative integer | Order within the message. |
| `raw_reference_json` | Canonical JSON | Complete Arelle reference object. |
| `resolution_status` | Controlled text | `resolved`, `ambiguous`, or `unresolved`. |
| `fact_key` / `fact_id` | Link or null | Filled only when the reference locator matches exactly one observation. |
| `source_document_key` / `source_document_id` | Link or null | Referenced source document when resolved by the extractor. |
| `source_locator` | Text or null | Arelle reference path or source-line locator. |

The extractor never guesses a fact link. Zero matches stay unresolved; multiple matches stay ambiguous.

### 18. Calculation network

Logical record: `CalculationNetworkRecord`; table: `relationship_networks`.

| Attribute / column | Type | Explanation |
| --- | --- | --- |
| `arcrole_uri` | URI text | Supported summation-item arcrole, currently Calculation 1.0 or 1.1. |
| `extraction_status` | Controlled text | Schema values are `extracted`, `extracted_empty`, or `extraction_failed`. The current extractor emits the first two; a lookup exception raises an extraction error and prevents snapshot commit instead of persisting a shortened network. |
| `relationship_count` | Nonnegative integer | Number of effective relationships Arelle returned for the arcrole. |

`extracted_empty` means lookup succeeded and found no effective arcs. It is different from extraction failure.

### 19. Calculation role

Table: `roles`.

| Column | Type / nullability | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | Snapshot-local database role identity. |
| `snapshot_id` | Foreign key | Owning snapshot. |
| `role_uri` | Text | Extended link role URI. |
| `definition` | Text or null | Arelle role-type definition. |
| `source_locator` | Text or null | Source locator captured from a relationship using the role. |

### 20. Calculation relationship / arc

Logical record: `CalculationRelationshipRecord`; table: `calculation_arcs`.

| Attribute / column | Type / nullability | Explanation |
| --- | --- | --- |
| `arcrole_uri` / `network_id` | Required link | Calculation 1.0 or 1.1 network. |
| `role_uri` / `role_id` | Required link | Extended link role that scopes the relationship. |
| `relationship_order` | Nonnegative integer | Deterministic order inside the extracted network. |
| `parent_concept_key` / `parent_concept_id` | Required concept link | Summation/source concept. |
| `child_concept_key` / `child_concept_id` | Required concept link | Contributing/target concept. |
| `exact_weight_text` | Text | Exact relationship weight, often `1` or `-1`. Kept as text to avoid floating-point loss. |
| `exact_order_text` | Text or null | Exact XLink order attribute. |
| `role_definition` / `roles.definition` | Text or null | Human-readable role definition from Arelle. |
| `link_namespace_uri` | Text or null | Namespace of the link element. |
| `link_local_name` | Text or null | Local name of the link element. |
| `arc_namespace_uri` | Text or null | Namespace of the arc element. |
| `arc_local_name` | Text or null | Local name of the arc element. |
| `source_document_key` / `source_document_id` | Link or null | Source linkbase/schema document. |
| `source_locator` | Text or null | XML node path of the relationship/arc. |
| `raw_arc_details_json` | JSON text or null | Reserved raw arc details. The current detacher does not populate it. |

These are effective Arelle relationships, not a byte-for-byte inventory of prohibited, overridden, or ineffective raw arcs. An arc also does not prove that reported facts reconcile; facts still require compatible contexts and units.

### 21. Extraction profile

Logical record: `ExtractionProfile`; stored as `evidence_snapshots.extraction_profile_json` and hashed into `extraction_profile_hash`.

| Attribute | Type | Explanation |
| --- | --- | --- |
| `application_version` | Text | Installed `sec-inline-financials` package version; falls back to `0.1.0` when package metadata is unavailable. |
| `extractor_version` | Text | Current detachment contract: `evidence-extractor-v3`. |
| `arelle_version` | Text | Installed `arelle-release` version or `unknown`. |
| `validation_options` | Ordered key/value pairs | Exact material Arelle settings listed below. |
| `transform_plugin_revision` | 16-character hash prefix | Revision derived from the canonical list of SEC transform plug-in file hashes. |
| `transform_plugin_hashes` | Ordered `(logical_name, sha256)` pairs | Exact transform plug-in files used for Inline XBRL conversions. |
| `serialization_version` | Text | Current semantic serialization contract: `evidence-v3`. |

Current validation options:

| Option | Value | Effect |
| --- | --- | --- |
| `validate` | `true` | Runs Arelle validation. |
| `calcs` | `c10d` | Calculation validation in deduplicating mode. |
| `validateDuplicateFacts` | `all` | Checks all duplicate-fact classes. |
| `logLevel` | `WARNING` | Captures warnings and higher-severity/inconsistency records. |
| `logTextMaxLength` | `10000` | Arelle-side maximum message-text length. |

Other runtime settings include online connectivity, a 60-second internet timeout, an attempt-private cache, SEC transform and taxonomy-retry plug-ins, buffered JSON logging, `keepOpen=true`, and disabled persistent Arelle configuration. Credentials, user-agent contact details, absolute local paths, timestamps, and process IDs are intentionally excluded from the profile fingerprint.

### 22. Coverage manifest

Logical record: `CoverageManifest`; stored as `coverage_manifest_json`.

| Attribute | Type | Explanation |
| --- | --- | --- |
| `recognized_fact_count` | Nonnegative integer | Observations recognized by Arelle's fact collections. |
| `unresolved_observation_count` | Nonnegative integer | Additional undefined/unresolved observations. |
| `numeric_count` | Nonnegative integer | Observations where `is_numeric is True`. |
| `nonnumeric_count` | Nonnegative integer | Observations where `is_numeric is False`. |
| `nil_count` | Nonnegative integer | Observations explicitly marked nil. A nil numeric fact can also be counted as numeric. |
| `invalid_count` | Nonnegative integer | Observations with missing validity or validity below Arelle's `VALID` threshold. |
| `context_count` | Nonnegative integer | Detached contexts. |
| `unit_count` | Nonnegative integer | Detached units. |
| `validation_message_count` | Nonnegative integer | Parsed log messages. |
| `calculation_relationship_count` | Nonnegative integer | Effective calculation arcs. |
| `source_document_count` | Nonnegative integer | Inventoried Arelle-loaded documents. |
| `filing_section_count` | Nonnegative integer | Required section records emitted by the section parser. |
| `extracted_filing_section_count` | Nonnegative integer | Section records with `extraction_status=extracted`. |

The key identity check is:

```text
recognized_fact_count + unresolved_observation_count == len(observations)
```

Counts overlap by design. For example, a nil fact can still belong to a numeric concept.

### 23. Artifact

Logical record: `InstalledArtifact`; tables: `artifacts`, `snapshot_artifacts`, and `attempt_artifacts`.

#### `artifacts`

| Column | Type | Explanation |
| --- | --- | --- |
| `id` | Integer primary key | Database artifact identity. |
| `sha256` | 64-character unique text | Hash of exact file bytes; content identity. |
| `relative_object_path` | Unique relative path | `objects/sha256/<first-two>/<full-hash>`. Absolute and traversal paths are rejected. |
| `byte_size` | Nonnegative integer | Exact file length. |
| `media_type` | Text | MIME type recorded at installation. |
| `created_at` | UTC ISO timestamp | First installation time. |

#### Link tables

| Column | Explanation |
| --- | --- |
| `snapshot_artifacts.snapshot_id` | Complete snapshot that requires the artifact. |
| `attempt_artifacts.attempt_id` | Processing attempt that produced/used the artifact, including failed-attempt logs. |
| `artifact_id` | Shared content-addressed artifact. The same bytes can support many snapshots/attempts. |
| `purpose` | `source-document`, `arelle-log`, `source-manifest`, or `failed-arelle-log` for failed attempts. |
| `logical_name` | Stable name within the owner/purpose, such as `source-0000`, `arelle-log.json`, or `source-manifest.json`. |
| `InstalledArtifact.source_document_key` | Transient logical link used while saving a bundle. It becomes `source_documents.artifact_id`; it is not stored as an `artifacts` column. |

Installed artifacts are flushed, hashed, and installed before the SQLite snapshot transaction. This can leave harmless unreferenced objects after interruption, but it prevents a committed snapshot from referencing partially written bytes.

### 24. Raw Arelle log

`raw_log_json` is the exact text returned by Arelle's buffered JSON logger. It is:

- written during the open Arelle session;
- installed as an immutable `arelle-log` artifact;
- linked to the snapshot and attempt;
- parsed into `validation_messages` and `validation_references`; and
- reloaded from the verified artifact when reconstructing `FilingEvidenceBundle`.

A failed attempt can retain a `failed-arelle-log` artifact even though no evidence snapshot committed.

### 25. Source manifest

The `source-manifest.json` artifact contains canonical JSON:

```text
{
  "version": "source-manifest-v1",
  "documents": [
    {
      "document_key": "...",
      "original_uri": "...",
      "document_kind": "...",
      "retention_kind": "...",
      "content_hash": "... or null",
      "hash_state": "verified or unavailable",
      "byte_size": 12345,
      "parent_uri": "... or null",
      "source_reference": "... or null"
    }
  ]
}
```

Documents are sorted by original URI, kind, and key. Staging paths and capture timestamps are excluded so equivalent source inputs produce the same manifest hash.

## Hashes and identity keys

| Key / hash | Material hashed | Purpose |
| --- | --- | --- |
| `document_key` | Original document URI | Deterministic loaded-document identity within the extraction design. |
| `concept_key` | Expanded name `{namespace}local` | Namespace-safe semantic concept identity; not actually a hash. |
| `context_key` | `context|document_key|node_path|fallback_order` | Deterministic context occurrence identity. |
| `unit_key` | `unit|document_key|node_path|fallback_order` | Deterministic unit occurrence identity. |
| `observation_key` | `fact|document_key|node_path|fallback_order` | Deterministic fact occurrence identity. |
| `content_hash` | Exact retained source-document bytes | Proves captured-source integrity. |
| `canonical_hash` | Serialized context or unit XML | Aids equality/integrity checks without merging occurrences. |
| `typed_hash` | Typed-dimension XML | Identifies typed-member content. |
| `content_sha256` | Normalized filing-section text | Detects section-text changes. |
| `text_payloads.sha256` | Uncompressed UTF-8 fact text | Verifies/deduplicates large compressed fact payloads. |
| `artifacts.sha256` | Exact artifact bytes | Content-addressed file identity. |
| `source_manifest_hash` | Canonical source-manifest JSON | Source-set identity. |
| `extraction_profile_hash` | Canonical extraction-profile JSON | Extractor/configuration identity. |
| `payload_hash` | Canonical semantic evidence payload | Detects meaningful changes in facts, contexts, dimensions, labels, validation, calculations, sections, and filing provenance. |

`payload_hash` deliberately excludes database IDs, attempt IDs, timestamps, process identity, temporary paths, current company display metadata, and downstream report evaluations. Captured legacy display strings are retained for replay but excluded where their Arelle object representations may vary between equivalent runs.

## SQLite table map for the raw-ingestion layer

| Group | Tables / view |
| --- | --- |
| Schema and current identity | `schema_migrations`, `companies`, `company_ciks`, `company_cik_transitions`, `filings`, `filing_provenance` |
| Processing provenance | `processing_runs`, `processing_run_filings` |
| Complete snapshot | `evidence_snapshots` |
| Files and artifacts | `artifacts`, `snapshot_artifacts`, `attempt_artifacts`, `source_documents`, `filing_sections`, `text_payloads` |
| Taxonomy concepts | `concepts`, `snapshot_concepts`, `concept_labels` |
| Contexts and dimensions | `contexts`, `context_dimensions`, read-only view `fact_dimensions` |
| Units | `units`, `unit_measures` |
| Facts and extraction diagnostics | `facts`, `extraction_diagnostics` |
| Arelle validation | `validation_messages`, `validation_references` |
| Arelle calculations | `roles`, `relationship_networks`, `calculation_arcs` |

### Complete physical column inventory

This inventory is taken from the live schema-v9 database. Detailed meanings appear in the entity sections above. Repeated columns follow these conventions:

- `id` is a database-local surrogate key unless a table documents a natural/content key instead.
- `snapshot_id` enforces the immutable filing-snapshot boundary.
- `source_document_id`, `concept_id`, `context_id`, `unit_id`, `fact_id`, `network_id`, `role_id`, `message_id`, and `artifact_id` are relational foreign keys.
- `*_order` columns preserve deterministic meaningful sequence.
- dates and timestamps are ISO-8601 text; exact monetary values and calculation weights are text rather than floating point.

| Table / view | Physical columns |
| --- | --- |
| `schema_migrations` | `version`, `filename`, `checksum`, `applied_at` |
| `companies` | `id`, `cik`, `ticker`, `current_name`, `created_at`, `updated_at`, `latest_10k_filing_date`, `latest_10q_filing_date`, `next_check_date_10k`, `next_check_date_10q` |
| `company_ciks` | `company_id`, `cik`, `legal_name`, `associated_at`, `updated_at` |
| `company_cik_transitions` | `company_id`, `predecessor_cik`, `successor_cik`, `created_at`, `effective_date` |
| `filings` | `id`, `company_id`, `accession`, `form`, `filing_date`, `report_date`, `primary_document`, `source_url`, `is_active`, `active_window_rank` |
| `filing_provenance` | `filing_id`, `company_id`, `registrant_cik`, `archive_owner_cik`, `recorded_at` |
| `processing_runs` | `id`, `company_id`, `purpose`, `requested_window_json`, `owner_pid`, `owner_process_start_identity`, `started_at`, `completed_at`, `error_summary`, `status` |
| `processing_run_filings` | `id`, `run_id`, `filing_id`, `status`, `started_at`, `completed_at`, `snapshot_id`, `error_code`, `error_text` |
| `evidence_snapshots` | `id`, `filing_id`, `completed_by_attempt_id`, `captured_company_name`, `captured_company_ticker`, `captured_filing_metadata_json`, `fiscal_year`, `fiscal_period`, `fiscal_year_source`, `fiscal_period_source`, `source_manifest_hash`, `extraction_profile_hash`, `extraction_profile_json`, `payload_hash`, `coverage_manifest_json`, `captured_at` |
| `artifacts` | `id`, `sha256`, `relative_object_path`, `byte_size`, `media_type`, `created_at` |
| `snapshot_artifacts` | `snapshot_id`, `artifact_id`, `purpose`, `logical_name` |
| `attempt_artifacts` | `attempt_id`, `artifact_id`, `purpose`, `logical_name` |
| `source_documents` | `id`, `snapshot_id`, `document_key`, `original_uri`, `document_kind`, `retention_kind`, `artifact_id`, `content_hash`, `parent_uri`, `source_reference` |
| `filing_sections` | `id`, `snapshot_id`, `section_key`, `section_order`, `part`, `item`, `title`, `extraction_status`, `source_document_id`, `heading_text`, `source_locator_start`, `source_locator_end`, `content_text`, `content_sha256`, `diagnostic` |
| `text_payloads` | `sha256`, `text_encoding`, `compression_codec`, `original_byte_size`, `compressed_byte_size`, `compressed_bytes`, `created_at` |
| `concepts` | `id`, `namespace_uri`, `local_name` |
| `snapshot_concepts` | `snapshot_id`, `concept_id`, `concept_key`, `display_qname`, `definition_status`, `data_type_namespace_uri`, `data_type_local_name`, `period_type`, `balance`, `is_numeric`, `is_abstract`, `source_document_id`, `source_locator` |
| `concept_labels` | `id`, `snapshot_id`, `concept_id`, `role_uri`, `language`, `label_text`, `source_order`, `source_document_id`, `source_locator` |
| `contexts` | `id`, `snapshot_id`, `context_key`, `source_order`, `source_document_id`, `source_locator`, `raw_xml`, `period_kind`, `xml_id`, `entity_scheme`, `entity_identifier`, `raw_start`, `raw_end`, `raw_instant`, `period_start_date`, `period_end_date`, `exclusive_end`, `segment_xml`, `scenario_xml`, `canonical_hash`, `legacy_report_dimensions_json` |
| `context_dimensions` | `id`, `snapshot_id`, `context_id`, `source_order`, `axis_namespace_uri`, `axis_local_name`, `member_kind`, `context_element`, `axis_concept_id`, `member_concept_id`, `explicit_member_namespace_uri`, `explicit_member_local_name`, `typed_xml`, `typed_text`, `typed_hash` |
| `units` | `id`, `snapshot_id`, `unit_key`, `source_order`, `source_document_id`, `source_locator`, `raw_xml`, `xml_id`, `legacy_report_unit_text`, `canonical_hash` |
| `unit_measures` | `unit_id`, `side`, `measure_order`, `namespace_uri`, `local_name`, `display_qname` |
| `facts` | `id`, `snapshot_id`, `observation_key`, `source_order`, `observation_origin`, `fact_kind`, `source_document_id`, `source_locator`, `is_nil`, `validity_code`, `validity_name`, `concept_id`, `display_qname`, `context_id`, `unit_id`, `raw_context_ref`, `raw_unit_ref`, `parent_fact_id`, `xml_id`, `source_line`, `top_level_order`, `raw_value_text`, `typed_value_kind`, `typed_value_text`, `is_numeric`, `numeric_conversion_error`, `decimals`, `precision`, `language`, `inline_metadata_json`, `legacy_report_label_text`, `raw_value_payload_sha256` |
| `extraction_diagnostics` | `id`, `snapshot_id`, `code`, `severity`, `message`, `source_order`, `fact_id`, `context_id`, `unit_id`, `source_document_id`, `raw_details_json` |
| `validation_messages` | `id`, `snapshot_id`, `message_order`, `level`, `code`, `message_text`, `raw_record_json` |
| `validation_references` | `id`, `message_id`, `snapshot_id`, `reference_order`, `raw_reference_json`, `resolution_status`, `fact_id`, `source_document_id`, `source_locator` |
| `roles` | `id`, `snapshot_id`, `role_uri`, `definition`, `source_locator` |
| `relationship_networks` | `id`, `snapshot_id`, `arcrole_uri`, `extraction_status`, `relationship_count` |
| `calculation_arcs` | `id`, `snapshot_id`, `network_id`, `role_id`, `relationship_order`, `parent_concept_id`, `child_concept_id`, `exact_weight_text`, `exact_order_text`, `link_namespace_uri`, `link_local_name`, `arc_namespace_uri`, `arc_local_name`, `source_document_id`, `source_locator`, `raw_arc_details_json` |
| `fact_dimensions` view | `fact_id`, `snapshot_id`, `dimension_id`, `source_order`, `axis_namespace_uri`, `axis_local_name`, `member_kind`, `context_element`, `explicit_member_namespace_uri`, `explicit_member_local_name`, `typed_xml`, `typed_text`, `typed_hash` |

### `schema_migrations`

| Column | Meaning |
| --- | --- |
| `version` | Positive migration number. |
| `filename` | Unique packaged SQL filename. |
| `checksum` | Checksum used to reject modified applied migrations. |
| `applied_at` | UTC application timestamp. |

### `fact_dimensions` view

This read-only view expands a fact's context dimensions without duplicating them in storage.

| View column | Meaning |
| --- | --- |
| `fact_id` | Fact occurrence. |
| `snapshot_id` | Snapshot boundary. |
| `dimension_id` | Underlying `context_dimensions.id`. |
| `source_order` | Dimension order within the context. |
| `axis_namespace_uri`, `axis_local_name` | Expanded axis identity. |
| `member_kind` | Explicit, typed, or unresolved. |
| `context_element` | Segment/scenario location. |
| `explicit_member_namespace_uri`, `explicit_member_local_name` | Explicit member identity. |
| `typed_xml`, `typed_text`, `typed_hash` | Typed-member representations. |

## Controlled values and interpretation

| Field | Allowed or expected values |
| --- | --- |
| Processing-run status | `running`, `succeeded`, `partial`, `failed`, `interrupted` |
| Filing-attempt status | `pending`, `processing`, `stored`, `reused`, `failed`, `interrupted` |
| Source retention | `retained_original`, `external_dependency_reference`, `generated_document` |
| Filing-section status | `extracted`, `not_found`, `parse_error` |
| Context period | `instant`, `duration`, `forever`, `unknown` |
| Dimension member | `explicit`, `typed`, `unresolved` |
| Unit side | `numerator`, `denominator` |
| Observation origin | `recognized`, `undefined` |
| Fact kind | `item`, `tuple`, `unresolved` |
| Arelle validity name | `unvalidated`, `unknown`, `invalid`, `none`, `valid`, `valid-id`, `valid-no-content`, or `code-N` |
| Typed value kind | `boolean`, `decimal`, `integer`, `float`, `datetime`, `date`, `string`, `qname`, `xml`, `unsupported`, or null |
| Validation-reference resolution | `resolved`, `ambiguous`, `unresolved` |
| Calculation-network status | `extracted`, `extracted_empty`, `extraction_failed` |
| SQLite booleans | `1=true`, `0=false`, SQL `NULL=unknown/not available` where null is allowed |

### Null, nil, empty, zero, and absent

| State | Meaning |
| --- | --- |
| SQL/JSON null | The attribute is unknown, unresolved, unavailable, or inapplicable. Interpret by field. |
| `is_nil=1` | A fact occurrence exists and explicitly reports nil. |
| Empty `raw_value_text` | The source lexical value is empty; use `is_nil`, validity, and typed fields to interpret it. |
| Numeric `0` | A reported value of zero. It must never be replaced with missing/null. |
| No fact row | The filing did not expose an observation matching the requested criteria. No synthetic zero or missing fact is created. |

## Current database observations

The following is a read-only snapshot of `C:\Users\johnk\SECInlineFinancials\data\evidence.sqlite3` observed on 2026-11-18. Counts can change after later ingestion.

| Item | Observed value |
| --- | ---: |
| Schema version | 9 |
| Total SQLite tables, including downstream layers | 41 |
| Companies | 6 |
| Filings | 105 |
| Completed evidence snapshots | 105 |
| Source-document records | 2,857 |
| Retained source-document artifacts | 582 |
| Global concepts | 18,094 |
| Snapshot concept records | 45,000 |
| Concept labels | 103,562 |
| Contexts | 31,257 |
| Context dimensions | 46,454 |
| Units | 782 |
| Unit measures | 887 |
| Fact occurrences | 121,896 |
| Compressed text payloads | 4,370 |
| Extraction diagnostics | 3,582 |
| Validation messages | 8,480 |
| Validation references | 20,084 |
| Calculation arcs | 13,785 |
| Filing-section records | 630 |

Observed states do not redefine allowed states. For example, all current fact rows are `recognized`, `item`, and `valid`, but the schema and extractor intentionally support undefined, tuple, unresolved, and invalid evidence.

### Observed extraction profile

The latest inspected snapshots used:

- application version `0.1.0`;
- Arelle `2.41.7`;
- extractor `evidence-extractor-v3`;
- serialization `evidence-v3`;
- `validate=true`;
- `calcs=c10d`;
- `validateDuplicateFacts=all`;
- `logLevel=WARNING`; and
- `logTextMaxLength=10000`.

### Concrete snapshot example

The latest stored AAPL 10-K snapshot observed during verification was:

| Attribute | Value |
| --- | --- |
| Snapshot ID | `69` |
| Accession | `0000320193-26-000026` |
| Filing date | `2026-11-03` |
| Report date | `2026-09-26` |
| Fiscal period | `FY 2026` |
| Source documents | 31 |
| Concepts | 522 |
| Concept labels | 1,152 |
| Contexts | 181 |
| Dimensions | 244 |
| Units / measures | 7 / 8 |
| Facts | 1,242 |
| Diagnostics | 35 |
| Validation messages / references | 84 / 185 |
| Calculation networks / arcs | 2 / 249 |
| Filing sections | 6 |
| Linked snapshot artifacts | 8 |

One stored `us-gaap:Assets` occurrence demonstrates the links:

```text
fact id:             69514
observation key:     fact:d46c2b78427cf8a0174f22bd8c088e2899b90e7acbb44d70125074ce44105778
raw / typed value:   404548000000 / 404548000000
decimals:            -6
validity:            valid
concept identity:    {http://fasb.org/us-gaap/2026}Assets
context:             instant at 2026-09-26, XML id c-19
unit:                iso4217:USD
```

This is one occurrence. Other occurrences of `Assets` can exist for comparative dates or different contexts and remain separate rows.

## How to query the raw evidence

Always query by an explicit `snapshot_id`. XML IDs, display QNames, and accession alone are not sufficient join keys for child evidence.

### List snapshots for a company

```sql
SELECT
    s.id AS snapshot_id,
    c.ticker,
    c.cik,
    f.accession,
    f.form,
    f.filing_date,
    f.report_date,
    s.fiscal_year,
    s.fiscal_period,
    s.extraction_profile_hash,
    s.payload_hash
FROM evidence_snapshots AS s
JOIN filings AS f ON f.id = s.filing_id
JOIN companies AS c ON c.id = f.company_id
WHERE upper(c.ticker) = upper(?)
ORDER BY f.report_date, f.accession, s.id;
```

### Retrieve every fact occurrence with concept, context, and unit

```sql
SELECT
    f.id,
    f.observation_key,
    f.source_order,
    f.observation_origin,
    f.fact_kind,
    f.display_qname,
    c.namespace_uri,
    c.local_name,
    f.raw_value_text,
    f.raw_value_payload_sha256,
    f.typed_value_kind,
    f.typed_value_text,
    f.is_nil,
    f.is_numeric,
    f.validity_name,
    f.decimals,
    f.precision,
    ctx.context_key,
    ctx.entity_identifier,
    ctx.period_kind,
    ctx.period_start_date,
    ctx.period_end_date,
    u.unit_key,
    u.legacy_report_unit_text
FROM facts AS f
LEFT JOIN concepts AS c ON c.id = f.concept_id
LEFT JOIN contexts AS ctx ON ctx.id = f.context_id
LEFT JOIN units AS u ON u.id = f.unit_id
WHERE f.snapshot_id = ?
ORDER BY f.source_order;
```

This direct SQL leaves compressed text values in `text_payloads`. Use `EvidenceStore.list_facts`, `get_fact`, or `load_snapshot` when you need automatic verified decompression and typed-string reconstruction.

### Retrieve dimensions for one fact

```sql
SELECT *
FROM fact_dimensions
WHERE fact_id = ?
ORDER BY source_order;
```

### Retrieve validation evidence

```sql
SELECT
    vm.id AS message_id,
    vm.message_order,
    vm.level,
    vm.code,
    vm.message_text,
    vr.reference_order,
    vr.resolution_status,
    vr.fact_id,
    vr.source_locator,
    vr.raw_reference_json
FROM validation_messages AS vm
LEFT JOIN validation_references AS vr ON vr.message_id = vm.id
WHERE vm.snapshot_id = ?
ORDER BY vm.message_order, vr.reference_order;
```

### Retrieve calculation relationships

```sql
SELECT
    rn.arcrole_uri,
    rn.extraction_status,
    r.role_uri,
    r.definition AS role_definition,
    ca.relationship_order,
    parent.namespace_uri AS parent_namespace_uri,
    parent.local_name AS parent_local_name,
    child.namespace_uri AS child_namespace_uri,
    child.local_name AS child_local_name,
    ca.exact_weight_text,
    ca.exact_order_text
FROM calculation_arcs AS ca
JOIN relationship_networks AS rn ON rn.id = ca.network_id
JOIN roles AS r ON r.id = ca.role_id
JOIN concepts AS parent ON parent.id = ca.parent_concept_id
JOIN concepts AS child ON child.id = ca.child_concept_id
WHERE ca.snapshot_id = ?
ORDER BY rn.arcrole_uri, r.role_uri, ca.relationship_order;
```

## What this evidence can and cannot prove

### It can prove

- Which observations Arelle exposed for the captured filing and extraction profile.
- Their exact stored lexical and typed representations.
- The contexts, dimensions, units, concepts, labels, and source locations attached to them.
- Which loaded filing-owned documents were retained and whether their bytes still match their hashes.
- Which warning-level validation messages and effective calculation relationships the configured Arelle run returned.
- That the stored bundle can be reconstructed without contacting the SEC or rerunning Arelle.

### It cannot prove by itself

- That the registrant's financial value is economically correct or audited.
- That every SEC EDGAR Filer Manual validation rule was run.
- That external taxonomy dependencies are fully archived for offline Arelle reprocessing.
- That dimensional members form a complete, non-overlapping total.
- That a calculation relationship reconciles actual reported facts across contexts and units.
- That a downstream annual/quarterly report or metric should select a particular fact.

## Verification basis

This document was checked against the following implementation sources:

- `evidence_models.py`
- `evidence_extraction.py`
- `arelle_adapter.py`
- `evidence_ingestion.py`
- `filing_sections.py`
- `storage/artifacts.py`
- `storage/fingerprints.py`
- `storage/evidence_store.py`
- SQL migrations `0001_evidence.sql` through `0009_company_scoped_filing_provenance.sql`
- the current schema-v9 evidence database, queried read-only on 2026-11-18

The implementation is the authority when this document and future code diverge.
