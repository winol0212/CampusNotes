"""Computer Science branch removal: seed data must be MCA-only.

Run: python -m unittest tests.test_branch_migration
"""
import unittest

import catalog
import imported_seed
import rich_seed


class BranchMigrationDataTests(unittest.TestCase):
    def test_default_branches_have_no_computer_science(self):
        self.assertNotIn('Computer Science', catalog.DEFAULT_BRANCHES)
        self.assertIn('MCA', catalog.DEFAULT_BRANCHES)

    def test_seed_people_and_content_are_mca(self):
        self.assertTrue(all(u[3] == 'MCA' for u in imported_seed.USERS))
        self.assertTrue(all(s[2] == 'MCA' for s in imported_seed.SUBJECTS))
        self.assertTrue(all(n[4] == 'MCA' for n in imported_seed.NOTES))
        self.assertTrue(all(f[3] == 'MCA' for f in rich_seed.NEW_FACULTY))

    def test_timetable_is_mca_only_without_overlaps(self):
        entries = imported_seed.TIMETABLE
        self.assertTrue(all(e[0] == 'MCA' for e in entries))
        for i, a in enumerate(entries):
            for b in entries[i + 1:]:
                if a[:3] == b[:3]:
                    self.assertFalse(a[3] < b[4] and b[3] < a[4],
                                     f'overlap: {a} vs {b}')

    def test_announcements_do_not_mention_removed_branch(self):
        for title, _author, _imp, _target, content in rich_seed.ANNOUNCEMENTS:
            self.assertNotIn('Computer Science', title + content)
            self.assertNotIn('MCA and CS', title + content)


if __name__ == '__main__':
    unittest.main()
