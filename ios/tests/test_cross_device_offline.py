"""Cross-device offline tests validating profile selection and strict status separation."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ios.geometry import CoordinateProvider, LayoutProvider, Size, VerificationStatus


class CrossDeviceOfflineTests(unittest.TestCase):
    def test_profile_selection_and_status_separation(self):
        provider = LayoutProvider()
        cases = [
            (Size(960, 720), "tablet-classic", VerificationStatus.SIMULATED),
            (Size(1031, 720), "tablet-wide", VerificationStatus.SIMULATED),
            (Size(1036, 720), "tablet-wide", VerificationStatus.SIMULATED),
            (Size(1040, 720), "tablet-wide", VerificationStatus.SIMULATED),
            (Size(1045, 720), "tablet-wide", VerificationStatus.SIMULATED),
            (Size(1096, 720), "tablet-mini", VerificationStatus.SIMULATED),
            (Size(1103, 720), "tablet-mini", VerificationStatus.SIMULATED),
            (Size(1280, 720), "phone-classic", VerificationStatus.SIMULATED),
            (Size(1281, 720), "phone-classic", VerificationStatus.SIMULATED),
            (Size(1558, 720), "phone-wide", VerificationStatus.VERIFIED_LIVE),
            (Size(1559, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1560, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1561, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1563, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1564, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1565, 720), "phone-wide", VerificationStatus.SIMULATED),
            (Size(1440, 720), "phone-wide", VerificationStatus.SIMULATED),  # unknown width
        ]
        for size, expected_profile, expected_status in cases:
            with self.subTest(size=f"{size.w}x{size.h}"):
                snap = provider.resolve(size, "battle")
                self.assertEqual(snap.profile_name, expected_profile)
                self.assertEqual(snap.status, expected_status)
                coords = CoordinateProvider.resolve_coords(snap)
                camera = {"神器_初始化_相机复制", "神器_初始化_相机粘贴"}
                self.assertEqual(len(coords.keys() - camera), 86)
                x, y = coords["神器_初始化_神器位置"]
                self.assertEqual(coords["神器_初始化_相机复制"], [x - 44, y - 102])
                self.assertEqual(coords["神器_初始化_相机粘贴"], [x + 43, y - 102])
                for key, (x, y) in coords.items():
                    self.assertTrue(0 <= x < size.w and 0 <= y < size.h, (key, x, y, size))


if __name__ == "__main__":
    unittest.main()
