"""Portable contract tests; no host provisioning or external dependencies.

Placeholder notation used in this file: the double-braced service_id token
represents the operator-selected service slug (at most 31 lowercase ASCII slug
characters). In the invalid-document fixture it is deliberately left unresolved
to prove that product validation rejects unfinished template substitution.
"""
import copy
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("kit_validate", Path(__file__).parents[1] / "validate.py")
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)


class KitTests(unittest.TestCase):
    def setUp(self):
        self.registry, self.blocks = v.load_master(v.KIT)
        self.data = {
            "values": {
                "project_name": "Example", "service_id": "example",
                "deliverable": "Worker", "first_operation": "Process one item",
                "process_layout": "One asyncio process",
                "selinux_mode": "disabled",
                "target_releases": ["RHEL 10", "CentOS Stream 10", "Fedora Server 44"],
                "master_fingerprint": v.kit_fingerprint(v.KIT),
            },
            "features": dict.fromkeys(self.registry["features"], False),
        }

    def render(self, root, data):
        values, guards = v.select(self.registry, data, "fixture")
        names = list(self.registry["core_documents"])
        names += [spec["path"] for spec in self.registry["documents"].values()
                  if spec["guard"] in guards]
        for name in names:
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("Fixture document\n", encoding="utf-8")
        (root / "docs/DECISIONS.md").write_text(values["master_fingerprint"], encoding="utf-8")
        (root / self.registry["profile_output"]).write_text(
            v.profile_text(self.blocks, values, guards), encoding="utf-8")
        return values, guards

    def test_selected_profiles(self):
        variants = [self.data]
        browser = copy.deepcopy(self.data)
        browser["features"].update(postgres=True, frontend=True, http_listener=True)
        browser["values"].update(asset_mode="public", auth_mode="session")
        browser["values"]["selinux_mode"] = "active"
        variants.append(browser)
        host_tests = copy.deepcopy(self.data)
        host_tests["features"]["host_tests"] = True
        variants.append(host_tests)
        for mode in ("command_event", "bounded_rpc"):
            broker = copy.deepcopy(self.data)
            broker["features"]["rabbitmq"] = True
            broker["values"]["broker_modes"] = {"example": mode}
            variants.append(broker)
        for data in variants:
            with self.subTest(features=data["features"]), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                values, guards = self.render(root, data)
                v.check_product(root, self.registry, self.blocks, values, guards)
                self.assertEqual((root / "docs/HOST-TESTS.md").exists(), data["features"]["host_tests"])
                self.assertEqual((root / "docs/DATABASE.md").exists(), data["features"]["postgres"])
                self.assertEqual((root / "docs/FRONTEND.md").exists(), data["features"]["frontend"])
                self.assertEqual((root / "docs/RABBITMQ.md").exists(), data["features"]["rabbitmq"])

    def test_invalid_selections(self):
        missing = copy.deepcopy(self.data)
        del missing["values"]["service_id"]
        dependency = copy.deepcopy(self.data)
        dependency["features"]["websocket"] = True
        host = copy.deepcopy(self.data)
        host["values"]["target_releases"] = ["Ubuntu 24.04"]
        identity = copy.deepcopy(self.data)
        identity["values"]["service_id"] = "x" * 32
        provenance = copy.deepcopy(self.data)
        provenance["values"]["master_fingerprint"] = "sha256:" + "0" * 64
        missing_selinux = copy.deepcopy(self.data)
        del missing_selinux["values"]["selinux_mode"]
        invalid_selinux = copy.deepcopy(self.data)
        invalid_selinux["values"]["selinux_mode"] = "automatic"
        for data in (missing, dependency, host, identity, provenance, missing_selinux, invalid_selinux):
            with self.subTest(data=data), self.assertRaises(ValueError):
                v.select(self.registry, data, "fixture")

    def test_invalid_product_documents(self):
        for kind in ("inactive_row", "placeholder", "inactive_document", "missing_stack", "provenance"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                values, guards = self.render(root, self.data)
                if kind == "inactive_row":
                    with (root / "docs/PROFILE.md").open("a", encoding="utf-8") as stream:
                        stream.write("\n| PostgreSQL | unexpected |\n")
                elif kind == "placeholder":
                    (root / "README.md").write_text("{{service_id}}", encoding="utf-8")
                elif kind == "inactive_document":
                    (root / "docs/DATABASE.md").write_text("Unexpected", encoding="utf-8")
                elif kind == "missing_stack":
                    (root / "docs/STACK.md").unlink()
                else:
                    (root / "docs/DECISIONS.md").write_text("Missing provenance", encoding="utf-8")
                with self.assertRaises(ValueError):
                    v.check_product(root, self.registry, self.blocks, values, guards)

    def test_required_development_deliverables(self):
        """Reject missing or empty development records for every product profile.

        Exercise the required-document gate with an otherwise valid minimal
        product. Content quality and IDE readability require separate review.
        """
        for name in ("docs/DEVLOG.md", "docs/DECISIONS.md", "docs/DEVELOPMENT.md"):
            self.assertIn(name, self.registry["core_documents"])
            for state in ("missing", "empty"):
                with self.subTest(document=name, state=state), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    values, guards = self.render(root, self.data)
                    if state == "missing":
                        (root / name).unlink()
                    else:
                        (root / name).write_text(" \n", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "missing or empty"):
                        v.check_product(root, self.registry, self.blocks, values, guards)

    def test_fingerprint_copy_and_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "README.md"
            file.write_bytes(b"one\ntwo\n")
            original = v.kit_fingerprint(root)
            file.write_bytes(b"one\r\ntwo\r\n")
            (root / "__pycache__").mkdir()
            (root / "__pycache__/ignored.pyc").write_bytes(b"cache")
            self.assertEqual(original, v.kit_fingerprint(root))
            file.write_bytes(b"changed\n")
            self.assertNotEqual(original, v.kit_fingerprint(root))
            file.write_bytes(b"one\ntwo\n")
            file.rename(root / "RENAMED.md")
            self.assertNotEqual(original, v.kit_fingerprint(root))


if __name__ == "__main__":
    unittest.main()
