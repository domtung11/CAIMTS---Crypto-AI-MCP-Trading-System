---
description: Create comprehensive UX design with wireframes, user flows, and accessibility
agent: build
---
Load the `ux-designer` skill via the skill tool, then execute the **Create UX Design** workflow for comprehensive UX design.

## Workflow Overview

**Goal:** Create comprehensive UX design with wireframes, user flows, and accessibility

**Phase:** Phase 2 (Planning) or Phase 3 (Solutioning)

**Agent:** UX Designer

**Inputs:** Requirements (PRD/tech-spec), user stories, target platforms

**Output:** UX design document with wireframes, flows, accessibility annotations, developer handoff

---

## UX Design Process

Use TodoWrite to track: Load Requirements → Define Scope → Create User Flows → Design Wireframes → Ensure Accessibility → Document Components → Generate Design Doc → Validate

### Part 1: Analyze Requirements

Load PRD/tech-spec. Extract user stories, UX-related NFRs. Ask: target platforms, design complexity level, accessibility level (WCAG A/AA/AAA), existing design system.

### Part 2: Identify Design Scope

Group user stories by screen/flow. Count total screens needed.

### Part 3: Create User Flows

For each major flow: happy path, decision points, error cases, exit points. Include ASCII diagram.

### Part 4: Design Wireframes

For each screen, create wireframe using ASCII art (quick) or structured description (detailed). Include: layout, interactions, states (default/hover/focus/active/disabled/loading), responsive behavior.

### Part 5: Ensure Accessibility

Per screen: WCAG compliance checklist (Perceivable, Operable, Understandable, Robust). Keyboard navigation, screen reader annotations, color contrast.

### Part 6: Define Components

Extract reusable components (Button, Card, Form Input, Modal, Navigation) with variants, states, sizing, and accessibility attributes.

### Part 7: Define Design Tokens

Colors (primary, semantic, neutral with contrast ratios), typography (type scale, responsive sizes), spacing (8px scale), shadows (elevation levels), border radius, breakpoints.

### Part 8: Create Developer Handoff

Implementation priorities, component CSS examples, responsive implementation guidance, accessibility attributes, required assets.

---

## Generate UX Design Document

Save to: `docs/ux-design-{project-name}.md`

---

## Validation

Map all user stories to screens. Verify WCAG compliance, keyboard navigation, screen reader compatibility, color contrast, responsive design.

---

## Notes for LLMs

- Design mobile-first, then scale up
- Always include accessibility annotations
- Define design tokens for consistency
- Extract reusable components
- Provide detailed developer handoff notes
- Map all user stories to screens

**Remember:** User-centered, accessible design ensures products work for everyone. Design with developers in mind - clear specs, design tokens, and handoff notes make implementation smooth.
