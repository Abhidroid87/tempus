"""How long do my tasks really take vs. what I planned? (hierarchical Bayesian, PyMC)

log(actual / planned) ~ Normal(mu[demand], sigma)
mu[demand] ~ Normal(mu_all, tau)            # fresh_mind vs free_time share strength

Writes duration_calibration: the typical overrun ratio and its 10th-90th percentile
per cognitive demand. Single core, two short chains: slow and cool is the point.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import psycopg
import pymc as pm

MIN_SESSIONS = 8
GROUPS = ["fresh_mind", "free_time"]


def main() -> int:
    url = os.environ["TEMPUS_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT cognitive_demand, actual_min, planned_min FROM session_logs "
            "WHERE actual_min > 0 AND planned_min > 0 AND ended_at > now() - interval '120 days'"
        ).fetchall()
        if len(rows) < MIN_SESSIONS:
            print(f"only {len(rows)} sessions logged; need {MIN_SESSIONS} before calibration is meaningful")
            return 0
        group = np.array([GROUPS.index(r[0]) for r in rows])
        y = np.log(np.array([r[1] / r[2] for r in rows]))

        with pm.Model():
            mu_all = pm.Normal("mu_all", 0.0, 0.5)
            tau = pm.HalfNormal("tau", 0.3)
            z = pm.Normal("z", 0.0, 1.0, shape=len(GROUPS))  # non-centred: avoids the funnel with few groups
            mu = pm.Deterministic("mu", mu_all + tau * z)
            sigma = pm.HalfNormal("sigma", 0.5)
            pm.Normal("obs", mu[group], sigma, observed=y)
            idata = pm.sample(draws=500, tune=1000, chains=2, cores=1, target_accept=0.95,
                              progressbar=False, random_seed=7)

        mu_s = idata.posterior["mu"].values.reshape(-1, len(GROUPS))
        sigma_s = idata.posterior["sigma"].values.reshape(-1)
        rng = np.random.default_rng(7)
        for g, name in enumerate(GROUPS):
            n = int((group == g).sum())
            predictive = np.exp(rng.normal(mu_s[:, g], sigma_s))  # ratio for the *next* task
            conn.execute(
                "INSERT INTO duration_calibration (cognitive_demand, ratio_mean, ratio_p10, ratio_p90, n, fitted_at) "
                "VALUES (%s, %s, %s, %s, %s, now()) ON CONFLICT (cognitive_demand) DO UPDATE SET "
                "ratio_mean = EXCLUDED.ratio_mean, ratio_p10 = EXCLUDED.ratio_p10, ratio_p90 = EXCLUDED.ratio_p90, "
                "n = EXCLUDED.n, fitted_at = now()",
                (name, float(np.exp(mu_s[:, g]).mean()), *map(float, np.percentile(predictive, [10, 90])), n),
            )
            print(f"{name}: typical ratio {np.exp(mu_s[:, g]).mean():.2f} (n={n})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
