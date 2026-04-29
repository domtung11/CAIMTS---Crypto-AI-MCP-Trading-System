---
description: Create a custom workflow command for BMAD agents
agent: build
---
Load the `builder` skill via the skill tool, then execute the **Create Workflow** workflow to build a custom BMAD command.

## Workflow Overview

**Goal:** Create a custom workflow command for BMAD agents

**Phase:** Builder Module

**Agent:** Builder

**Inputs:** Workflow purpose, steps, agent, inputs/outputs

**Output:** Custom command .md file ready for installation

---

## Workflow Creation Process

Use TodoWrite to track: Define Purpose → Design Steps → Specify Inputs/Outputs → Generate Command → Test → Install

### Part 1: Define Workflow

Ask: command name (`/your-command-name`), purpose, agent to execute, inputs, outputs, duration.

### Part 2: Break Into Steps

3-10 steps in the workflow, each named as "Part N: Step Name".

### Part 3: Generate Command File

Follow BMAD command template with:
- Workflow Overview (goal, phase, agent, inputs, output, duration)
- Pre-Flight (context loading, setup)
- Process steps with TodoWrite tracking
- Generate Output section
- Update Status step
- Recommend Next Steps
- Helper References
- Notes for LLMs

### Part 4: Save and Install

Save to: `.opencode/commands/{category}/{command-name}.md`

Commands are auto-discovered by OpenCode on restart.

---

## Notes for LLMs

- Follow BMAD workflow template
- Include TodoWrite tracking steps
- Keep token-optimized
- Use proper OpenCode tool references (Read, Write, Edit, Bash, TodoWrite)

**Remember:** Custom workflows extend BMAD capabilities while maintaining patterns. They should feel native to BMAD, not like external plugins.
