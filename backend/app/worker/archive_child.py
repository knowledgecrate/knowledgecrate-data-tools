"""Extract a 7z or RAR archive in a resource-limited child process (started through sandbox.run).

    python -P -m app.worker.archive_child <archive> <outdir> <manifest.json> <max_entries> <max_total_bytes>

libarchive parses hostile input, so it runs here, under the sandbox's memory, CPU-time and
file-size limits, never inside the worker process. Only regular files are written, as
outdir/x0, x1, ... (the archive's own names are never used as paths). Sizes are counted
from the bytes actually decompressed, never from headers. Writes a JSON manifest on success;
on a problem with the archive prints one user-facing message to stderr and exits 2.
"""
from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path


def fail(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


def _encrypted(entry) -> bool:
    import libarchive.ffi as ffi

    fn = ffi.libarchive.archive_entry_is_encrypted
    fn.argtypes, fn.restype = [ctypes.c_void_p], ctypes.c_int
    return fn(entry._entry_p) == 1


def extract(src: str, outdir: str, max_entries: int, max_total: int) -> dict:
    import libarchive
    from libarchive.exception import ArchiveError

    out = Path(outdir)
    files: list[dict] = []
    skipped = total = 0
    try:
        with libarchive.file_reader(src) as arc:
            for entry in arc:
                if entry.isdir:
                    continue
                if not entry.isreg:  # symlinks, hard links, devices: never created
                    skipped += 1
                    continue
                if _encrypted(entry):
                    fail("Password-protected archives are not supported.")
                if len(files) >= max_entries:
                    fail(f"Archive has more than {max_entries} files.")
                dest = out / f"x{len(files)}"
                with dest.open("wb") as fh:
                    for block in entry.get_blocks():
                        total += len(block)
                        if total > max_total:
                            fail(f"Archive expands to more than {max_total // 1048576} MB.")
                        fh.write(block)
                files.append({"file": dest.name, "name": str(entry.pathname or dest.name)[:1000]})
    except ArchiveError as e:
        msg = str(e).lower()
        if "encrypt" in msg or "passphrase" in msg:
            fail("Password-protected archives are not supported.")
        if "memory" in msg:
            fail("This archive needs more memory to unpack than this server allows.")
        fail("The archive is damaged or uses a format variant that can't be read.")
    except MemoryError:
        fail("This archive needs more memory to unpack than this server allows.")
    return {"files": files, "skipped": skipped}


if __name__ == "__main__":
    a = sys.argv
    result = extract(a[1], a[2], int(a[4]), int(a[5]))
    Path(a[3]).write_text(json.dumps(result), encoding="utf-8")
