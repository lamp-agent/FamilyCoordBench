"""Exercise file verification and the opt-in transfer with tiny in-memory replies."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from familycoordbench.experiments import checkpoints, runtime
from fcb.relay.protocol import MODELS
from tools import weights


DATA = b"tiny test fixture"


class Reply(BytesIO):
    def __init__(self, data=DATA, status=200, **headers):
        super().__init__(data)
        self.status = status
        self.getheader = headers.get


class WeightTests(unittest.TestCase):
    def setUp(self):
        storage = TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name).resolve()
        transport = patch.object(weights, "HTTPSConnection", side_effect=AssertionError("unexpected GET"))
        self.connect = transport.start()
        self.addCleanup(transport.stop)
        delay = patch.object(weights.time, "sleep")
        delay.start()
        self.addCleanup(delay.stop)

    def fixture(self):
        self.pin = dict(weights.catalog()["qwen05"], bytes=len(DATA), sha256=sha256(DATA).hexdigest())
        source = patch.object(weights, "catalog", return_value={"qwen05": self.pin})
        source.start()
        self.addCleanup(source.stop)
        self.path = self.root / self.pin["file"]

    def replies(self, *items):
        connections = [Mock(getresponse=Mock(return_value=item)) for item in items]
        self.connect.side_effect = connections
        return connections

    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = weights.main(args)
        self.assertNotIn(str(self.root), out.getvalue() + err.getvalue())
        return status, out.getvalue(), err.getvalue()

    def test_default_lists_only_pinned_runtime_models_offline(self):
        status, listing, errors = self.cli()
        self.assertEqual((status, errors), (0, ""))
        rows = json.loads(listing)
        self.assertEqual(tuple(p["alias"] for p in rows), checkpoints.GGUF)
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum(p["bytes"] for p in rows), 12917857344)
        for row in rows:
            alias = row["alias"]
            for key, value in runtime._gguf_spec(alias, None).items():
                self.assertEqual(row[key], value)
            if alias in MODELS:
                self.assertEqual(row["file"], MODELS[alias]["file"])
            if alias == "qwen05":
                self.assertEqual(row["filename"], "qwen2.5-0.5b-instruct-q4_k_m.gguf")
                self.assertEqual(row["file"], "model.gguf")
            else:
                self.assertEqual(row["filename"], Path(row["file"]).name)
        self.connect.assert_not_called()

    def test_explicit_alias_required_and_missing_files_do_not_create_directories(self):
        for args in (("verify",), ("download",), ("download", "--model", "ollama"),
                     ("download", "--model", "qwen05", "--model", "unlisted")):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli(*args)
        code, _, err = self.cli("verify", "--weights", str(self.root / "absent"),
                                "--model", "qwen05", "--model", "smol17")
        self.assertEqual(code, 1)
        self.assertIn("qwen05", err)
        self.assertIn("smol17", err)
        self.assertFalse(list(self.root.iterdir()))
        self.connect.assert_not_called()

    def test_existing_file_is_verified_or_left_unchanged(self):
        self.fixture()
        self.path.write_bytes(DATA)
        for download in (False, True):
            self.assertEqual(weights.ensure(self.root, "qwen05", download=download), "verified")
        for data in (b"", b"!" * len(DATA)):
            self.path.write_bytes(data)
            with self.assertRaises(weights.WeightError):
                weights.ensure(self.root, "qwen05", download=True)
            self.assertEqual(self.path.read_bytes(), data)
        self.connect.assert_not_called()

    def test_pinned_get_redirect_and_retry_from_empty_file(self):
        self.fixture()
        first, second, third = self.replies(
            Reply(DATA[:3]), Reply(status=302, Location="https://cas-bridge.xethub.hf.co/file?sig=test"),
            Reply(**{"Content-Length": str(len(DATA))}))
        code, out, err = self.cli("download", "--weights", str(self.root),
                                  "--model", "qwen05", "--model", "qwen05")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("sig=", out)
        self.assertEqual(self.connect.call_args_list, [
            call("huggingface.co", timeout=60), call("huggingface.co", timeout=60),
            call("cas-bridge.xethub.hf.co", timeout=60)])
        target = ("/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/"
                  "qwen2.5-0.5b-instruct-q4_k_m.gguf")
        for conn in (first, second):
            conn.request.assert_called_once_with("GET", target)
        third.request.assert_called_once_with("GET", "/file?sig=test")
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), DATA)

    def test_bad_status_redirect_size_and_digest_leave_no_file(self):
        self.fixture()
        for reply in (Reply(status=404), Reply(status=302, Location="http://cdn-lfs.hf.co/file"),
                      Reply(status=302, Location="https://cdn-lfs.hf.co.example.org/file"),
                      Reply(status=302, Location="https://huggingface.co/other/resolve/main/test.gguf"),
                      Reply(**{"Content-Length": "0"}), Reply(DATA + b"!"), Reply(b"!" * len(DATA))):
            with self.subTest(reply=reply):
                self.replies(reply)
                with self.assertRaises(weights.WeightError):
                    weights.ensure(self.root, "qwen05", download=True)
                self.assertFalse(list(self.root.iterdir()))

    def test_retries_are_bounded_and_publication_cannot_replace_a_file(self):
        self.fixture()
        self.replies(Reply(status=503), Reply(b""))
        with self.assertRaises(weights.Interrupted):
            weights.ensure(self.root, "qwen05", download=True)
        self.assertFalse(list(self.root.iterdir()))
        conn, = self.replies(Reply())
        conn.request.side_effect = lambda *_: self.path.write_bytes(b"concurrent file")
        with self.assertRaises(FileExistsError):
            weights.ensure(self.root, "qwen05", download=True)
        self.assertEqual(self.path.read_bytes(), b"concurrent file")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_cancelled_transfer_removes_temporary_file(self):
        self.fixture()
        reply = Reply()
        reply.read = Mock(side_effect=[DATA[:5], KeyboardInterrupt()])
        self.replies(reply)
        status, out, err = self.cli("download", "--model", "qwen05", "--weights", str(self.root))
        self.assertEqual((status, out, err), (130, "", "qwen05: cancelled\n"))
        self.assertFalse(list(self.root.iterdir()))

    def test_untrusted_paths_fail_before_transfer(self):
        self.fixture()
        for bad in ("../other.gguf", "/other.gguf", "C:/other.gguf", r"..\other.gguf", "other.txt"):
            with self.subTest(bad=bad), patch.dict(self.pin, file=bad), self.assertRaises(weights.WeightError):
                weights.ensure(self.root, "qwen05", download=True)
        with self.assertRaises(weights.WeightError):
            weights.ensure(self.root / "..", "qwen05", download=True)
        self.path.mkdir()
        with self.assertRaises(weights.WeightError):
            weights.ensure(self.root, "qwen05", download=True)
        self.connect.assert_not_called()

    def test_symlinked_file_or_directory_is_refused(self):
        self.fixture()
        other = self.root / "other"
        other.mkdir()
        try:
            self.path.symlink_to(other / "missing")
            (self.root / "link").symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable on this host")
        for directory in (self.root, self.root / "link"):
            with self.assertRaises(weights.WeightError):
                weights.ensure(directory, "qwen05", download=True)
        self.assertFalse(list(other.iterdir()))
        self.connect.assert_not_called()
