from tempus.odds import posterior


def test_flat_prior_with_no_data_is_uninformative():
    p = posterior(0, 0, 0.8)
    assert p["n"] == 0 and abs(p["mean"] - 0.5) < 1e-9
    assert abs(p["p_hit_target"] - 0.2) < 1e-9  # P(rate >= 0.8) under Beta(1,1)


def test_short_streak_is_not_certainty():
    p = posterior(3, 0, 0.8)
    assert p["p_hit_target"] < 0.6
    assert p["ci90"][0] < 0.5 < p["ci90"][1]


def test_long_record_concentrates():
    p = posterior(50, 5, 0.8)
    assert p["p_hit_target"] > 0.9
    assert p["ci90"][1] - p["ci90"][0] < 0.2
