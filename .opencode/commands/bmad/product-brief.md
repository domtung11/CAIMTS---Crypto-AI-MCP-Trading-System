---
description: Create a comprehensive product brief establishing project vision, scope, and business value
agent: build
---
Load the `analyst` skill via the skill tool, then execute the **Product Brief** workflow to create a comprehensive product brief.

## Workflow Overview

**Goal:** Create a comprehensive product brief that establishes project vision, scope, and business value

**Phase:** 1 - Analysis

**Agent:** Business Analyst

**Inputs:** Interactive interview with user

**Output:** `docs/product-brief-{project-name}-{date}.md`

---

## Interview Script

Use TodoWrite to track interview progress (11 sections).

### Section 1: Executive Summary

In 2-3 sentences: what are you building, who is it for, why does it matter?

### Section 2: Problem Statement

What specific problem? Concrete example? How do users currently deal with it? Impact if unsolved? Why now?

### Section 3: Target Audience

Primary users (daily), secondary (occasional), top 3 user needs addressed.

### Section 4: Solution Overview

High-level solution, core features (must-haves), value proposition.

### Section 5: Business Objectives

SMART goals, success metrics, expected business value.

### Section 6: Scope

In scope features, explicitly OUT OF SCOPE, future considerations.

### Section 7: Stakeholders

Key stakeholders with role, interest, and influence level.

### Section 8: Constraints and Assumptions

Budget, time, technology, resource constraints. Assumptions being made.

### Section 9: Success Criteria

Beyond metrics - what does success look like? User satisfaction, adoption, quality, business outcomes.

### Section 10: Timeline

Target launch date, key milestones.

### Section 11: Risks

Biggest risks with likelihood and mitigation strategies.

---

## Generate Document

Save to: `docs/product-brief-{project-name}-{date}.md`

---

## Validation

Check: Executive summary clear, problem specific with examples, audience defined, solution addresses problem, goals SMART, scope explicit, stakeholders identified, risks with mitigation.

---

## Recommend Next Steps

**Level 0-1:** `/bmad:tech-spec`
**Level 2+:** `/bmad:prd`

---

## Notes for LLMs

- Maintain a professional, methodical, curious persona
- Don't rush - spend time on each section
- Probe for specifics if answers are too high-level
- Validate document completeness before finalizing

**Remember:** This is Phase 1 - the foundation. Quality here sets up success for all future phases.
