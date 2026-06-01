from pathlib import Path

from whisper_web.config import WebConfig
from whisper_web.worker import (
    CancelRegistry,
    EventHub,
    build_whisper_command,
    cancel_job,
    load_transcript_preview,
    normalize_result_files,
    parse_segment_line,
)


def test_parse_segment_line_extracts_timestamps_and_text():
    event = parse_segment_line("[00:00:01.000 --> 00:00:04.200] Xin chào Việt Nam")

    assert event == {
        "type": "segment",
        "start": "00:00:01.000",
        "end": "00:00:04.200",
        "text": "Xin chào Việt Nam",
    }


def test_parse_segment_line_accepts_minute_second_timestamps():
    event = parse_segment_line("[00:00.000 --> 00:11.000] And so, my fellow Americans")

    assert event == {
        "type": "segment",
        "start": "00:00.000",
        "end": "00:11.000",
        "text": "And so, my fellow Americans",
    }


def test_parse_segment_line_ignores_non_segment_output():
    assert parse_segment_line("Detecting language using up to the first 30 seconds") is None


def test_build_whisper_command_uses_cpu_vietnamese_defaults(tmp_path):
    config = WebConfig(
        output_dir=tmp_path / "outputs",
        model_dir=tmp_path / "models",
        ffmpeg_dir=tmp_path / "ffmpeg",
    )
    source = tmp_path / "source.wav"
    job_dir = tmp_path / "job"

    command, env = build_whisper_command(
        config,
        source_path=source,
        job_dir=job_dir,
        model="large-v3",
        language="vi",
        formats=["txt", "srt"],
    )

    assert command[:3] == [str(Path(command[0])), "-m", "whisper.transcribe"]
    assert command[command.index("--model") + 1] == "large-v3"
    assert command[command.index("--language") + 1] == "vi"
    assert command[command.index("--device") + 1] == "cpu"
    assert command[command.index("--fp16") + 1] == "False"
    assert command[command.index("--threads") + 1] == "6"
    assert command[command.index("--model_dir") + 1] == str(config.model_dir)
    assert command[command.index("--output_format") + 1] == "all"
    assert str(config.ffmpeg_dir) in env["PATH"]
    assert env["PYTHONUTF8"] == "1"


def test_event_hub_replays_existing_events_and_marks_done():
    hub = EventHub()
    hub.publish("job-1", {"type": "progress", "progress": 10})
    hub.publish("job-1", {"type": "segment", "text": "xin chào"})
    hub.close("job-1")

    assert list(hub.events_since("job-1", 0)) == [
        {"type": "progress", "progress": 10},
        {"type": "segment", "text": "xin chào"},
        {"type": "done"},
    ]


def test_normalize_result_files_renames_whisper_outputs(tmp_path):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "audio.txt").write_text("xin chao", encoding="utf-8")
    (job_dir / "audio.srt").write_text("subtitle", encoding="utf-8")
    (job_dir / "audio.json").write_text("{}", encoding="utf-8")

    normalize_result_files(job_dir, source_name="audio.wav")

    assert (job_dir / "transcript.txt").read_text(encoding="utf-8") == "xin chao"
    assert (job_dir / "transcript.srt").read_text(encoding="utf-8") == "subtitle"
    assert (job_dir / "transcript.json").read_text(encoding="utf-8") == "{}"


def test_load_transcript_preview_falls_back_to_transcript_file(tmp_path):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "transcript.txt").write_text("noi dung tu file", encoding="utf-8")

    assert load_transcript_preview(job_dir, []) == "noi dung tu file"
    assert load_transcript_preview(job_dir, ["noi dung realtime"]) == "noi dung realtime"


def test_cancel_registry_terminates_registered_process():
    registry = CancelRegistry()

    class FakeProcess:
        def __init__(self):
            self.terminated = False

        def terminate(self):
            self.terminated = True

    process = FakeProcess()
    registry.register_process("job-1", process)

    registry.cancel("job-1")

    assert registry.is_cancelled("job-1") is True
    assert process.terminated is True


def test_cancel_job_updates_metadata_and_publishes_event(tmp_path):
    from whisper_web.jobs import create_job, read_job, update_job

    config = WebConfig(output_dir=tmp_path / "outputs")
    source = tmp_path / "audio.wav"
    source.write_bytes(b"audio")
    job = create_job(config, source, model="large-v3", language="vi", formats=["txt"])
    update_job(config, job["id"], status="running", stage="transcribing")
    hub = EventHub()
    registry = CancelRegistry()

    cancelled = cancel_job(config, job["id"], hub, registry)

    assert cancelled["status"] == "cancelled"
    assert read_job(config, job["id"])["status"] == "cancelled"
    assert hub.events_since(job["id"], 0)[0]["type"] == "cancelled"
    assert registry.is_cancelled(job["id"]) is True
