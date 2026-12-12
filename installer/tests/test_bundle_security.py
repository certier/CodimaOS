import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from codima_install.cli import (
    MAX_ARCHIVE_ENTRIES,
    MAX_ARCHIVE_INPUT_BYTES,
    MAX_MANIFEST_BYTES,
    Bundle,
    _safe_extract,
)
from codima_install.util import CodimaError


def make_tar(entries: list[tuple[str, bytes, bytes | None]]) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, payload, entry_type in entries:
            info = tarfile.TarInfo(name)
            if entry_type is not None:
                info.type = entry_type
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return stream.getvalue()


def run_safe_extract(dest: Path, archive_bytes: bytes) -> None:
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as archive:
        _safe_extract(archive, dest)


class BundleSecurityTests(unittest.TestCase):
    def test_rejects_duplicate_normalized_paths(self):
        archive_bytes = make_tar(
            [
                ("./same.bin", b"first", None),
                ("same.bin", b"second", None),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(CodimaError, "duplicate path"):
                run_safe_extract(Path(directory), archive_bytes)

    def test_rejects_too_many_entries(self):
        entries = [
            (f"entry-{index}", b"", None)
            for index in range(MAX_ARCHIVE_ENTRIES + 1)
        ]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(CodimaError, "too many archive entries"):
                run_safe_extract(Path(directory), make_tar(entries))

    def test_rejects_tar_special_file_types(self):
        archive_bytes = make_tar([("fifo", b"", tarfile.FIFOTYPE)])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(CodimaError, "special file"):
                run_safe_extract(Path(directory), archive_bytes)

    def test_rejects_sparse_oversized_archive_before_opening(self):
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "oversized.tar"
            with archive_path.open("wb") as output:
                output.truncate(MAX_ARCHIVE_INPUT_BYTES + 1)
            with self.assertRaisesRegex(CodimaError, "compressed input limit"):
                Bundle.load(archive_path, verify=False)

    def test_rejects_oversized_manifest_before_json_parse(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "manifest.json").write_bytes(
                b"x" * (MAX_MANIFEST_BYTES + 1)
            )
            with self.assertRaisesRegex(CodimaError, "manifest is unexpectedly large"):
                Bundle.load(root, verify=False)

    def test_standard_openiboot_is_pinned_even_without_manifest_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "openiboot_appletv2g_0.3.bin").write_bytes(
                b"untrusted loader"
            )
            with self.assertRaisesRegex(CodimaError, "not the verified upstream"):
                _ = Bundle(root, {}).bootloader


if __name__ == "__main__":
    unittest.main()
