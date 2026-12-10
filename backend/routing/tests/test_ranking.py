from django.test import SimpleTestCase

from routing.ranking import RouteStats, deciding_criterion, explain, rank


def stats(route_id, no_travel=0.0, severe=0.0, high=0.0, average=0.0, hours=10.0):
    return RouteStats(route_id, no_travel, severe, high, average, hours * 3600)


class RankTests(SimpleTestCase):
    def ids(self, routes):
        return [r.route_id for r in rank(routes)]

    def test_fewest_severe_miles_beats_everything_below_it(self):
        fast_but_severe = stats("A", severe=20, hours=5)
        slow_and_clear = stats("B", high=300, average=2.0, hours=9)
        self.assertEqual(self.ids([fast_but_severe, slow_and_clear]), ["B", "A"])

    def test_high_miles_break_a_severe_tie(self):
        self.assertEqual(self.ids([stats("A", severe=10, high=50), stats("B", severe=10, high=5)]), ["B", "A"])

    def test_average_risk_breaks_a_high_tie(self):
        self.assertEqual(self.ids([stats("A", average=1.2, hours=5), stats("B", average=0.4, hours=9)]), ["B", "A"])

    def test_travel_time_breaks_a_full_weather_tie(self):
        self.assertEqual(self.ids([stats("A", hours=9), stats("B", hours=7)]), ["B", "A"])

    def test_near_identical_average_risk_falls_through_to_time(self):
        self.assertEqual(self.ids([stats("A", average=0.52, hours=9), stats("B", average=0.54, hours=7)]), ["B", "A"])

    def test_no_travel_miles_rank_last(self):
        blocked = stats("A", no_travel=12, hours=4)
        severe = stats("B", severe=200, hours=12)
        self.assertEqual(self.ids([blocked, severe]), ["B", "A"])

    def test_identical_routes_keep_input_order(self):
        self.assertEqual(self.ids([stats("A"), stats("B")]), ["A", "B"])


class ExplainTests(SimpleTestCase):
    def test_deciding_criterion(self):
        self.assertEqual(deciding_criterion(stats("A", high=5), stats("B", high=50)), "high_mi")
        self.assertIsNone(deciding_criterion(stats("A"), stats("B")))

    def test_sentence_names_the_criterion_and_values(self):
        ranked = rank([stats("A", severe=40, hours=6), stats("B", hours=7.5)])
        text = explain(ranked, {"A": "Route A", "B": "Route B"})
        self.assertEqual(text, "Fewer Severe miles than Route A (0 mi vs 40 mi).")

    def test_time_is_formatted_as_hours_and_minutes(self):
        ranked = rank([stats("A", hours=6.5), stats("B", hours=7.25)])
        text = explain(ranked, {"A": "Route A", "B": "Route B"})
        self.assertIn("6 h 30 min vs 7 h 15 min", text)
