from __future__ import annotations

from typing import Any

from wc_database import strip_secret_fields


def strip_bet_links(payload: Any) -> Any:
    return strip_secret_fields(payload)


def no_vig_probabilities(outcomes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    total = 0.0
    parsed = []
    for outcome in outcomes:
        prob = outcome.get("rawImpliedProbability")
        try:
            prob = float(prob)
        except (TypeError, ValueError):
            prob = None
        item = dict(outcome)
        if prob is not None and prob > 0:
            total += prob
        parsed.append((item, prob))
    result = []
    for item, prob in parsed:
        if prob is not None and total > 0:
            item["noVigProbability"] = prob / total
        result.append(strip_secret_fields(item))
    return result
