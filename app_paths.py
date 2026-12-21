"""
Central path resolution for DMSim.

Works in both development mode and as a PyInstaller frozen bundle.

Usage in any module:
    from app_paths import APP_ROOT

APP_ROOT is always the DMSim project root directory — the folder that contains
`actors/`, `spells/`, `App/`, `model/`, etc.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path


def _compute_app_root() -> Path:
    if getattr(sys, 'frozen', False):
        # PyInstaller: all bundled files are extracted to sys._MEIPASS
        return Path(sys._MEIPASS)
    # Development: this file lives at <repo_root>/app_paths.py
    return Path(__file__).resolve().parent


APP_ROOT = _compute_app_root()


def atomic_write(path, data: bytes):
    """Replace only after a complete write, keeping the prior file alongside it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def stage(target, write):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                write(stream)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                os.replace(temp, target)
            finally:
                stream.close()
                temp.unlink(missing_ok=True)

    if path.is_file():
        with path.open('rb') as previous:
            stage(path.with_name(path.name + '.bak'),
                  lambda out: shutil.copyfileobj(previous, out))
    stage(path, lambda out: out.write(data))

def initialize_campaign(bundle: Path, destination: Path):
    """Seed writable data once, leaving any existing user files untouched."""
    for folder in ("actors/savedObjs", "spells", "App/Maps"):
        source = bundle / folder
        for original in source.rglob("*"):
            if not original.is_file() or original.suffix == ".bak":
                continue
            target = destination / original.relative_to(bundle)
            if not target.exists():
                atomic_write(target, original.read_bytes())
    return destination


# Source installations keep using their existing paths. Installed copies can run
# from a read-only directory and retain saves when the bundle is replaced.
DATA_ROOT = APP_ROOT
if getattr(sys, "frozen", False):
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    DATA_ROOT = initialize_campaign(APP_ROOT, base / "DMSim" / "Campaign")
