# GLD real-filing pilot and local benchmark

Observed on 2026-12-09. This is an offline backend trial using real retained SEC filing evidence and an injected mock provider. It does not establish live-provider compatibility or model recommendation quality.

## Real evidence and exact QName recovery

The original local inventory contained complete selected windows but no stored calculation link QName for their arcs. The extractor now reads Arelle's public `linkQname` accessor and uses the new `evidence-extractor-v4` profile; serialization and database schema are unchanged.

The pilot recovered both expanded QNames from each hash-verified retained calculation XML node and its parent, using the existing source-document key and exact XPath. The replay checked role, arcrole and any existing arc QName before saving a new immutable snapshot through `EvidenceIngestionService` in an isolated store. It did not modify the source database, invent generic QNames, or rerun Arelle validation.

The sealed five-annual fixture contains these accessions:

- `0001437749-26-038190`
- `0001437749-25-036305`
- `0001437749-24-036161`
- `0001437749-23-032876`
- `0001193125-22-291881`

Fixture: [manifest](../tests/fixtures/recommendation/manifest.json), [retained filing store](../tests/fixtures/recommendation/gld-runtime.zip), [screened packet](../tests/fixtures/recommendation/gld-screened.json), [omission ledger](../tests/fixtures/recommendation/gld-screened-ledger.json). The archive is 1,817,573 bytes and includes the isolated SQLite database plus its retained artifacts. These fixtures are explicit audit/test outputs, not a runtime context cache.

## Omission audit

The three manually supplied selectors were `us-gaap:AssetsNet`, `us-gaap:Assets`, and `us-gaap:FairValueNetAssetLiability`. For the Equity target, the reviewed trial policy vetted `AssetsNet` as the broader aggregate and marked the exact `Assets` group screenable. The separate fair-value measure was retained.

One group, `Assets`, was omitted. All five usable component occurrences had a selected-primary `AssetsNet` fact in the same snapshot, matching entity, instant period, unit and dimension scope, and an original direct positive calculation arc. The independent fixture audit checked the original XML locator, endpoint labels, role, arcrole, exact weight, source hash, fact status and every usable `Assets` occurrence. It also verifies that the broader and independently meaningful fair-value groups remain selectable.

Zero incorrect omissions were found in this one audited group/five-pair case. This is not an estimate of omission safety across companies or targets. The fixed packet retains intermittent `/0` evidence; it is not a financial zero.

| Measurement | Before screening | After screening |
| --- | ---: | ---: |
| Complete canonical packet bytes | 59,134 | 32,590 |
| Supplied/retained groups | 3 | 2 |
| Exact offline mock serializer units | 65,502 | 37,024 |

The observed packet reduction was 26,544 bytes (44.9%). The mock defines one UTF-8 byte per mock token; its units are not a live tokenizer or a monetary savings estimate. One measured replay preparation took 1.29 seconds and two full recommendation trials took 2.61 seconds. A later populated-store fixture trial took 1.28 seconds; no independent fresh-developer study has run.

The sealed packet SHA-256 is `aed6589ff3669c53dfe768af53b493ab5ca64bdc78121810cb22ffa82e79b999`. The mock's selected group is `cg_3f2013ba7428798ea57154db1c282276c18a51a900684d82a0acbfde862beec0` (`AssetsNet`). This is an orchestration assertion, not a model-quality result.

## Complete annual and quarterly window

Command: `uv run --no-sync python -m examples.llm_evidence_benchmark`.

The benchmark qualified and replayed GLD's five annual plus twelve quarterly snapshots. Other companies' original windows remained ineligible for exact calculation compilation because of the missing QName coverage; they were not benchmarked as qualifying windows.

| Observed value | Result |
| --- | ---: |
| Snapshot loads / unique snapshots | 17 / 17 |
| Retained facts in the isolated store | 5,523 |
| Snapshot load time | 0.796 seconds |
| Index construction | 0.086 seconds |
| Pure compiler time | 0.013 seconds |
| Complete company request with offline mock | 4.351 seconds |
| Peak process working set | 78,716,928 bytes |
| Retained artifacts | 23,025,832 bytes |
| SQLite file | 15,814,656 bytes |
| Valid packet, one supplied `AssetsNet` candidate | 50,149 bytes |

Machine: Windows 11 build 26300, Python 3.12.14, Intel64 Family 6 Model 142 Stepping 12, 8 logical CPUs. The filesystem cache was warm. Peak memory includes imports and replay preparation, so it is not an isolated incremental compiler allocation. The provisional 1 GiB or 30-second load-plus-compile review triggers were not exceeded in this run.

The three-candidate packet for the same 17 snapshots was 102,391 bytes after screening and was rejected intact with `context_too_large`. The benchmark then measured the same full filing window with one manually supplied candidate. This demonstrates that the byte gate remains necessary even when memory and load time are modest. No context was truncated.

## Verification limits

The portable fixture tests assert exact screened and unscreened bytes, ledger order, and original-XML proof. Synthetic tests exercise alternatives, ambiguity, invalid facts, cycles, strict selected windows, lineage races, canonical serialization, provider failure and packet-local validation.

Live schema acceptance, live token counts/cost, model semantic accuracy, an independent fresh-developer onboarding time, and the wider multi-company quality pilot remain unmeasured. A configured provider must pass the exact capability and token-counter checks before any charged completion. Human approval and accepted mapping reuse remain outside this increment.
