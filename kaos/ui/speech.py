"""Optional offline dictation. Desk accepts PCM only on its token-protected loopback endpoint."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

RATE = 16000
MAX_BYTES = 2 * RATE * 60

MODEL_SHA256 = "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21"
MODEL_SIZE = 77_691_713
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin"
_download_lock = threading.Lock()


def _cli() -> str | None:
    if override := os.getenv("KAOS_WHISPER_CLI"):
        return shutil.which(override)
    if hasattr(sys, "_MEIPASS"):
        name = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
        bundled = Path(sys._MEIPASS) / "voice" / name
        if bundled.is_file():
            return str(bundled)
    return shutil.which("whisper-cli")


def _default_model() -> Path:
    return Path(os.getenv("KAOS_HOME") or Path.home() / ".kaos") / "voice" / "ggml-tiny.bin"


def can_install() -> bool:
    return bool(_cli() and not os.getenv("KAOS_WHISPER_MODEL") and not _default_model().exists())


def install_model() -> None:
    """Download data only, on explicit request. Verify before making it available."""
    import httpx
    with _download_lock:
        if not can_install():
            if engine():
                return
            raise ValueError("No local Whisper installation found.")
        model = _default_model()
        model.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        try:
            with tempfile.TemporaryDirectory(dir=model.parent) as folder:
                temp = Path(folder) / "download"
                with httpx.stream("GET", MODEL_URL, follow_redirects=True, timeout=60) as response:
                    response.raise_for_status()
                    with temp.open("wb") as dest:
                        for chunk in response.iter_bytes(65536):
                            if dest.tell() + len(chunk) > MODEL_SIZE:
                                raise ValueError("Unexpected voice model size.")
                            digest.update(chunk)
                            dest.write(chunk)
                if digest.hexdigest() != MODEL_SHA256:
                    raise ValueError("Speech model verification failed. Try again.")
                temp.replace(model)
        except (OSError, httpx.HTTPError) as exc:
            raise ValueError("Cannot download the speech model. Check network and disk space.") from exc


def engine() -> tuple[str, Path] | None:
    executable = _cli()
    model = Path(os.getenv("KAOS_WHISPER_MODEL") or _default_model()).expanduser()
    return (executable, model) if executable and model.is_file() else None


def transcribe(pcm: bytes) -> str:
    config = engine()
    if not config:
        raise ValueError("Configure whisper-cli and KAOS_WHISPER_MODEL to dictate offline.")
    if not RATE // 2 <= len(pcm) <= MAX_BYTES or len(pcm) % 2:
        raise ValueError("Record between a quarter second and one minute of speech.")
    cli, model = config
    with tempfile.TemporaryDirectory(prefix="kaos-voice-") as folder:
        audio = Path(folder) / "voice.wav"
        with wave.open(str(audio), "wb") as dest:
            dest.setparams((1, 2, RATE, 0, "NONE", ""))
            dest.writeframes(pcm)
        try:
            result = subprocess.run([cli, "-m", str(model), "-f", str(audio),
                                     "-nt", "-np", "-l", "auto"],
                                    timeout=90, capture_output=True, text=True)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Local speech recognition could not finish.") from exc
        if result.returncode:
            raise ValueError("Check your Whisper model and whisper-cli installation.")
        text = result.stdout.strip()
        if not text or text == "[BLANK_AUDIO]":
            raise ValueError("No speech detected. Try again.")
        return text
