"""Test paired shard selection and safe PgDog route replacement."""

import importlib.util
import tomllib
import unittest
from pathlib import Path

from ansible.errors import AnsibleFilterError


MODULE = Path(__file__).resolve().parents[4] / "plugins/filter/logical_shards.py"
SPEC = importlib.util.spec_from_file_location("logical_shards", MODULE)
logical = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(logical)


class LogicalTopologyTests(unittest.TestCase):
    def setUp(self):
        self.groups = {"source_cluster": ["blue1", "blue0"], "target_cluster": ["green0", "green1", "green1-replica"]}
        self.hosts = {
            "blue0": {"shard_id": 0}, "blue1": {"shard_id": 1},
            "green0": {"shard_id": 0}, "green1": {"shard_id": 1}, "green1-replica": {"shard_id": 1},
        }

    def test_all_and_one_shard(self):
        all_pairs = logical.logical_shard_topology(self.groups, self.hosts)
        self.assertEqual(all_pairs["selected_ids"], [0, 1])
        selected = logical.logical_shard_topology(self.groups, self.hosts, "1")
        self.assertEqual(selected["selected"], ["blue1", "green1", "green1-replica"])
        self.assertEqual(selected["source"], {0: ["blue0"], 1: ["blue1"]})

    def test_mismatched_and_incomplete_pairs(self):
        with self.assertRaisesRegex(AnsibleFilterError, "same shard IDs"):
            logical.logical_shard_topology({**self.groups, "target_cluster": ["green0"]}, self.hosts)
        with self.assertRaisesRegex(AnsibleFilterError, "non-negative integer"):
            logical.logical_shard_topology(self.groups, {**self.hosts, "green1": {}})
        with self.assertRaisesRegex(AnsibleFilterError, "Unknown target_shard"):
            logical.logical_shard_topology(self.groups, self.hosts, 2)

    def test_legacy_inventory_keeps_both_clusters(self):
        hosts = {host: {} for host in self.hosts}
        topology = logical.logical_shard_topology(self.groups, hosts)
        self.assertFalse(topology["explicit"])
        self.assertEqual(topology["selected"], self.groups["source_cluster"] + self.groups["target_cluster"])


class PgDogRoutesTests(unittest.TestCase):
    def setUp(self):
        self.config = '[general]\nport = 6432\n\n[admin]\nuser = "admin"\npassword = "test"\n\n'
        for pool in ("orders", "postgres"):
            for shard, host in ((0, "10.0.0.10"), (1, "10.0.0.11")):
                self.config += (
                    f'[[databases]]\nname = "{pool}"\nshard = {shard}\nhost = "{host}"\n'
                    'port = 5432\nrole = "auto"\npool_size = 20\n\n'
                )
        self.config += '[[sharded_tables]]\nname = "orders"\ncolumn = "id"\n'
        self.pairs = {
            "0": {"source": [["10.0.0.10", 5432]], "target": [["10.0.0.20", 6432]]},
            "1": {"source": [["10.0.0.11", 5432]], "target": [["10.0.0.21", 5432], ["10.0.0.22", 5432]]},
        }

    def hosts_by_shard(self, config, pool="orders"):
        return {
            shard: [(entry["host"], entry["port"]) for entry in config["databases"]
                    if entry["shard"] == shard and entry["name"] == pool]
            for shard in (0, 1)
        }

    def test_switch_all_pools_in_one_pass(self):
        candidate = logical.pgdog_switch_shards(self.config, self.pairs)
        config = tomllib.loads(candidate["config"])
        for pool in ("orders", "postgres"):
            self.assertEqual(
                self.hosts_by_shard(config, pool),
                {
                    0: [("10.0.0.20", 6432)],
                    1: [("10.0.0.21", 5432), ("10.0.0.22", 5432)],
                },
            )
        self.assertEqual(config["sharded_tables"], tomllib.loads(self.config)["sharded_tables"])
        self.assertTrue(all(entry["pool_size"] == 20 for entry in config["databases"]))
        self.assertEqual(candidate["port"], 6432)

    def test_switch_and_roll_back_one_shard_preserves_previously_switched_routes(self):
        first = logical.pgdog_switch_shards(self.config, {"0": self.pairs["0"]})["config"]
        second = logical.pgdog_switch_shards(first, {"1": self.pairs["1"]})["config"]
        reverse = {"1": {"source": self.pairs["1"]["target"], "target": self.pairs["1"]["source"]}}
        rollback = logical.pgdog_switch_shards(second, reverse)["config"]
        self.assertEqual(self.hosts_by_shard(tomllib.loads(rollback)),
                         {0: [("10.0.0.20", 6432)], 1: [("10.0.0.11", 5432)]})

    def test_switch_and_roll_back_unsharded_pools(self):
        config = self.config.replace('shard = 0\n', '').replace('shard = 1\n', '')
        blue = [["10.0.0.10", 5432], ["10.0.0.11", 5432]]
        green = [["10.0.0.20", 5432]]
        switched = logical.pgdog_switch_shards(config, {"": {"source": blue, "target": green}})["config"]
        databases = tomllib.loads(switched)["databases"]
        self.assertEqual([(entry["name"], entry["host"]) for entry in databases],
                         [("orders", "10.0.0.20"), ("postgres", "10.0.0.20")])
        self.assertTrue(all("shard" not in entry for entry in databases))
        rollback = logical.pgdog_switch_shards(switched, {"": {"source": green, "target": blue}})["config"]
        self.assertEqual(tomllib.loads(rollback), tomllib.loads(config))

    def test_regular_config_can_only_adopt_active_cutover_backends(self):
        switched = logical.pgdog_switch_shards(self.config, {"0": self.pairs["0"]})["config"]
        self.assertFalse(logical.pgdog_preserves_cutover_routes(switched, self.config))
        self.assertTrue(logical.pgdog_preserves_cutover_routes(switched, switched.replace('pool_size = 20', 'pool_size = 10')))
        self.assertTrue(logical.pgdog_preserves_cutover_routes(self.config, switched))

    def test_rejects_mismatched_live_routes_or_missing_shards(self):
        mismatched = self.config.replace("10.0.0.11", "10.0.0.19", 1)
        with self.assertRaisesRegex(AnsibleFilterError, "current routes"):
            logical.pgdog_switch_shards(mismatched, {"1": self.pairs["1"]})
        with self.assertRaisesRegex(AnsibleFilterError, "all selected shards"):
            logical.pgdog_switch_shards(self.config, {"2": self.pairs["1"]})


if __name__ == "__main__":
    unittest.main()
