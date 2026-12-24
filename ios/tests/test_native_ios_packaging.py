"""Portable Windows packer reproduction. No native binary or attached phone."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from ios.tools.package_mxu import package

class NativePackagingTests(unittest.TestCase):
    def test_checksums_and_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=root/"clean-mxu"
            d.mkdir()
            original={"name":"原版","type":"Adb","adb":{"test":"unchanged"}}
            initial={"controller":[original],"agent":{},"task":[],"import":[],"icon":"app.png"}
            (d/"interface.json").write_text(json.dumps(initial),encoding="utf8")
            lib=d/"python/Lib/site-packages"
            paths=[d/"maafw/MaaIOSControlUnit.dll",lib/"maa/bin/MaaIOSControlUnit.dll"]
            for path in paths:
                path.parent.mkdir(parents=True)
                path.write_bytes(b"MZ-official-fixture")
            meta=lib/"maafw-5.16.1.dist-info/METADATA"
            meta.parent.mkdir()
            meta.write_text("Version: 5.16.1\n",encoding="utf8")
            src=root/"MaaIOSControlUnit.dll"
            src.write_bytes(b"MZ-normalized-video-fixture")
            valid=hashlib.sha256(src.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                package(d,native_ios_dll=src,native_ios_sha256="0"*64)
            self.assertEqual(json.loads((d/"interface.json").read_text(encoding="utf8")),initial)
            self.assertTrue(all(p.read_bytes()==b"MZ-official-fixture" for p in paths))
            package(d,native_ios_dll=src,native_ios_sha256=valid)
            self.assertTrue(all(p.read_bytes()==src.read_bytes() for p in paths))
            after=json.loads((d/"interface.json").read_text(encoding="utf8"))["controller"]
            self.assertEqual(after[0],original)
            self.assertTrue(after[1]["ios"]["config"]["normalize_scaled_video"])
            self.assertTrue(json.loads((d/"ios/config.json").read_text(encoding="utf8"))["controller"]["normalize_scaled_video"])
            self.assertEqual(json.loads((d/"ios/native-runtime.json").read_text(encoding="utf8"))["sha256"],valid)


if __name__=="__main__":
    unittest.main()
