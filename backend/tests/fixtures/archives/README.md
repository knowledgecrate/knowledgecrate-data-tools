# Archive test fixtures

- `*.rar`: from the libarchive 3.6.2 test suite (`libarchive/test/test_read_format_*.rar.uu`, decoded),
  BSD-2-Clause, Copyright (c) Tim Kientzle and libarchive contributors. No free tool can create RAR files.
  - `rar.rar` (RAR4): `test.txt`, `testdir/test.txt`, a symlink `testlink`, two directories
  - `rar5_multiple_files.rar` (RAR5): four 4 KiB files
  - `rar5_symlink.rar` (RAR5): one file and two symlinks
  - `rar_encryption_data.rar`, `rar_encryption_header.rar`: password-protected
- `*.7z`: made with p7zip 16.02 for these tests
  - `basic.7z`: `readme.txt`, `docs/pic.png`, `docs/sub/note.txt`
  - `encrypted.7z`, `encrypted-headers.7z`: password `secret` (contents / contents and names)
  - `bomb.7z`: 32 KB that unpacks to 220 MB of zeros
  - `many.7z`: 201 small files
