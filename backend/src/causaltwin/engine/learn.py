"""Learning from outcomes: every applied fix is a small experiment on the edges it relied on.

Each edge keeps a Beta(successes, failures) record. A fix "succeeds" when the observed outcome is at least as good
as predicted (failure prevented, or risk at or below what we said). The posterior mean becomes a reliability factor
that multiplies the edge's stability in future confidence: edges that keep delivering earn trust, edges that
disappoint lose it. Only outcomes are used, never ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PRIOR_SUCCESS, PRIOR_FAILURE = 4.0, 1.0   # mild optimism: discovered edges start at 0.8 reliability


@dataclass
class EdgeReliability:
    counts: dict[str, list[float]] = field(default_factory=dict)

    def factor(self, edge_id: str) -> float:
        s, f = self.counts.get(edge_id, [0.0, 0.0])
        return (PRIOR_SUCCESS + s) / (PRIOR_SUCCESS + PRIOR_FAILURE + s + f)

    def as_dict(self) -> dict[str, float]:
        return {e: round(self.factor(e), 4) for e in self.counts}

    def update(self, path_edge_ids: list[str], predicted_risk: float, observed_failed: bool,
               observed_failure_share: float) -> list[dict]:
        """Record one outcome. Returns [{edge_id, before, after}] for the UI."""
        success = (not observed_failed) or observed_failure_share <= predicted_risk + 0.05
        changes = []
        for e in path_edge_ids:
            if e.endswith("__failure__0"):
                continue  # definition edges are not hypotheses
            before = self.factor(e)
            s, f = self.counts.get(e, [0.0, 0.0])
            self.counts[e] = [s + (1.0 if success else 0.0), f + (0.0 if success else 1.0)]
            changes.append({"edge_id": e, "before": round(before, 3), "after": round(self.factor(e), 3)})
        return changes
