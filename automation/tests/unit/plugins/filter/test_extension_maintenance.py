"""Version transitions for maintenance rules with backports."""

import importlib.util
import unittest
from pathlib import Path

import yaml
from ansible.errors import AnsibleFilterError

ROOT = Path(__file__).resolve().parents[4]
SPEC = importlib.util.spec_from_file_location("extension_maintenance", ROOT / "plugins/filter/extension_maintenance.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
RULES = yaml.safe_load((ROOT / "roles/extension_maintenance/vars/main.yml").read_text())
FIX = RULES["_maintenance_rules"]["postgis:6173"]["first_fixed"]


class ExtensionFixTests(unittest.TestCase):
    def test_crossing_each_boundary(self):
        for source, target in [("3.5.7", "3.5.8"), ("3.6.4", "3.6.5"), ("3.7.0", "3.7.1"),
                               ("3.6.4", "3.7.1"), ("3.5.7", "3.7.10")]:
            with self.subTest(source=source, target=target):
                self.assertEqual(module.extension_fix_action(source, target, FIX), "repair")

    def test_verify_existing_backport_or_same_version(self):
        for source in ("3.5.8", "3.5.10", "3.6.5", "3.7.1"):
            with self.subTest(source=source):
                self.assertEqual(module.extension_fix_action(source, "3.7.1", FIX), "verify")

    def test_review_unknown_or_unsafe_transition(self):
        for source, target in [("3.4.9", "3.7.1"), ("3.6.5", "3.7.0"), ("3.7.1", "3.6.5"),
                               ("3.7.0", "3.8.0"), ("3.7.0", "3.7.1rc1")]:
            with self.subTest(source=source, target=target), self.assertRaises(AnsibleFilterError):
                module.extension_fix_action(source, target, FIX)
