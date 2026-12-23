"""Timezone regression tests (Render runs in UTC, users are in India).

Run: python -m unittest tests.test_timezone
"""
import os
import unittest
from datetime import datetime, time
from types import SimpleNamespace

os.environ.setdefault('APP_TIMEZONE', 'Asia/Kolkata')

import tzutil
from class_schedule import next_period


class ConversionTests(unittest.TestCase):
    def test_stored_utc_displays_as_india_time(self):
        # The reported bug: 13:09 UTC shown raw at 6:39 PM IST.
        stored = datetime(2026, 12, 23, 13, 9)
        self.assertEqual(tzutil.format_local(stored, '%d %b %I:%M %p'),
                         '23 Dec 06:39 PM')

    def test_wall_time_is_not_shifted(self):
        # Deadlines/expiry are entered and stored in local wall time.
        deadline = datetime(2026, 12, 24, 23, 59)
        self.assertEqual(tzutil.format_wall(deadline, '%d %b %I:%M %p'),
                         '24 Dec 11:59 PM')

    def test_local_date_of_utc_evening(self):
        # 19:00 UTC is already the next calendar day in India.
        self.assertEqual(tzutil.local_date_of(datetime(2026, 12, 23, 19, 0)).isoformat(),
                         '2026-12-24')

    def test_wall_to_utc_round_trip(self):
        wall = datetime(2026, 12, 23, 18, 39)
        self.assertEqual(tzutil.wall_to_utc_naive(wall), datetime(2026, 12, 23, 13, 9))


class TimetableTests(unittest.TestCase):
    def _entry(self, day, start, end, subject='Software Engineering'):
        return SimpleNamespace(day=day, start_time=start, end_time=end,
                               subject=subject, kind='tutorial', reminder=None)

    def test_afternoon_class_not_next_in_evening(self):
        # Wednesday 23 Dec 2026, 6:39 PM IST: the 1:15 PM period is over,
        # so the next one is tomorrow's, not "in 6 min".
        wed = datetime(2026, 12, 23, 18, 39)
        entries = [self._entry(2, time(13, 15), time(14, 15)),
                   self._entry(3, time(9, 0), time(10, 0), 'Python')]
        nxt = next_period(entries, wed)
        self.assertEqual(nxt['entry'].subject, 'Python')
        self.assertEqual(nxt['when'], 'Tomorrow')
        self.assertFalse(nxt['ongoing'])

    def test_class_starting_soon_in_local_time(self):
        wed = datetime(2026, 12, 23, 13, 9)
        entries = [self._entry(2, time(13, 15), time(14, 15))]
        nxt = next_period(entries, wed)
        self.assertEqual(nxt['minutes'], 6)
        self.assertEqual(nxt['when'], 'Today')


if __name__ == '__main__':
    unittest.main()
