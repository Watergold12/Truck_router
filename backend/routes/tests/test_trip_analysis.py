from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from django.test import Client

from routes.services.checkpoints import CheckpointError, generate_checkpoints
from routes.services.risk import classify_weather, summarize_route_checkpoints
from routes.services.analysis import analyze_trip, TripAnalysisError


def test_checkpoints_include_origin_regular_intervals_and_destination():
    geometry = {
        "type": "LineString",
        "coordinates": [[0.0, 0.0], [1.0, 0.0]],
    }
    checkpoints = generate_checkpoints(geometry, 25)

    assert checkpoints[0]["distance_miles"] == 0
    assert checkpoints[-1]["distance_miles"] > 60
    assert [round(item["distance_miles"]) for item in checkpoints[:-1]] == [0, 25, 50]
    assert sum(item["interval_miles"] for item in checkpoints) == pytest.approx(
        checkpoints[-1]["distance_miles"], abs=0.01
    )


@pytest.mark.parametrize("interval", [0, 5, 100])
def test_checkpoint_rejects_unsupported_interval(interval):
    with pytest.raises(CheckpointError):
        generate_checkpoints(
            {"type": "LineString", "coordinates": [[0, 0], [1, 0]]},
            interval,
        )


def test_checkpoint_rejects_invalid_geometry():
    with pytest.raises(CheckpointError):
        generate_checkpoints({"type": "Point", "coordinates": [0, 0]})


@pytest.mark.parametrize(
    ("weather", "expected"),
    [
        ({"wind_speed_mph": 24.9, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}, "low"),
        ({"wind_speed_mph": 25, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}, "moderate"),
        ({"wind_speed_mph": 35, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}, "high"),
        ({"wind_speed_mph": 45, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}, "severe"),
        ({"wind_speed_mph": 55, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}, "no_travel"),
        ({"wind_speed_mph": 0, "rain_in_per_hour": 1.01, "snowfall_in_per_hour": 0}, "no_travel"),
        ({"wind_speed_mph": 0, "rain_in_per_hour": 0, "snowfall_in_per_hour": 3.01}, "no_travel"),
    ],
)
def test_weather_risk_thresholds(weather, expected):
    assert classify_weather(weather, 10000)["risk_level"] == expected


def test_rain_and_snow_severe_upper_bounds_are_inclusive():
    rain_at_limit = {
        "wind_speed_mph": 0,
        "rain_in_per_hour": 1.0,
        "snowfall_in_per_hour": 0,
    }
    snow_at_limit = {
        "wind_speed_mph": 0,
        "rain_in_per_hour": 0,
        "snowfall_in_per_hour": 3.0,
    }
    assert classify_weather(rain_at_limit, 10000)["risk_level"] == "severe"
    assert classify_weather(snow_at_limit, 10000)["risk_level"] == "severe"


def test_load_rules_increase_wind_risk():
    weather = {"wind_speed_mph": 46, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}
    assert classify_weather(weather, 30000)["risk_level"] == "severe"
    assert classify_weather(weather, 30001)["risk_level"] == "no_travel"

    heavy_wind = {"wind_speed_mph": 36, "rain_in_per_hour": 0, "snowfall_in_per_hour": 0}
    result = classify_weather(heavy_wind, 40001)
    assert result["risk_level"] == "severe"
    assert result["load_rule"]


def test_missing_weather_factor_produces_unknown_overall_risk():
    result = classify_weather(
        {
            "wind_speed_mph": 10,
            "rain_in_per_hour": None,
            "snowfall_in_per_hour": 0,
        },
        10000,
    )
    assert result["risk_level"] == "unknown"
    assert result["factors"]["rain"] == "unknown"


def test_worst_weather_factor_determines_checkpoint_risk():
    weather = {"wind_speed_mph": 10, "rain_in_per_hour": 0.3, "snowfall_in_per_hour": 0}
    result = classify_weather(weather, 10000)
    assert result["risk_level"] == "high"
    assert result["factors"]["rain"] == "high"


def test_route_summary_attributes_interval_miles_to_checkpoint_risk():
    checkpoints = [
        {"interval_miles": 0, "risk": {"risk_level": "low"}},
        {"interval_miles": 25, "risk": {"risk_level": "high"}},
        {"interval_miles": 10, "risk": {"risk_level": "severe"}},
    ]
    summary = summarize_route_checkpoints(checkpoints)
    assert summary["high_miles"] == 25
    assert summary["severe_miles"] == 10
    assert summary["weather_coverage_percent"] == 100


def test_analyze_trip_integrates_routes_checkpoints_weather_and_risk(monkeypatch):
    departure = datetime(2026, 12, 15, 8, tzinfo=timezone.utc)
    route = {
        "route_id": "route-1",
        "name": "Route 1",
        "distance_meters": 100000,
        "distance_km": 100,
        "duration_seconds": 3600,
        "geometry": {
            "type": "LineString",
            "coordinates": [[0.0, 0.0], [0.9, 0.0]],
        },
        "segments": [{"distance": 100000, "duration": 3600}],
        "origin": {"address": "A", "latitude": 0, "longitude": 0},
        "destination": {"address": "B", "latitude": 0, "longitude": 1},
    }
    monkeypatch.setattr("routes.services.analysis.get_route_options", lambda *_: [route])

    def fake_forecasts(locations):
        times = [
            (departure + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
            for i in range(48)
        ]
        forecast = {
            "hourly": {
                "time": times,
                "wind_speed_mph": [10] * 48,
                "rain_in_per_hour": [0] * 48,
                "snowfall_in_per_hour": [0] * 48,
            }
        }
        return [forecast for _ in locations]

    monkeypatch.setattr(
        "routes.services.analysis.fetch_weather_forecasts",
        fake_forecasts,
    )

    result = analyze_trip(
        origin="A",
        destination="B",
        departure_time=departure.isoformat(),
        load_weight_lb=20000,
        checkpoint_interval_miles=25,
    )

    assert len(result["routes"]) == 1
    analyzed = result["routes"][0]
    assert len(analyzed["checkpoints"]) >= 3
    assert analyzed["checkpoints"][0]["eta"] == departure.isoformat()
    assert analyzed["risk_summary"]["weather_coverage_percent"] == 100
    assert result["recommended_route_id"] == "route-1"


def test_analyze_trip_requires_timezone_aware_departure():
    with pytest.raises(TripAnalysisError, match="timezone"):
        analyze_trip(
            origin="A",
            destination="B",
            departure_time="2026-12-15T08:00:00",
            load_weight_lb=10000,
        )


def test_analyze_endpoint_requires_fields():
    response = Client().post(
        "/api/analyze/",
        data={"origin": "Coimbatore"},
        content_type="application/json",
    )
    assert response.status_code == 400
    assert "missing_fields" in response.json()


def test_analyze_endpoint_returns_pipeline_result(monkeypatch):
    expected = {
        "routes": [],
        "recommended_route_id": None,
        "recommendation_message": "No safe route.",
    }
    monkeypatch.setattr("routes.views.analyze_trip", lambda **kwargs: expected)

    response = Client().post(
        "/api/analyze/",
        data={
            "origin": "Coimbatore",
            "destination": "Tiruppur",
            "departure_time": "2026-12-15T08:00:00+05:30",
            "load_weight_lb": 20000,
            "checkpoint_interval_miles": 25,
        },
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json() == expected


def test_long_route_alternative_limit_falls_back_to_single_route(monkeypatch):
    from routes.services import routing

    monkeypatch.setattr(
        "routes.services.routing.geocode_location",
        lambda address: {
            "address": address,
            "latitude": 0.0,
            "longitude": 0.0 if address == "A" else 1.0,
        },
    )
    calls = []

    def fake_request(method, endpoint, accept="application/json", **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            raise routing.RoutingServiceError(
                "Alternative routes are limited to 100000 meters."
            )
        return {
            "features": [{
                "properties": {
                    "summary": {"distance": 100000, "duration": 3600},
                    "segments": [{"distance": 100000, "duration": 3600}],
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[0.0, 0.0], [0.9, 0.0]],
                },
            }]
        }

    monkeypatch.setattr("routes.services.routing._request", fake_request)
    routes = routing.get_route_options("A", "B")

    assert len(calls) == 2
    assert "alternative_routes" in calls[0]
    assert "alternative_routes" not in calls[1]
    assert routes[0]["alternatives_available"] is False
    assert "approximately 100 km" in routes[0]["routing_notice"]
