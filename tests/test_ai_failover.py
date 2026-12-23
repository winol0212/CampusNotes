"""Backup Gemini key auto-failover tests (mocked; no real keys, no network).

Run: python -m unittest tests.test_ai_failover
"""
import unittest
from unittest import mock

import ai_engine

PRIMARY = "primary-test-key-0000000001"
BACKUP = "backup-test-key-0000000002"
CFG = {"key": PRIMARY, "source": "database", "backup_key": BACKUP,
       "backup_source": "database", "model": "gemini-2.5-flash",
       "enabled": True, "last_failover_at": None, "last_failover_reason": ""}


def quota():
    return ai_engine.AIError("Quota or rate limit reached", 429,
                            "RESOURCE_EXHAUSTED quota exceeded")


class FailoverTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.failovers = []
        patchers = [
            mock.patch.object(ai_engine, "get_config", return_value=dict(CFG)),
            mock.patch.object(ai_engine, "_record_failover",
                              side_effect=self.failovers.append),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        ai_engine._last.update(ok=None, msg="", at=None, model="", key_role="")

    def run_with(self, behaviour):
        def fake_generate(model, key, system, user, max_tokens, history, timeout):
            self.calls.append((key, model))
            return behaviour(key, model)
        with mock.patch.object(ai_engine, "_generate", side_effect=fake_generate):
            return ai_engine.call_llm("sys", "hello")

    def test_primary_success_never_calls_backup(self):
        out = self.run_with(lambda k, m: "primary answer")
        self.assertEqual(out, "primary answer")
        self.assertEqual(self.calls, [(PRIMARY, "gemini-2.5-flash")])
        self.assertEqual(self.failovers, [])
        self.assertEqual(ai_engine.active_key_label(dict(CFG)), "Primary")

    def test_quota_on_primary_activates_backup(self):
        def behaviour(k, m):
            if k == PRIMARY:
                raise quota()
            return "backup answer"
        out = self.run_with(behaviour)
        self.assertEqual(out, "backup answer")
        self.assertEqual(self.calls, [(PRIMARY, "gemini-2.5-flash"),
                                      (BACKUP, "gemini-2.5-flash")])
        self.assertEqual(len(self.failovers), 1)
        self.assertIn("quota", self.failovers[0].lower())
        self.assertEqual(ai_engine.active_key_label(dict(CFG)), "Backup")

    def test_rejected_primary_key_also_fails_over(self):
        def behaviour(k, m):
            if k == PRIMARY:
                raise ai_engine.AIError("The API key is not valid.", 400,
                                        "API key not valid")
            return "backup answer"
        self.assertEqual(self.run_with(behaviour), "backup answer")
        self.assertIn("rejected", self.failovers[0].lower())

    def test_both_keys_fail_raises_after_lite_attempt(self):
        def behaviour(k, m):
            raise quota()
        with self.assertRaises(ai_engine.AIError):
            self.run_with(behaviour)
        self.assertEqual(self.calls, [(PRIMARY, "gemini-2.5-flash"),
                                      (BACKUP, "gemini-2.5-flash"),
                                      (BACKUP, "gemini-2.5-flash-lite")])

    def test_explicit_key_is_tested_alone_no_failover(self):
        def behaviour(k, m):
            raise quota()
        with mock.patch.object(ai_engine, "_generate",
                               side_effect=lambda model, key, *a: (
                                   self.calls.append((key, model)),
                                   behaviour(key, model))[1]):
            with self.assertRaises(ai_engine.AIError):
                ai_engine.call_llm("sys", "hi", key=PRIMARY, fallback=False)
        self.assertEqual(self.calls, [(PRIMARY, "gemini-2.5-flash")])

    def test_both_fail_falls_back_to_offline_assistant(self):
        notes = [{"id": 1, "title": "DBMS", "subject": "DBMS", "topics": "",
                  "text": "Normalisation reduces redundancy in a database. "
                          "First normal form removes repeating groups from tables. "
                          "Second normal form removes partial dependency on a key."}]
        with mock.patch.object(ai_engine, "_generate", side_effect=quota()):
            res = ai_engine.campus_assistant("Explain normalisation", notes)
        self.assertEqual(res["mode"], "Offline engine")
        self.assertIn("Normalisation", res["answer"])


if __name__ == "__main__":
    unittest.main()
