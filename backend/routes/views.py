from django.http import JsonResponse
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status

from django.core.exceptions import ImproperlyConfigured

from .services.analysis import TripAnalysisError, analyze_trip
from .services.checkpoints import CheckpointError
from .services.routing import RoutingServiceError
from .services.weather import WeatherServiceError


@require_GET
def health_check(request):
    return JsonResponse(
        {
            "status": "healthy",
            "service": "weather-truck-routing-api",
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def analyze_route(request):
    """Analyze alternative truck routes against ETA-aligned weather forecasts."""
    required = ("origin", "destination", "departure_time", "load_weight_lb")
    missing = [field for field in required if field not in request.data]
    if missing:
        return Response(
            {
                "error": "Missing required fields.",
                "missing_fields": missing,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        result = analyze_trip(
            origin=request.data["origin"],
            destination=request.data["destination"],
            departure_time=request.data["departure_time"],
            load_weight_lb=request.data["load_weight_lb"],
            checkpoint_interval_miles=request.data.get(
                "checkpoint_interval_miles", 25
            ),
        )
        return Response(result, status=status.HTTP_200_OK)

    except (TripAnalysisError, CheckpointError) as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except (RoutingServiceError, WeatherServiceError, ImproperlyConfigured) as exc:
        return Response(
            {
                "error": "A required external service could not complete the analysis.",
                "detail": str(exc),
            },
            status=status.HTTP_502_BAD_GATEWAY,
        )
