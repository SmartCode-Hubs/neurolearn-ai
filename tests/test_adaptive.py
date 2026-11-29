import random

import pytest

from neurolearn import adaptive as A


def test_single_attempt_bands_follow_score():
    assert A.compute_mastery([0.4]).band == "foundation"
    assert A.compute_mastery([0.6]).band == "developing"
    assert A.compute_mastery([0.8]).band == "proficient"
    assert A.compute_mastery([1.0]).band == "mastered"


def test_known_values():
    assert A.compute_mastery([0.4]).mastery == 38.0
    assert A.compute_mastery([0.9]).mastery == 85.5
    assert A.compute_mastery([1, 1, 1]).mastery == 100.0


def test_mastery_increases_with_accuracy():
    values = [A.compute_mastery([s / 10]).mastery for s in range(0, 11)]
    assert values == sorted(values)


def test_recent_accuracy_weights_newest_attempt_most():
    assert A.recent_accuracy([0.0, 1.0]) > 0.5 > A.recent_accuracy([1.0, 0.0])


def test_consistency_values():
    assert A.consistency([0.7]) == 0.5            # not enough evidence
    assert A.consistency([0.7, 0.9]) == 0.5       # still not enough evidence
    assert A.consistency([0.8, 0.8, 0.8]) == pytest.approx(1.0)
    assert A.consistency([0.0, 1.0, 0.0, 1.0]) < 0.1


def test_steady_improvement_or_decline_is_not_inconsistency():
    assert A.consistency([0.4, 0.6, 0.8, 1.0]) == pytest.approx(1.0)
    assert A.consistency([1.0, 0.8, 0.6, 0.4]) == pytest.approx(1.0)


def test_trend_direction():
    assert A.trend_slope([0.4, 0.6, 0.8]) == pytest.approx(0.2)
    assert A.trend_slope([0.8, 0.6, 0.4]) == pytest.approx(-0.2)
    assert A.trend_slope([0.5]) == 0.0


def test_improving_student_scores_higher_than_declining_one():
    assert A.compute_mastery([0.4, 0.6, 0.8]).mastery > A.compute_mastery([0.8, 0.6, 0.4]).mastery


def test_mastery_always_within_bounds():
    rng = random.Random(7)
    for _ in range(300):
        scores = [rng.random() for _ in range(rng.randint(1, 12))]
        assert 0 <= A.compute_mastery(scores).mastery <= 100


def test_requires_at_least_one_attempt():
    with pytest.raises(ValueError):
        A.compute_mastery([])


def test_revision_interval_depends_on_band_and_trend():
    assert A.revision_interval("foundation", 0.0, 1) == 1
    assert A.revision_interval("developing", 0.0, 1) == 3
    assert A.revision_interval("proficient", 0.0, 1) == 7
    assert A.revision_interval("mastered", 0.0, 1) == 14
    assert A.revision_interval("proficient", -0.2, 3) < 7      # falling trend shortens
    assert A.revision_interval("proficient", 0.2, 3) > 7       # rising trend lengthens
    assert A.revision_interval("proficient", -0.2, 1) == 7     # one attempt: no trend evidence


def test_retention_curve():
    assert A.estimated_retention(0, 7) == 1.0
    assert A.estimated_retention(7, 7) == pytest.approx(0.70)
    assert A.estimated_retention(3, 7) > A.estimated_retention(10, 7)


POOL = [{"id": i, "difficulty": d} for i, d in enumerate([1, 1, 2, 2, 3, 3])]


def _levels(chosen):
    return sorted(q["difficulty"] for q in chosen)


def test_question_mix_adapts_to_band():
    rng = random.Random(1)
    assert _levels(A.select_questions(POOL, "foundation", 5, rng)).count(3) == 1
    assert _levels(A.select_questions(POOL, "proficient", 5, rng)).count(1) == 1
    assert _levels(A.select_questions(POOL, "mastered", 5, rng)).count(3) == 2
    assert len(A.select_questions(POOL, None, 5, rng)) == 5


def test_selected_questions_are_ordered_easy_to_hard_and_unique():
    chosen = A.select_questions(POOL, "developing", 5, random.Random(3))
    assert _levels(chosen) == [q["difficulty"] for q in chosen]
    assert len({q["id"] for q in chosen}) == 5


def _result(score):
    return A.compute_mastery([score])


def test_recommendations_differ_by_performance():
    low = A.build_recommendations("Topic", _result(0.4), 0.4, ["Part A"], "Next", 1)
    mid = A.build_recommendations("Topic", _result(0.6), 0.6, ["Part B"], "Next", 3)
    high = A.build_recommendations("Topic", _result(0.8), 0.8, [], "Next", 7)
    top = A.build_recommendations("Topic", _result(1.0), 1.0, [], "Next", 14)
    assert low[0].kind == "foundation" and "Part A" in low[0].detail
    assert mid[0].kind == "practice"
    assert high[0].kind == "advanced"
    assert top[0].kind == "next_topic"
    assert len({r[0].title for r in (low, mid, high, top)}) == 4


def test_trend_warnings_appear_only_with_evidence():
    falling = A.compute_mastery([0.8, 0.6, 0.4])
    kinds = [r.kind for r in A.build_recommendations("T", falling, 0.4, [], None, 1)]
    assert "warning" in kinds
    single = [r.kind for r in A.build_recommendations("T", _result(0.4), 0.4, [], None, 1)]
    assert "warning" not in single
