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


class ShatterTargetValidationTests(TestCase):
    def test_only_shatter_marker_counts_as_shatter_pwned(self):
        self.assertTrue(shatter.is_pwned(VALID_SERIAL + " PWND:[SHAtter]"))
        self.assertFalse(shatter.is_pwned(VALID_SERIAL + " PWND:[limera1n]"))
        self.assertFalse(shatter.is_pwned(VALID_SERIAL + " PWND:[checkm8]"))
        self.assertTrue(
            shatter.has_foreign_pwned_marker(VALID_SERIAL + " PWND:[limera1n]")
        )
        self.assertFalse(
            shatter.has_foreign_pwned_marker(VALID_SERIAL + " PWND:[SHAtter]")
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
    @mock.patch.object(shatter.dfu, "acquire_dfu")
    def test_rejects_other_exploit_marker_before_any_exploit_transfer(
        self, acquire_dfu, release, _log
    ):
        device = FakeDfuDevice(VALID_SERIAL + " PWND:[limera1n]")
        acquire_dfu.return_value = device

        with self.assertRaises(CodimaError):
            shatter.exploit()

        acquire_dfu.assert_called_once_with(timeout=5.0)
        release.assert_called_once_with(device)

    @mock.patch.object(shatter, "_acquire")
    @mock.patch.object(shatter.dfu, "release")
    def test_stage_reacquisition_is_bound_to_original_ecid(self, release, acquire):
        device = FakeDfuDevice(VALID_SERIAL)
        acquire.return_value = device

        result = shatter._run_on_dfu(
            lambda current: current.serial_number, "ECID:00001234"
        )

        self.assertEqual(result, VALID_SERIAL)
        acquire.assert_called_once_with(serial_match="ECID:00001234")
        release.assert_called_once_with(device)

    @mock.patch.object(shatter, "log")
    @mock.patch.object(shatter.dfu, "release")
    @mock.patch.object(shatter.dfu, "acquire_dfu")
    def test_supported_shatter_pwned_device_is_not_exploited_again(
        self, acquire_dfu, release, _log
    ):
        device = FakeDfuDevice(VALID_SERIAL + " PWND:[SHAtter]")
        acquire_dfu.return_value = device

        self.assertFalse(shatter.exploit(timeout=12.0))

        acquire_dfu.assert_called_once_with(timeout=12.0)
        release.assert_called_once_with(device)
