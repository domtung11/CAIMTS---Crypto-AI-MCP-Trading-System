---
description: Create a detailed user story document with acceptance criteria and technical notes
agent: build
---
Load the `scrum-master` skill via the skill tool, then execute the **Create Story** workflow to create a detailed user story document.

## Workflow Overview

**Goal:** Create detailed user story document for a single story

**Phase:** 4 - Implementation (Story Definition)

**Agent:** Scrum Master

**Inputs:** Story ID or description, sprint plan (if exists)

**Output:** `docs/stories/STORY-{ID}.md`

**Duration:** 10-20 minutes per story

---

## Pre-Flight

1. Load sprint status
2. Load sprint plan (if exists): `docs/sprint-plan-*.md`
3. Get story input:
   - If user provides STORY-ID: Find it in sprint plan
   - If user provides description: Create new story

---

## Story Creation Process

Use TodoWrite to track: Pre-flight → Gather Info → Define Story → Acceptance Criteria → Technical Details → Dependencies → Generate → Update Status

### Part 1: Story Identification

**If story ID provided (e.g., "STORY-001"):**
1. Load sprint plan
2. Find story by ID
3. Expand with full details

**If description provided:**
1. Generate next story ID
2. Ask user for epic/category and priority
3. Proceed with story creation

### Part 2: Define User Story

**Core user story format:**
```
As a {user type}
I want to {capability}
So that {benefit}
```

### Part 3: Detailed Description

Include background, scope (in/out), and user flow.

### Part 4: Acceptance Criteria

Define testable acceptance criteria. Typical count: 5-12 criteria. Each criterion should be testable (pass/fail), use specific measurable language, cover happy path and error cases.

### Part 5: Technical Notes

Implementation guidance: components involved, APIs/endpoints, database changes, third-party services, edge cases, security considerations.

### Part 6: Story Points Estimation

Apply Fibonacci scale:
- 1: Trivial (1-2 hours)
- 2: Simple (2-4 hours)
- 3: Moderate (4-8 hours)
- 5: Complex (1-2 days)
- 8: Very Complex (2-3 days)
- 13: Too large (BREAK DOWN)

### Part 7: Dependencies

Technical prerequisites, blocked stories, external dependencies.

### Part 8: Definition of Done

Standard DoD: code implemented, tests passing (≥80% coverage), integration tests, code reviewed, documentation updated.

---

## Generate Story Document

**Save to:** `docs/stories/STORY-{ID}.md`

---

## Display Summary

```
✓ Story Created!

STORY-{ID}: {Title}
Epic: {epic}
Priority: {priority}
Story Points: {points}

Document: docs/stories/STORY-{ID}.md

Ready for implementation!
Run /bmad:dev-story STORY-{ID} to begin development.
```

---

## Notes for LLMs

- Ensure acceptance criteria are specific and testable
- Include technical details to guide implementation
- Apply INVEST criteria (Independent, Negotiable, Valuable, Estimable, Small, Testable)
- Reference helpers.md for status operations
- Generate complete, production-ready story documents
- Hand off to Developer for implementation

**Remember:** A well-defined story = smooth development. Vague stories = confusion, rework, and delays.
