"""Rich campus seed data sanity tests (no database needed).

Run: python -m unittest tests.test_rich_seed
"""
import unittest

import rich_seed


class RichSeedDataTests(unittest.TestCase):
    def test_people_counts_and_unique_usernames(self):
        self.assertEqual(len(rich_seed.STUDENT_USERNAMES), 15)
        self.assertEqual(len(rich_seed.FACULTY_USERNAMES), 8)
        all_names = rich_seed.STUDENT_USERNAMES + rich_seed.FACULTY_USERNAMES
        self.assertEqual(len(all_names), len(set(all_names)))

    def test_every_subject_has_content(self):
        codes = {'MCA301', 'MCA302', 'MCA303', 'MCA304', 'MCA305',
                 'MCACB103', 'MCADB202'}
        self.assertEqual({n[0] for n in rich_seed.NOTES}, codes)
        self.assertEqual({a[0] for a in rich_seed.ASSIGNMENTS}, codes)
        self.assertEqual({q[0] for q in rich_seed.IMPORTANT}, codes)
        # Rich papers fill the subjects demo_seed papers do not cover.
        self.assertTrue({'MCA304', 'MCA305', 'MCACB103', 'MCADB202'}
                        <= {p[0] for p in rich_seed.PAPERS})

    def test_note_bodies_support_ai_features(self):
        for _code, _unit, _title, _uploader, _desc, body in rich_seed.NOTES:
            self.assertGreater(len(body), 600)
            self.assertGreaterEqual(body.count('. '), 8)


if __name__ == '__main__':
    unittest.main()
