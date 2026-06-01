import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterable

from .config import WebConfig
from .drive import download_public_drive_file
from .jobs import read_job, update_job


SEGMENT_RE = re.compile(
    r"^\[(?P<start>(?:\d\d:)?\d\d:\d\d(?:\.\d+)?)\s+-->\s+"
    r"(?P<end>(?:\d\d:)?\d\d:\d\d(?:\.\d+)?)\]\s*(?P<text>.*)$"
)


class EventHub:
    def __init__(self) -> None:
        self._events: dict[str, list[dict]] = {}
        self._condition = threading.Condition()

    def publish(self, job_id: str, event: dict) -> None:
        with self._condition:
            self._events.setdefault(job_id, []).append(event)
            self._condition.notify_all()

    def close(self, job_id: str) -> None:
        self.publish(job_id, {"type": "done"})

    def events_since(self, job_id: str, index: int) -> list[dict]:
        with self._condition:
            return list(self._events.get(job_id, [])[index:])

    def wait_for_events(self, job_id: str, index: int, timeout: float = 1.0) -> list[dict]:
        with self._condition:
            if len(self._events.get(job_id, [])) <= index:
                self._condition.wait(timeout)
            return list(self._events.get(job_id, [])[index:])


class CancelledError(RuntimeError):
    pass


class CancelRegistry:
    def __init__(self) -> None:
        self._cancelled: set[str] = set()
        self._processes: dict[str, object] = {}
        self._lock = threading.Lock()

    def register_process(self, job_id: str, process: object) -> None:
        with self._lock:
            self._processes[job_id] = process
            if job_id in self._cancelled:
                process.terminate()

    def unregister_process(self, job_id: str) -> None:
        with self._lock:
            self._processes.pop(job_id, None)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            self._cancelled.add(job_id)
            process = self._processes.get(job_id)
        if process is not None:
            process.terminate()

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._cancelled


GLOBAL_CANCEL_REGISTRY = CancelRegistry()


def cancel_job(
    config: WebConfig,
    job_id: str,
    hub: EventHub,
    registry: CancelRegistry = GLOBAL_CANCEL_REGISTRY,
) -> dict:
    job = read_job(config, job_id)
    if job.get("status") not in {"queued", "running", "downloading"}:
        raise ValueError(f"Cannot cancel {job.get('status')} job")
    registry.cancel(job_id)
    cancelled = update_job(
        config,
        job_id,
        status="cancelled",
        stage="cancelled",
        error="Job cancelled by user",
    )
    hub.publish(job_id, {"type": "cancelled", "message": "Job cancelled by user"})
    hub.close(job_id)
    return cancelled


def parse_segment_line(line: str) -> dict | None:
    match = SEGMENT_RE.match(line.strip())
    if not match:
        return None
    return {"type": "segment", **match.groupdict()}


def build_whisper_command(
    config: WebConfig,
    *,
    source_path: Path,
    job_dir: Path,
    model: str,
    language: str,
    formats: Iterable[str],
) -> tuple[list[str], dict[str, str]]:
    del formats  # Whisper writes all formats; UI filters available download files.
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PATH"] = f"{config.ffmpeg_dir}{os.pathsep}{env.get('PATH', '')}"

    command = [
        sys.executable,
        "-m",
        "whisper.transcribe",
        str(source_path),
        "--model",
        model,
        "--language",
        language,
        "--task",
        config.default_task,
        "--device",
        config.default_device,
        "--fp16",
        "False",
        "--threads",
        str(config.default_threads),
        "--model_dir",
        str(config.model_dir),
        "--output_dir",
        str(job_dir),
        "--output_format",
        "all",
        "--verbose",
        "True",
    ]
    return command, env


def normalize_result_files(job_dir: Path, *, source_name: str) -> None:
    stem = Path(source_name).stem
    mapping = {
        f"{stem}.txt": "transcript.txt",
        f"{stem}.srt": "transcript.srt",
        f"{stem}.vtt": "transcript.vtt",
        f"{stem}.json": "transcript.json",
    }
    for source, target in mapping.items():
        source_path = job_dir / source
        if source_path.exists():
            source_path.replace(job_dir / target)


def load_transcript_preview(job_dir: Path, transcript_parts: list[str]) -> str:
    if transcript_parts:
        return "\n".join(transcript_parts)
    transcript_path = job_dir / "transcript.txt"
    if transcript_path.exists():
        return transcript_path.read_text(encoding="utf-8").strip()
    return ""


def run_whisper_job(
    config: WebConfig,
    job_id: str,
    hub: EventHub,
    registry: CancelRegistry = GLOBAL_CANCEL_REGISTRY,
) -> None:
    config.model_dir.mkdir(parents=True, exist_ok=True)
    if registry.is_cancelled(job_id):
        raise CancelledError("Job cancelled by user")
    job = read_job(config, job_id)
    source_path = Path(job["source_path"])
    job_dir = Path(job["job_dir"])
    command, env = build_whisper_command(
        config,
        source_path=source_path,
        job_dir=job_dir,
        model=job["model"],
        language=job["language"],
        formats=job["formats"],
    )

    update_job(config, job_id, status="running", stage="starting", progress=5)
    hub.publish(job_id, {"type": "progress", "stage": "starting", "progress": 5})

    transcript_parts: list[str] = []
    process = subprocess.Popen(
        command,
        cwd=str(Path(__file__).resolve().parent.parent),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    registry.register_process(job_id, process)

    progress = 10
    hub.publish(job_id, {"type": "progress", "stage": "transcribing", "progress": progress})
    try:
        assert process.stdout is not None
        for raw_line in process.stdout:
            if registry.is_cancelled(job_id):
                raise CancelledError("Job cancelled by user")
            line = raw_line.strip()
            if not line:
                continue
            segment = parse_segment_line(line)
            if segment:
                transcript_parts.append(segment["text"])
                progress = min(progress + 3, 95)
                preview = "\n".join(transcript_parts)
                update_job(
                    config,
                    job_id,
                    status="running",
                    stage="transcribing",
                    progress=progress,
                    transcript_preview=preview,
                )
                hub.publish(job_id, {**segment, "progress": progress})
            else:
                hub.publish(job_id, {"type": "log", "message": line})

        return_code = process.wait()
        if registry.is_cancelled(job_id):
            raise CancelledError("Job cancelled by user")
        if return_code != 0:
            raise RuntimeError(f"Whisper exited with code {return_code}")

        normalize_result_files(job_dir, source_name=source_path.name)
        transcript_preview = load_transcript_preview(job_dir, transcript_parts)
        update_job(
            config,
            job_id,
            status="done",
            stage="done",
            progress=100,
            transcript_preview=transcript_preview,
            error=None,
        )
        hub.publish(job_id, {"type": "progress", "stage": "done", "progress": 100})
    except CancelledError as exc:
        update_job(config, job_id, status="cancelled", stage="cancelled", error=str(exc))
        hub.publish(job_id, {"type": "cancelled", "message": str(exc)})
    except Exception as exc:
        update_job(config, job_id, status="error", stage="error", error=str(exc))
        hub.publish(job_id, {"type": "error", "message": str(exc)})
    finally:
        registry.unregister_process(job_id)
        hub.close(job_id)


def start_job_thread(
    config: WebConfig,
    job_id: str,
    hub: EventHub,
    registry: CancelRegistry = GLOBAL_CANCEL_REGISTRY,
) -> threading.Thread:
    thread = threading.Thread(target=run_whisper_job, args=(config, job_id, hub, registry), daemon=True)
    thread.start()
    return thread


def run_drive_import_job(
    config: WebConfig,
    job_id: str,
    drive_url: str,
    hub: EventHub,
    registry: CancelRegistry = GLOBAL_CANCEL_REGISTRY,
) -> None:
    job = read_job(config, job_id)
    job_dir = Path(job["job_dir"])
    source_dir = job_dir / "source"
    source_dir.mkdir(parents=True, exist_ok=True)

    def publish_progress(progress: dict) -> None:
        if registry.is_cancelled(job_id):
            raise CancelledError("Job cancelled by user")
        event = {
            "type": "download",
            "source": "Google Drive",
            "stage": "downloading",
            "progress": progress.get("percent", 0),
            "downloaded": progress.get("downloaded", 0),
            "total": progress.get("total"),
        }
        update_job(
            config,
            job_id,
            status="downloading",
            stage="downloading",
            progress=event["progress"],
            download={
                "source": "Google Drive",
                "downloaded": event["downloaded"],
                "total": event["total"],
                "percent": event["progress"],
            },
        )
        hub.publish(job_id, event)

    try:
        if registry.is_cancelled(job_id):
            raise CancelledError("Job cancelled by user")
        hub.publish(
            job_id,
            {
                "type": "download",
                "source": "Google Drive",
                "stage": "downloading",
                "progress": 0,
                "downloaded": 0,
                "total": None,
            },
        )
        downloaded_path = download_public_drive_file(
            drive_url,
            source_dir,
            progress_callback=publish_progress,
        )
        if registry.is_cancelled(job_id):
            raise CancelledError("Job cancelled by user")
        update_job(
            config,
            job_id,
            status="queued",
            stage="starting",
            progress=0,
            source_file=downloaded_path.name,
            source_path=str(downloaded_path),
        )
        hub.publish(
            job_id,
            {
                "type": "download",
                "source": "Google Drive",
                "stage": "downloaded",
                "progress": 100,
                "downloaded": downloaded_path.stat().st_size,
                "total": downloaded_path.stat().st_size,
                "filename": downloaded_path.name,
            },
        )
        run_whisper_job(config, job_id, hub, registry)
    except CancelledError as exc:
        update_job(config, job_id, status="cancelled", stage="cancelled", error=str(exc))
        hub.publish(job_id, {"type": "cancelled", "message": str(exc)})
        hub.close(job_id)
    except Exception as exc:
        update_job(config, job_id, status="error", stage="error", error=str(exc))
        hub.publish(job_id, {"type": "error", "message": str(exc)})
        hub.close(job_id)


def start_drive_import_thread(
    config: WebConfig,
    job_id: str,
    drive_url: str,
    hub: EventHub,
    registry: CancelRegistry = GLOBAL_CANCEL_REGISTRY,
) -> threading.Thread:
    thread = threading.Thread(
        target=run_drive_import_job,
        args=(config, job_id, drive_url, hub, registry),
        daemon=True,
    )
    thread.start()
    return thread
