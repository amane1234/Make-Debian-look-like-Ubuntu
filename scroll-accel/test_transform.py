#!/usr/bin/env python3
"""Tests for the scroll_accel Transformer. Run: python3 -m unittest scroll-accel/test_transform.py"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scroll_accel as s

SLOT, TID, X, Y = s.ABS_MT_SLOT, s.ABS_MT_TRACKING_ID, s.ABS_MT_POSITION_X, s.ABS_MT_POSITION_Y
A = s.EV_ABS
BIG = 1e6   # margin large enough that clamping never kicks in


def two_fingers(tr, y=1000, t=0.0):
    tr.process([(A, SLOT, 0), (A, TID, 1), (A, X, 500), (A, Y, y),
                (A, SLOT, 1), (A, TID, 2), (A, X, 700), (A, Y, y)], t)


def drag(tr, speed_mm_s, frames=60, fps=125):
    """Move finger 0 only (like a real pad reporting one slot) and return total y travel."""
    two_fingers(tr)
    y, t = 1000, 0.0
    for _ in range(frames):
        t += 1 / fps
        y += speed_mm_s * 30 / fps
        tr.process([(A, SLOT, 0), (A, Y, int(y))], t)
    return y - 1000


class CurveTest(unittest.TestCase):
    def test_shape(self):
        c = s.Curve(1.0, 4.0, 30, 400, 1.5)
        self.assertEqual(c(0), 1.0)
        self.assertEqual(c(30), 1.0)
        self.assertEqual(c(400), 4.0)
        self.assertEqual(c(5000), 4.0)
        self.assertTrue(1.0 < c(150) < c(300) < 4.0)


class TransformTest(unittest.TestCase):
    def new(self):
        return s.Transformer(s.Curve(), 30, 30, BIG, BIG)

    def test_slow_has_no_gain(self):
        tr = self.new()
        travel = drag(tr, 10)
        self.assertAlmostEqual(tr.offy, 0, delta=1)
        self.assertGreater(travel, 0)

    def test_fast_has_gain(self):
        tr = self.new()
        travel = drag(tr, 800)
        # only one of two fingers moves, so the centroid moves travel/2
        self.assertGreater(1 + tr.offy / (travel / 2), 3.5)   # near gmax=4

    def test_gain_grows_with_speed(self):
        gains = []
        for v in (50, 150, 400):
            tr = self.new()
            travel = drag(tr, v)
            gains.append(1 + tr.offy / (travel / 2))
        self.assertEqual(gains, sorted(gains))

    def test_other_finger_is_resent_with_offset(self):
        tr = self.new()
        two_fingers(tr)
        tr.offx = tr.offy = 50.0
        out = tr.process([(A, SLOT, 0), (A, Y, 1010)], 0.01)
        self.assertIn((A, SLOT, 1), out)
        self.assertIn((A, X, 750), out)       # slot 1 raw x=700 + 50
        self.assertIn((A, Y, 1050), out)      # slot 1 raw y=1000 + 50
        self.assertIn((A, Y, 1060), out)      # slot 0 raw y=1010 + 50
        self.assertEqual(out[-1], (A, SLOT, 0))   # current slot restored

    def test_no_jump_when_finger_lifts(self):
        tr = self.new()
        drag(tr, 800)
        off = tr.offy
        self.assertGreater(off, 0)
        out = tr.process([(A, SLOT, 1), (A, TID, -1)], 5.0)
        # remaining finger keeps the same offset: no jump
        self.assertIn((A, Y, tr.slots[0][2] + int(round(off))), out)

    def test_lift_all_resets(self):
        tr = self.new()
        drag(tr, 800)
        out = tr.process([(A, SLOT, 0), (A, TID, -1), (A, SLOT, 1), (A, TID, -1)], 9.0)
        self.assertEqual((tr.offx, tr.offy), (0.0, 0.0))
        self.assertNotIn((A, Y), [(a, b) for a, b, _ in out])

    def test_clamped_to_margin(self):
        tr = s.Transformer(s.Curve(), 30, 30, 100, 100)
        drag(tr, 800, frames=500)
        self.assertLessEqual(abs(tr.offy), 90)

    def test_release_all(self):
        tr = self.new()
        two_fingers(tr)
        tr.offy = 40.0
        out = tr.release_all()
        self.assertIn((A, SLOT, 0), out)
        self.assertIn((A, SLOT, 1), out)
        self.assertEqual(out.count((A, TID, -1)), 2)
        self.assertIn((s.EV_KEY, 0x14A, 0), out)   # BTN_TOUCH up
        self.assertEqual(tr.offy, 0.0)
        self.assertEqual(tr.release_all(), [])      # nothing left to release


if __name__ == '__main__':
    unittest.main()
