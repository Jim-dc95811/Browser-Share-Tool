import unittest
from timeline_model import Cadence, PictureEvent, PcmPtsObserver, schedule_pictures


class TimelineTest(unittest.TestCase):
    def test_integer_frame_clock_48_hours(self):
        c = Cadence()
        n = 48 * 3600 * 30
        self.assertEqual(c.deadline_ns(n), 48 * 3600 * 1_000_000_000)
        self.assertEqual(c.audio_boundary(n), 48 * 3600 * 48_000)
        self.assertEqual(c.audio_range(n - 1)[1], c.audio_boundary(n))

    def test_no_rounded_millisecond_accumulation(self):
        c = Cadence()
        self.assertEqual([c.deadline_ns(i) for i in range(4)],
                         [0, 33_333_333, 66_666_666, 100_000_000])

    def test_fractional_frame_rate_sample_accounting(self):
        c = Cadence(30_000, 1001, 48_000)
        bounds = [c.audio_range(i) for i in range(30_000)]
        self.assertTrue(all(a[1] == b[0] for a, b in zip(bounds, bounds[1:])))
        self.assertEqual({b-a for a, b in bounds}, {1601, 1602})
        self.assertEqual(c.deadline_ns(30_000), 1001 * 1_000_000_000)
        self.assertEqual(bounds[-1][1], 1001 * 48_000)

    def test_motion_still_motion(self):
        c = Cadence()
        events = [PictureEvent(0, "start"), PictureEvent(1_000_000_000, "still"),
                  PictureEvent(6_000_000_000, "moving again")]
        ticks = list(schedule_pictures(c, events, 10 * 30))
        self.assertEqual(len(ticks), 300)
        self.assertEqual([t.picture_id for t in ticks[30:180]], ["still"] * 150)
        self.assertEqual(ticks[180].picture_id, "moving again")
        self.assertEqual(ticks[-1].audio_until, 480_000)

    def test_explicit_loss_and_recovery(self):
        ticks = list(schedule_pictures(Cadence(),
                     [PictureEvent(0, "one"), PictureEvent(100_000_000, None),
                      PictureEvent(200_000_000, "two")], 9))
        self.assertEqual(ticks[2].picture_id, "one")
        self.assertEqual([t.picture_id for t in ticks[3:6]], [None] * 3)
        self.assertEqual(ticks[6].picture_id, "two")

    def test_no_future_picture(self):
        ticks = list(schedule_pictures(Cadence(), [PictureEvent(1, "late")], 3))
        self.assertIsNone(ticks[0].picture_id)
        self.assertEqual(ticks[1].picture_id, "late")

    def test_pts_quantization_and_discontinuities(self):
        epoch = 1_797_000_000_000
        o = PcmPtsObserver(48_000, epoch)
        self.assertEqual(o.observe(epoch, 480).status, "first")
        self.assertEqual(o.observe(epoch + 11, 480).status, "continuous")
        self.assertEqual(o.observe(epoch + 20, 480).status, "continuous")
        gap = o.observe(epoch + 40, 480)
        self.assertEqual((gap.status, gap.delta_samples), ("gap", 480))
        overlap = o.observe(epoch + 45, 480)
        self.assertEqual((overlap.status, overlap.delta_samples), ("overlap", -240))
        self.assertEqual(o.observe(epoch + 44, 480).status, "reversed")

    def test_invalid_rates_and_packets(self):
        with self.assertRaises(ValueError):
            Cadence(0)
        with self.assertRaises(ValueError):
            PcmPtsObserver(48_000, 0).observe(0, 0)

    def test_unsorted_picture_events(self):
        with self.assertRaises(ValueError):
            list(schedule_pictures(Cadence(),
                 [PictureEvent(1, "one"), PictureEvent(0, "two")], 3))


if __name__ == "__main__":
    unittest.main(verbosity=2)
