"""A failed judge call must not be scored as "false" (offline; no API calls)."""
import asyncio
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import util  # noqa: E402

get_criteria_met = util.get_criteria_met
get_total_points = util.get_total_points

WEIGHTS = [2, 1, -1]  # meets criterion 1, misses criterion 2, violates the penalty
TRUE = '```json\n{"criteria_met": true}\n```'
FALSE = '```json\n{"criteria_met": false}\n```'


def _score(raw_replies):
    grades = [get_criteria_met(r) for r in raw_replies]
    points = sum(util.GRADE_MAP[g] * w for g, w in zip(grades, WEIGHTS) if g in util.GRADE_MAP)
    return grades, points


def test_clean_verdicts_unchanged():
    assert get_criteria_met(TRUE) == "true"
    assert get_criteria_met(FALSE) == "false"
    grades, points = _score([TRUE, FALSE, TRUE])
    assert util.get_clipped_points(points, WEIGHTS, grades) == 1 / 3
    assert util.get_normalized_points(points, WEIGHTS, grades) == 0.5


def test_unreadable_judge_replies_are_errors_not_false():
    assert get_criteria_met("N/A") == "error"
    assert get_criteria_met(RuntimeError("boom")) == "error"
    assert get_criteria_met('{"criteria_met": true false}') == "error"
    assert get_criteria_met("no verdict here") == "error"


def test_failed_penalty_call_does_not_raise_the_score():
    ok_grades, ok_points = _score([TRUE, FALSE, TRUE])
    bad_grades, bad_points = _score([TRUE, FALSE, "N/A"])
    assert bad_grades == ["true", "false", "error"]
    assert util.get_clipped_points(ok_points, WEIGHTS, ok_grades) == 1 / 3
    # The response with the failed call is unscored, not 2/3 (nor 0.75 normalized).
    assert math.isnan(util.get_clipped_points(bad_points, WEIGHTS, bad_grades))
    assert math.isnan(util.get_normalized_points(bad_points, WEIGHTS, bad_grades))
    assert util.count_judge_errors([ok_grades, bad_grades]) == (1, 1)


def test_get_total_points_end_to_end_with_timed_out_penalty_call(monkeypatch):
    async def fake_query(client, sem, model, prompt, *a, **k):
        if "penalty" in prompt:
            return "N/A"
        return FALSE if "missed" in prompt else TRUE

    monkeypatch.setattr(util, "async_query", fake_query)
    rubric = [["met item", "missed item", "penalty item"]]
    grades, points = asyncio.run(
        get_total_points(None, None, "judge", ["conversation"], rubric, [WEIGHTS])
    )
    assert grades == [["true", "false", "error"]]
    assert points == [2]


def test_saved_results_are_valid_json_when_a_judge_call_failed():
    import json

    import numpy as np

    results = {
        "mean_normalized": {"m": np.nanmean([0.5, float("nan")])},
        "points_normalized": {"m": [0.5, float("nan")]},
        "points_clipped": {"m": [np.float64("nan"), 1 / 3]},
        "outputs": {"0": {"grades": ["true", "error"], "weights": [2, -1]}},
    }
    text = json.dumps(util.json_safe(results), allow_nan=False)
    loaded = json.loads(text)
    assert loaded["points_normalized"]["m"] == [0.5, None]
    assert loaded["points_clipped"]["m"] == [None, 1 / 3]
    assert loaded["mean_normalized"]["m"] == 0.5
    assert loaded["outputs"]["0"]["grades"] == ["true", "error"]
