# Spotter — Weather-Aware Truck Routing

**Make the safer route your first choice.**

Spotter is a full-stack weather-aware truck routing application that evaluates alternative truck routes using forecasted weather conditions, checkpoint-level risk analysis and cargo-weight constraints.

Instead of choosing a route based solely on distance or travel time, Spotter analyses weather conditions along each route at estimated arrival times and recommends an option based on safety and journey duration.

---

## Features

- **Truck-compatible routing:** Generate alternative routes using OpenRouteService's heavy goods vehicle routing profile.
- **Weather-aware analysis:** Retrieve hourly weather forecasts from Open-Meteo.
- **Route checkpoints:** Sample weather conditions at configurable intervals of 10, 25 or 50 miles.
- **ETA-based forecasts:** Match forecast conditions to the estimated arrival time at each checkpoint.
- **Load-aware risk assessment:** Adjust wind risk according to cargo weight.
- **Route comparison:** Compare distance, travel duration, weather coverage and risk distribution.
- **Intelligent recommendation:** Rank available routes using weather risk and travel time.
- **Interactive map:** Visualise route geometry, weather checkpoints and risk levels.
- **48-hour forecast view:** Explore stored hourly forecast data using the forecast slider.

## How It Works

Spotter processes a trip through the following pipeline:

1. **Trip configuration:** The user provides an origin, destination, departure date and time, cargo weight and checkpoint interval.
2. **Route generation:** OpenRouteService geocodes the locations and generates truck-compatible route options.
3. **Checkpoint generation:** Each route is sampled at the selected distance interval, including its origin and destination.
4. **ETA calculation:** Estimated arrival times are calculated using routing API distance and duration information.
5. **Weather retrieval:** Open-Meteo supplies hourly forecasts for the checkpoint coordinates. Forecast responses are cached.
6. **Risk classification:** Wind, rainfall and snowfall are classified independently. Cargo-weight rules can increase wind risk.
7. **Route ranking:** Routes are compared using severe-risk miles, high-risk miles, average risk and travel duration.
8. **Recommendation:** Spotter identifies the best route with complete forecast coverage and no no-travel segments.

## Weather Risk Classification

The application uses the following assessment thresholds.

| Weather factor | Low | Moderate | High | Severe | No travel |
|---|---|---|---|---|---|
| Wind (mph) | Below 25 | 25–34 | 35–44 | 45–54 | 55+ |
| Rain (in/hr) | Below 0.10 | 0.10–0.24 | 0.25–0.49 | 0.50–1.00 | Above 1.00 |
| Snow (in/hr) | Below 0.5 | 0.5–0.99 | 1.0–1.99 | 2.0–3.00 | Above 3.00 |

### Cargo-weight adjustments

Additional wind-risk rules are applied:

- Wind at or above 55 mph: No travel for every load.
- Wind between 45 and 54 mph with cargo weight above 30,000 lb: No travel.
- Wind between 35 and 44 mph with cargo weight above 40,000 lb: Severe risk.

The overall checkpoint risk is determined by the worst weather factor. Incomplete weather information is marked as unknown rather than being treated as safe.

### Route ranking

Routes are ranked using the following priorities:

1. Routes without no-travel segments.
2. Routes with complete weather coverage.
3. Fewer severe-risk miles.
4. Fewer high-risk miles.
5. Lower average risk score.
6. Shorter travel duration.

A route is recommended only when it has complete forecast coverage and no no-travel segments.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19 |
| Build tool | Vite |
| Styling | CSS |
| Mapping | Leaflet, React Leaflet |
| Weather visualisation | Leaflet.heat |
| Backend | Python, Django |
| API framework | Django REST Framework |
| Routing | OpenRouteService |
| Weather data | Open-Meteo |
| HTTP requests | Requests |
| Caching | Django cache framework |
| Testing | Pytest, pytest-django |
| Configuration | python-dotenv |

## Architecture

```text
spotter/
│
├── backend/
│   ├── config/
│   │   ├── settings.py
│   │   ├── urls.py
│   │   ├── asgi.py
│   │   └── wsgi.py
│   │
│   ├── routes/
│   │   ├── services/
│   │   │   ├── routing.py
│   │   │   ├── weather.py
│   │   │   ├── checkpoints.py
│   │   │   ├── risk.py
│   │   │   └── analysis.py
│   │   │
│   │   ├── tests/
│   │   ├── urls.py
│   │   └── views.py
│   │
│   ├── manage.py
│   ├── pytest.ini
│   └── requirements.txt
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   │
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
│
├── .gitignore
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js and npm
- Git
- An OpenRouteService API key

### 1. Clone the repository

```bash
git clone https://github.com/Watergold12/Truck_router.git
cd Spotter
```

### 2. Backend setup

Navigate to the backend:

```bash
cd backend
```

Create and activate a virtual environment:

```bash
python3.12 -m venv venv
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file inside the `backend/` directory:

```env
DJANGO_SECRET_KEY=replace-with-a-secret-key
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
FRONTEND_URL=http://localhost:5173

ORS_API_KEY=your-openrouteservice-api-key
```

Run database migrations:

```bash
python manage.py migrate
```

Start the backend server:

```bash
python manage.py runserver
```

The backend will be available at:

`http://127.0.0.1:8000`

### 3. Frontend setup

Open another terminal:

```bash
cd frontend
```

Install dependencies:

```bash
npm ci
```

Create a `.env` file if needed:

```env
VITE_API_BASE_URL=/api
```

Start the development server:

```bash
npm run dev
```

Open:

`http://localhost:5173`

The Vite development server proxies `/api` requests to the Django backend at `http://127.0.0.1:8000`.

## API Reference

### Health Check

**GET** `/api/health/`

Checks whether the backend service is running.

Example response:

```json
{
  "status": "healthy",
  "service": "weather-truck-routing-api"
}
```

### Analyze a Trip

**POST** `/api/analyze/`

Generates routes and evaluates their checkpoint-level weather risks.

Example request:

```json
{
  "origin": "Coimbatore, Tamil Nadu",
  "destination": "Tiruppur, Tamil Nadu",
  "departure_time": "2026-12-15T08:00:00+05:30",
  "load_weight_lb": 25000,
  "checkpoint_interval_miles": 25
}
```

Required fields:

| Field | Type | Description |
|---|---|---|
| `origin` | String | Starting location |
| `destination` | String | Destination |
| `departure_time` | ISO-8601 string | Timezone-aware departure timestamp |
| `load_weight_lb` | Number | Cargo weight in pounds |
| `checkpoint_interval_miles` | Integer | Checkpoint spacing: 10, 25 or 50 |

The response contains:

- Departure and trip configuration information.
- Routing and weather provider information.
- Available route alternatives.
- Route geometry and travel metrics.
- Checkpoint coordinates and estimated arrival times.
- Weather conditions and risk classifications.
- Hourly forecast data for the forecast slider.
- Risk summaries and route rankings.
- Recommended route ID and recommendation explanation.

## Testing

The backend test suite covers checkpoint generation, weather processing, risk classification, cargo-weight rules, route analysis and API behaviour.

Run the tests from the backend directory:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -p pytest_django.plugin -v
```

The current implementation has passed **30 backend tests**.

Frontend checks:

```bash
npm run lint
npm run build
```

## External Data Providers

- [OpenRouteService](https://openrouteservice.org/) — Geocoding and truck-compatible route generation.
- [Open-Meteo](https://open-meteo.com/) — Hourly weather forecast data.
- [OpenStreetMap](https://www.openstreetmap.org/) — Map tiles and geographic data.

Please review each provider's terms, usage limits and attribution requirements before deployment.

## Known Limitations

- Weather assessment depends on the availability and coverage of the external forecast provider.
- Forecasts are limited to the available 48-hour forecast window. Checkpoints without a sufficiently close forecast hour are marked as unknown.
- OpenRouteService has limitations on alternative-route generation for longer journeys. When its alternative-route request reaches the provider's limit, the application can fall back to a single route.
- Checkpoint weather represents sampled locations and does not guarantee conditions across every point of the road.
- ETA calculations interpolate the routing API's segment duration information; actual journey times may vary with traffic, stops and changing road conditions.

## Security Notes

- Keep API keys and Django secrets in environment variables.
- Never commit `.env` files or credentials.
- Configure `DJANGO_DEBUG=False`, secure secret keys, allowed hosts and production CORS settings before deployment.
- Do not expose the OpenRouteService API key in frontend code.

## Project Status

Spotter currently includes the core backend analysis pipeline and an interactive React frontend.

The backend has passed its current 30-test suite, and the frontend lint and production build checks have passed in the development environment.
