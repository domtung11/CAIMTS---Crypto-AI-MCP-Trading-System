---
description: Create a custom BMAD agent skill for specialized domains
agent: build
---
Load the `builder` skill via the skill tool, then execute the **Create Agent** workflow to build a custom BMAD agent.

## Workflow Overview

**Goal:** Create a custom BMAD agent skill for specialized domains

**Phase:** Builder Module

**Agent:** Builder

**Inputs:** Agent role, responsibilities, workflows, integration points

**Output:** Custom SKILL.md file ready for installation

---

## Agent Creation Process

Use TodoWrite to track: Gather Requirements → Design Agent → Define Workflows → Specify Integration → Generate Skill → Test → Install

### Part 1: Gather Requirements

Ask: agent role (e.g., QA Engineer, DevOps, Security Analyst), domain/phase, 3-7 key responsibilities.

### Part 2: Define Core Principles

3-5 guiding principles for the agent.

### Part 3: Define Workflows

1-5 slash commands the agent handles.

### Part 4: Specify Integration Points

Which agents does it work after/before/with?

### Part 5: Domain-Specific Guidance

Specific tools, frameworks, standards, patterns for this domain.

### Part 6: Generate Skill File

Create SKILL.md following BMAD template with:
- Frontmatter (name, description, version, module)
- Role and function
- Responsibilities
- Core principles
- Available commands
- Workflow execution patterns
- Integration points
- Critical actions on load
- Domain-specific guidance
- LLM notes
- Example interaction

### Part 7: Validate and Review

Display generated skill to user for review.

### Part 8: Save Skill File

Save to: `.opencode/skills/{role-name}/SKILL.md`

---

## Installation

Custom agents are saved to `.opencode/skills/` and auto-discovered by OpenCode on restart.

---

## Next Steps

- Create workflow commands: `/bmad:create-workflow`
- Create templates: Use `/bmad:create-workflow` with template option

---

## Notes for LLMs

- Follow BMAD skill template strictly
- Focus on what the agent DOES (functional, not persona)
- Keep token-optimized
- Ensure integration points are clear
- Generate skills ready for OpenCode auto-discovery (.opencode/skills/)

**Remember:** Custom agents extend BMAD's capabilities while maintaining its token-optimized, pattern-based architecture.
