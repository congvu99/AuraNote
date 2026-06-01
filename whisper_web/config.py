from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class WebConfig:
    output_dir: Path = PROJECT_ROOT / "outputs" / "web"
    model_dir: Path = PROJECT_ROOT / "outputs" / "models"
    ffmpeg_dir: Path = PROJECT_ROOT / ".tools" / "ffmpeg-8.1.1-essentials_build" / "bin"
    default_model: str = "large-v3"
    default_language: str = "vi"
    default_task: str = "transcribe"
    default_device: str = "cpu"
    default_threads: int = 6
