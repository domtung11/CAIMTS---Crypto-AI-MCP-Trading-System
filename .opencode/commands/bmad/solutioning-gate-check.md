---
description: Validate architecture completeness and quality before moving to implementation
agent: build
---
Load the `architect` skill via the skill tool, then execute the **Solutioning Gate Check** workflow to validate architecture quality.

## Workflow Overview

**Goal:** Validate architecture completeness and quality before moving to implementation

**Phase:** 3 - Solutioning (Gate)

**Agent:** System Architect

**Inputs:** Architecture document, PRD or tech-spec

**Output:** Validation report with pass/fail and detailed findings

**Required for:** Level 2+ projects (or any project with architecture)

---

## Validation Process

Use TodoWrite to track: Pre-flight → Load Docs → Extract Requirements → Validate Coverage → Check Quality → Generate Report

### Part 1: Load and Parse Documents

Extract all FRs and NFRs from PRD/tech-spec, extract architecture sections.

### Part 2: Validate FR Coverage

For each FR: check if covered in architecture, verify component assignment, record findings. Target: ≥90% coverage.

### Part 3: Validate NFR Coverage

For each NFR: check dedicated section, solution quality, measurable target, trade-offs. Target: ≥90% coverage.

### Part 4: Architecture Quality Checks

Systematic checklist covering: system design, technology stack, data architecture, API design, security, scalability, reliability, development/deployment, traceability, completeness. Target: ≥80% passed.

---

## Generate Gate Check Report

**Gate Decision Criteria:**
- **PASS:** FR≥90%, NFR≥90%, Quality≥80%, No blockers
- **CONDITIONAL PASS:** FR≥80%, NFR≥80%, Quality≥70%, Mitigated blockers
- **FAIL:** Below thresholds or critical blockers

Save to: `docs/solutioning-gate-check-{project-name}-{date}.md`

---

## Notes for LLMs

- Apply objective pass/fail criteria
- Generate comprehensive report even if architecture fails
- If FAIL, provide specific, actionable feedback
- CONDITIONAL PASS is valid when core architecture is solid but details need work
- Hand off to Scrum Master only if PASS or CONDITIONAL PASS

**Remember:** The gate check protects implementation quality. Better to catch architectural gaps now than discover them mid-development.
