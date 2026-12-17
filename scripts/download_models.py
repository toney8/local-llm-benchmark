"""Download the benchmark's models one by one into the oMLX model folder.

Stops before a download that would leave less than --min-free-gb. Never deletes anything.
Finished folders are skipped, so the script can be run again after an interruption.
"""
import argparse
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

REPOS = [
    "z-lab/Qwen3.5-9B-DFlash", "mlx-community/Qwen3.5-9B-MLX-4bit",
    "z-lab/gemma-4-26B-A4B-it-DFlash", "lmstudio-community/gemma-4-26B-A4B-it-MLX-4bit",
    "lmstudio-community/GLM-4.7-Flash-MLX-4bit", "lmstudio-community/GLM-4.7-Flash-MLX-6bit",
    "incoai/Inkling-2-Mini-DFlash2", "lmstudio-community/Inkling-2-Mini-MLX-4bit",
    "incoai/Flint-DFlash2", "lmstudio-community/flint-v1.1-GGUF:flint-v1.1-Q4_K_M.gguf",
    "incoai/Muse-Glimmer-30B-DFlash2", "mlx-community/Muse-Glimmer-30B-4bit",
]


def repo_info(repo: str) -> dict:
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true", timeout=30) as response:
        return json.load(response)


def complete(folder: Path, files: dict[str, int]) -> bool:
    return all((folder / name).exists() and (folder / name).stat().st_size == size for name, size in files.items())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models-dir", type=Path, default=Path.home() / ".omlx" / "models")
    ap.add_argument("--min-free-gb", type=float, default=100)
    ap.add_argument("--lock", type=Path, default=Path("configs/model_revisions.json"))
    ap.add_argument("repos", nargs="*", default=REPOS, help="owner/name, or owner/name:file for a single file")
    args = ap.parse_args()
    revisions = json.loads(args.lock.read_text()) if args.lock.exists() else {}
    failed = []
    for spec in args.repos or REPOS:
        repo, _, single = spec.partition(":")
        info, folder = repo_info(repo), args.models_dir / repo
        files = {s["rfilename"]: s.get("size") or 0 for s in info["siblings"] if single in ("", s["rfilename"])}
        if not files:
            print(f"FAILED {spec}: no such file", flush=True)
            failed.append(spec)
            continue
        if not complete(folder, files):
            need, free = sum(files.values()) / 1e9, shutil.disk_usage(args.models_dir).free / 1e9
            if free - need < args.min_free_gb:
                print(f"STOP {repo}: needs {need:.1f} GB, {free:.1f} GB free", flush=True)
                return 2
            print(f"GET {repo} {need:.1f} GB ({free:.0f} GB free)", flush=True)
            code = subprocess.run(["uvx", "--from", "huggingface_hub", "hf", "download", repo, *([single] if single else []), "--revision", info["sha"],
                                   "--local-dir", str(folder), "--quiet"]).returncode
            if code or not complete(folder, files):
                print(f"FAILED {repo} (exit {code})", flush=True)
                failed.append(repo)
                continue
        revisions[spec] = {"revision": info["sha"], "bytes": sum(files.values())}
        args.lock.write_text(json.dumps(revisions, indent=1, sort_keys=True) + "\n")
        print(f"OK {spec}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
