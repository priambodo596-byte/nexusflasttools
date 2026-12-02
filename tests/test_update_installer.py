"""update_installer: pure validation paths (no real network calls)."""
from __future__ import annotations

import pytest

from core.update.update_installer import DownloadError, download_installer

OK_URL = "https://github.com/priambodo596-byte/nexusflasttools/releases/latest/download/NexusFlashStudio_Setup.exe"
SHA = "a" * 64


def test_refuses_without_a_checksum(tmp_path):
    with pytest.raises(DownloadError, match="checksum"):
        download_installer(OK_URL, "", dest_dir=tmp_path)


@pytest.mark.parametrize("bad_url", [
    "http://github.com/priambodo596-byte/nexusflasttools/releases/latest/download/x.exe",   # not https
    "https://evil.example/priambodo596-byte/nexusflasttools/x.exe",                         # wrong host
    "https://github.com/someone-else/repo/releases/latest/download/x.exe",                  # wrong repo
])
def test_refuses_untrusted_url(bad_url, tmp_path):
    with pytest.raises(DownloadError, match="not an allowed"):
        download_installer(bad_url, SHA, dest_dir=tmp_path)
