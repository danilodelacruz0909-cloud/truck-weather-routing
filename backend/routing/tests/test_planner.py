import json
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing import heatmap, planner, views
from routing.services import routes as routing
from routing.services import weather
from routing.services.http import RateLimited

DEPARTURE = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def straight_route(miles: float, mph: float = 50.0, lat: float = 40.0) -> routing.Route:
    """A west-to-east route with a point every mile, driven at a constant speed."""
    per_mile_deg = 1 / 53.0
    count = int(miles) + 1
    coords = [(lat, -100.0 + i * per_mile_deg) for i in range(count)]
    cum_mi = [float(i) for i in range(count)]
    return routing.Route(coords, cum_mi, [m / mph * 3600 for m in cum_mi])


def constant_weather(wind=5.0, rain=0.0, snow=0.0, hours=72):
    return weather.Hourly(
        start_ts=int(DEPARTURE.replace(hour=0).timestamp()),
        wind=[wind] * hours, gust=[wind * 1.4] * hours,
        rain=[rain] * hours, snow=[snow] * hours, temp=[30.0] * hours,
    )


class CheckpointTests(SimpleTestCase):
    def test_checkpoints_include_origin_interval_and_destination(self):
        self.assertEqual(planner.checkpoint_miles(60, 25), [0.0, 25, 50, 60])

    def test_no_checkpoint_right_before_destination(self):
        self.assertEqual(planner.checkpoint_miles(50.2, 25), [0.0, 25, 50.2])

    def test_stretches_cover_the_route_exactly_once(self):
        miles = planner.checkpoint_miles(60, 25)
        stretches = planner.owned_stretches(miles)
        self.assertEqual(stretches, [(0.0, 12.5), (12.5, 37.5), (37.5, 55.0), (55.0, 60)])
        self.assertEqual(sum(b - a for a, b in stretches), 60)

    @override_settings(MAX_WEATHER_POINTS=50)
    def test_interval_widens_when_over_budget(self):
        self.assertEqual(planner.choose_interval([400, 400, 400], 10), 50)
        self.assertEqual(planner.choose_interval([100], 10), 10)


class HourlyTests(SimpleTestCase):
    def test_wind_is_interpolated_and_precipitation_uses_the_containing_hour(self):
        hourly = weather.Hourly(0, wind=[10, 30], gust=[20, 40], rain=[0.0, 0.4], snow=[0.0, 1.0], temp=[30, 40])
        sample = hourly.at(1800)
        self.assertEqual(sample.wind_mph, 20)
        self.assertEqual(sample.rain_in_hr, 0.4)
        self.assertEqual(sample.snow_in_hr, 1.0)

    def test_outside_the_forecast_is_none(self):
        hourly = weather.Hourly(0, [10, 30], [20, 40], [0, 0], [0, 0], [30, 40])
        self.assertIsNone(hourly.at(-1))
        self.assertIsNone(hourly.at(3601))

    def test_missing_values_are_none(self):
        hourly = weather.Hourly(0, [10, None], [20, 40], [0, 0], [0, 0], [30, 40])
        self.assertIsNone(hourly.at(1800))


class PlanTripTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.request = planner.TripRequest((40.0, -100.0), (40.0, -98.0), DEPARTURE, 42_000, 25)

    def plan(self, routes, weather_for):
        """Run plan_trip with fake routes; weather_for(point) -> Hourly or None."""
        with mock.patch.object(routing, "find_routes", return_value=routes), mock.patch.object(
            weather, "fetch", side_effect=lambda points, start, end, relay_id="": [weather_for(p) for p in points]
        ):
            return planner.plan_trip(self.request)

    def test_eta_uses_truck_time_at_each_checkpoint(self):
        plan = self.plan([straight_route(100, mph=50)], lambda p: constant_weather())
        etas = [cp["eta"] for cp in plan["routes"][0]["checkpoints"]]
        self.assertEqual(etas[0], "2026-12-10T12:00:00Z")
        self.assertEqual(etas[1], "2026-12-10T12:30:00Z")  # mile 25 at 50 mph
        self.assertEqual(etas[-1], "2026-12-10T14:00:00Z")
        self.assertEqual(plan["routes"][0]["arrival"], "2026-12-10T14:00:00Z")

    def test_weather_is_read_at_arrival_time_not_departure(self):
        # Calm now, 50 mph wind from 13:00 onwards.
        hourly = constant_weather()
        hourly.wind[13:] = [50.0] * (len(hourly.wind) - 13)
        plan = self.plan([straight_route(100, mph=50)], lambda p: hourly)
        levels = [cp["level"] for cp in plan["routes"][0]["checkpoints"]]
        # 42,000 lb in 45-54 mph wind is No Travel.
        self.assertEqual(levels, ["low", "moderate", "no_travel", "no_travel", "no_travel"])

    def test_miles_by_level_and_average(self):
        # Heavy snow east of mile 50 only.
        def weather_for(point):
            return constant_weather(snow=2.5) if point[1] > -100.0 + 50 / 53.0 else constant_weather()

        summary = self.plan([straight_route(100)], weather_for)["routes"][0]["summary"]
        self.assertEqual(summary["miles"]["low"], 62.5)  # checkpoints at 0, 25, 50
        self.assertEqual(summary["miles"]["severe"], 37.5)  # checkpoints at 75, 100
        self.assertEqual(summary["average_risk"], round(37.5 * 3 / 100, 2))
        self.assertEqual(summary["worst_level"], "severe")

    def test_safer_slower_route_is_recommended(self):
        fast, slow = straight_route(100, mph=60, lat=40.0), straight_route(130, mph=60, lat=41.0)
        plan = self.plan(
            [fast, slow], lambda p: constant_weather(wind=50) if p[0] < 40.5 else constant_weather()
        )
        self.assertEqual(plan["recommended_id"], "B")
        self.assertEqual([r["rank"] for r in plan["routes"]], [2, 1])
        self.assertIn("No Travel miles", plan["recommendation_reason"])

    def test_fastest_route_wins_when_weather_is_equal(self):
        plan = self.plan([straight_route(100), straight_route(130, lat=41.0)], lambda p: constant_weather())
        self.assertEqual(plan["recommended_id"], "A")
        self.assertIn("travel time", plan["recommendation_reason"])

    def test_missing_forecast_is_unknown_and_reported(self):
        plan = self.plan([straight_route(100)], lambda p: None)
        route = plan["routes"][0]
        self.assertEqual(route["summary"]["miles"]["unknown"], 100)
        self.assertIsNone(route["summary"]["average_risk"])
        self.assertTrue(any("beyond the available forecast" in n for n in plan["notices"]))

    def test_segments_merge_equal_levels_and_span_the_route(self):
        def weather_for(point):
            return constant_weather(snow=2.5) if point[1] > -100.0 + 50 / 53.0 else constant_weather()

        segments = self.plan([straight_route(100)], weather_for)["routes"][0]["segments"]
        self.assertEqual([(s["level"], s["from_mi"], s["to_mi"]) for s in segments],
                         [("low", 0.0, 62.5), ("severe", 62.5, 100.0)])
        self.assertEqual(segments[0]["coords"][-1], segments[1]["coords"][0])

    def test_timeline_follows_the_truck_then_stops(self):
        timeline = self.plan([straight_route(100, mph=50)], lambda p: constant_weather())["routes"][0]["timeline"]
        positions = timeline["positions"]
        self.assertEqual(timeline["step_min"], 15)
        self.assertEqual(len(positions), 9)  # 2 hours in 15-minute steps, both ends included
        self.assertEqual(positions[0], [-100.0, 40.0])
        self.assertAlmostEqual(positions[4][0], -100.0 + 50 / 53.0, places=4)  # mile 50 after 1 hour
        self.assertAlmostEqual(positions[-1][0], -100.0 + 100 / 53.0, places=4)


class HeatmapTests(SimpleTestCase):
    def test_grid_nodes_stay_near_the_route_and_frames_are_complete(self):
        request = planner.TripRequest((40.0, -100.0), (40.0, -96.0), DEPARTURE, 45_000, 25)
        with mock.patch.object(routing, "find_routes", return_value=[straight_route(212)]), mock.patch.object(
            weather, "fetch", side_effect=lambda points, start, end, relay_id="": [constant_weather(wind=40) for _ in points]
        ):
            data = heatmap.build_heatmap(request)
        grid = data["grid"]
        self.assertLessEqual(len(grid["nodes"]), 220)
        for node in grid["nodes"]:
            lat = grid["south"] + (node // grid["cols"]) * grid["step_lat"]
            self.assertLess(abs(lat - 40.0), 1.0)
            self.assertTrue(0 < node // grid["cols"] < grid["rows"] - 1)  # never on the grid edge
        self.assertEqual(len(data["layers"]["risk"]), 49)
        self.assertEqual(len(data["layers"]["risk"][0]), len(grid["nodes"]))
        # 40 mph with a 45,000 lb load scores 3.5 (Severe band), stored as 35.
        self.assertEqual(set(data["layers"]["wind"][0]), {35})
        self.assertEqual(set(data["layers"]["risk"][0]), {35})
        self.assertEqual(set(data["layers"]["rain"][0]), {0})


class ParseTripTests(SimpleTestCase):
    now = DEPARTURE

    def body(self, **changes):
        data = {
            "origin": {"lat": 41.88, "lon": -87.63},
            "destination": {"lat": 39.74, "lon": -104.99},
            "departure": "2026-12-10T14:00:00-06:00",
            "load_lb": 42000,
            "interval_mi": 25,
        }
        data.update(changes)
        return json.dumps(data).encode()

    def test_valid_request(self):
        trip = views.parse_trip(self.body(), now=self.now)
        self.assertEqual(trip.departure.astimezone(timezone.utc), datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc))
        self.assertEqual((trip.load_lb, trip.interval_mi), (42000.0, 25))

    def test_rejections(self):
        bad = [
            ({"origin": None}, "origin"),
            ({"destination": {"lat": 41.88, "lon": -87.63}}, "same place"),
            ({"departure": "2026-12-10T14:00:00"}, "time zone"),
            ({"departure": (self.now - timedelta(days=1)).isoformat()}, "past"),
            ({"departure": (self.now + timedelta(days=30)).isoformat()}, "days ahead"),
            ({"load_lb": "heavy"}, "load weight"),
            ({"load_lb": -5}, "between"),
            ({"interval_mi": 7}, "10, 25 or 50"),
        ]
        for changes, message in bad:
            with self.subTest(changes=changes):
                with self.assertRaisesMessage(views.BadRequest, message):
                    views.parse_trip(self.body(**changes), now=self.now)

    def test_invalid_json_returns_400(self):
        response = self.client.post("/api/plan", data="{", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())


RELAY_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def open_meteo_hourly(hours=48, wind=12.0):
    start = int(DEPARTURE.replace(hour=0).timestamp())
    return {
        "time": [start + h * 3600 for h in range(hours)],
        "wind_speed_10m": [wind] * hours, "wind_gusts_10m": [wind + 8] * hours,
        "rain": [0.0] * hours, "showers": [0.0] * hours, "snowfall": [0.0] * hours,
        "temperature_2m": [30.0] * hours,
    }


class WeatherRelayTests(SimpleTestCase):
    """When the provider rate limits the server, the browser relays the forecast."""

    points = [(40.0, -100.0), (40.5, -99.0)]
    end = DEPARTURE + timedelta(hours=10)

    def setUp(self):
        cache.clear()

    def rate_limited(self):
        return mock.patch.object(weather, "get_json", side_effect=RateLimited("Weather rate limit reached."))

    def test_rate_limit_asks_for_exactly_the_missing_points(self):
        with self.rate_limited(), self.assertRaises(weather.WeatherNeeded) as raised:
            weather.fetch(self.points, DEPARTURE, self.end)
        request = raised.exception.as_request()
        self.assertEqual(request["points"], [[40.0, -100.0], [40.5, -99.0]])
        self.assertEqual(request["params"]["start_date"], "2026-12-10")
        self.assertEqual(request["params"]["wind_speed_unit"], "mph")

    def test_relayed_forecasts_satisfy_the_retried_request(self):
        weather.store_relayed(RELAY_ID, "2026-12-10", "2026-12-10", self.points, [open_meteo_hourly(), open_meteo_hourly(wind=50)])
        with self.rate_limited():
            first, second = weather.fetch(self.points, DEPARTURE, self.end, RELAY_ID)
        self.assertEqual(first.at(DEPARTURE.timestamp()).wind_mph, 12.0)
        self.assertEqual(second.at(DEPARTURE.timestamp()).wind_mph, 50.0)

    def test_relayed_forecasts_are_private_to_their_relay_id(self):
        weather.store_relayed(RELAY_ID, "2026-12-10", "2026-12-10", self.points, [open_meteo_hourly(), open_meteo_hourly()])
        with self.rate_limited(), self.assertRaises(weather.WeatherNeeded):
            weather.fetch(self.points, DEPARTURE, self.end, RELAY_ID.replace("0", "1"))
        with self.rate_limited(), self.assertRaises(weather.WeatherNeeded):
            weather.fetch(self.points, DEPARTURE, self.end)

    def test_relay_endpoint_rejects_malformed_forecasts(self):
        def post(**changes):
            body = {"relay_id": RELAY_ID, "start_date": "2026-12-10", "end_date": "2026-12-10",
                    "points": [[40.0, -100.0]], "results": [open_meteo_hourly()]}
            body.update(changes)
            return self.client.post("/api/weather", data=json.dumps(body), content_type="application/json")

        self.assertEqual(post().json(), {"stored": 1})
        bad_wind = open_meteo_hourly(); bad_wind["wind_speed_10m"][3] = "gale"
        short = open_meteo_hourly(); short["snowfall"] = short["snowfall"][:5]
        for changes in ({"relay_id": "nope"}, {"start_date": "today"}, {"results": []},
                        {"results": [bad_wind]}, {"results": [short]}, {"points": [[40.0, -100.0]] * 101}):
            with self.subTest(changes=list(changes)):
                self.assertEqual(post(**changes).status_code, 400)

    def test_plan_endpoint_returns_the_weather_request_instead_of_an_error(self):
        body = {"origin": {"lat": 40.0, "lon": -100.0}, "destination": {"lat": 40.0, "lon": -98.0},
                "departure": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "load_lb": 42000, "interval_mi": 25, "relay_id": RELAY_ID}
        with mock.patch.object(routing, "find_routes", return_value=[straight_route(100)]), self.rate_limited():
            response = self.client.post("/api/plan", data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["weather_needed"]["points"]), 5)
