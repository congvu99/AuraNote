import json
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import pytest

from whisper_web.config import WebConfig
from whisper_web.jobs import create_job, update_job
from whisper_web.server import create_server, ensure_static_ready
from whisper_web.worker import EventHub


@contextmanager
def running_server(config):
    server = create_server(("127.0.0.1", 0), config=config, hub=EventHub())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()


def get_json(url):
    with urlopen(url, timeout=5) as response:
        assert response.status == 200
        return json.loads(response.read().decode("utf-8"))


def test_health_endpoint_reports_defaults(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs", ffmpeg_dir=tmp_path / "missing-ffmpeg")

    with running_server(config) as base_url:
        data = get_json(f"{base_url}/api/health")

    assert data["default_model"] == "large-v3"
    assert data["default_language"] == "vi"
    assert data["device"] == "cpu"
    assert data["ffmpeg_available"] is False


def test_root_serves_web_workspace(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")

    with running_server(config) as base_url:
        with urlopen(f"{base_url}/", timeout=5) as response:
            html = response.read().decode("utf-8")

    assert response.status == 200
    assert "AuraNote Whisper" in html
    assert "app.js" in html


def test_jobs_endpoint_lists_existing_jobs(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="done")

    with running_server(config) as base_url:
        data = get_json(f"{base_url}/api/jobs")

    assert data["jobs"][0]["id"] == job["id"]
    assert data["jobs"][0]["source_file"] == "audio.wav"


def test_download_endpoint_serves_transcript_and_zip(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    job_dir = config.output_dir / job["id"]
    (job_dir / "transcript.txt").write_text("xin chao", encoding="utf-8")

    with running_server(config) as base_url:
        with urlopen(f"{base_url}/api/jobs/{job['id']}/files/transcript.txt", timeout=5) as response:
            assert response.status == 200
            assert response.read().decode("utf-8") == "xin chao"

        with urlopen(f"{base_url}/api/jobs/{job['id']}/download.zip", timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"] == "application/zip"
            assert response.read().startswith(b"PK")


def test_delete_job_endpoint_removes_completed_job(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="done")

    with running_server(config) as base_url:
        request = __import__("urllib.request").request.Request(
            f"{base_url}/api/jobs/{job['id']}",
            method="DELETE",
        )
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))

    assert response.status == 200
    assert data["deleted"] is True
    assert not (config.output_dir / job["id"]).exists()


def test_delete_job_endpoint_rejects_running_job(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="running")

    with running_server(config) as base_url:
        request = __import__("urllib.request").request.Request(
            f"{base_url}/api/jobs/{job['id']}",
            method="DELETE",
        )
        try:
            urlopen(request, timeout=5)
        except HTTPError as exc:
            assert exc.code == 409
        else:
            raise AssertionError("running job deletion should fail")

    assert (config.output_dir / job["id"]).exists()


def test_drive_job_endpoint_returns_downloading_job_and_starts_import_thread(tmp_path, monkeypatch):
    config = WebConfig(output_dir=tmp_path / "outputs")

    started = []
    monkeypatch.setattr(
        "whisper_web.server.start_drive_import_thread",
        lambda config, job_id, drive_url, hub: started.append((job_id, drive_url)),
    )

    with running_server(config) as base_url:
        payload = urlencode(
            {
                "drive_url": "https://drive.google.com/file/d/abc123/view",
                "model": "medium",
                "language": "vi",
                "formats": "txt,srt",
            }
        ).encode("utf-8")
        request = __import__("urllib.request").request.Request(
            f"{base_url}/api/jobs/drive",
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))

    assert response.status == 201
    assert data["job"]["status"] == "downloading"
    assert data["job"]["stage"] == "downloading"
    assert data["job"]["source_file"] == "Google Drive"
    assert data["job"]["model"] == "medium"
    assert started == [(data["job"]["id"], "https://drive.google.com/file/d/abc123/view")]


def test_cancel_job_endpoint_cancels_running_job(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="running", stage="transcribing")

    with running_server(config) as base_url:
        request = __import__("urllib.request").request.Request(
            f"{base_url}/api/jobs/{job['id']}/cancel",
            data=b"",
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))

    assert response.status == 200
    assert data["job"]["status"] == "cancelled"


def test_cancel_job_endpoint_rejects_completed_job(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="done", stage="done")

    with running_server(config) as base_url:
        request = __import__("urllib.request").request.Request(
            f"{base_url}/api/jobs/{job['id']}/cancel",
            data=b"",
            method="POST",
        )
        try:
            urlopen(request, timeout=5)
        except HTTPError as exc:
            assert exc.code == 409
        else:
            raise AssertionError("completed job cancellation should fail")


def test_ensure_static_ready_raises_when_missing(monkeypatch, tmp_path):
    monkeypatch.setattr("whisper_web.server.STATIC_DIR", Path(tmp_path / "missing-static"))

    with pytest.raises(RuntimeError, match="Run `npm run build`"):
        ensure_static_ready()
