
import math
from typing import Any

METERS_PER_MILE = 1609.344
EARTH_RADIUS_METERS = 6_371_008.8

ALLOWED_INTERVALS = {10, 25, 50}


class CheckpointError(ValueError):
    """Raised when route geometry or checkpoint settings are invalid."""


def _haversine_distance(
    point_a: tuple[float, float],
    point_b: tuple[float, float],
) -> float:
    """Calculate distance in meters between two (longitude, latitude) points."""
    lon1, lat1 = map(math.radians, point_a)
    lon2, lat2 = map(math.radians, point_b)

    delta_lon = lon2 - lon1
    delta_lat = lat2 - lat1

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(delta_lon / 2) ** 2
    )

    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))


def _interpolate_point(
    start: tuple[float, float],
    end: tuple[float, float],
    fraction: float,
) -> tuple[float, float]:
    """Interpolate between two nearby route coordinates."""
    longitude = start[0] + (end[0] - start[0]) * fraction
    latitude = start[1] + (end[1] - start[1]) * fraction

    return longitude, latitude


def generate_checkpoints(
    geometry: dict[str, Any],
    interval_miles: int = 25,
) -> list[dict[str, Any]]:
    """
    Generate weather checkpoints along a GeoJSON LineString.

    Includes the route origin, regular interval checkpoints, and destination.
    Each checkpoint's interval_miles represents the distance since the
    previous checkpoint.
    """
    if interval_miles not in ALLOWED_INTERVALS:
        raise CheckpointError(
            "Checkpoint interval must be 10, 25, or 50 miles."
        )

    if not isinstance(geometry, dict):
        raise CheckpointError("Route geometry must be a GeoJSON object.")

    if geometry.get("type") != "LineString":
        raise CheckpointError("Route geometry must be a LineString.")

    coordinates = geometry.get("coordinates")

    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise CheckpointError(
            "Route geometry must contain at least two coordinates."
        )

    points = []

    for coordinate in coordinates:
        if not isinstance(coordinate, (list, tuple)) or len(coordinate) < 2:
            raise CheckpointError("Invalid route coordinate.")

        longitude, latitude = coordinate[:2]

        if not isinstance(longitude, (int, float)) or not isinstance(
            latitude, (int, float)
        ):
            raise CheckpointError("Route coordinates must be numeric.")

        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            raise CheckpointError("Route coordinates are outside valid ranges.")

        points.append((float(longitude), float(latitude)))

    segment_distances = [
        _haversine_distance(points[index], points[index + 1])
        for index in range(len(points) - 1)
    ]

    total_distance = sum(segment_distances)

    if total_distance <= 0:
        raise CheckpointError("Route geometry has no measurable distance.")

    interval_meters = interval_miles * METERS_PER_MILE

    target_distances = [0.0]
    target = interval_meters

    while target < total_distance:
        target_distances.append(target)
        target += interval_meters

    target_distances.append(total_distance)

    checkpoints = []
    segment_index = 0
    segment_start_distance = 0.0
    previous_checkpoint_distance = 0.0

    for checkpoint_number, target_distance in enumerate(target_distances):
        if checkpoint_number == 0:
            longitude, latitude = points[0]

        elif checkpoint_number == len(target_distances) - 1:
            longitude, latitude = points[-1]

        else:
            while (
                segment_index < len(segment_distances) - 1
                and segment_start_distance
                + segment_distances[segment_index]
                < target_distance
            ):
                segment_start_distance += segment_distances[segment_index]
                segment_index += 1

            segment_length = segment_distances[segment_index]

            fraction = (
                (target_distance - segment_start_distance) / segment_length
                if segment_length > 0
                else 0.0
            )

            longitude, latitude = _interpolate_point(
                points[segment_index],
                points[segment_index + 1],
                fraction,
            )

        checkpoints.append(
            {
                "checkpoint_number": checkpoint_number,
                "latitude": latitude,
                "longitude": longitude,
                "distance_miles": round(
                    target_distance / METERS_PER_MILE, 3
                ),
                "interval_miles": round(
                    (target_distance - previous_checkpoint_distance)
                    / METERS_PER_MILE,
                    3,
                ),
            }
        )

        previous_checkpoint_distance = target_distance

    return checkpoints
