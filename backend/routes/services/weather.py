
from typing import Any

import requests
from django.core.cache import cache

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT = 30
FORECAST_HOURS = 48
CACHE_TTL = 1800  # 30 minutes

HOURLY_VARIABLES = [
    "wind_speed_10m",
    "rain",
    "snowfall",
]


class WeatherServiceError(Exception):
    """Raised when weather data cannot be retrieved or processed."""


def _cache_key(latitude: float, longitude: float) -> str:
    return (
        f"weather:48h:"
        f"{latitude:.4f}:{longitude:.4f}"
    )


def _validate_location(location: dict) -> tuple[float, float]:
    try:
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise WeatherServiceError(
            "Each location must contain valid latitude and longitude."
        ) from exc

    if not -90 <= latitude <= 90:
        raise WeatherServiceError("Invalid latitude.")

    if not -180 <= longitude <= 180:
        raise WeatherServiceError("Invalid longitude.")

    return latitude, longitude


def _normalize_forecast(data: dict) -> dict:
    hourly = data.get("hourly", {})

    times = hourly.get("time", [])
    wind = hourly.get("wind_speed_10m", [])
    rain = hourly.get("rain", [])
    snow = hourly.get("snowfall", [])

    if not times:
        raise WeatherServiceError(
            "Open-Meteo returned an empty hourly forecast."
        )

    if not all(len(values) == len(times) for values in (
        wind, rain, snow
    )):
        raise WeatherServiceError(
            "Open-Meteo returned incomplete hourly weather data."
        )

    return {
        "latitude": data.get("latitude"),
        "longitude": data.get("longitude"),
        "timezone": data.get("timezone"),
        "hourly_units": {
            "wind_speed": "mph",
            "rain": "inch/hour",
            "snowfall": "inch/hour",
        },
        "hourly": {
            "time": times,
            "wind_speed_mph": wind,
            "rain_in_per_hour": rain,
            "snowfall_in_per_hour": [
                value / 2.54 for value in snow
            ],
        },
    }


def fetch_weather_forecasts(
    locations: list[dict],
) -> list[dict]:
    """
    Fetch 48-hour weather forecasts for multiple coordinates.

    Uses a batched Open-Meteo request for cache misses and
    caches each location's normalized forecast independently.

    Each location must contain:
        latitude: float
        longitude: float
    """

    if not locations:
        return []

    coordinates = [
        _validate_location(location)
        for location in locations
    ]

    results: list[dict | None] = [None] * len(coordinates)

    missing_coordinates = []
    missing_keys = []
    missing_indices = []

    for index, (latitude, longitude) in enumerate(coordinates):
        key = _cache_key(latitude, longitude)
        cached = cache.get(key)

        if cached is not None:
            results[index] = cached
        else:
            missing_coordinates.append((latitude, longitude))
            missing_keys.append(key)
            missing_indices.append(index)

    if missing_coordinates:
        latitudes = ",".join(
            str(latitude) for latitude, _ in missing_coordinates
        )
        longitudes = ",".join(
            str(longitude) for _, longitude in missing_coordinates
        )

        params = {
            "latitude": latitudes,
            "longitude": longitudes,
            "hourly": ",".join(HOURLY_VARIABLES),
            "forecast_hours": FORECAST_HOURS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
        }

        try:
            response = requests.get(
                OPEN_METEO_URL,
                params=params,
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()

        except requests.Timeout as exc:
            raise WeatherServiceError(
                "Open-Meteo request timed out."
            ) from exc

        except requests.RequestException as exc:
            detail = "Open-Meteo request failed."

            if exc.response is not None:
                try:
                    detail = exc.response.json().get(
                        "reason", detail
                    )
                except ValueError:
                    detail = exc.response.text[:300] or detail

            raise WeatherServiceError(detail) from exc

        except ValueError as exc:
            raise WeatherServiceError(
                "Open-Meteo returned invalid JSON."
            ) from exc

        # Multiple coordinates return a list of responses.
        # A single coordinate returns one response object.
        if isinstance(data, dict):
            weather_data = [data]
        elif isinstance(data, list):
            weather_data = data
        else:
            raise WeatherServiceError(
                "Unexpected Open-Meteo response format."
            )

        if len(weather_data) != len(missing_coordinates):
            raise WeatherServiceError(
                "Open-Meteo returned an unexpected number of locations."
            )

        for index, key, raw_forecast in zip(
            missing_indices,
            missing_keys,
            weather_data,
        ):
            forecast = _normalize_forecast(raw_forecast)

            cache.set(
                key,
                forecast,
                timeout=CACHE_TTL,
            )

            results[index] = forecast

    return results
