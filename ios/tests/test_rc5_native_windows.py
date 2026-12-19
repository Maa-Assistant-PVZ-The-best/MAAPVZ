"""Locked Windows iOS packaging tests; no network, devices or real DLL use."""
import hashlib
import json
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest.mock import patch

from ios.native import build_windows_x64 as native

ROOT=Path(__file__).resolve().parents[2]


def fake_pe(machine):
    out=bytearray(128)
    out[0:2]=b"MZ"
    struct.pack_into("<I",out,0x3c,64)
    out[64:68]=b"PE\0\0"
    struct.pack_into("<H",out,68,machine)
    return bytes(out)


class NativeLockTests(unittest.TestCase):
    def test_dependency_and_patch_provenance_locks(self):
        lock=native.LOCK
        self.assertEqual(lock["maafw"]["tag"], "v5.16.1")
        self.assertEqual(len(lock["maafw"]["gitlinks"]),6)
        self.assertEqual(set(lock["maafw"]["build_gitlinks"]),{"3rdparty/XDeviceBridge","source/MaaUtils"})
        self.assertTrue(all(re.fullmatch(r"[a-f\d]{40}",oid) for oid in lock["maafw"]["gitlinks"].values()))
        self.assertEqual(lock["nlohmann_json"],"3.12.0")
        self.assertEqual(lock["consumer"],{"maafw":"5.16.1","mxu":"2.13.0-beta.3","xdb_server":"1.7.0"})
        body=(native.HERE/lock["patch"]["file"]).read_bytes().replace(b"\r\n",b"\n")
        self.assertEqual(hashlib.sha256(body).hexdigest(),lock["patch"]["lf_sha256"])
        self.assertIsNone(re.search(rb"(?i)0000[0-9a-f]{4}-[0-9a-f]{16}",body))
        self.assertTrue(all(re.fullmatch(r"[a-f\d]{64}",row["sha256"]) for row in lock["assets"].values()))

    def test_archive_rejects_traversal_and_common_windows_separators(self):
        for unsafe in ("a/../../private","/temp/out","C:/temp/out","a\\outside"):
            with self.subTest(unsafe=unsafe), self.assertRaises(RuntimeError):
                native.safe_member(unsafe)
        native.safe_member("./vcpkg/installed/maa-x64-windows/include")

    def test_wrong_architecture_or_missing_copy_rejects_before_library_load(self):
        for alt in (None,0x14c,0x8664):
            with self.subTest(architecture=alt), tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                a,b=[root/rel for rel in (native.HOST_DLL,native.PYTHON_DLL)]
                for f in (a,b): f.parent.mkdir(parents=True)
                body=fake_pe(0x8664)
                a.write_bytes(body)
                if alt is not None: b.write_bytes(fake_pe(alt)+b"different")
                meta=root/"python/Lib/site-packages/maafw-5.16.1.dist-info/METADATA"
                meta.parent.mkdir(parents=True);meta.write_text("Version: v5.16.1\n")
                locks=native.LOCK
                q=root/"proof.json"
                q.write_text(json.dumps({"framework":"v5.16.1","source_commit":locks["maafw"]["commit"],
                    "gitlinks":locks["maafw"]["gitlinks"],"patch_sha256":locks["patch"]["lf_sha256"],
                    "dll_sha256":hashlib.sha256(body).hexdigest()}))
                with patch.object(native.sys,"platform","win32"),patch.object(native,"run") as loader:
                    with self.assertRaisesRegex(RuntimeError,"exactly|Different or unpatched"):
                        native.verify_package(root,q,"v5.16.1")
                    loader.assert_not_called()

    def test_ci_native_build_is_ios_only_and_fails_closed(self):
        flow=(ROOT/".github/workflows/install-mxu.yml").read_text(encoding="utf8")
        build=flow.split("- name: Build pinned MaaFramework iOS native patch\n",1)[1].split("- name:",1)[0]
        pack=flow.split("- name: Attach iOS resources to Windows MXU\n",1)[1].split("- name:",1)[0]
        self.assertIn("if: matrix.ios",build)
        self.assertIn("if: matrix.ios",pack)
        self.assertIn("--profile ci",build)
        self.assertIn("--native-ios-dll $dll",pack)
        self.assertIn("build_windows_x64.py verify-package",pack)
        self.assertNotIn("continue-on-error:",build+pack)
        self.assertIn("throw ",build)
        self.assertIn("throw ",pack)
        self.assertIn("Move-Item -LiteralPath $staged -Destination 'install-mxu'",pack)
        self.assertIn("MAA_FRAMEWORK_VERSION: v5.16.1",flow)
        self.assertNotIn("build_windows_x64", (ROOT/".github/workflows/install.yml").read_text(encoding="utf8"))
