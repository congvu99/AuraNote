from pathlib import Path

from whisper_web.drive import (
    download_public_drive_file,
    extract_drive_file_id,
    filename_from_content_disposition,
)


class FakeResponse:
    def __init__(self, data: bytes, headers: dict[str, str] | None = None):
        self._data = data
        self._offset = 0
        self.headers = headers or {}

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self._data) - self._offset
        chunk = self._data[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_extract_drive_file_id_from_common_public_links():
    assert extract_drive_file_id("https://drive.google.com/file/d/abc123-XYZ/view?usp=sharing") == "abc123-XYZ"
    assert extract_drive_file_id("https://drive.google.com/open?id=abc123") == "abc123"
    assert extract_drive_file_id("https://drive.google.com/uc?export=download&id=abc123") == "abc123"


def test_extract_drive_file_id_rejects_invalid_link():
    try:
        extract_drive_file_id("https://example.com/file.mp3")
    except ValueError as exc:
        assert "Google Drive" in str(exc)
    else:
        raise AssertionError("invalid link should fail")


def test_filename_from_content_disposition_handles_utf8_filename():
    header = "attachment; filename*=UTF-8''ghi%20am%20tieng%20viet.mp3"

    assert filename_from_content_disposition(header) == "ghi am tieng viet.mp3"


def test_download_public_drive_file_writes_response_body(tmp_path):
    calls = []

    def opener(url):
        calls.append(url)
        return FakeResponse(
            b"audio-bytes",
            {"Content-Disposition": 'attachment; filename="audio.mp3"', "Content-Type": "audio/mpeg"},
        )

    downloaded = download_public_drive_file(
        "https://drive.google.com/file/d/abc123/view",
        tmp_path,
        opener=opener,
    )

    assert calls == ["https://drive.google.com/uc?export=download&id=abc123"]
    assert downloaded == tmp_path / "audio.mp3"
    assert downloaded.read_bytes() == b"audio-bytes"


def test_download_public_drive_file_reports_chunk_progress(tmp_path):
    events = []

    def opener(url):
        return FakeResponse(
            b"abcdefghij",
            {
                "Content-Disposition": 'attachment; filename="audio.mp3"',
                "Content-Length": "10",
                "Content-Type": "audio/mpeg",
            },
        )

    download_public_drive_file(
        "https://drive.google.com/file/d/abc123/view",
        tmp_path,
        opener=opener,
        progress_callback=events.append,
        chunk_size=4,
    )

    assert events == [
        {"downloaded": 4, "total": 10, "percent": 40},
        {"downloaded": 8, "total": 10, "percent": 80},
        {"downloaded": 10, "total": 10, "percent": 100},
    ]


def test_download_public_drive_file_rejects_html_private_page(tmp_path):
    def opener(url):
        return FakeResponse(b"<html>login</html>", {"Content-Type": "text/html; charset=utf-8"})

    try:
        download_public_drive_file("https://drive.google.com/file/d/abc123/view", tmp_path, opener=opener)
    except ValueError as exc:
        assert "cong khai" in str(exc)
    else:
        raise AssertionError("private HTML response should fail")
