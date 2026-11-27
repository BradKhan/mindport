"""Mindport repository bridge behavior, offline, no GitHub credits or network."""
import json
import tempfile
import unittest
from pathlib import Path
from tools.repo_bridge import (BridgeError, default_manifest, validate_manifest,
                               valid_path, scan_snapshot, scan_online, summarize)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "AGENTS.md").write_text("# agent contract\n")
        (self.root / "CONTEXT.md").write_text("# scoped context\n")
        self.m = default_manifest("BradKhan/mindport", ["AGENTS.md", "CONTEXT.md"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_passes_with_real_files(self):
        self.assertEqual(validate_manifest(self.m, self.root)["schema"], "mindport.repo-bridge.v0")

    def test_no_implicit_export_or_pub_without_review(self):
        for key, value in [
            ("sharing", {"mode": "automatic", "export_paths": ["private/docs.md"]}),
            ("sharing", {"mode": "references-only", "export_paths": ["AGENTS.md"]}),
            ("publication", {"mode": "auto-push", "target": "inbox/"})]:
            m = json.loads(json.dumps(self.m))
            m[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(BridgeError):
                validate_manifest(m)

    def test_traversal_duplicates_symlink_missing_denied(self):
        for path in ["../secrets.md", "/etc/passwd", "AGENTS.md/../other", "private/data.md", "./AGENTS.md", "A\\B"]:
            with self.assertRaises(BridgeError):
                valid_path(path)
        m = dict(self.m, entrypoints=["AGENTS.md", "AGENTS.md"])
        with self.assertRaises(BridgeError):
            validate_manifest(m, self.root)
        (self.root / "CONTEXT.md").unlink()
        (self.root / "CONTEXT.md").symlink_to(self.root / "AGENTS.md")
        with self.assertRaises(BridgeError):
            validate_manifest(self.m, self.root)

    def test_reject_nonexistent_and_repo_mismatch(self):
        m = dict(self.m, entrypoints=["AGENTS.md", "MISSING.md"])
        with self.assertRaises(BridgeError):
            validate_manifest(m, self.root)
        m = dict(self.m, repository="not-a-repo")
        with self.assertRaises(BridgeError):
            validate_manifest(m, self.root)


class DiscoveryTests(unittest.TestCase):
    def test_snapshot_is_explicitly_uninspected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "repos.json"
            p.write_text(json.dumps({"repositories":[
                {"full_name": "BradKhan/mindport", "visibility": "public"},
                {"full_name": "BradKhan/sovereign-spine", "visibility": "private"},
                {"full_name": "cyberagencyorg/ca-brand"},
            ]}))
            records = scan_snapshot(p)
            self.assertEqual(len(records), 3)
            self.assertEqual(records[1]["bridge_status"], "uninspected")
            self.assertEqual(records[1]["visibility"], "private")
            self.assertEqual(records[2]["visibility"], "unknown")
            self.assertIsNone(records[2]["fork"])

    def test_existing_repo_with_agents_is_compatible_without_manifest(self):
        repo = {"full_name": "BradKhan/humanscaled", "private": True}
        item = summarize(repo, ["AGENTS.md", "CONTEXT.md", "README.md"])
        self.assertEqual(item["bridge_status"], "route-detected")
        self.assertEqual(item["authority"], "source-repository")
        self.assertIsNone(item["manifest"])

    def test_recursive_nested_entrypoints_and_tree_sha(self):
        from tools.repo_bridge import GitHubReadOnly
        class FakeRemote(GitHubReadOnly):
            def __init__(self):
                self.calls = []
            def get(self, path):
                self.calls.append(path)
                return {"sha": "a" * 40, "truncated": False, "tree": [
                    {"path": "AGENTS.md", "type": "blob", "mode": "100644"},
                    {"path": "private.md", "type": "blob", "mode": "120000"},
                    {"path": "context/routes.json", "type": "blob", "mode": "100644"},
                    {"path": ".context-hub.json", "type": "blob", "mode": "100644", "sha": "b" * 40},
                ]}
        remote = FakeRemote()
        snapshot = remote.root("BradKhan/open-ASS", "main")
        self.assertIn("?recursive=1", remote.calls[0])
        self.assertIn("context/routes.json", snapshot["paths"])
        self.assertNotIn("private.md", snapshot["paths"])
        self.assertEqual(snapshot["manifest_sha"], "b" * 40)
        self.assertEqual(snapshot["tree_sha"], "a" * 40)
        class Truncated(FakeRemote):
            def get(self, path):
                result = super().get(path)
                result["truncated"] = True
                return result
        with self.assertRaises(BridgeError):
            Truncated().root("BradKhan/open-ASS", "main")

    def test_bearer_redirect_refused_before_follow(self):
        from tools.repo_bridge import NoRedirect
        with self.assertRaisesRegex(BridgeError, "redirect refused"):
            NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.invalid/")

    def test_manifest_is_pinned_verified_and_free_form_note_is_not_exported(self):
        import base64
        import hashlib
        from tools.repo_bridge import GitHubReadOnly
        raw = json.dumps(default_manifest("example/demo", ["AGENTS.md"])).encode()
        sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        class FakeRemote(GitHubReadOnly):
            def __init__(self):
                self.calls = []
            def get(self, path):
                self.calls.append(path)
                return {"encoding": "base64", "sha": sha,
                        "content": base64.b64encode(raw).decode()}
        remote = FakeRemote()
        result = remote.manifest("example/demo", sha)
        self.assertEqual(remote.calls, ["/repos/example/demo/git/blobs/" + sha])
        self.assertNotIn("note", result)
        with self.assertRaises(BridgeError):
            remote.manifest("example/demo", "f" * 40)

    def test_manifest_rejects_unrecognized_fields_and_nested_private_paths(self):
        m = default_manifest("example/demo", ["AGENTS.md"])
        m["credential"] = "not permitted"
        with self.assertRaises(BridgeError):
            validate_manifest(m)
        with self.assertRaises(BridgeError):
            valid_path("docs/.env.local")
        from tools.repo_bridge import valid_repo
        with self.assertRaises(BridgeError):
            valid_repo("../demo")

    def test_online_discovery_deduplicates_and_preserves_error(self):
        class Fake:
            def pages(self, path):
                if path.startswith("/user/"):
                    return [{"full_name": "BradKhan/mindport", "default_branch": "main", "private": False}]
                return [{"full_name": "BradKhan/mindport", "default_branch": "main", "private": False},
                        {"full_name": "cyberagencyorg/ca-os", "default_branch": "main", "private": True}]
            def root(self, name, branch):
                if name.startswith("cyberagencyorg"):
                    raise BridgeError("GitHub REST returned HTTP 403 for root")
                return {"paths": ["AGENTS.md", ".context-hub.json"], "tree_sha": "a" * 40,
                        "manifest_sha": "b" * 40}
            def manifest(self, name, blob_sha):
                assert blob_sha == "b" * 40
                return default_manifest(name, ["AGENTS.md"])
        records = scan_online(Fake(), ["cyberagencyorg"])
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["bridge_status"], "manifest-linked")
        self.assertEqual(records[1]["bridge_status"], "inspection-failed")
        self.assertIn("403", records[1]["inspection_error"])


if __name__ == "__main__":
    unittest.main()
