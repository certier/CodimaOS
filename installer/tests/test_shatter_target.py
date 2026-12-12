from unittest import TestCase, mock

from codima_install import shatter
from codima_install.util import CodimaError

VALID_SERIAL = (
    "CPID:8930 CPRV:20 CPFM:03 SCEP:02 BDID:10 ECID:00001234 "
    "SRTG:[iBoot-574.4]"
)


class FakeDfuDevice:
    def __init__(self, serial: str):
        self.serial_number = serial
        self.configuration_selected = False

    def set_configuration(self):
        self.configuration_selected = True


class ShatterTargetValidationTests(TestCase):
    def test_only_shatter_marker_counts_as_shatter_pwned(self):
        self.assertTrue(shatter.is_pwned(VALID_SERIAL + " PWND:[SHAtter]"))
        self.assertFalse(shatter.is_pwned(VALID_SERIAL + " PWND:[limera1n]"))
        self.assertFalse(shatter.is_pwned(VALID_SERIAL + " PWND:[checkm8]"))
        self.assertFalse(shatter.is_pwned(VALID_SERIAL + " NOTPWND:[SHAtter]"))
        self.assertTrue(
            shatter.has_foreign_pwned_marker(VALID_SERIAL + " PWND:[limera1n]")
        )
        self.assertFalse(
            shatter.has_foreign_pwned_marker(VALID_SERIAL + " PWND:[SHAtter]")
        )
        self.assertFalse(
            shatter.has_foreign_pwned_marker(VALID_SERIAL + " NOTPWND:[limera1n]")
        )

    def test_rejects_other_chip_even_when_pwned(self):
        with self.assertRaises(CodimaError):
            shatter.check_device("CPID:8940 SRTG:[iBoot-838.3] PWND:[checkm8]")

    def test_rejects_cpid_prefix_collision(self):
        with self.assertRaises(CodimaError):
            shatter.check_device(
                "CPID:89300 CPRV:20 BDID:10 SRTG:[iBoot-574.4]"
            )

    def test_rejects_different_a4_board_even_when_pwned(self):
        with self.assertRaises(CodimaError):
            shatter.check_device(
                "CPID:8930 CPRV:20 BDID:00 ECID:00001234 "
                "SRTG:[iBoot-574.4] PWND:[SHAtter]"
            )

    def test_rejects_wrong_secure_rom_revision_even_when_pwned(self):
        with self.assertRaises(CodimaError):
            shatter.check_device(
                "CPID:8930 BDID:10 SRTG:[iBoot-574.5] PWND:[SHAtter]"
            )

    def test_ecid_match_is_stable_and_case_insensitive(self):
        self.assertEqual(
            shatter._ecid_match(VALID_SERIAL),
            "ECID:00001234",
        )
        self.assertEqual(
            shatter._ecid_match("CPID:8930 ecid:ABCDEF SRTG:[iBoot-574.4]"),
            "ecid:ABCDEF",
        )

    def test_missing_ecid_prevents_unbound_reenumeration(self):
        with self.assertRaises(CodimaError):
            shatter._ecid_match("CPID:8930 SRTG:[iBoot-574.4]")

    @mock.patch.object(shatter, "log")
    @mock.patch.object(shatter.dfu, "release")
    @mock.patch.object(shatter, "acquire_target")
    def test_rejects_other_exploit_marker_before_any_exploit_transfer(
        self, acquire_target, release, _log
    ):
        device = FakeDfuDevice(VALID_SERIAL + " PWND:[limera1n]")
        acquire_target.return_value = (device, device.serial_number)

        with self.assertRaises(CodimaError):
            shatter.exploit()

        acquire_target.assert_called_once_with(timeout=5.0)
        release.assert_called_once_with(device)

    @mock.patch.object(shatter.dfu, "release")
    @mock.patch.object(shatter.dfu, "serial_of")
    @mock.patch.object(shatter.usb.core, "find")
    def test_acquire_target_skips_other_apple_board_and_selects_atv2(
        self, find, serial_of, release
    ):
        other = FakeDfuDevice(
            "CPID:8930 BDID:00 ECID:OTHER SRTG:[iBoot-574.4]"
        )
        target = FakeDfuDevice(VALID_SERIAL)
        find.return_value = iter((other, target))
        serial_of.side_effect = (other.serial_number, target.serial_number)

        acquired, serial = shatter.acquire_target(timeout=0.01)

        self.assertIs(acquired, target)
        self.assertEqual(serial, VALID_SERIAL)
        self.assertFalse(other.configuration_selected)
        self.assertTrue(target.configuration_selected)
        find.assert_called_once_with(
            find_all=True,
            idVendor=shatter.dfu.APPLE_VID,
            idProduct=shatter.dfu.DFU_PID,
        )
        release.assert_called_once_with(other)

    @mock.patch.object(shatter.dfu, "release")
    @mock.patch.object(shatter.dfu, "serial_of")
    @mock.patch.object(shatter.usb.core, "find")
    def test_acquire_scans_all_dfu_devices_for_the_original_ecid(
        self, find, serial_of, release
    ):
        other = FakeDfuDevice("other")
        target = FakeDfuDevice("target")
        find.return_value = iter((other, target))
        serial_of.side_effect = (
            "CPID:8930 BDID:10 ECID:OTHER SRTG:[iBoot-574.4]",
            VALID_SERIAL,
        )

        acquired = shatter._acquire("ECID:00001234", timeout=0.01)

        self.assertIs(acquired, target)
        find.assert_called_once_with(
            find_all=True,
            idVendor=shatter.dfu.APPLE_VID,
            idProduct=shatter.dfu.DFU_PID,
        )
        release.assert_called_once_with(other)

    @mock.patch.object(shatter, "log")
    @mock.patch.object(shatter.dfu, "release")
    @mock.patch.object(shatter, "acquire_target")
    def test_supported_shatter_pwned_device_is_not_exploited_again(
        self, acquire_target, release, _log
    ):
        device = FakeDfuDevice(VALID_SERIAL + " PWND:[SHAtter]")
        acquire_target.return_value = (device, device.serial_number)

        self.assertFalse(shatter.exploit(timeout=12.0))

        acquire_target.assert_called_once_with(timeout=12.0)
        release.assert_called_once_with(device)
