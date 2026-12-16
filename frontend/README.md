# Spotter — Weather-aware truck routing

Spotter compares truck-compatible routes using ETA-aligned hourly weather forecasts. It visualizes checkpoint weather conditions, highlights route risk, and surfaces a recommendation when a route has complete forecast coverage and no no-travel intervals.

## Stack

- React 19 + Vite
- React Leaflet + OpenStreetMap
- Leaflet.heat for checkpoint weather-risk visualization
- Django REST API (`/api/analyze/`)
- OpenRouteService truck routing
- Open-Meteo hourly forecasts

## Run locally

Start the Django backend first:

```bash
cd backend
source venv/bin/activate
python manage.py runserver
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite proxies `/api/*` to `http://127.0.0.1:8000`. To use another API host, set `VITE_API_BASE_URL` in a frontend `.env` file (for example, `VITE_API_BASE_URL=https://your-api.example.com/api`). Do not put provider API keys in frontend environment variables.

## Analysis inputs

The app submits origin, destination, timezone-aware departure timestamp, cargo weight in pounds, and checkpoint spacing (10, 25, or 50 miles) to `POST /api/analyze/`.

## Notes

- The forecast slider reads the 48-hour hourly arrays returned with each checkpoint; moving it does not issue additional weather API requests.
- OpenStreetMap tiles are provided by the public OSM tile service and should be used in accordance with its usage policy.
- The map heat layer is a visual aid; individual checkpoint risk badges and route summaries are the primary risk information.
