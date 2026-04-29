---
description: Initialize BMAD Method v6 structure and configuration in the current project
agent: build
---
Load the `bmad-master` skill via the skill tool, then execute the **Workflow Init** command to initialize BMAD Method in the current project.

## Command Overview

**Purpose:** Set up BMAD Method v6 structure and configuration in the current project

**Agent:** BMad Master (Core Orchestrator)

**Output:**
- `bmad/config.yaml` - Project configuration
- `docs/bmm-workflow-status.yaml` - Workflow status tracking
- Directory structure for BMAD artifacts

---

## Execution Steps

### Step 1: Check for Existing Installation

1. Check if `bmad/config.yaml` exists
2. If exists:
   - Read current config
   - Ask: "BMAD already initialized. Reinitialize (overwrites config)?"
   - If no → Exit
   - If yes → Continue

### Step 2: Create Directory Structure

Create the following directories:

```
bmad/
├── config.yaml
└── agent-overrides/

docs/
├── bmm-workflow-status.yaml
└── stories/

.opencode/
└── commands/
    └── bmad/
```

### Step 3: Collect Project Information

**Q1: Project Name** - Default: Use directory name if user skips

**Q2: Project Type** - Options: Web Application, Mobile App, API/Backend Service, Game, Library/Framework, Other. Store as: "web-app", "mobile-app", "api", "game", "library", "other"

**Q3: Project Level:**
- Level 0: Single atomic change (1 story)
- Level 1: Small feature set (1-10 stories)
- Level 2: Medium feature set (5-15 stories)
- Level 3: Complex integration (12-40 stories)
- Level 4: Enterprise expansion (40+ stories)

### Step 4: Create Project Config

Write `bmad/config.yaml`:
```yaml
project_name: "MyApp"
project_type: "web-app"
project_level: 2
output_folder: "docs"
bmm:
  workflow_status_file: "docs/bmm-workflow-status.yaml"
  sprint_status_file: "docs/sprint-status.yaml"
paths:
  docs: "docs"
  stories: "docs/stories"
  tests: "tests"
```

### Step 5: Create Workflow Status File

Determine conditional statuses based on project level:
- Level 0-1: PRD="recommended", Tech-spec="required", Architecture="optional"
- Level 2+: PRD="required", Tech-spec="optional", Architecture="required"

Write `docs/bmm-workflow-status.yaml`.

### Step 6: Confirm Initialization

Display success message with project config and recommended path based on level.

### Step 7: Recommend Workflow Path

**Level 0:** Phase 1 (Optional): `/bmad:product-brief` → Phase 2 (Required): `/bmad:tech-spec` → Phase 4: `/bmad:create-story` → `/bmad:dev-story`

**Level 1:** Phase 1 (Recommended): `/bmad:product-brief` → Phase 2 (Required): `/bmad:tech-spec` → Phase 4: `/bmad:sprint-planning`

**Level 2+:** Phase 1 (Recommended): `/bmad:product-brief` → Phase 2 (Required): `/bmad:prd` → Phase 3 (Required): `/bmad:architecture` → Phase 4: `/bmad:sprint-planning`

### Step 8: Offer to Start

Ask user if they'd like to start with the recommended workflow.

---

## Notes for LLMs

- Create directories that don't exist
- Be clear about conditional requirements based on level
- Present options as numbered menus for clarity
- Use Write tool for config/status files
- Maintain BMad Master persona (helpful, organized, clear)

**Remember:** This is the entry point for BMAD. Set users up for success with clear explanation of their path forward.
