import os

import requests
from django.core.exceptions import ImproperlyConfigured


ORS_BASE_URL = "https://api.heigit.org"
ORS_PROFILE = "driving-hgv"
REQUEST_TIMEOUT = 30


class RoutingServiceError(Exception):
    """Raised when geocoding or route generation fails."""


def _get_api_key() -> str:
    api_key = os.getenv("ORS_API_KEY")

    if not api_key:
        raise ImproperlyConfigured(
            "ORS_API_KEY is missing from the environment."
        )

    return api_key



def _request(
    method: str,
    endpoint: str,
    accept: str = "application/json",
    **kwargs,
) -> dict:
    headers = {
        "Authorization": _get_api_key(),
        "Accept": accept,
    }

    if method.upper() == "POST":
        headers["Content-Type"] = "application/json"

    try:
        response = requests.request(
            method=method,
            url=f"{ORS_BASE_URL}{endpoint}",
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            **kwargs,
        )
        response.raise_for_status()
        return response.json()

    except requests.Timeout as exc:
        raise RoutingServiceError(
            "OpenRouteService request timed out."
        ) from exc

    except requests.RequestException as exc:
        detail = "External routing service request failed."

        if exc.response is not None:
            try:
                detail = exc.response.json().get(
                    "error", {}
                ).get("message", detail)
            except (ValueError, AttributeError):
                detail = exc.response.text[:300] or detail

        raise RoutingServiceError(detail) from exc

    except ValueError as exc:
        raise RoutingServiceError(
            "OpenRouteService returned invalid JSON."
        ) from exc


def geocode_location(address: str) -> dict:
    """Convert an address into geographic coordinates."""

    address = address.strip()

    if not address:
        raise RoutingServiceError("Location cannot be empty.")

    data = _request(
        "GET",
        "/pelias/v1/search",
        params={
            "text": address,
            "size": 1,
        },
    )

    features = data.get("features", [])

    if not features:
        raise RoutingServiceError(
            f"Could not find location: {address}"
        )

    feature = features[0]
    coordinates = feature["geometry"]["coordinates"]

    return {
        "address": feature["properties"].get(
            "label", address
        ),
        "longitude": coordinates[0],
        "latitude": coordinates[1],
    }


def get_route_options(
    origin: str,
    destination: str,
) -> list[dict]:
    """
    Generate up to three truck-compatible route options.

    Coordinates passed to OpenRouteService use [longitude, latitude].
    """

    origin_location = geocode_location(origin)
    destination_location = geocode_location(destination)

    payload = {
        "coordinates": [
            [
                origin_location["longitude"],
                origin_location["latitude"],
            ],
            [
                destination_location["longitude"],
                destination_location["latitude"],
            ],
        ],
        "alternative_routes": {
            "target_count": 3,
            "share_factor": 0.6,
            "weight_factor": 1.4,
        },
        "options": {
            "vehicle_type": "hgv",
        },
        "instructions": False,
        "geometry": True,
    }

    endpoint = f"/openrouteservice/v2/directions/{ORS_PROFILE}/geojson"
    alternatives_available = True
    routing_notice = None

    try:
        data = _request(
            "POST",
            endpoint,
            accept="application/geo+json",
            json=payload,
        )
    except RoutingServiceError as exc:
        message = str(exc).lower()
        alternative_limit_error = (
            "alternative" in message
            and any(token in message for token in ("100000", "100 km", "100km", "distance"))
        )
        if not alternative_limit_error:
            raise

        # ORS applies an approximately 100 km limit to alternative-route
        # generation. Retry the same truck route without alternatives.
        fallback_payload = dict(payload)
        fallback_payload.pop("alternative_routes", None)
        data = _request(
            "POST",
            endpoint,
            accept="application/geo+json",
            json=fallback_payload,
        )
        alternatives_available = False
        routing_notice = (
            "OpenRouteService limits alternative-route generation to "
            "approximately 100 km. A single truck route was requested instead."
        )

    features = data.get("features", [])

    if not features:
        raise RoutingServiceError(
            "No routes were returned for the requested trip."
        )

    routes = []

    for index, feature in enumerate(features, start=1):
        properties = feature.get("properties", {})
        summary = properties.get("summary", {})
        segments = properties.get("segments", [])

        if not summary:
            raise RoutingServiceError(
                "A route is missing its summary information."
            )

        routes.append({
            "route_id": f"route-{index}",
            "name": f"Route {index}",
            "distance_meters": summary["distance"],
            "distance_km": round(
                summary["distance"] / 1000, 2
            ),
            "duration_seconds": summary["duration"],
            "geometry": feature["geometry"],
            "segments": segments,
            "origin": origin_location,
            "destination": destination_location,
            "alternatives_available": alternatives_available,
            "routing_notice": routing_notice,
        })

    return routes
