from django.test import SimpleTestCase

from routing import geo
from routing.services.routes import spur_bounds


class GeoTests(SimpleTestCase):
    def test_haversine_known_distance(self):
        chicago, denver = (41.8781, -87.6298), (39.7392, -104.9903)
        self.assertAlmostEqual(geo.haversine_mi(chicago, denver), 920, delta=5)

    def test_decode_polyline_reference_example(self):
        # Example from the encoded polyline format documentation.
        points = geo.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
        self.assertEqual(points, [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)])

    def test_locate_and_interpolate(self):
        cum = [0.0, 10.0, 30.0]
        self.assertEqual(geo.locate(cum, 20.0), (1, 0.5))
        self.assertEqual(geo.locate(cum, -5), (0, 0.0))
        self.assertEqual(geo.locate(cum, 99), (1, 1.0))
        self.assertEqual(geo.interpolate(cum, [0.0, 100.0, 200.0], 20.0), 150.0)

    def test_simplify_drops_points_on_a_straight_line(self):
        line = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0), (1.0, 2.0)]
        self.assertEqual(geo.simplify_indices(line, 0.001), [0, 2, 3])

    def test_offset_point_round_trip(self):
        start = (40.0, -100.0)
        moved = geo.offset_point(start, 90, 50)
        self.assertAlmostEqual(geo.haversine_mi(start, moved), 50, delta=0.1)
        self.assertAlmostEqual(geo.bearing_deg(start, moved), 90, delta=1)


class SpurTests(SimpleTestCase):
    main = [(40.0, -100.0 + i * 0.01) for i in range(6)]

    def test_out_and_back_through_a_single_turning_point(self):
        spur = [(40.01, -99.97), (40.02, -99.97)]
        coords = self.main[:4] + spur + spur[-2::-1] + [self.main[3]] + self.main[4:]
        # main0..3, up, top, up, main3, main4, main5
        self.assertEqual(spur_bounds(coords, 5), (3, 7))

    def test_out_and_back_with_a_repeated_turning_point(self):
        up, top = (40.01, -99.97), (40.02, -99.97)
        coords = self.main[:4] + [up, top, top, up, self.main[3]] + self.main[4:]
        self.assertEqual(spur_bounds(coords, 5), (3, 8))

    def test_no_spur_on_a_plain_route(self):
        self.assertIsNone(spur_bounds(self.main, 3))

    def test_loop_that_returns_by_a_different_road(self):
        # Leaves the main road at main2, passes the via point, rejoins at main2.
        loop = [(40.01, -99.98), (40.02, -99.97), (40.01, -99.96)]
        coords = self.main[:3] + loop + [self.main[2]] + self.main[3:]
        self.assertEqual(spur_bounds(coords, 4), (2, 6))
