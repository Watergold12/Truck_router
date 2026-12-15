from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .checkpoints import generate_checkpoints
from .risk import RISK_SCORES, classify_weather, summarize_route_checkpoints
from .routing import get_route_options
from .weather import fetch_weather_forecasts


class TripAnalysisError(ValueError):
    """Raised when trip inputs or analysis cannot be completed."""


def _parse_departure(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise TripAnalysisError("departure_time is required as an ISO-8601 timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TripAnalysisError("departure_time must be a valid ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise TripAnalysisError("departure_time must include a timezone, such as +05:30 or Z.")
    return parsed.astimezone(timezone.utc)


def _duration_at_distance(
    distance_miles: float,
    total_distance_miles: float,
    segments: list[dict[str, Any]],
    route_duration_seconds: float,
) -> float:
    """
    Interpolate elapsed time from ORS segment distance/duration values.
    ORS segment durations are used directly; when there is one segment,
    elapsed time is interpolated within that API-provided segment.
    """
    valid_segments = [
        segment for segment in segments
        if isinstance(segment, dict)
        and isinstance(segment.get("distance"), (int, float))
        and isinstance(segment.get("duration"), (int, float))
        and segment["distance"] >= 0
        and segment["duration"] >= 0
    ]
    if not valid_segments:
        fraction = min(max(distance_miles / total_distance_miles, 0), 1)
        return route_duration_seconds * fraction

    total_segment_distance = sum(float(s["distance"]) for s in valid_segments)
    if total_segment_distance <= 0:
        fraction = min(max(distance_miles / total_distance_miles, 0), 1)
        return route_duration_seconds * fraction

    target_meters = (
        min(max(distance_miles / total_distance_miles, 0), 1)
        * total_segment_distance
    )
    elapsed = 0.0
    traversed = 0.0

    for segment in valid_segments:
        segment_distance = float(segment["distance"])
        segment_duration = float(segment["duration"])
        if target_meters >= traversed + segment_distance:
            elapsed += segment_duration
            traversed += segment_distance
        else:
            within = max(0.0, target_meters - traversed)
            fraction = within / segment_distance if segment_distance else 0.0
            elapsed += segment_duration * fraction
            break

    return min(elapsed, sum(float(s["duration"]) for s in valid_segments))


def _forecast_at_eta(forecast: dict, eta: datetime) -> dict | None:
    hourly = forecast.get("hourly", {})
    times = hourly.get("time", [])
    if not times:
        return None

    parsed_times = []
    for index, value in enumerate(times):
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            parsed_times.append((timestamp.astimezone(timezone.utc), index))
        except (TypeError, ValueError):
            continue

    if not parsed_times:
        return None

    nearest_time, index = min(parsed_times, key=lambda item: abs((item[0] - eta).total_seconds()))
    # The Open-Meteo response is hourly. Do not silently use a distant hour
    # or extrapolate outside its forecast window.
    if abs((nearest_time - eta).total_seconds()) > 30 * 60:
        return None

    def value(key: str):
        values = hourly.get(key, [])
        return values[index] if index < len(values) else None

    return {
        "forecast_time": nearest_time.isoformat(),
        "wind_speed_mph": value("wind_speed_mph"),
        "rain_in_per_hour": value("rain_in_per_hour"),
        "snowfall_in_per_hour": value("snowfall_in_per_hour"),
    }


def analyze_trip(
    *,
    origin: str,
    destination: str,
    departure_time: str,
    load_weight_lb: float,
    checkpoint_interval_miles: int = 25,
) -> dict[str, Any]:
    """Generate routes, checkpoints, ETA-aligned weather risk and recommendation."""
    if not isinstance(origin, str) or not origin.strip():
        raise TripAnalysisError("origin is required.")
    if not isinstance(destination, str) or not destination.strip():
        raise TripAnalysisError("destination is required.")
    try:
        load = float(load_weight_lb)
    except (TypeError, ValueError) as exc:
        raise TripAnalysisError("load_weight_lb must be a number.") from exc
    if load < 0:
        raise TripAnalysisError("load_weight_lb cannot be negative.")
    if checkpoint_interval_miles not in (10, 25, 50):
        raise TripAnalysisError("checkpoint_interval_miles must be 10, 25, or 50.")

    departure = _parse_departure(departure_time)
    routes = get_route_options(origin.strip(), destination.strip())
    if not routes:
        raise TripAnalysisError("The routing service returned no routes.")

    route_checkpoints: list[list[dict[str, Any]]] = []
    all_locations: list[dict[str, float]] = []

    for route in routes:
        checkpoints = generate_checkpoints(
            route["geometry"],
            interval_miles=checkpoint_interval_miles,
        )
        total_miles = float(route["distance_meters"]) / 1609.344
        duration = float(route["duration_seconds"])
        segments = route.get("segments", [])

        for checkpoint in checkpoints:
            elapsed = _duration_at_distance(
                checkpoint["distance_miles"],
                total_miles,
                segments,
                duration,
            )
            eta = departure.timestamp() + elapsed
            checkpoint["elapsed_seconds"] = round(elapsed)
            checkpoint["eta"] = datetime.fromtimestamp(
                eta, tz=timezone.utc
            ).isoformat()
            all_locations.append({
                "latitude": checkpoint["latitude"],
                "longitude": checkpoint["longitude"],
            })

        route_checkpoints.append(checkpoints)

    forecasts = fetch_weather_forecasts(all_locations)
    forecast_index = 0
    analyzed_routes = []

    for route, checkpoints in zip(routes, route_checkpoints):
        for checkpoint in checkpoints:
            forecast = forecasts[forecast_index]
            forecast_index += 1
            selected_weather = _forecast_at_eta(
                forecast,
                datetime.fromisoformat(checkpoint["eta"]),
            ) if forecast else None

            if selected_weather is None:
                checkpoint["weather"] = None
                checkpoint["risk"] = {
                    "risk_level": "unknown",
                    "risk_score": RISK_SCORES["unknown"],
                    "factors": {
                        "wind": "unknown",
                        "rain": "unknown",
                        "snow": "unknown",
                    },
                    "load_rule": None,
                }
            else:
                checkpoint["weather"] = selected_weather
                checkpoint["risk"] = classify_weather(selected_weather, load)

            # Include the full hourly series so the client-side 0–48h
            # forecast slider can use already-fetched data without new calls.
            checkpoint["forecast"] = forecast.get("hourly") if forecast else None

        summary = summarize_route_checkpoints(checkpoints)
        route_id = route["route_id"]
        analyzed_routes.append({
            "route_id": route_id,
            "name": route.get("name", route_id),
            "distance_meters": route["distance_meters"],
            "distance_km": route["distance_km"],
            "distance_miles": round(float(route["distance_meters"]) / 1609.344, 2),
            "duration_seconds": route["duration_seconds"],
            "duration_minutes": round(float(route["duration_seconds"]) / 60, 1),
            "geometry": route["geometry"],
            "origin": route.get("origin"),
            "destination": route.get("destination"),
            "checkpoints": checkpoints,
            "alternatives_available": route.get("alternatives_available", True),
            "routing_notice": route.get("routing_notice"),
            "risk_summary": summary,
            "recommendable": (
                summary["weather_coverage_percent"] == 100
                and summary["no_travel_miles"] == 0
            ),
        })

    def ranking_key(route: dict):
        summary = route["risk_summary"]
        # A route with unknown weather is not allowed to outrank one with
        # complete weather coverage. No-travel routes rank below safe routes.
        unknown = summary["has_unknown_weather"]
        no_travel = summary["no_travel_miles"] > 0
        return (
            no_travel,
            unknown,
            summary["severe_miles"],
            summary["high_miles"],
            summary["average_risk_score"] if summary["average_risk_score"] is not None else 999,
            route["duration_seconds"],
        )

    ranked = sorted(analyzed_routes, key=ranking_key)
    for position, route in enumerate(ranked, start=1):
        route["rank"] = position

    recommended = next((route for route in ranked if route["recommendable"]), None)

    return {
        "departure_time": departure.isoformat(),
        "load_weight_lb": load,
        "checkpoint_interval_miles": checkpoint_interval_miles,
        "routing_provider": "OpenRouteService",
        "weather_provider": "Open-Meteo",
        "alternatives_available": all(
            route.get("alternatives_available", True) for route in routes
        ),
        "routing_notice": next(
            (route.get("routing_notice") for route in routes if route.get("routing_notice")),
            None,
        ),
        "routes": ranked,
        "recommended_route_id": recommended["route_id"] if recommended else None,
        "recommendation_message": (
            f"{recommended['name']} is the best available route based on weather risk and travel time."
            if recommended else
            "No route has complete forecast coverage without a no-travel segment. Review the route risks before departure."
        ),
    }
