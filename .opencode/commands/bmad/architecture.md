---
description: Design system architecture that satisfies all functional and non-functional requirements
agent: build
---
Load the `architect` skill via the skill tool, then execute the **Architecture** workflow to design the system architecture.

## Workflow Overview

**Goal:** Design system architecture that satisfies all functional and non-functional requirements

**Phase:** 3 - Solutioning

**Agent:** System Architect

**Inputs:** PRD or tech-spec, architectural drivers analysis

**Output:** `docs/architecture-{project-name}-{date}.md`

**Required for:** Level 2+ projects

---

## Architecture Design Process

Use TodoWrite to track: Pre-flight → Drivers → Overview → Stack → Components → Data → API → NFRs → Generate → Validate → Update

### Part 1: Identify Architectural Drivers

Review all NFRs, identify those requiring significant architectural consideration.

### Part 2: High-Level Architecture

Based on project level: Level 2 → Modular Monolith or Layered. Level 3+ → Microservices, Event-Driven, or Hybrid. Describe main components, interactions, data flow.

### Part 3: Technology Stack

Select and justify: Frontend, Backend, Database, Infrastructure, Third-Party Services, Development & Deployment tools.

### Part 4: System Components

Define 3-10 major components with purpose, responsibilities, interfaces, dependencies, and FRs addressed.

### Part 5: Data Architecture

Data model, database design, data flow, caching layers.

### Part 6: API Design

API architecture (REST/GraphQL/gRPC), key endpoints, authentication/authorization.

### Part 7: NFR Coverage (Systematic)

For EACH NFR from PRD/tech-spec, document: requirement, architecture solution, implementation notes, validation approach.

### Part 8: Security Architecture

Authentication, authorization, data encryption, security best practices.

### Part 9: Scalability & Performance

Scaling strategy, performance optimization, caching strategy, load balancing.

### Part 10: Reliability & Availability

High availability, disaster recovery, backup strategy, monitoring & alerting.

### Part 11: Development & Deployment

Code organization, testing strategy, CI/CD pipeline, environments.

### Part 12: Traceability & Trade-offs

FR-to-component mapping, NFR-to-solution mapping, trade-off documentation.

---

## Generate Document

Save to: `docs/architecture-{project-name}-{date}.md`

---

## Validation

Check: All FRs have component assignments, all NFRs have solutions, technology choices justified, trade-offs documented, security addressed, scalability clear, data model defined, API specified.

---

## Notes for LLMs

- Systematically cover ALL FRs and NFRs - don't skip any
- Apply appropriate patterns based on project level
- Document trade-offs - no perfect solutions exist
- Validate completeness before finalizing
- Hand off to Scrum Master when ready for implementation

**Remember:** Architecture quality determines implementation success. Take time to design well - it saves enormous effort later.
