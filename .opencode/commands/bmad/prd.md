---
description: Create a comprehensive Product Requirements Document (PRD) for Level 2+ projects
agent: build
---
Load the `pm` skill via the skill tool, then execute the **PRD (Product Requirements Document)** workflow to create comprehensive requirements.

## Workflow Overview

**Goal:** Create comprehensive PRD defining functional requirements, non-functional requirements, and epics

**Phase:** 2 - Planning

**Agent:** Product Manager

**Inputs:** Product brief (if available), interactive requirements gathering

**Output:** `docs/prd-{project-name}-{date}.md`

**Best for:** Level 2+ projects (5+ stories)

---

## Requirements Gathering Process

Use TodoWrite to track: Pre-flight → FRs → NFRs → Epics → Stories → Generate → Validate → Update

### Part 1: Foundation (From Product Brief)

If product brief exists, extract executive summary, business objectives, success metrics, user personas. If not, establish foundations.

### Part 2: Functional Requirements (FRs)

**MoSCoW priorities:** Must Have, Should Have, Could Have.

**Format each FR:**
```markdown
### FR-{ID}: {Short Title}
**Priority:** {Must Have | Should Have | Could Have}
**Description:** {What the system should do - specific and testable}
**Acceptance Criteria:** - [ ] Criterion 1, - [ ] Criterion 2
**Dependencies:** {FR-XXX if applicable}
```

Typical count: Level 2: 8-15 FRs, Level 3: 15-30 FRs, Level 4: 30-50 FRs.

### Part 3: Non-Functional Requirements (NFRs)

Cover: Performance, Security, Scalability, Reliability, Usability, Maintainability, Compatibility.

Typical count: 5-12 NFRs. Each NFR must be measurable.

### Part 4: Epics

Group related FRs into epics. Epic count: Level 2: 2-4, Level 3: 4-8, Level 4: 8-15.

### Part 5: High-Level User Stories (Optional)

Create 2-3 example stories per epic, or defer to sprint planning.

### Part 6: Additional Sections

User personas, key user flows, dependencies, assumptions, out of scope, open questions, stakeholders.

---

## Generate Document

Save to: `docs/prd-{project-name}-{date}.md`

---

## Validation

Check: All Must-Have FRs defined, acceptance criteria testable, NFRs measurable, epics logical, traceability complete, out of scope stated.

---

## Notes for LLMs

- Apply MoSCoW prioritization consistently
- Ensure all requirements are testable
- Create traceability (FRs → Epics → Stories)
- Don't rush - good requirements save time later
- Validate completeness before finalizing

**Remember:** PRD quality determines implementation success. Take time to get requirements right.
