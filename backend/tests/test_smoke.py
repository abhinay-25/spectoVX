"""Smoke test: core libraries import and the PCMCI API we rely on exists."""
import importlib.metadata as md

import numpy as np


def test_versions_print():
    for pkg in ["tigramite", "lightgbm", "shap", "dowhy", "scikit-learn", "pydantic", "fastapi", "duckdb"]:
        print(pkg, md.version(pkg))


def test_pcmciplus_runs_on_toy_chain():
    from tigramite import data_processing as pp
    from tigramite.independence_tests.parcorr import ParCorr
    from tigramite.pcmci import PCMCI

    rng = np.random.default_rng(0)
    n = 600
    x = np.zeros((n, 3))
    for t in range(1, n):
        x[t, 0] = 0.5 * x[t - 1, 0] + rng.normal()
        x[t, 1] = 0.6 * x[t - 1, 0] + rng.normal()
        x[t, 2] = 0.6 * x[t - 1, 1] + rng.normal()
    pcmci = PCMCI(dataframe=pp.DataFrame(x, var_names=["a", "b", "c"]), cond_ind_test=ParCorr(), verbosity=0)
    res = pcmci.run_pcmciplus(tau_min=0, tau_max=2, pc_alpha=0.01)
    g = res["graph"]
    assert g[0, 1, 1] == "-->"  # a(t-1) -> b(t)
    assert g[1, 2, 1] == "-->"  # b(t-1) -> c(t)
