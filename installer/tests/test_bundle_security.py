import io
import tarfile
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


def run_safe_extract(tmp_path: Path, archive_bytes: bytes) -> None:
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as archive:
        _safe_extract(archive, tmp_path)


def test_rejects_duplicate_normalized_paths(tmp_path: Path) -> None:
    archive_bytes = make_tar(
        [
            ("./same.bin", b"first", None),
            ("same.bin", b"second", None),
        ]
    )
    try:
        run_safe_extract(tmp_path, archive_bytes)
    except CodimaError as exc:
        assert "duplicate path" in str(exc)
    else:
        raise AssertionError("duplicate archive path was accepted")


def test_rejects_too_many_entries(tmp_path: Path) -> None:
    entries = [
        (f"entry-{index}", b"", None)
        for index in range(MAX_ARCHIVE_ENTRIES + 1)
    ]
    try:
        run_safe_extract(tmp_path, make_tar(entries))
    except CodimaError as exc:
        assert "too many archive entries" in str(exc)
    else:
        raise AssertionError("archive entry-count limit was not enforced")


def test_rejects_tar_special_file_types(tmp_path: Path) -> None:
    archive_bytes = make_tar([("fifo", b"", tarfile.FIFOTYPE)])
    try:
        run_safe_extract(tmp_path, archive_bytes)
    except CodimaError as exc:
        assert "special file" in str(exc)
    else:
        raise AssertionError("TAR FIFO entry was accepted")


def test_rejects_sparse_oversized_archive_before_opening(tmp_path: Path) -> None:
    archive_path = tmp_path / "oversized.tar"
    with archive_path.open("wb") as output:
        output.truncate(MAX_ARCHIVE_INPUT_BYTES + 1)

    try:
        Bundle.load(archive_path, verify=False)
    except CodimaError as exc:
        assert "compressed input limit" in str(exc)
    else:
        raise AssertionError("oversized compressed archive was accepted")


def test_rejects_oversized_manifest_before_json_parse(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_bytes(
        b"x" * (MAX_MANIFEST_BYTES + 1)
    )
    try:
        Bundle.load(tmp_path, verify=False)
    except CodimaError as exc:
        assert "manifest is unexpectedly large" in str(exc)
    else:
        raise AssertionError("oversized manifest was accepted")


def test_standard_openiboot_is_pinned_even_without_manifest_checksums(
    tmp_path: Path,
) -> None:
    (tmp_path / "openiboot_appletv2g_0.3.bin").write_bytes(b"untrusted loader")
    try:
        Bundle(tmp_path, {}).bootloader
    except CodimaError as exc:
        assert "not the verified upstream" in str(exc)
    else:
        raise AssertionError("unverified standard openiBoot image was accepted")
