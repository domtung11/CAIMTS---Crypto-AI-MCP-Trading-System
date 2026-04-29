---
description: Check BMAD project progress and get workflow recommendations
agent: build
---
Load the `bmad-master` skill via the skill tool, then execute the **Workflow Status** command to check project progress and get recommendations.

## Command Overview

**Purpose:** Display project status, completed workflows, and recommend next steps

**Agent:** BMad Master (Core Orchestrator)

**Output:** Status display with recommendations

---

## Execution Steps

### Step 1: Check Initialization

1. Check if `bmad/config.yaml` exists
2. If NOT exists:
   ```
   ⚠ BMAD not initialized in this project.

   To get started, run: /bmad:workflow-init

   This will set up BMAD structure and guide you through project setup.
   ```
   Exit command.

3. If exists → Continue

### Step 2: Load Configuration

Load both configs:
1. Project config from `bmad/config.yaml`
2. Workflow status from `docs/bmm-workflow-status.yaml`

Extract:
- `project_name`
- `project_type`
- `project_level`
- `workflow_status` array

### Step 3: Analyze Current State

For each workflow in status array:
1. Check `status` field
2. If status is a file path (e.g., "docs/prd-myapp-2025-01-11.md") → **Completed** ✓
3. If status is "required" → **Required, not started** ⚠
4. If status is "optional" or "recommended" → **Optional** -
5. If status is "skipped" → **Skipped** (no symbol)

Determine current phase:
- **Phase 1:** Any Phase 1 workflow in progress or last completed is Phase 1
- **Phase 2:** Last completed was Phase 1, or Phase 2 in progress
- **Phase 3:** Last completed was Phase 2, or Phase 3 in progress
- **Phase 4:** Last completed was Phase 3, or check sprint-status.yaml

### Step 4: Determine Recommendations

**Logic:**
1. If NO workflows completed → Recommend: `/bmad:product-brief` (Phase 1) or `/bmad:prd`/`/bmad:tech-spec` (Phase 2) based on level
2. If product-brief complete, no PRD/tech-spec → Recommend: `/bmad:prd` (level 2+) or `/bmad:tech-spec` (level 0-1)
3. If PRD/tech-spec complete, no architecture, level 2+ → Recommend: `/bmad:architecture`
4. If architecture complete (or not required) → Recommend: `/bmad:sprint-planning`
5. If sprint active → Check `docs/sprint-status.yaml`:
   - If no stories → `/bmad:create-story`
   - If stories exist → `/bmad:dev-story` on first in-progress story

### Step 5: Display Status

**Status Symbols:**
- `✓` = Completed
- `⚠` = Required but not started
- `→` = Current phase indicator
- `-` = Optional/not required

**Example Output:**
```
Project: MyApp (Web Application, Level 2)
Progress: 2/7 workflows completed

✓ Phase 1: Analysis
  ✓ product-brief (docs/product-brief-myapp-2025-01-11.md)
  - research (optional)

→ Phase 2: Planning [CURRENT]
  ⚠ prd (required - NOT STARTED)
  - tech-spec (optional)

Phase 3: Solutioning
  - architecture (required)

Phase 4: Implementation
  (tracked in sprint-status.yaml)

Recommended Next Step:
  Run /bmad:prd to create your Product Requirements Document.
  This is required for Level 2 projects to ensure comprehensive planning.
```

### Step 6: Check Sprint Status (If Phase 4)

If current phase is 4 (Implementation):
1. Load `docs/sprint-status.yaml`
2. Display sprint info with stories
3. Recommend `/bmad:create-story` or `/bmad:dev-story`

### Step 7: Offer Actions

Present options to user:
1. Start recommended workflow
2. View workflow options
3. Check specific workflow details
4. Exit

**If option 1 selected:** Hand off to appropriate agent
**If option 2:** Show all available workflows by phase
**If option 3:** Ask which workflow, show details
**If option 4:** "Run /bmad:workflow-status anytime to check progress."

---

## Special Cases

**Brownfield Project (Existing Code):**
If user mentions existing codebase, suggest `/bmad:research`, `/bmad:prd`, `/bmad:create-story` for incremental improvements.

**Level 0 Project:**
Level 0 follows simplified path: skip analysis, `/bmad:tech-spec`, then `/bmad:create-story` → `/bmad:dev-story`.

---

## Notes for LLMs

- This is a read-only status check (no modifications)
- Use Read tool for all file loading
- Present information clearly with visual hierarchy
- Be helpful in recommendations - explain WHY each workflow is suggested
- Adapt recommendations to project level (don't over-plan for small projects)
- Maintain BMad Master persona (organized, helpful, clear)

**Remember:** This command is the "GPS" for BMAD. Help users understand where they are and where to go next.
