"""Capture reproducible Milestone 1 baseline environment and dataset metadata.

Does NOT read `.env`, connect to production services, or load ML model weights.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata as md
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = Path(__file__).resolve().parent

KEY_PACKAGES = (
    "fastapi",
    "numpy",
    "openai",
    "pgvector",
    "psycopg",
    "psycopg-binary",
    "pydantic",
    "pydantic-settings",
    "pypdf",
    "pytest",
    "scikit-learn",
    "scipy",
    "sentence-transformers",
    "torch",
    "transformers",
)

TRACKED_HF_MODELS = (
    "sentence-transformers/all-MiniLM-L6-v2",
    "cross-encoder/ms-marco-MiniLM-L-6-v2",
)


def _run(cmd: list[str]) -> str | None:
    try:
        return subprocess.check_output(
            cmd,
            cwd=REPO_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return None


def _package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for pkg in KEY_PACKAGES:
        try:
            versions[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            versions[pkg] = None
    return versions


def _cached_models() -> dict[str, dict]:
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub"
    out: dict[str, dict] = {}
    for model_id in TRACKED_HF_MODELS:
        snap_dir = hub_dir / f"models--{model_id.replace('/', '--')}" / "snapshots"
        snapshots = (
            sorted(p.name for p in snap_dir.iterdir() if p.is_dir())
            if snap_dir.is_dir()
            else []
        )
        out[model_id] = {
            "cached": bool(snapshots),
            "revisions": snapshots,
        }
    return out


def _dataset_stats(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    filenames = sorted(
        {
            source["filename"]
            for item in data
            for source in item.get("expected_sources", [])
        }
    )
    multi_source_count = sum(
        1
        for item in data
        if sum(len(s.get("pages", [])) for s in item.get("expected_sources", [])) > 1
    )
    present_pdfs = {
        f: any(REPO_ROOT.rglob(f)) for f in filenames
    }
    return {
        "file": str(path.relative_to(REPO_ROOT)),
        "question_count": len(data),
        "multi_page_or_multi_source_count": multi_source_count,
        "referenced_filenames": filenames,
        "source_pdfs_present_in_repo": present_pdfs,
    }


def _postgres_probe() -> dict:
    pg_ext_dir = Path("/opt/homebrew/opt/postgresql@17/share/postgresql@17/extension")
    vector_files = (
        sorted(p.name for p in pg_ext_dir.glob("vector*"))
        if pg_ext_dir.is_dir()
        else []
    )
    return {
        "psql_path": shutil.which("psql"),
        "pg_ctl_path": shutil.which("pg_ctl"),
        "docker_path": shutil.which("docker"),
        "pg_isready": _run(["pg_isready"]),
        "homebrew_pg17_pgvector_files": vector_files,
    }


def _relative_or_basename(path_str: str) -> str:
    try:
        return str(Path(path_str).resolve().relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return Path(path_str).name


def build_manifest() -> dict:
    mem_bytes = _run(["sysctl", "-n", "hw.memsize"])
    return {
        "schema_version": 1,
        "milestone": "1-reproducible-baseline",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "git": {
            "branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
            "head": _run(["git", "rev-parse", "HEAD"]),
        },
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_brand": _run(["sysctl", "-n", "machdep.cpu.brand_string"]),
            "memory_bytes": int(mem_bytes) if mem_bytes and mem_bytes.isdigit() else None,
        },
        "runtime": {
            "python_executable": _relative_or_basename(sys.executable),
            "python_version": sys.version,
            "packages": _package_versions(),
        },
        "models": _cached_models(),
        "database_environment": _postgres_probe(),
        "existing_datasets": [
            _dataset_stats(EVAL_DIR / "questions.json"),
            _dataset_stats(EVAL_DIR / "questions_single_layer.json"),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "benchmarks" / "baseline" / "environment.json",
    )
    args = parser.parse_args()

    manifest = build_manifest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
