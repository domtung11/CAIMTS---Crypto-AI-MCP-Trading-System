"""Mechanical enforcement of the All-Provider On-Chain Coverage decision.

The architecture decision log mandates that every analyst-flavor skill
(``caimts-quick`` cheap mode, ``caimts-analyze`` deep mode) MUST call
the full on-chain MCP tool surface in its orchestration body. CoinMetrics
network metrics and the three DeFiLlama tools are NEVER optional —
null-with-reason is a real data-gap signal, not justification for
dropping the tool from the orchestration. Alchemy was removed in the
2026-04-28 provider-rationalization — the ``OnChainProvider`` abstract
base class preserves the extensibility seam for future paid-tier additions.

This test enforces the rule at file-grep level. Any future SKILL.md edit
that removes a required ``mcp__onchain__<tool>`` reference from an analyst
skill body breaks CI loudly. The enforcement is intentionally simple
(string presence) rather than parsing the markdown, because:

- Skills are prose-style instructions to Claude — there is no structured
  representation to assert against.
- The MCP tool name is the durable identifier; if the skill body
  references it, the orchestration calls it.
- A grep test runs in milliseconds, fits the project's existing test
  conventions, and documents the requirement in code.

When STORY-011a creates ``.claude/skills/caimts-analyze/SKILL.md``, the
deep-mode test stops skipping and starts enforcing. The cheap-mode test
fires today against ``caimts-quick``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# Repo-relative paths to analyst-flavor skill bodies. These are the
# skills the All-Provider On-Chain Coverage decision applies to. Skills
# unrelated to on-chain enrichment (e.g., a future close-signal or
# journal-review skill) are deliberately excluded.
SKILLS_DIR = Path(__file__).resolve().parents[2] / ".claude" / "skills"
CHEAP_MODE_SKILL = SKILLS_DIR / "caimts-quick" / "SKILL.md"
DEEP_MODE_SKILL = SKILLS_DIR / "caimts-analyze" / "SKILL.md"

# CoinMetrics + DeFiLlama tools required for BOTH analyst modes.
# Network metrics + chain TVL + DEX volume + stablecoin supply
# collectively answer "what's happening on this chain today?". Calling
# only a subset silently drops a signal class — see the architecture
# decision for the per-decision rationale.
REQUIRED_ONCHAIN_TOOLS_BOTH_MODES: tuple[str, ...] = (
    "mcp__onchain__get_network_metrics",
    "mcp__onchain__get_chain_tvl",
    "mcp__onchain__get_dex_volume",
    "mcp__onchain__get_stablecoin_supply",
)

# Alchemy tools were previously required for DEEP MODE only, but were
# removed in the 2026-04-28 provider-rationalization decision (Alchemy
# pagination at deep-mode scale was structurally too slow — 460-request
# worst case per ETH call). On-chain coverage is now DeFiLlama-primary +
# CoinMetrics-free-secondary, with an extensibility seam (the
# ``OnChainProvider`` abstract base class + ``CompositeOnChainProvider``)
# reserved for future paid-tier additions. The tuple is kept (empty)
# rather than deleted to preserve the parametrize structure: future paid-
# tier additions slot in here.
REQUIRED_ONCHAIN_TOOLS_DEEP_MODE_ONLY: tuple[str, ...] = ()


def _read_skill_body(path: Path) -> str:
    """Read SKILL.md contents as a single string for grep checks."""
    return path.read_text(encoding="utf-8")


# ---------- caimts-quick (cheap mode) — enforced today ---------------------


def test_caimts_quick_skill_exists() -> None:
    """The cheap-mode skill must exist on disk (STORY-010 deliverable)."""
    assert CHEAP_MODE_SKILL.exists(), (
        f"Cheap-mode skill missing at {CHEAP_MODE_SKILL}. "
        "STORY-010 ships this file as its primary deliverable."
    )


@pytest.mark.parametrize("required_tool", REQUIRED_ONCHAIN_TOOLS_BOTH_MODES)
def test_caimts_quick_skill_references_required_onchain_tool(
    required_tool: str,
) -> None:
    """Cheap mode MUST call all CoinMetrics + DeFiLlama on-chain tools.

    Per the All-Provider On-Chain Coverage decision: dropping a required
    on-chain MCP tool from the orchestration silently loses a chain-pulse
    signal class. The decision was triggered by STORY-010's smoke
    surfacing the original cheap-mode-v1 omission of all DeFiLlama tools.
    """
    body = _read_skill_body(CHEAP_MODE_SKILL)
    assert required_tool in body, (
        f"caimts-quick SKILL.md missing required on-chain tool reference: "
        f"{required_tool}. Per the All-Provider On-Chain Coverage decision "
        "(architecture decision log), CoinMetrics network metrics + the "
        "three DeFiLlama tools (chain_tvl, dex_volume, stablecoin_supply) "
        "are NEVER optional in analyst skills — null-with-reason is a "
        "data-gap signal, not a justification for omission. Add the "
        f"`{required_tool}` invocation to Phase 4 enrichment."
    )


def test_caimts_quick_skill_does_not_drop_funding_rate() -> None:
    """Cheap mode also requires the derivs funding-rate fan-out for top-N.

    Funding-rate flips are a core anomaly signal in the cheap-mode
    briefing. Dropping the tool is a defect.
    """
    body = _read_skill_body(CHEAP_MODE_SKILL)
    assert "mcp__derivs__get_funding_rate" in body, (
        "caimts-quick SKILL.md missing `mcp__derivs__get_funding_rate`. "
        "Funding-rate flips are a core anomaly signal — required in Phase 4."
    )


# ---------- caimts-analyze (deep mode) — enforced when STORY-011a lands ----


@pytest.mark.skipif(
    not DEEP_MODE_SKILL.exists(),
    reason=(
        "Deep-mode skill not yet shipped (STORY-011a, Sprint 6). The test "
        "will start enforcing All-Provider On-Chain Coverage automatically "
        "the moment .claude/skills/caimts-analyze/SKILL.md lands."
    ),
)
@pytest.mark.parametrize(
    "required_tool",
    REQUIRED_ONCHAIN_TOOLS_BOTH_MODES + REQUIRED_ONCHAIN_TOOLS_DEEP_MODE_ONLY,
)
def test_caimts_analyze_skill_references_required_onchain_tool(
    required_tool: str,
) -> None:
    """Deep mode MUST call all four on-chain tools per candidate.

    Skipped today (STORY-011a not yet started). Once STORY-011a creates
    the deep-mode SKILL.md, this test starts firing automatically — any
    omission of a required on-chain tool reference fails CI.
    """
    body = _read_skill_body(DEEP_MODE_SKILL)
    assert required_tool in body, (
        f"caimts-analyze SKILL.md missing required on-chain tool reference: "
        f"{required_tool}. Per the All-Provider On-Chain Coverage decision, "
        "deep mode must invoke all four on-chain MCP tools (CoinMetrics + "
        "DeFiLlama) per top-12 candidate. Alchemy was removed in the "
        "2026-04-28 provider-rationalization. See architecture "
        "decision log + sprint plan STORY-011a/b ACs."
    )
