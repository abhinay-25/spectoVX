"""Every fixture must validate against the API contract, and the OpenAPI export must be current."""
import json
from pathlib import Path

import pytest

from causaltwin.api import schemas as S
from causaltwin.api.contract_app import build_contract_app

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "fixtures"

SINGLE = {
    "graph.json": S.CausalGraph,
    "whatif.json": S.WhatIfResult,
    "recommendation.json": S.Recommendation,
    "recommendation_abstain.json": S.Recommendation,
    "baseline.json": S.BaselineResult,
    "verify_causal.json": S.VerifyResult,
    "verify_baseline.json": S.VerifyResult,
    "results.json": S.ResultsBundle,
}
LISTS = {"graph_history.json": S.GraphRevision, "audit.json": S.AuditTrace}


def _load(name):
    data = json.loads((FIX / name).read_text())
    assert data.pop("_fixture") is True, f"{name} must be marked as a fixture"
    return data


@pytest.mark.parametrize("name, model", SINGLE.items())
def test_single_fixtures_validate(name, model):
    model.model_validate(_load(name))


@pytest.mark.parametrize("name, model", LISTS.items())
def test_list_fixtures_validate(name, model):
    items = _load(name)["items"]
    assert items
    for it in items:
        model.model_validate(it)


def test_graph_fixture_is_consistent():
    g = S.CausalGraph.model_validate(_load("graph.json"))
    node_ids = {n.id for n in g.nodes}
    assert all(e.source in node_ids and e.target in node_ids for e in g.edges)
    kinds = [e.kind for e in g.edges]
    # PCMCI+ assumes causal sufficiency, so the recorded graph has no hidden_confounder edges;
    # that kind exists in the schema for latent-aware discovery (LPCMCI, optional extra).
    assert kinds.count("correlation_only") >= 3
    assert len([k for k in kinds if k == "causal"]) >= 14
    assert len({e.id for e in g.edges}) == len(g.edges)


def test_recommendation_paths_exist_in_graph():
    g = S.CausalGraph.model_validate(_load("graph.json"))
    ids = {e.id for e in g.edges}
    rec = S.Recommendation.model_validate(_load("recommendation.json"))
    for opt in rec.options:
        assert set(opt.path_edge_ids) <= ids


def test_verify_fixtures_tell_the_true_story():
    causal = S.VerifyResult.model_validate(_load("verify_causal.json"))
    base = S.VerifyResult.model_validate(_load("verify_baseline.json"))
    assert causal.prevented and not base.prevented
    assert causal.failure_steps_after < base.failure_steps_after


def test_stream_sample():
    lines = (FIX / "stream_sample.ndjson").read_text().splitlines()
    assert json.loads(lines[0]) == {"_fixture": True}
    events = [json.loads(x) for x in lines[1:]]
    ticks = [S.TickEvent.model_validate(e["data"]) for e in events if e["event"] == "tick"]
    risks = [S.RiskEvent.model_validate(e["data"]) for e in events if e["event"] == "risk"]
    assert len(ticks) == 200 and len(risks) == 200


def test_openapi_export_is_current():
    exported = json.loads((ROOT / "docs" / "openapi.json").read_text())
    assert exported == json.loads(json.dumps(build_contract_app().openapi())), \
        "docs/openapi.json is stale: run `uv run python ../scripts/export_openapi.py` then `pnpm -C web gen:types`"


def test_contract_doc_lists_every_route():
    doc = (ROOT / "docs" / "api-contract.md").read_text()
    paths = [p for p in build_contract_app().openapi()["paths"] if "_contract" not in p]
    assert len(paths) >= 17
    missing = [p for p in paths if p.removeprefix("/api/v1") not in doc]
    assert not missing, f"missing from docs/api-contract.md: {missing}"


def test_published_results_load_through_the_api_schema():
    """Every result file in docs/results must validate against the API's schema (the Results page reads them)."""
    from causaltwin.api.main import load_results
    b = load_results(ROOT / "docs" / "results")
    assert b.scoreboards and b.generalization and b.hard and b.drift
