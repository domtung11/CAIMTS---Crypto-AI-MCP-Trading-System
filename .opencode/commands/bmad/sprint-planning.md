---
description: Plan sprint iterations with detailed, estimated stories for implementation
agent: build
---
Load the `scrum-master` skill via the skill tool, then execute the **Sprint Planning** workflow to plan sprint iterations with detailed, estimated stories.

## Workflow Overview

**Goal:** Plan sprint iterations with detailed, estimated stories

**Phase:** 4 - Implementation (Planning)

**Agent:** Scrum Master

**Inputs:** PRD or tech-spec, architecture (if Level 2+), team capacity

**Output:** `docs/sprint-plan-{project-name}-{date}.md`, `docs/sprint-status.yaml`

**Duration:** 30-90 minutes

---

## Sprint Planning Process

Use TodoWrite to track: Pre-flight → Extract Requirements → Break Into Stories → Estimate Stories → Calculate Capacity → Allocate to Sprints → Define Goals → Generate Plan → Update Status

### Part 1: Extract and Inventory

From PRD (Level 2+): Extract all epics and associated FRs. From Tech-Spec (Level 0-1): Extract requirements list. From Architecture: Review component structure, note technical dependencies.

### Part 2: Break Epics Into Stories

For each epic, identify user stories. Size appropriately by level. Ensure all FRs are covered.

### Part 3: Estimate Story Points

Fibonacci scale: 1=Trivial, 2=Simple, 3=Moderate, 5=Complex, 8=Very Complex, 13=Too large (break down). No story >8 points.

### Part 4: Calculate Team Capacity

Ask: developers, sprint length, holidays/PTO, team experience level. Junior: 1pt=4h, Mid: 1pt=3h, Senior: 1pt=2h.

### Part 5: Allocate Stories to Sprints

Level 0: Single story, no sprint. Level 1: Single sprint, all stories. Level 2+: Multiple sprints, fill to 80-90% capacity.

### Part 6: Define Sprint Goals

SMART goals for each sprint.

### Part 7: Create Traceability

Epic-to-story and FR-to-story mapping tables.

### Part 8: Identify Risks and Dependencies

Technical, resource, dependency, and scope risks with mitigation strategies.

---

## Generate Sprint Plan Document

Save to: `docs/sprint-plan-{project-name}-{date}.md`

---

## Initialize Sprint Status

Create `docs/sprint-status.yaml` with sprint structure, story tracking, and velocity metrics.

---

## Notes for LLMs

- Break stories systematically - don't skip any FRs
- Apply sizing guidelines strictly (no stories >8 points)
- Calculate realistic capacity based on team size and experience
- Create traceability tables to ensure coverage
- Hand off to Developer when ready for implementation

**Remember:** Good sprint planning = smooth implementation. Poor planning = chaos, delays, and frustration.
