---
description: Create a focused technical specification for small projects (Level 0-1)
agent: build
---
Load the `pm` skill via the skill tool, then execute the **Tech Spec (Technical Specification)** workflow for small projects.

## Workflow Overview

**Goal:** Create focused technical specification for small projects

**Phase:** 2 - Planning

**Agent:** Product Manager

**Inputs:** Product brief (if available), requirements discussion

**Output:** `docs/tech-spec-{project-name}-{date}.md`

**Best for:** Level 0-1 projects (≤10 stories)

---

## Streamlined Requirements Process

Use TodoWrite to track: Pre-flight → Requirements → Technical → Plan → Generate → Validate → Update

### Section 1: Problem & Solution

In 2-3 sentences: what problem and what solution?

### Section 2: Requirements List

Key features as bulleted list with acceptance criteria. Typical: 3-8 requirements. Also define what's out of scope.

### Section 3: Technical Approach

Technology stack (language, framework, database, hosting), architecture overview, data model (if applicable), API design (if applicable).

### Section 4: Implementation Plan

1-10 stories. Level 0: single story. Level 1: break into logical chunks (1-3 days each).

### Section 5: Acceptance Criteria

Checklist of what must work for completion.

### Section 6: Non-Functional Requirements (Brief)

Performance, security, and other NFRs concisely.

### Section 7: Dependencies, Risks, Timeline

Dependencies, risks with mitigation, target completion date, milestones.

---

## Generate Document

Save to: `docs/tech-spec-{project-name}-{date}.md`

---

## Notes for LLMs

- Keep it lightweight - don't over-plan for small projects
- Move faster than PRD - less ceremony
- Still ensure clarity and testability
- For Level 0, keep it very simple (single story focus)
- For Level 1, provide just enough structure

**Remember:** Tech specs are for speed on small projects. Don't over-engineer the planning process.
