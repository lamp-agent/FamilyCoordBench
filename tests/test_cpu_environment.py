"""Check the optional CPU recipe and machine-independent runtime fields offline."""

import json
import os
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tools import cpu_image as image
from tools import cpu_record as stack

ROOT = Path(__file__).resolve().parents[1]


class BuildInputs(TestCase):
    def test_locked_publishers(self):
        from urllib.parse import urlsplit

        spec = image.plan()
        self.assertTrue(spec["base"].startswith("python:3.12-alpine@sha256:"))
        self.assertEqual(len(spec["files"]), 9)
        self.assertEqual(sum(v["size"] for v in spec["files"].values()), 33_272_106)
        for name, f in spec["files"].items():
            self.assertEqual(name, Path(name).name)
            self.assertTrue(f["url"].endswith("/" + name))
            address = urlsplit(f["url"])
            self.assertEqual(address.scheme, "https")
            self.assertIn(
                address.netloc,
                {"files.pythonhosted.org", "github.com", "dl-cdn.alpinelinux.org"},
            )
            self.assertRegex(f["sha256"], r"^[a-f0-9]{64}$")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "new build"
        self.files = {"one.apk": b"pkg", "two.whl": b"wheel"}
        for name, data in self.files.items():
            (self.base / name).write_bytes(data)
        self.small = {
            n: (len(b), sha256(b).hexdigest(), "https://example.invalid/")
            for n, b in self.files.items()
        }

    def test_offline_rebuild_and_new_files(self):
        with (
            patch.object(image, "LOCK", self.small),
            patch.object(image, "urlopen") as network,
        ):
            image.prepare(self.out, local=self.base)
            image.verify(self.out)
            with self.assertRaises(FileExistsError):
                image.prepare(self.out, local=self.base)
            extra = self.out / "wheels/extra.whl"
            extra.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                image.verify(self.out)
            extra.unlink()
            (self.out / "Dockerfile").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Dockerfile"):
                image.verify(self.out)
            network.assert_not_called()

    def test_truncated_extended_or_changed_inputs_leave_no_output(self):
        with patch.object(image, "LOCK", self.small):
            for changed in (b"whee", b"wheel!", b"OTHER"):
                (self.base / "two.whl").write_bytes(changed)
                with self.assertRaisesRegex(ValueError, "two.whl"):
                    image.prepare(self.out, local=self.base)
                self.assertFalse(self.out.exists())
            with self.assertRaises(ValueError):
                image.prepare(self.out)
            with self.assertRaises(ValueError):
                image.prepare(self.out, local=self.base, download=True)

    def test_download_is_explicit_and_still_verified(self):
        with (
            patch.object(image, "LOCK", self.small),
            patch.object(image, "urlopen") as network,
        ):
            network.side_effect = [BytesIO(b"pkg"), BytesIO(b"wrong")]
            with self.assertRaises(ValueError):
                image.prepare(self.out, download=True)
            self.assertFalse(self.out.exists())
            network.side_effect = [BytesIO(b"pkg"), BytesIO(b"wheel")]
            image.prepare(self.out, download=True)
            image.verify(self.out)
            self.assertEqual(network.call_count, 4)
            (self.out / "packages/one.apk").write_bytes(b"123")
            with self.assertRaisesRegex(ValueError, "one.apk"):
                image.verify(self.out)


class CpuRecord(TestCase):
    def test_allowlisted_values_and_no_private_fields(self):
        with TemporaryDirectory() as tmp:
            lib = Path(tmp) / "lib"
            lib.mkdir()
            for name in stack.LIBRARIES:
                (lib / f"lib{name}.so").write_bytes(name.encode())
            cpp = SimpleNamespace(
                __version__="3",
                __file__=str(Path(tmp) / "__init__.py"),
                llama_print_system_info=lambda: (
                    b"Other = 123 | AVX2 = 1 | CPU = 1 | FMA = 0"
                ),
            )
            modules = {"llama_cpp": cpp, "numpy": SimpleNamespace(__version__="3")}
            with (
                patch.dict("sys.modules", modules),
                patch.object(stack, "version", return_value="3"),
                patch.object(stack.platform, "system", return_value="Linux"),
                patch.dict(
                    os.environ,
                    {"OMP_NUM_THREADS": "6", "OPENBLAS_NUM_THREADS": "unrelated text"},
                ),
            ):
                record = stack.record()
            self.assertEqual(record["features"], ["AVX2"])
            self.assertEqual(
                record["thread_limits"],
                {"OMP_NUM_THREADS": 6, "OPENBLAS_NUM_THREADS": "other"},
            )
            self.assertEqual(
                record["native_sha256"]["llama"], sha256(b"llama").hexdigest()
            )
            self.assertNotIn(tmp, json.dumps(record))
            self.assertNotIn("unrelated text", json.dumps(record))
            with self.assertRaises(ValueError):
                stack._native(lib, "Other")

    def test_published_stack_fingerprints(self):
        folder = ROOT / "results/cpu-comparison"
        records = []
        for system in ("Windows", "Linux"):
            doc = json.loads((folder / (system.lower() + ".json")).read_bytes())
            self.assertEqual(doc["platform"], system)
            self.assertEqual(doc["protocol"], "fcb-cpu-stack/1")
            self.assertEqual(
                set(doc),
                {
                    "platform",
                    "protocol",
                    "python",
                    "features",
                    "packages",
                    "thread_limits",
                    "native_sha256",
                    "machine",
                },
            )
            self.assertEqual(
                sorted(doc["features"]),
                sorted(set(doc["features"]) & set(stack.FEATURES)),
            )
            self.assertEqual(set(doc["native_sha256"]), set(stack.LIBRARIES))
            self.assertEqual(set(doc["packages"]), set(stack.DEPENDENCIES))
            self.assertEqual(doc["packages"]["llama-cpp-python"], "0.3.19")
            for h in doc["native_sha256"].values():
                self.assertRegex(h, "^[a-f0-9]{64}$")
            records.append(doc)
        self.assertEqual(records[0]["packages"], records[1]["packages"])
        self.assertNotEqual(records[0]["native_sha256"], records[1]["native_sha256"])
