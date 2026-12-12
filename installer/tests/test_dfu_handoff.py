import tempfile
import unittest
from pathlib import Path
from unittest import mock

import usb.core

from codima_install import dfu
from codima_install.util import CodimaError


class FakeDfuDevice:
    def __init__(self, fail_request=None, fail_empty_dnload=False, reset_result=0):
        self.calls = []
        self.fail_request = fail_request
        self.fail_empty_dnload = fail_empty_dnload
        self.reset_result = reset_result

    def ctrl_transfer(
        self, request_type, request, value, index, data, timeout_ms
    ):
        self.calls.append((request_type, request, value, index, data, timeout_ms))
        if request == self.fail_request:
            raise usb.core.USBError("device disconnected")
        if request == 1 and data == b"" and self.fail_empty_dnload:
            raise usb.core.USBError("finalize stalled")
        if request == 4:
            return self.reset_result
        return len(data) if isinstance(data, (bytes, bytearray)) else 0


class DfuHandoffTests(unittest.TestCase):
    def make_image(self, directory):
        image = Path(directory) / "openiboot.bin"
        image.write_bytes(b"test-openiboot")
        return image

    def test_counter_reset_requires_a_zero_length_success_response(self):
        device = FakeDfuDevice()
        dfu.reset_counters(device)
        self.assertEqual(
            device.calls,
            [(0x21, 4, 0, 0, 0, 1000)],
        )

    def test_counter_reset_stall_stops_before_shatter_continues(self):
        device = FakeDfuDevice(fail_request=4)
        with self.assertRaisesRegex(CodimaError, "counter reset"):
            dfu.reset_counters(device)
        self.assertEqual(
            device.calls,
            [(0x21, 4, 0, 0, 0, 1000)],
        )

    def test_counter_reset_rejects_nonzero_transfer_length(self):
        device = FakeDfuDevice(reset_result=1)
        with self.assertRaisesRegex(CodimaError, "unexpected length 1"):
            dfu.reset_counters(device)

    def test_abort_failure_is_non_fatal_after_a4_boot_request(self):
        device = FakeDfuDevice(fail_request=4)
        with tempfile.TemporaryDirectory() as directory, mock.patch(
            "codima_install.dfu.log"
        ) as log:
            dfu.upload_bootloader(device, self.make_image(directory))

        self.assertEqual(
            [call[1] for call in device.calls],
            [1, 1, 8, 4],
        )
        self.assertTrue(
            any(
                "boot handoff" in str(call.args[0])
                for call in log.call_args_list
            )
        )

    def test_a4_boot_request_failure_is_fatal_and_does_not_abort(self):
        expected_error = self.assertRaises(usb.core.USBError)
        with tempfile.TemporaryDirectory() as directory, expected_error:
            device = FakeDfuDevice(fail_request=8)
            dfu.upload_bootloader(device, self.make_image(directory))

        self.assertEqual([call[1] for call in device.calls], [1, 1, 8])

    def test_final_dnload_failure_stops_before_a4_boot_request(self):
        expected_error = self.assertRaises(usb.core.USBError)
        with tempfile.TemporaryDirectory() as directory, expected_error:
            device = FakeDfuDevice(fail_empty_dnload=True)
            dfu.upload_bootloader(device, self.make_image(directory))

        self.assertEqual([call[1] for call in device.calls], [1, 1])

    def test_a4_handoff_uses_primepwn_100ms_control_timeouts(self):
        device = FakeDfuDevice()
        with tempfile.TemporaryDirectory() as directory, mock.patch(
            "codima_install.dfu.log"
        ):
            dfu.upload_bootloader(device, self.make_image(directory))

        self.assertEqual(
            [call[5] for call in device.calls[-3:]],
            [100, 100, 100],
        )


if __name__ == "__main__":
    unittest.main()
