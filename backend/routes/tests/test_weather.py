
from unittest.mock import Mock

import pytest
from django.core.cache import cache

from routes.services.weather import (
    WeatherServiceError,
    fetch_weather_forecasts,
)


@pytest.fixture(autouse=True)
def clear_weather_cache():
    cache.clear()
    yield
    cache.clear()


def make_forecast(latitude, longitude):
    return {
        "latitude": latitude,
        "longitude": longitude,
        "timezone": "GMT",
        "hourly": {
            "time": [
                "2026-12-15T08:00",
                "2026-12-15T09:00",
            ],
            "wind_speed_10m": [7.7, 8.2],
            "rain": [0.0, 0.1],
            "snowfall": [0.0, 0.254],
        },
    }


def make_response(data):
    response = Mock()
    response.json.return_value = data
    response.raise_for_status.return_value = None
    return response


@pytest.fixture
def locations():
    return [
        {"latitude": 11.0168, "longitude": 76.9558},
        {"latitude": 11.1085, "longitude": 77.3411},
    ]


def test_fetch_weather_for_multiple_locations(
    monkeypatch, locations
):
    response_data = [
        make_forecast(11.0, 76.9),
        make_forecast(11.1, 77.3),
    ]

    mock_get = Mock(
        return_value=make_response(response_data)
    )

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    forecasts = fetch_weather_forecasts(locations)

    assert len(forecasts) == 2
    assert forecasts[0]["latitude"] == 11.0
    assert forecasts[1]["longitude"] == 77.3

    assert len(forecasts[0]["hourly"]["time"]) == 2
    assert forecasts[0]["hourly"]["wind_speed_mph"][0] == 7.7
    assert forecasts[0]["hourly"]["rain_in_per_hour"][1] == 0.1

    assert forecasts[0]["hourly"]["snowfall_in_per_hour"][1] == pytest.approx(
        0.1
    )

    mock_get.assert_called_once()


def test_weather_request_uses_required_units(
    monkeypatch, locations
):
    mock_get = Mock(
        return_value=make_response([
            make_forecast(11.0, 76.9),
            make_forecast(11.1, 77.3),
        ])
    )

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    fetch_weather_forecasts(locations)

    params = mock_get.call_args.kwargs["params"]

    assert params["wind_speed_unit"] == "mph"
    assert params["precipitation_unit"] == "inch"
    assert params["timezone"] == "UTC"
    assert params["forecast_hours"] == 48


def test_cached_forecasts_avoid_repeated_api_calls(
    monkeypatch, locations
):
    mock_get = Mock(
        return_value=make_response([
            make_forecast(11.0, 76.9),
            make_forecast(11.1, 77.3),
        ])
    )

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    first_result = fetch_weather_forecasts(locations)
    second_result = fetch_weather_forecasts(locations)

    assert first_result == second_result
    mock_get.assert_called_once()


def test_empty_locations_return_empty_list(monkeypatch):
    mock_get = Mock()

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    assert fetch_weather_forecasts([]) == []
    mock_get.assert_not_called()


def test_invalid_latitude_is_rejected():
    with pytest.raises(WeatherServiceError, match="latitude"):
        fetch_weather_forecasts([
            {"latitude": 95, "longitude": 76.9}
        ])


def test_missing_coordinates_are_rejected():
    with pytest.raises(
        WeatherServiceError,
        match="valid latitude and longitude",
    ):
        fetch_weather_forecasts([
            {"latitude": 11.0}
        ])


def test_incomplete_weather_data_is_rejected(
    monkeypatch, locations
):
    incomplete_forecast = make_forecast(11.0, 76.9)
    incomplete_forecast["hourly"]["rain"] = [0.0]

    mock_get = Mock(
        return_value=make_response([
            incomplete_forecast,
            make_forecast(11.1, 77.3),
        ])
    )

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    with pytest.raises(
        WeatherServiceError,
        match="incomplete hourly weather data",
    ):
        fetch_weather_forecasts(locations)


def test_weather_api_failure_is_handled(
    monkeypatch, locations
):
    import requests

    mock_get = Mock(
        side_effect=requests.Timeout("Request timed out")
    )

    monkeypatch.setattr(
        "routes.services.weather.requests.get",
        mock_get,
    )

    with pytest.raises(
        WeatherServiceError,
        match="timed out",
    ):
        fetch_weather_forecasts(locations)
