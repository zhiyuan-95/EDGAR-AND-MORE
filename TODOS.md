# TODOS

## LLM mapping workflow

### Candidate discovery for unresolved metrics

**What:** Supply exact raw-concept selectors to the temporary evidence compiler.

**Why:** The first backend trial requires manually supplied selectors and cannot discover unexpected concepts itself.

**Context:** The approved context design at `docs/designs/temporary-llm-evidence-context.md` defines `(concept_scope, local_name)` selectors and deliberately keeps discovery upstream. Design candidate retrieval against stored Arelle concepts after the compiler contract is proven.

**Effort:** Human team M; Codex S  
**Priority:** P2  
**Depends on:** Temporary evidence compiler and manual selector trial

### Human review and accepted mapping reuse

**What:** Add a review decision flow and reuse accepted company-concept mappings across reporting periods with drift checks.

**Why:** A model recommendation is not an accepted or published mapping.

**Context:** The temporary compiler returns validated recommendations without DB writes. The approved design explicitly leaves acceptance, persistence, and reuse to a later subsystem. Define reviewer authority and concept-change invalidation before implementing persistence.

**Effort:** Human team L; Codex M  
**Priority:** P2  
**Depends on:** Temporary evidence compiler and recommendation output contract

### Adjudicated model-quality pilot

**What:** Compare recommendations and abstentions with human judgments across several companies and unresolved metrics.

**Why:** One real-company packet proves readability but cannot establish recommendation accuracy or reviewer savings.

**Context:** After the manual trial, count candidate availability, correct and false recommendations, abstentions, and reviewer effort against Direct Mapping alone. Keep company and metric selection explicit and do not infer quality from synthetic fixtures.

**Effort:** Human team M; Codex S  
**Priority:** P2  
**Depends on:** Temporary evidence compiler, qualifying stored companies, and human adjudication

## Completed
