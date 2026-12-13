"""Build the pinned whisper.cpp command for the desktop distribution."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

REV = "2eeeba56e9edd762b4b38467bab96c2517163158"  # v1.8.3
DEST = Path(__file__).resolve().parents[1] / "build" / "voice"


def build():
    DEST.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as folder:
        def run(*args):
            subprocess.run(args, cwd=folder, check=True)

        run("git", "init", "-q")
        run("git", "fetch", "--depth=1", "https://github.com/ggml-org/whisper.cpp.git", REV)
        run("git", "checkout", "--detach", REV)
        run("cmake", "-S", ".", "-B", "out", "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_SHARED_LIBS=OFF", "-DGGML_METAL=OFF", "-DGGML_NATIVE=OFF",
            "-DGGML_OPENMP=OFF", "-DWHISPER_BUILD_TESTS=OFF")
        run("cmake", "--build", "out", "--config", "Release", "--target", "whisper-cli",
            "--parallel", "4")
        exe = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
        binary, = (Path(folder) / "out" / "bin").rglob(exe)
        shutil.copy2(binary, DEST / exe)
        shutil.copy2(Path(folder) / "LICENSE", DEST / "whisper-LICENSE.txt")


if __name__ == "__main__":
    build()
