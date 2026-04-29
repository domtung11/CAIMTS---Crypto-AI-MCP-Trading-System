---
description: Conduct comprehensive research with findings, competitive analysis, and actionable recommendations
agent: build
---
Load the `creative-intelligence` skill via the skill tool, then execute the **Research** workflow for comprehensive research and insights.

## Workflow Overview

**Goal:** Conduct comprehensive research and provide actionable insights

**Phase:** Cross-phase (supports all BMAD phases)

**Agent:** Creative Intelligence

**Inputs:** Research topic, research type, specific questions

**Output:** Structured research report with findings, analysis, and recommendations

---

## Research Process

Use TodoWrite to track: Define Scope → Select Research Type → Gather Information → Analyze Findings → Create Competitive Matrix → Extract Insights → Generate Report

### Part 1: Define Research Scope

Identify research topic, type (Market/Competitive/Technical/User/Mixed), specific questions (3-7), and constraints.

### Part 2: Select Research Methods

Based on type: WebSearch for industry data, WebFetch for documentation and product pages, Task tool for codebase research, etc.

### Part 3: Gather Information

Execute research using appropriate tools. Capture per-source with URLs.

### Part 4: Analyze Findings

Synthesize information per research question with supporting evidence and confidence level.

### Part 5: Create Competitive Matrix (if applicable)

Feature comparison table, pricing comparison.

### Part 6: Extract Key Insights

5-10 actionable insights with findings, implications, recommendations, and priority.

---

## Generate Research Report

Save to: `docs/research-{topic}-{date}.md`

Report includes: executive summary, methodology, findings per question, detailed analysis, competitive landscape, key insights, recommendations (immediate/short-term/long-term), research gaps, sources.

---

## Notes for LLMs

- Cite all sources with URLs
- Quantify findings when possible (market size, feature counts)
- Note confidence level for each finding
- Identify research gaps and recommend follow-up
- Extract actionable insights, not just raw data

**Remember:** Research should answer specific questions with evidence-based findings and actionable recommendations.
