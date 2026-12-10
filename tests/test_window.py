import unittest

from dailynews.core.pipeline import prepare_items, widening_windows

from helpers import make_item


class WideningWindowTest(unittest.TestCase):
    def test_windows_step_one_day_up_to_fallback(self) -> None:
        self.assertEqual(widening_windows(24, 120), [24, 48, 72, 96, 120])
        self.assertEqual(widening_windows(24, 60), [24, 48, 60])
        self.assertEqual(widening_windows(24, 24), [24])

    def test_slow_day_widens_until_seven_items(self) -> None:
        # Weekend: only 2 items in the last 24h, enough only once the window reaches 72h.
        items = [
            make_item("a", 0, hours_ago=2),
            make_item("b", 0, hours_ago=3),
            make_item("c", 0, hours_ago=30),
            make_item("d", 0, hours_ago=40),
            make_item("e", 0, hours_ago=50),
            make_item("f", 0, hours_ago=60),
            make_item("g", 0, hours_ago=70),
            make_item("h", 0, hours_ago=100),
        ]

        ranked = prepare_items(items, since_hours=24, fallback_hours=120, min_items=7, min_sources=3, limit=9)

        self.assertEqual(len(ranked), 7)
        self.assertNotIn("h-0", {item.item.id for item in ranked})

    def test_busy_day_stays_in_first_window(self) -> None:
        items = [make_item(s, i, hours_ago=1 + i) for s in "abcde" for i in range(2)]
        items.append(make_item("old", 0, hours_ago=40))

        ranked = prepare_items(items, since_hours=24, min_items=7, min_sources=3, limit=9)

        self.assertEqual(len(ranked), 9)
        self.assertNotIn("old", {item.item.source_id for item in ranked})

    def test_returns_widest_window_when_minimums_never_met(self) -> None:
        items = [make_item("a", 0, hours_ago=2), make_item("b", 0, hours_ago=90), make_item("c", 0, hours_ago=200)]

        ranked = prepare_items(items, since_hours=24, fallback_hours=120, min_items=7, min_sources=3, limit=9)

        self.assertEqual({item.item.id for item in ranked}, {"a-0", "b-0"})


if __name__ == "__main__":
    unittest.main()
