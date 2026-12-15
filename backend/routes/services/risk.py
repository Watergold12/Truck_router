from __future__ import annotations

from typing import Any

RISK_SCORES = {
    "low": 0,
    "moderate": 1,
    "high": 2,
    "severe": 3,
    "no_travel": 4,
    "unknown": 5,
}


def _classify(
    value: float | int | None,
    thresholds: tuple[float, ...],
    *,
    final_inclusive: bool = False,
) -> str:
    """Classify a value using the assessment thresholds."""
    if value is None:
        return "unknown"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if number < 0:
        return "unknown"
    if number < thresholds[0]:
        return "low"
    if number < thresholds[1]:
        return "moderate"
    if number < thresholds[2]:
        return "high"
    if number < thresholds[3] or (final_inclusive and number == thresholds[3]):
        return "severe"
    return "no_travel"


def classify_weather(
    weather: dict[str, Any],
    load_weight_lb: float,
) -> dict[str, Any]:
    """
    Classify wind, rain and snow independently, then use the worst result.
    Load rules can only increase wind severity.
    """
    wind = weather.get("wind_speed_mph")
    rain = weather.get("rain_in_per_hour")
    snow = weather.get("snowfall_in_per_hour")

    wind_risk = _classify(wind, (25, 35, 45, 55))
    rain_risk = _classify(rain, (0.10, 0.25, 0.50, 1.00), final_inclusive=True)
    snow_risk = _classify(snow, (0.5, 1.0, 2.0, 3.0), final_inclusive=True)

    load_rule = None
    if wind is not None:
        wind_value = float(wind)
        if wind_value >= 55:
            wind_risk = "no_travel"
            load_rule = "Wind at or above 55 mph: no travel for every load."
        elif 45 <= wind_value < 55 and load_weight_lb > 30000:
            wind_risk = "no_travel"
            load_rule = "Wind of 45–54 mph with a load above 30,000 lb: no travel."
        elif 35 <= wind_value < 45 and load_weight_lb > 40000:
            if RISK_SCORES[wind_risk] < RISK_SCORES["severe"]:
                wind_risk = "severe"
            load_rule = "Wind of 35–44 mph with a load above 40,000 lb: severe risk."

    factors = {
        "wind": wind_risk,
        "rain": rain_risk,
        "snow": snow_risk,
    }
    known = [risk for risk in factors.values() if risk != "unknown"]
    worst_known = (
        max(known, key=lambda risk: RISK_SCORES[risk])
        if known else "unknown"
    )
    has_missing_factor = len(known) != len(factors)
    # Incomplete weather data is never presented as a complete risk rating.
    # Individual known factors remain visible in the factors breakdown.
    overall = "unknown" if has_missing_factor else worst_known

    return {
        "risk_level": overall,
        "risk_score": RISK_SCORES[overall],
        "factors": factors,
        "load_rule": load_rule,
    }


def summarize_route_checkpoints(checkpoints: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize interval miles by the risk at each interval's ending checkpoint."""
    miles_by_risk = {name: 0.0 for name in RISK_SCORES}
    weighted_score = 0.0
    scored_miles = 0.0
    unknown_miles = 0.0

    for checkpoint in checkpoints:
        miles = float(checkpoint.get("interval_miles", 0))
        risk = checkpoint.get("risk", {}).get("risk_level", "unknown")
        if risk not in miles_by_risk:
            risk = "unknown"
        miles_by_risk[risk] += miles
        if risk == "unknown":
            unknown_miles += miles
        else:
            weighted_score += RISK_SCORES[risk] * miles
            scored_miles += miles

    total_miles = sum(miles_by_risk.values())
    average_risk = weighted_score / scored_miles if scored_miles else None
    coverage = (
        (total_miles - unknown_miles) / total_miles * 100
        if total_miles else 0.0
    )

    return {
        "miles_by_risk": {key: round(value, 2) for key, value in miles_by_risk.items()},
        "total_miles": round(total_miles, 2),
        "average_risk_score": round(average_risk, 3) if average_risk is not None else None,
        "weather_coverage_percent": round(coverage, 1),
        "severe_miles": round(miles_by_risk["severe"], 2),
        "high_miles": round(miles_by_risk["high"], 2),
        "no_travel_miles": round(miles_by_risk["no_travel"], 2),
        "has_unknown_weather": unknown_miles > 0,
    }
