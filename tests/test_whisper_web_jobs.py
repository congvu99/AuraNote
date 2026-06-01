import json
from pathlib import Path

from whisper_web.config import WebConfig
from whisper_web.jobs import (
    create_job,
    delete_job,
    list_downloadable_files,
    list_jobs,
    make_results_zip,
    read_job,
    slugify_filename,
    update_job,
)


def test_slugify_filename_keeps_safe_vietnamese_stem_readable():
    assert slugify_filename("Ghi am tieng Viet 01.mp3") == "ghi-am-tieng-viet-01"
    assert slugify_filename("   !!!.wav") == "audio"


def test_create_job_copies_source_and_persists_metadata(tmp_path):
    source = tmp_path / "Phong van tieng Viet.mp3"
    source.write_bytes(b"fake-audio")
    config = WebConfig(output_dir=tmp_path / "outputs")

    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])

    assert job["id"].endswith("-phong-van-tieng-viet")
    assert job["status"] == "queued"
    assert Path(job["job_dir"]).is_dir()
    copied_source = Path(job["job_dir"]) / "source" / source.name
    assert copied_source.read_bytes() == b"fake-audio"

    saved = read_job(config, job["id"])
    assert saved["source_file"] == source.name
    assert saved["model"] == "large-v3"
    assert saved["language"] == "vi"
    assert saved["formats"] == ["txt"]


def test_update_job_and_list_jobs_sort_newest_first(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    older_source = tmp_path / "older.wav"
    newer_source = tmp_path / "newer.wav"
    older_source.write_bytes(b"1")
    newer_source.write_bytes(b"2")

    older = create_job(config, older_source, model="medium", language="vi", formats=["txt"])
    newer = create_job(config, newer_source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, older["id"], status="done", progress=100, error=None)

    jobs = list_jobs(config)

    assert [job["id"] for job in jobs] == [newer["id"], older["id"]]
    assert read_job(config, older["id"])["status"] == "done"
    assert read_job(config, older["id"])["progress"] == 100


def test_downloadable_files_and_zip_include_transcripts(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt", "srt"])
    job_dir = Path(job["job_dir"])
    (job_dir / "transcript.txt").write_text("xin chao", encoding="utf-8")
    (job_dir / "transcript.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nxin chao\n", encoding="utf-8")
    update_job(config, job["id"], status="done", progress=100)

    files = list_downloadable_files(config, job["id"])
    zip_path = make_results_zip(config, job["id"])

    assert [item["name"] for item in files] == ["job.json", "transcript.srt", "transcript.txt"]
    assert zip_path.name == f"{job['id']}.zip"
    assert zip_path.exists()
    assert json.loads((job_dir / "job.json").read_text(encoding="utf-8"))["status"] == "done"


def test_delete_job_removes_completed_job_directory(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="done", progress=100)

    delete_job(config, job["id"])

    assert not (config.output_dir / job["id"]).exists()


def test_delete_job_rejects_running_job(tmp_path):
    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="running", progress=50)

    try:
        delete_job(config, job["id"])
    except ValueError as exc:
        assert "running" in str(exc)
    else:
        raise AssertionError("running job should not be deleted")

    assert (config.output_dir / job["id"]).exists()
