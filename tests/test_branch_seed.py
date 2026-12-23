"""Branch seed data sanity tests (no database needed).

Run: python -m unittest tests.test_branch_seed
"""
import unittest

import branch_seed


class BranchSeedDataTests(unittest.TestCase):
    def test_four_branches_with_people(self):
        self.assertEqual(set(branch_seed.BRANCHES),
                         {'Information Technology', 'Electronics',
                          'Mechanical', 'Civil'})
        for data in branch_seed.BRANCHES.values():
            self.assertEqual(len(data['faculty']), 4)
            self.assertEqual(len(data['students']), 9)
            self.assertEqual({sem for *_x, sem in data['students']}, {1, 3, 5})
        usernames = [u for u, *_ in branch_seed.ALL_FACULTY + branch_seed.ALL_STUDENTS]
        self.assertEqual(len(usernames), len(set(usernames)))

    def test_subjects_cover_semesters(self):
        codes = []
        for data in branch_seed.BRANCHES.values():
            self.assertEqual(len(data['subjects']), 5)
            self.assertEqual([s[2] for s in data['subjects']], [1, 1, 3, 3, 5])
            codes += [s[0] for s in data['subjects']]
        self.assertEqual(len(codes), len(set(codes)))

    def test_note_bodies_support_ai_features(self):
        titles = []
        for data in branch_seed.BRANCHES.values():
            for _code, name, _sem, _fi, overview, note_titles, concepts, _task in data['subjects']:
                self.assertEqual(len(concepts), 6)
                titles += note_titles
                for half in (concepts[:3], concepts[3:]):
                    body = branch_seed.note_body(name, overview, half)
                    self.assertGreater(len(body), 600)
                    self.assertGreaterEqual(body.count('. '), 8)
        self.assertEqual(len(titles), len(set(titles)))

    def test_timetable_has_no_overlaps(self):
        for branch, data in branch_seed.BRANCHES.items():
            plan = branch_seed.timetable_plan(branch, data)
            self.assertEqual(len(plan), 60)          # 3 semesters x 5 days x 4 slots
            slots = [(sem, day, start) for sem, day, start, *_ in plan]
            self.assertEqual(len(slots), len(set(slots)))


if __name__ == '__main__':
    unittest.main()
