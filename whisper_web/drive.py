import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable


DRIVE_DOWNLOAD_URL = "https://drive.google.com/uc?export=download&id={file_id}"


def extract_drive_file_id(link: str) -> str:
    parsed = urllib.parse.urlparse(link.strip())
    if "drive.google.com" not in parsed.netloc:
        raise ValueError("Link Google Drive khong hop le")

    query = urllib.parse.parse_qs(parsed.query)
    if query.get("id", [""])[0]:
        return query["id"][0]

    match = re.search(r"/file/d/([^/]+)", parsed.path)
    if match:
        return match.group(1)

    raise ValueError("Khong tim thay file id trong link Google Drive")


def filename_from_content_disposition(header: str | None) -> str | None:
    if not header:
        return None

    utf8_match = re.search(r"filename\*=UTF-8''([^;]+)", header, flags=re.IGNORECASE)
    if utf8_match:
        return Path(urllib.parse.unquote(utf8_match.group(1))).name

    plain_match = re.search(r'filename="([^"]+)"', header, flags=re.IGNORECASE)
    if plain_match:
        return Path(plain_match.group(1)).name

    return None


def _safe_download_name(name: str | None) -> str:
    cleaned = Path(name or "google-drive-file").name.strip()
    return cleaned or "google-drive-file"


def download_public_drive_file(
    link: str,
    destination_dir: Path,
    *,
    opener: Callable[[str], object] = urllib.request.urlopen,
    progress_callback: Callable[[dict], None] | None = None,
    chunk_size: int = 1024 * 1024,
) -> Path:
    file_id = extract_drive_file_id(link)
    url = DRIVE_DOWNLOAD_URL.format(file_id=urllib.parse.quote(file_id))
    destination_dir.mkdir(parents=True, exist_ok=True)

    with opener(url) as response:
        content_type = response.headers.get("Content-Type", "")
        if "text/html" in content_type.lower():
            raise ValueError("Google Drive link chua cong khai hoac khong cho tai truc tiep")

        filename = _safe_download_name(
            filename_from_content_disposition(response.headers.get("Content-Disposition"))
        )
        target = destination_dir / filename
        total_header = response.headers.get("Content-Length")
        total = int(total_header) if total_header and total_header.isdigit() else None
        downloaded = 0

        with target.open("wb") as output:
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                output.write(chunk)
                downloaded += len(chunk)
                if progress_callback is not None:
                    percent = int(downloaded * 100 / total) if total else 0
                    progress_callback(
                        {"downloaded": downloaded, "total": total, "percent": min(percent, 100)}
                    )

        if downloaded == 0:
            target.unlink(missing_ok=True)
            raise ValueError("File Google Drive tai ve rong")
        return target
