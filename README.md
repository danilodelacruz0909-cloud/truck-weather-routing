# Weather-Aware Truck Routing

A React + Django app that helps a truck driver choose the safest route. It compares three
routes by the weather the truck will meet at each point **when it gets there**, applies the
load-weight rules, and recommends one route.

![Routes, checkpoints and the weather heatmap](docs/screenshot.png)

- **Live app:** https://truck-weather-routing-gx4h.onrender.com (free hosting, so the first load after a quiet period can take up to a minute)
- **Walkthrough:** _add the Loom link here_

## What it does

| Requirement | How it is met |
|---|---|
| Origin, destination, departure, load weight | Form with place search, date/time picker and load in pounds |
| 3 route options from a routing API | OSRM alternatives, topped up with forced detours when OSRM returns fewer than three |
| Weather every 10 / 25 / 50 miles at the truck's ETA | Selectable interval; each checkpoint reads the hourly forecast for its own arrival time |
| Risk from the risk and load rules | `backend/routing/risk.py`, pure functions with a test on every threshold edge |
| Recommend the best route | `backend/routing/ranking.py`; the app states which criterion decided it |
| Routes, checkpoints, risk, ETAs, summaries on a map | MapLibre map: all routes coloured by risk, checkpoint popups, ranked route cards, a wind profile along the selected route, checkpoint table |
| Weather heatmap along the corridor, 0–48 h slider | Canvas layer with Risk / Wind / Rain / Snow views, slider and playback; truck markers move with the slider |

## Run it locally

Requires Python 3.10+ and Node 20+. No API keys are needed.

```bash
# Backend (http://127.0.0.1:8000)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver

# Frontend, in a second terminal (http://localhost:5173, proxies /api to Django)
cd frontend
npm install
npm run dev
```

Tests: `cd backend && python manage.py test` (62 tests, no network access needed).

Production build: `cd frontend && npm run build`. Django then serves `frontend/dist` itself,
so one process hosts both the API and the app. The `Dockerfile` does this in one image and
`render.yaml` deploys it to Render.

## How it works

```
React (Vite, TypeScript, MapLibre GL)
   │  POST /api/plan      routes, checkpoints, risk, recommendation
   │  POST /api/heatmap   corridor weather grid, hours 0–48
   │  GET  /api/geocode   place suggestions
   ▼
Django (stateless, in-memory cache)
   ├─ services/routes.py    OSRM       → route geometry, per-segment distance and time
   ├─ services/weather.py   Open-Meteo → hourly wind, rain, snow (mph and inches)
   ├─ services/geocode.py   Photon     → place search
   ├─ planner.py   checkpoints, ETAs, miles per risk level, map segments
   ├─ risk.py      risk table and load rules
   ├─ ranking.py   recommendation order and its explanation
   └─ heatmap.py   weather grid around the routes
```

**Checkpoint ETAs.** OSRM returns distance and time for every road segment. Each segment is
driven at the car speed capped at 65 mph (`TRUCK_MAX_SPEED_MPH`), which gives the truck's
arrival time at any mile of the route. Weather is read at that time: wind is interpolated
between the two surrounding forecast hours, and rain and snow use the hourly total for the
hour the truck arrives in.

**Miles per risk level.** A checkpoint stands for the road from halfway back to the previous
checkpoint to halfway on to the next one. Those stretches cover the route exactly once, so
"Severe miles" is the sum of the stretches whose checkpoint is Severe.

**Heatmap.** The backend lays a grid over the corridor (nodes within about 35 miles of any
route), fetches 49 hourly frames for each node, and sends a 0–4 risk score per node, hour
and layer, computed with the same thresholds as the checkpoints. In the browser everything
that depends only on the grid is computed once, so drawing a frame takes about 2 ms and
frames between forecast hours are blended. The slider and playback never wait on the
network.

## Decisions where the brief is open

| Question | Decision |
|---|---|
| Band edges (0.25 in/hr is listed as both Moderate and High) | The lower bound is inclusive: 25 mph is Moderate, 35 mph is High. The brief writes No Travel as ">1.00" and ">3.0", so exactly 1.00 in/hr of rain and 3.0 in/hr of snow stay Severe. |
| Several conditions at one checkpoint | The checkpoint takes the worst of wind (after load rules), rain and snow. |
| No Travel miles are not in the preference list | They are compared first. A route the truck must not drive never beats one it can. If every route has No Travel miles, the app says so and suggests leaving later. |
| "Lowest average risk" | Mile-weighted average of the level (Low 0 … No Travel 4). Averages within 0.25 of each other count as equal, so routes with practically the same weather are separated by travel time, not sent on a detour of hours for a difference of a few hundredths. |
| "10 / 25 / 50 miles" | A sampling interval the user chooses. |
| Wind speed or gusts | The table is applied to sustained wind speed. Gusts are shown in the checkpoint popup. |
| Slider origin | Hour 0 is the departure hour, so the slider shows what the truck drives into. |
| Time zone | Times are shown in the viewer's time zone, which is named under the results. |

## Limits worth knowing

- **Truck routing.** OSRM's public server routes for cars, so truck restrictions (bridge
  heights, weight limits) are not applied and drive time is an estimate without rest stops.
  `OSRM_BASE_URL` can point at a server with a truck profile.
- **Free API tiers.** Open-Meteo allows about 600 locations per minute. A trip uses up to 300
  checkpoints and 220 heatmap nodes, so a very long trip at 10-mile spacing is widened to 25
  or 50 miles and the app says it did so. Forecasts are cached for 15 minutes and routes for
  an hour. `OPEN_METEO_API_KEY` switches to a paid plan.
- **Shared hosting addresses.** Open-Meteo counts its free limit (10,000 locations a day)
  per IP address, and hosting platforms share outgoing addresses between customers, so the
  hosted server can be refused even when this app has made few requests. When that happens
  the server answers with the exact forecast request it needs, the browser fetches it from
  the visitor's own address and posts the raw result to `/api/weather`, and the request is
  retried. Risk and ranking still run on the server. Relayed forecasts are validated and
  stored under a per-tab id, never in the shared cache, so one visitor cannot change what
  another sees. `/api/health?providers=1` reports the state of each provider.
- **Forecast horizon.** Forecasts reach about 15 days. Checkpoints beyond that are shown as
  "No forecast" and left out of the averages.
- **Third route.** When OSRM offers fewer than three routes, the extra ones are forced through
  points to either side of the fastest route. A detour is kept only if it follows different
  roads and takes at most 60% longer, and any dead-end loop around the forcing point is cut out. If none qualifies, fewer routes are shown, with a note.
