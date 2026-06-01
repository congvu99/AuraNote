import json
import mimetypes
import re
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .config import WebConfig
from .jobs import (
    create_job,
    create_drive_job,
    delete_job,
    list_downloadable_files,
    list_jobs,
    make_results_zip,
    read_job,
)
from .worker import (
    EventHub,
    GLOBAL_CANCEL_REGISTRY,
    cancel_job,
    start_drive_import_thread,
    start_job_thread,
)


STATIC_DIR = Path(__file__).resolve().parent / "static"


def _json_bytes(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def ensure_static_ready() -> None:
    if (STATIC_DIR / "index.html").is_file():
        return
    raise RuntimeError(
        "Web UI static assets not found. Run `npm run build` in `whisper_web/frontend` first."
    )


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    boundary_match = re.search(r"boundary=(?P<boundary>[^;]+)", content_type)
    if not boundary_match:
        raise ValueError("Missing multipart boundary")
    boundary = ("--" + boundary_match.group("boundary").strip('"')).encode("utf-8")

    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}
    for part in body.split(boundary):
        part = part.strip(b"\r\n")
        if not part or part == b"--" or b"\r\n\r\n" not in part:
            continue
        raw_headers, value = part.split(b"\r\n\r\n", 1)
        value = value.rstrip(b"\r\n")
        disposition = ""
        for header in raw_headers.decode("utf-8", errors="replace").split("\r\n"):
            if header.lower().startswith("content-disposition:"):
                disposition = header
                break
        name_match = re.search(r'name="([^"]+)"', disposition)
        if not name_match:
            continue
        name = name_match.group(1)
        filename_match = re.search(r'filename="([^"]*)"', disposition)
        if filename_match:
            files[name] = (Path(filename_match.group(1)).name, value)
        else:
            fields[name] = value.decode("utf-8", errors="replace")
    return fields, files


def _active_job_exists(config: WebConfig) -> bool:
    return any(job.get("status") in {"queued", "running", "downloading"} for job in list_jobs(config))


def _split_formats(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def make_handler(config: WebConfig, hub: EventHub):
    class WhisperWebHandler(SimpleHTTPRequestHandler):
        server_version = "WhisperWeb/1.0"

        def log_message(self, format, *args):  # noqa: A002
            return

        def _send_json(self, data: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
            payload = _json_bytes(data)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send_error_json(self, message: str, status: HTTPStatus) -> None:
            self._send_json({"error": message}, status)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path == "/":
                self._send_static_file(STATIC_DIR / "index.html")
            elif path.startswith("/static/"):
                self._send_static_file(STATIC_DIR / path.removeprefix("/static/"))
            elif path == "/api/health":
                self._send_json(
                    {
                        "default_model": config.default_model,
                        "default_language": config.default_language,
                        "device": config.default_device,
                        "threads": config.default_threads,
                        "output_dir": str(config.output_dir),
                        "model_dir": str(config.model_dir),
                        "ffmpeg_available": (config.ffmpeg_dir / "ffmpeg.exe").exists(),
                    }
                )
            elif path == "/api/jobs":
                self._send_json({"jobs": list_jobs(config)})
            elif match := re.fullmatch(r"/api/jobs/([^/]+)", path):
                self._send_job(match.group(1))
            elif match := re.fullmatch(r"/api/jobs/([^/]+)/events", path):
                self._send_events(match.group(1))
            elif match := re.fullmatch(r"/api/jobs/([^/]+)/files/([^/]+)", path):
                self._send_result_file(match.group(1), match.group(2))
            elif match := re.fullmatch(r"/api/jobs/([^/]+)/download\.zip", path):
                self._send_zip(match.group(1))
            else:
                self._send_error_json("Not found", HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/jobs":
                self._create_upload_job()
            elif parsed.path == "/api/jobs/drive":
                self._create_drive_job()
            elif match := re.fullmatch(r"/api/jobs/([^/]+)/cancel", parsed.path):
                self._cancel_job(match.group(1))
            else:
                self._send_error_json("Not found", HTTPStatus.NOT_FOUND)
        
        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if not (match := re.fullmatch(r"/api/jobs/([^/]+)", path)):
                self._send_error_json("Not found", HTTPStatus.NOT_FOUND)
                return

            try:
                delete_job(config, match.group(1))
            except FileNotFoundError:
                self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.CONFLICT)
            else:
                self._send_json({"deleted": True})

        def _create_upload_job(self) -> None:
            if _active_job_exists(config):
                self._send_error_json("A job is already running", HTTPStatus.CONFLICT)
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                fields, files = _parse_multipart(
                    self.headers.get("Content-Type", ""),
                    self.rfile.read(length),
                )
                if "file" not in files or not files["file"][0]:
                    self._send_error_json("Missing upload file", HTTPStatus.BAD_REQUEST)
                    return

                filename, file_bytes = files["file"]
                uploads_dir = config.output_dir / ".uploads"
                uploads_dir.mkdir(parents=True, exist_ok=True)
                upload_path = uploads_dir / filename
                upload_path.write_bytes(file_bytes)

                formats = _split_formats(fields.get("formats", "txt,srt,vtt,json"))
                job = create_job(
                    config,
                    upload_path,
                    model=fields.get("model") or config.default_model,
                    language=fields.get("language") or config.default_language,
                    formats=formats,
                )
                upload_path.unlink(missing_ok=True)
                start_job_thread(config, job["id"], hub)
                self._send_json({"job": job}, HTTPStatus.CREATED)
            except Exception as exc:
                self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

        def _create_drive_job(self) -> None:
            if _active_job_exists(config):
                self._send_error_json("A job is already running", HTTPStatus.CONFLICT)
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                fields = {
                    key: values[0]
                    for key, values in parse_qs(body, keep_blank_values=True).items()
                }
                drive_url = fields.get("drive_url", "").strip()
                if not drive_url:
                    self._send_error_json("Missing Google Drive link", HTTPStatus.BAD_REQUEST)
                    return

                job = create_drive_job(
                    config,
                    drive_url=drive_url,
                    model=fields.get("model") or config.default_model,
                    language=fields.get("language") or config.default_language,
                    formats=_split_formats(fields.get("formats", "txt,srt,vtt,json")),
                )
                start_drive_import_thread(config, job["id"], drive_url, hub)
                self._send_json({"job": job}, HTTPStatus.CREATED)
            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

        def _cancel_job(self, job_id: str) -> None:
            try:
                job = cancel_job(config, job_id, hub, GLOBAL_CANCEL_REGISTRY)
            except FileNotFoundError:
                self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.CONFLICT)
            else:
                self._send_json({"job": job})

        def _send_job(self, job_id: str) -> None:
            try:
                job = read_job(config, job_id)
            except FileNotFoundError:
                self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
                return
            job["files"] = list_downloadable_files(config, job_id)
            self._send_json({"job": job})

        def _send_events(self, job_id: str) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            index = 0
            while True:
                events = hub.wait_for_events(job_id, index, timeout=1.0)
                if not events:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                for event in events:
                    payload = _json_bytes(event)
                    self.wfile.write(b"data: " + payload + b"\n\n")
                    self.wfile.flush()
                    index += 1
                    if event.get("type") == "done":
                        return

        def _send_result_file(self, job_id: str, filename: str) -> None:
            allowed = {item["name"] for item in list_downloadable_files(config, job_id)}
            if filename not in allowed:
                self._send_error_json("File not found", HTTPStatus.NOT_FOUND)
                return
            self._send_file(config.output_dir / job_id / filename, attachment_name=filename)

        def _send_zip(self, job_id: str) -> None:
            try:
                zip_path = make_results_zip(config, job_id)
            except FileNotFoundError:
                self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
                return
            self._send_file(zip_path, attachment_name=zip_path.name, content_type="application/zip")

        def _send_static_file(self, path: Path) -> None:
            if not path.is_file() or STATIC_DIR not in path.resolve().parents and path.resolve() != STATIC_DIR:
                self._send_error_json("Not found", HTTPStatus.NOT_FOUND)
                return
            self._send_file(path)

        def _send_file(
            self,
            path: Path,
            *,
            attachment_name: str | None = None,
            content_type: str | None = None,
        ) -> None:
            if not path.is_file():
                self._send_error_json("File not found", HTTPStatus.NOT_FOUND)
                return
            payload = path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type",
                content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            )
            self.send_header("Content-Length", str(len(payload)))
            if attachment_name:
                self.send_header("Content-Disposition", f'attachment; filename="{attachment_name}"')
            self.end_headers()
            self.wfile.write(payload)

    return WhisperWebHandler


def create_server(address, *, config: WebConfig | None = None, hub: EventHub | None = None):
    config = config or WebConfig()
    hub = hub or EventHub()
    return ThreadingHTTPServer(address, make_handler(config, hub))


def main() -> None:
    ensure_static_ready()
    config = WebConfig()
    config.output_dir.mkdir(parents=True, exist_ok=True)
    config.model_dir.mkdir(parents=True, exist_ok=True)
    server = create_server(("127.0.0.1", 8765), config=config, hub=EventHub())
    print("Whisper Web UI: http://127.0.0.1:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
