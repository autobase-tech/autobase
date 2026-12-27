"""Test stable PgDog node ID allocation when scaling an existing inventory."""

import importlib.util
import unittest
from pathlib import Path

from ansible.errors import AnsibleFilterError


MODULE = Path(__file__).resolve().parents[4] / "plugins/filter/pgdog_node_ids.py"
SPEC = importlib.util.spec_from_file_location("pgdog_node_ids", MODULE)
allocator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(allocator)


class PgDogNodeIdTests(unittest.TestCase):
    def test_new_router_only_uses_a_free_id(self):
        saved = {"shard1-pg01": "NODE_ID=1\n", "shard0-pg01": "NODE_ID=0\n"}
        routers = ["shard0-pg02", "shard1-pg01", "shard0-pg01"]
        expected = {"shard0-pg01": 0, "shard1-pg01": 1, "shard0-pg02": 2}
        self.assertEqual(allocator.pgdog_node_ids(routers, saved, 1023), expected)
        self.assertEqual(allocator.pgdog_node_ids(list(reversed(routers)), saved, 1023), expected)

    def test_retry_keeps_partially_saved_assignments(self):
        saved = {"b": "NODE_ID=1\n"}
        self.assertEqual(allocator.pgdog_node_ids(["c", "b", "a"], saved, 1023), {"a": 0, "b": 1, "c": 2})

    def test_rejects_duplicate_saved_ids(self):
        saved = {"a": "NODE_ID=0\n", "b": "NODE_ID=0\n"}
        with self.assertRaisesRegex(AnsibleFilterError, "Duplicate PgDog NODE_ID 0 on a and b"):
            allocator.pgdog_node_ids(["a", "b"], saved, 1023)

    def test_rejects_invalid_or_out_of_range_ids(self):
        for value in ("", "NODE_ID=-1", "NODE_ID=64", "NODE_ID=0\nNODE_ID=1"):
            with self.subTest(value=value), self.assertRaisesRegex(AnsibleFilterError, "between 0 and 63"):
                allocator.pgdog_node_ids(["a"], {"a": value}, 63)

    def test_rejects_an_exhausted_id_range(self):
        with self.assertRaisesRegex(AnsibleFilterError, "No free PgDog NODE_ID"):
            allocator.pgdog_node_ids(["a", "b"], {"a": "NODE_ID=0\n"}, 0)


if __name__ == "__main__":
    unittest.main()
