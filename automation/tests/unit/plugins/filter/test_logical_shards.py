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
        config = self.config.replace('port = 6432\n', 'port = 6432\ntls_verify = "verify_ca"\n')
        config = config.replace('pool_size = 20\n', 'pool_size = 20\ntls_verify = "verify_full"\n', 1)
        first_candidate = logical.pgdog_switch_shards(config, {"0": self.pairs["0"]})
        self.assertTrue(first_candidate["tls_verification_relaxed"])
        first = first_candidate["config"]
        first_config = tomllib.loads(first)
        self.assertEqual(first_config["general"]["tls_verify"], "verify_ca")
        self.assertEqual([entry.get("tls_verify") for entry in first_config["databases"]],
                         ["prefer", None, "prefer", None])

        second = logical.pgdog_switch_shards(first, {"1": self.pairs["1"]})["config"]
        reverse = {"0": {"source": self.pairs["0"]["target"], "target": self.pairs["0"]["source"]}}
        rollback = logical.pgdog_switch_shards(second, reverse, rollback=True)
        self.assertFalse(rollback["tls_verification_relaxed"])
        rolled_back = tomllib.loads(rollback["config"])
        self.assertEqual(self.hosts_by_shard(rolled_back),
                         {0: [("10.0.0.10", 5432)], 1: [("10.0.0.21", 5432), ("10.0.0.22", 5432)]})
        self.assertTrue(all(entry["tls_verify"] == "prefer" for entry in rolled_back["databases"]))

    def test_existing_backend_prefer_and_none_override_the_general_mode(self):
        config = self.config.replace('port = 6432\n', 'port = 6432\ntls_verify = "verify_full"\n')
        for mode in ("prefer", "none"):
            with self.subTest(mode=mode):
                overrides = config.replace('role = "auto"\n', f'role = "auto"\ntls_verify = "{mode}"\n')
                candidate = logical.pgdog_switch_shards(overrides, self.pairs)
                self.assertFalse(candidate["tls_verification_relaxed"])
                self.assertTrue(all(entry["tls_verify"] == mode
                                    for entry in tomllib.loads(candidate["config"])["databases"]))

    def test_switch_and_roll_back_unsharded_pools(self):
        config = self.config.replace('shard = 0\n', '').replace('shard = 1\n', '')
        config = config.replace('port = 6432\n', 'port = 6432\ntls_verify = "verify_ca"\n')
        blue = [["10.0.0.10", 5432], ["10.0.0.11", 5432]]
        green = [["10.0.0.20", 5432]]
        switched = logical.pgdog_switch_shards(config, {"": {"source": blue, "target": green}})["config"]
        databases = tomllib.loads(switched)["databases"]
        self.assertEqual([(entry["name"], entry["host"]) for entry in databases],
                         [("orders", "10.0.0.20"), ("postgres", "10.0.0.20")])
        self.assertTrue(all("shard" not in entry for entry in databases))
        self.assertTrue(all(entry["tls_verify"] == "prefer" for entry in databases))
        reverse = {"": {"source": green, "target": blue}}
        for mode in ("prefer", "verify_full"):
            with self.subTest(mode=mode):
                active = switched.replace('tls_verify = "prefer"', f'tls_verify = "{mode}"')
                rollback = logical.pgdog_switch_shards(active, reverse, rollback=True)
                expected = tomllib.loads(config)
                for entry in expected["databases"]:
                    entry["tls_verify"] = mode
                self.assertEqual(tomllib.loads(rollback["config"]), expected)
                self.assertFalse(rollback["tls_verification_relaxed"])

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
