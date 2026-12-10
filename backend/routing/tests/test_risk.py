from django.test import SimpleTestCase

from routing.risk import (
    Risk,
    assess,
    rain_risk,
    rain_score,
    snow_risk,
    wind_risk,
    wind_risk_for_load,
    wind_score,
)


class WindTableTests(SimpleTestCase):
    def test_every_band_edge(self):
        cases = [
            (0, Risk.LOW), (24.9, Risk.LOW),
            (25, Risk.MODERATE), (34.9, Risk.MODERATE),
            (35, Risk.HIGH), (44.9, Risk.HIGH),
            (45, Risk.SEVERE), (54.9, Risk.SEVERE),
            (55, Risk.NO_TRAVEL), (80, Risk.NO_TRAVEL),
        ]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(wind_risk(mph), expected)


class RainTableTests(SimpleTestCase):
    def test_every_band_edge(self):
        cases = [
            (0, Risk.LOW), (0.09, Risk.LOW),
            (0.10, Risk.MODERATE), (0.24, Risk.MODERATE),
            (0.25, Risk.HIGH), (0.49, Risk.HIGH),
            (0.50, Risk.SEVERE), (1.00, Risk.SEVERE),  # the brief says ">1.00" for No Travel
            (1.01, Risk.NO_TRAVEL),
        ]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(rain_risk(rate), expected)


class SnowTableTests(SimpleTestCase):
    def test_every_band_edge(self):
        cases = [
            (0, Risk.LOW), (0.49, Risk.LOW),
            (0.5, Risk.MODERATE), (0.99, Risk.MODERATE),
            (1.0, Risk.HIGH), (1.99, Risk.HIGH),
            (2.0, Risk.SEVERE), (3.0, Risk.SEVERE),  # the brief says ">3.0" for No Travel
            (3.01, Risk.NO_TRAVEL),
        ]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(snow_risk(rate), expected)


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        for load in (0, 10_000, 80_000):
            self.assertEqual(wind_risk_for_load(55, load)[0], Risk.NO_TRAVEL)

    def test_45_to_54_mph_over_30000_lb_is_no_travel(self):
        self.assertEqual(wind_risk_for_load(45, 30_001)[0], Risk.NO_TRAVEL)
        self.assertEqual(wind_risk_for_load(54.9, 45_000)[0], Risk.NO_TRAVEL)

    def test_45_to_54_mph_at_or_under_30000_lb_stays_severe(self):
        risk, rule = wind_risk_for_load(50, 30_000)
        self.assertEqual(risk, Risk.SEVERE)
        self.assertIsNone(rule)

    def test_35_to_44_mph_over_40000_lb_is_severe(self):
        risk, rule = wind_risk_for_load(35, 40_001)
        self.assertEqual(risk, Risk.SEVERE)
        self.assertIn("40,000", rule)

    def test_35_to_44_mph_at_or_under_40000_lb_stays_high(self):
        self.assertEqual(wind_risk_for_load(44, 40_000)[0], Risk.HIGH)
        self.assertEqual(wind_risk_for_load(40, 35_000)[0], Risk.HIGH)

    def test_load_does_not_change_lower_bands(self):
        self.assertEqual(wind_risk_for_load(34.9, 80_000)[0], Risk.MODERATE)
        self.assertEqual(wind_risk_for_load(10, 80_000)[0], Risk.LOW)


class AssessTests(SimpleTestCase):
    def test_overall_is_worst_condition(self):
        result = assess(wind_mph=10, rain_in_hr=0.3, snow_in_hr=2.5, load_lb=20_000)
        self.assertEqual(result.risk, Risk.SEVERE)
        self.assertEqual(result.drivers, ["snow"])

    def test_calm_weather_has_no_drivers(self):
        result = assess(5, 0, 0, 80_000)
        self.assertEqual(result.risk, Risk.LOW)
        self.assertEqual(result.drivers, [])

    def test_load_rule_raises_overall_risk(self):
        result = assess(wind_mph=47, rain_in_hr=0, snow_in_hr=0, load_lb=42_000)
        self.assertEqual(result.risk, Risk.NO_TRAVEL)
        self.assertEqual(result.drivers, ["wind"])
        self.assertIsNotNone(result.load_rule)

    def test_two_conditions_at_same_level_are_both_drivers(self):
        result = assess(wind_mph=30, rain_in_hr=0.15, snow_in_hr=0, load_lb=0)
        self.assertEqual(result.drivers, ["wind", "rain"])


class ScoreTests(SimpleTestCase):
    def test_score_matches_band_at_edges(self):
        self.assertEqual(rain_score(0.10), 1.0)
        self.assertEqual(rain_score(0.25), 2.0)
        self.assertEqual(wind_score(55, 0), 4.0)

    def test_score_is_linear_inside_band(self):
        self.assertAlmostEqual(wind_score(40, 0), 2.5)
        self.assertAlmostEqual(wind_score(12.5, 0), 0.5)

    def test_wind_score_applies_load_rules(self):
        self.assertAlmostEqual(wind_score(40, 45_000), 3.5)
        self.assertEqual(wind_score(46, 35_000), 4.0)
