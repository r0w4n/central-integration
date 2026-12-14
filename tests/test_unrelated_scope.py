"""Controlled unrelated failure for the Central #152 hosted observation.

It fails only on AI pull-request branches, so this fixture pull request itself
stays green. Remove it after the observation.
"""
import os
import unittest


class UnrelatedScopeFailure(unittest.TestCase):
    def test_controlled_unrelated_failure(self):
        if os.environ.get("GITHUB_HEAD_REF", "").startswith("ai/"):
            self.fail("controlled unrelated failure for the Central #152 observation")
