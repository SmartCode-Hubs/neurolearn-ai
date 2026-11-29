"""NeuroLearn AI adaptive learning engine.

This module is deliberately free of Flask and database code so that every formula
can be unit-tested and explained. It is *rule-based adaptive intelligence*: a
transparent mathematical model, not a trained machine-learning model.

Inputs are a student's quiz accuracies for one topic, in chronological order
(each value between 0 and 1). Outputs are a mastery score (0-100), a mastery band,
a revision interval, a retention estimate, the mix of questions for the next quiz
and a set of personalised recommendations.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

# ---- Model parameters (documented in docs/ADAPTIVE_ALGORITHM.md) -------------
WINDOW = 5                 # number of most recent attempts used for "recent" measures
DECAY = 0.6                # exponential weight decay per attempt of age
W_RECENT = 0.6             # weight of recent accuracy in the base score
W_HISTORY = 0.4            # weight of historical accuracy in the base score
CONSISTENCY_SD_REF = 0.30  # RMS distance from the trend line at which consistency reaches 0
CONSISTENCY_FLOOR = 0.90   # mastery multiplier when consistency = 0
TREND_CAP = 0.10           # slope (per attempt) that earns the maximum trend adjustment
TREND_POINTS = 50.0        # => at most +/- 5 mastery points from the trend
RETENTION_TARGET = 0.70    # revision is due when estimated retention falls to 70 %

BANDS = (
    ("foundation", 0.0, 50.0),
    ("developing", 50.0, 75.0),
    ("proficient", 75.0, 90.0),
    ("mastered", 90.0, 100.01),
)
BAND_LABELS = {
    "foundation": "Needs foundation",
    "developing": "Developing",
    "proficient": "Proficient",
    "mastered": "Mastered",
}
REVISION_BASE_DAYS = {"foundation": 1, "developing": 3, "proficient": 7, "mastered": 14}


@dataclass(frozen=True)
class MasteryResult:
    mastery: float             # 0-100
    recent_accuracy: float     # 0-1, exponentially weighted
    historical_accuracy: float # 0-1, simple mean of all attempts
    consistency: float         # 0-1
    trend: float               # slope of accuracy per attempt (can be negative)
    attempts: int
    band: str

    @property
    def band_label(self) -> str:
        return BAND_LABELS[self.band]


@dataclass(frozen=True)
class Recommendation:
    kind: str
    title: str
    detail: str
    priority: int  # 1 = most important


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# ---- Component measures -------------------------------------------------------
def recent_accuracy(scores: Sequence[float]) -> float:
    """Exponentially weighted mean of the last WINDOW attempts (newest weighs most)."""
    last = list(scores)[-WINDOW:]
    weights = [DECAY ** (len(last) - 1 - i) for i in range(len(last))]
    return sum(w * s for w, s in zip(weights, last)) / sum(weights)


def historical_accuracy(scores: Sequence[float]) -> float:
    return sum(scores) / len(scores)


def trend_slope(scores: Sequence[float]) -> float:
    """Least-squares slope of accuracy against attempt index over the last WINDOW attempts."""
    last = list(scores)[-WINDOW:]
    n = len(last)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(last) / n
    num = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(last))
    den = sum((i - mean_x) ** 2 for i in range(n))
    return num / den


def consistency(scores: Sequence[float]) -> float:
    """How predictable recent results are: 1 = results follow a smooth line, 0 = erratic.

    It is measured as the root-mean-square distance of the recent scores from their own
    trend line, so steady improvement or steady decline is NOT treated as inconsistency.
    With fewer than three attempts there is not enough evidence, so 0.5 is returned.
    """
    last = list(scores)[-WINDOW:]
    n = len(last)
    if n < 3:
        return 0.5
    slope = trend_slope(last)
    mean_x = (n - 1) / 2
    mean_y = sum(last) / n
    residuals = [y - (mean_y + slope * (i - mean_x)) for i, y in enumerate(last)]
    rms = math.sqrt(sum(r * r for r in residuals) / n)
    return clamp(1.0 - rms / CONSISTENCY_SD_REF, 0.0, 1.0)


def band_for(mastery: float) -> str:
    for name, low, high in BANDS:
        if low <= mastery < high:
            return name
    return "mastered" if mastery >= 100 else "foundation"


def compute_mastery(scores: Sequence[float]) -> MasteryResult:
    """Combine the component measures into a single explainable mastery score.

        base    = 0.6 * recent + 0.4 * historical
        mastery = 100 * base * (0.9 + 0.1 * consistency) + 50 * clamp(slope, -0.1, 0.1)
    """
    if not scores:
        raise ValueError("at least one attempt is required")
    clean = [clamp(float(s), 0.0, 1.0) for s in scores]
    recent = recent_accuracy(clean)
    hist = historical_accuracy(clean)
    cons = consistency(clean)
    slope = trend_slope(clean)
    base = W_RECENT * recent + W_HISTORY * hist
    mastery = 100.0 * base * (CONSISTENCY_FLOOR + (1 - CONSISTENCY_FLOOR) * cons)
    mastery += TREND_POINTS * clamp(slope, -TREND_CAP, TREND_CAP)
    mastery = clamp(mastery, 0.0, 100.0)
    return MasteryResult(
        mastery=round(mastery, 1),
        recent_accuracy=round(recent, 4),
        historical_accuracy=round(hist, 4),
        consistency=round(cons, 4),
        trend=round(slope, 4),
        attempts=len(clean),
        band=band_for(mastery),
    )


# ---- Spaced revision and retention -------------------------------------------
def revision_interval(band: str, trend: float, attempts: int) -> int:
    """Days until the topic should be revised.

    The band sets the base interval. A clearly falling trend halves it and a clearly
    rising trend lengthens it by a quarter (only once there are >= 2 attempts).
    """
    days = REVISION_BASE_DAYS[band]
    if attempts >= 2 and trend < -0.05:
        days = max(1, round(days / 2))
    elif attempts >= 2 and trend > 0.05:
        days = round(days * 1.25)
    return days


def stability_days(interval_days: int) -> float:
    """Memory-stability constant S chosen so that retention equals RETENTION_TARGET
    exactly on the scheduled revision date."""
    return interval_days / -math.log(RETENTION_TARGET)


def estimated_retention(days_since_last: float, interval_days: int) -> float:
    """Forgetting-curve style estimate  R(t) = exp(-t / S)  (a model estimate, not a measurement)."""
    if days_since_last <= 0:
        return 1.0
    return math.exp(-days_since_last / stability_days(interval_days))


# ---- Adaptive question selection ----------------------------------------------
def select_questions(questions: Sequence[Mapping], band: Optional[str], n: int,
                     rng: Optional[random.Random] = None) -> list:
    """Choose n questions whose difficulty mix suits the student's current band.

    Question difficulty is 1 (easy), 2 (medium) or 3 (hard).
        foundation  -> more easy/medium, at most one hard question
        proficient / mastered -> fewer easy questions, more hard ones
        developing / no history -> balanced, with one random difficulty trimmed
    The selected questions are returned ordered from easiest to hardest.
    """
    rng = rng or random.Random()
    pool = {1: [], 2: [], 3: []}
    for q in questions:
        pool[int(q["difficulty"])].append(q)
    for items in pool.values():
        rng.shuffle(items)

    if band == "foundation":
        target = {1: 2, 2: 2, 3: 1}
    elif band in ("proficient", "mastered"):
        target = {1: 1, 2: 2, 3: 2}
    else:
        target = {1: 2, 2: 2, 3: 2}
        target[rng.choice((1, 2, 3))] -= 1

    chosen = []
    for level in (1, 2, 3):
        chosen.extend(pool[level][: target[level]])
    if len(chosen) < n:  # top up from whatever is left
        leftovers = [q for level in (1, 2, 3) for q in pool[level] if q not in chosen]
        rng.shuffle(leftovers)
        chosen.extend(leftovers[: n - len(chosen)])
    chosen = chosen[:n]
    chosen.sort(key=lambda q: int(q["difficulty"]))
    return chosen


# ---- Personalised recommendations ---------------------------------------------
def _focus_text(concepts: Sequence[str]) -> str:
    return ", ".join(concepts[:3])


def build_recommendations(topic_title: str, result: MasteryResult, accuracy: float,
                          missed_concepts: Sequence[str], next_topic_title: Optional[str],
                          interval_days: int) -> list:
    """Create recommendations from the student's actual result for this attempt."""
    m = f"{result.mastery:.0f}%"
    day_word = "day" if interval_days == 1 else "days"
    focus = _focus_text(missed_concepts)
    recs = []

    if result.band == "foundation":
        extra = f", especially: {focus}" if focus else ""
        recs.append(Recommendation(
            "foundation", f"Rebuild the foundations of {topic_title}",
            f"Your mastery is {m} (this quiz: {accuracy:.0%}). Start with the foundation recap "
            f"and re-read the study notes{extra}. Then take the quiz again.", 1))
        recs.append(Recommendation(
            "practice", "Retake an easier-weighted quiz",
            "Your next quiz will contain more easy and medium questions so you can rebuild "
            "confidence and measure genuine progress.", 2))
    elif result.band == "developing":
        extra = f"Concentrate on: {focus}." if focus else "Review the explanations for any questions you missed."
        recs.append(Recommendation(
            "practice", f"Practise the weak spots in {topic_title}",
            f"You are developing well (mastery {m}, this quiz: {accuracy:.0%}). {extra}", 1))
        recs.append(Recommendation(
            "practice", "Take a consolidation quiz",
            "Another attempt with a balanced mix of questions will show whether the gaps have closed.", 2))
    elif result.band == "proficient":
        recs.append(Recommendation(
            "advanced", "Try the advanced challenge exercises",
            f"You are proficient (mastery {m}, this quiz: {accuracy:.0%}). Work through the challenge "
            "exercises for this topic; your next quiz will include more hard questions.", 1))
        if next_topic_title:
            recs.append(Recommendation(
                "next_topic", f"Start the next topic: {next_topic_title}",
                "You are ready to keep moving while revising this topic on schedule.", 2))
        if focus:
            recs.append(Recommendation(
                "practice", "Close the remaining gaps",
                f"A quick look at {focus} would turn this into full mastery.", 3))
    else:  # mastered
        if next_topic_title:
            recs.append(Recommendation(
                "next_topic", f"Move on to {next_topic_title}",
                f"Excellent work: mastery {m} (this quiz: {accuracy:.0%}). You are ready for new material.", 1))
        else:
            recs.append(Recommendation(
                "next_topic", "Explore another subject",
                f"Excellent work: mastery {m}. You have reached the end of this subject's topics, "
                "so try a different subject.", 1))
        recs.append(Recommendation(
            "advanced", "Stretch yourself with the challenge exercises",
            "Attempt the challenge exercises to deepen understanding beyond the quiz.", 2))

    recs.append(Recommendation(
        "revision", f"Revise {topic_title} again in {interval_days} {day_word}",
        "Spaced revision at the right time helps knowledge stay available. "
        f"Your reminder is scheduled for {interval_days} {day_word} from now.", 4))

    if result.attempts >= 2 and result.trend < -0.05:
        recs.append(Recommendation(
            "warning", "Your recent scores are going down",
            "Slow down, re-read the recap before the next quiz, and avoid answering too quickly.", 2))
    elif result.attempts >= 2 and result.trend > 0.05:
        recs.append(Recommendation(
            "encouragement", "Your scores are improving",
            "Your results are trending upwards across attempts. Keep the same study routine.", 5))
    if result.attempts >= 3 and result.consistency < 0.5:
        recs.append(Recommendation(
            "routine", "Aim for steadier results",
            "Your scores vary a lot from attempt to attempt. Short, regular study sessions "
            "usually produce more stable results.", 5))

    recs.sort(key=lambda r: r.priority)
    return recs
