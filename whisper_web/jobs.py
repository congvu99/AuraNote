import json
import re
import shutil
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .config import WebConfig


RESULT_FILES = {
    "job.json",
    "transcript.txt",
    "transcript.srt",
    "transcript.vtt",
    "transcript.json",
}


def slugify_filename(filename: str) -> str:
    stem = Path(filename).stem.strip().lower()
    normalized = unicodedata.normalize("NFKD", stem)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "audio"


def _job_json_path(config: WebConfig, job_id: str) -> Path:
    return config.output_dir / job_id / "job.json"


def _write_job(job: dict) -> None:
    path = Path(job["job_dir"]) / "job.json"
    path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")


def _unique_job_id(config: WebConfig, source_path: Path) -> str:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = f"{timestamp}-{slugify_filename(source_path.name)}"
    candidate = base
    counter = 2
    while (config.output_dir / candidate).exists():
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def create_job(
    config: WebConfig,
    source_path: Path,
    *,
    model: str,
    language: str,
    formats: Iterable[str],
) -> dict:
    source_path = Path(source_path)
    job_id = _unique_job_id(config, source_path)
    job_dir = config.output_dir / job_id
    source_dir = job_dir / "source"
    source_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(source_path, source_dir / source_path.name)

    now = datetime.now().isoformat(timespec="microseconds")
    job = {
        "id": job_id,
        "status": "queued",
        "progress": 0,
        "stage": "queued",
        "error": None,
        "created_at": now,
        "updated_at": now,
        "source_file": source_path.name,
        "source_path": str(source_dir / source_path.name),
        "job_dir": str(job_dir),
        "model": model,
        "language": language,
        "formats": list(formats),
        "transcript_preview": "",
    }
    _write_job(job)
    return job


def create_drive_job(
    config: WebConfig,
    *,
    drive_url: str,
    model: str,
    language: str,
    formats: Iterable[str],
) -> dict:
    job_id = _unique_job_id(config, Path("google-drive"))
    job_dir = config.output_dir / job_id
    source_dir = job_dir / "source"
    source_dir.mkdir(parents=True, exist_ok=False)

    now = datetime.now().isoformat(timespec="microseconds")
    job = {
        "id": job_id,
        "status": "downloading",
        "progress": 0,
        "stage": "downloading",
        "error": None,
        "created_at": now,
        "updated_at": now,
        "source_file": "Google Drive",
        "source_path": "",
        "drive_url": drive_url,
        "job_dir": str(job_dir),
        "model": model,
        "language": language,
        "formats": list(formats),
        "transcript_preview": "",
        "download": {"source": "Google Drive", "downloaded": 0, "total": None, "percent": 0},
    }
    _write_job(job)
    return job


def read_job(config: WebConfig, job_id: str) -> dict:
    return json.loads(_job_json_path(config, job_id).read_text(encoding="utf-8"))


def update_job(config: WebConfig, job_id: str, **updates) -> dict:
    job = read_job(config, job_id)
    job.update(updates)
    job["updated_at"] = datetime.now().isoformat(timespec="microseconds")
    _write_job(job)
    return job


def list_jobs(config: WebConfig) -> list[dict]:
    if not config.output_dir.exists():
        return []

    jobs = []
    for path in config.output_dir.iterdir():
        job_file = path / "job.json"
        if path.is_dir() and job_file.exists():
            try:
                jobs.append(json.loads(job_file.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
    return sorted(jobs, key=lambda job: (job.get("created_at", ""), job.get("id", "")), reverse=True)


def list_downloadable_files(config: WebConfig, job_id: str) -> list[dict]:
    job_dir = config.output_dir / job_id
    files = []
    for name in sorted(RESULT_FILES):
        path = job_dir / name
        if path.is_file():
            files.append({"name": name, "size": path.stat().st_size})
    return files


def make_results_zip(config: WebConfig, job_id: str) -> Path:
    job_dir = config.output_dir / job_id
    zip_path = job_dir / f"{job_id}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in list_downloadable_files(config, job_id):
            archive.write(job_dir / item["name"], arcname=item["name"])
        source_dir = job_dir / "source"
        if source_dir.exists():
            for source_file in source_dir.iterdir():
                if source_file.is_file():
                    archive.write(source_file, arcname=f"source/{source_file.name}")
    return zip_path


def delete_job(config: WebConfig, job_id: str) -> None:
    job = read_job(config, job_id)
    if job.get("status") in {"queued", "running", "downloading"}:
        raise ValueError(f"Cannot delete {job.get('status')} job")

    output_root = config.output_dir.resolve()
    job_dir = (config.output_dir / job_id).resolve()
    if output_root != job_dir and output_root not in job_dir.parents:
        raise ValueError("Job directory is outside output directory")
    shutil.rmtree(job_dir)
