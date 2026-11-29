"""Publish Munshi to a Hugging Face Space as a public demo.

    uv run --with huggingface_hub python scripts/deploy_space.py --space <your-hf-name>/munshi
    uv run --with huggingface_hub python scripts/deploy_space.py --space <your-hf-name>/munshi --dry-run

It creates the Space (Gradio SDK, free CPU) if needed, uploads the app, and sets its settings: your
SARVAM_API_KEY from .env as a SECRET (never uploaded as a file), and the demo settings below as variables.
Log in first with a write token: `uv run --with huggingface_hub hf auth login`, or set HF_TOKEN.

--dry-run only builds the folder that would be uploaded (in deploy/huggingface/build) and prints the
settings, with the key masked. Nothing is contacted.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPACE_FILES = ROOT / "deploy" / "huggingface"
BUILD = SPACE_FILES / "build"

# Public-demo settings. The limits bound what strangers can spend of your Sarvam credit.
VARIABLES = {
    "BRAIN": "sarvam",
    "STT_PROVIDER": "sarvam",
    "TTS_PROVIDER": "sarvam",
    "DEMO_MAX_PER_HOUR": "20",
    "DEMO_MAX_PER_DAY": "300",
    "DEMO_NOTICE": "Public demo: data resets when the app restarts. Please do not enter real financial details.",
    "LOG_LEVEL": "INFO",
}


def build() -> Path:
    """The folder the Space receives: the app package, the entry point, its README and requirements."""
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    shutil.copytree(ROOT / "app", BUILD / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("README.md", "space_app.py"):
        shutil.copy(SPACE_FILES / name, BUILD / name)
    # Exact versions from uv.lock, so the Space runs what the tests ran.
    reqs = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project",
                           "--format", "requirements-txt"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    (BUILD / "requirements.txt").write_text(reqs, encoding="utf-8")
    return BUILD


def read_key() -> str | None:
    from dotenv import dotenv_values
    return (dotenv_values(ROOT / ".env").get("SARVAM_API_KEY") or "").strip() or None


def direct_url(space: str) -> str:
    owner, name = space.split("/", 1)
    return f"https://{owner.lower()}-{name.lower().replace('_', '-').replace('.', '-')}.hf.space"


def main(argv=None, api=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--space", required=True, help="owner/name, e.g. bishnu/munshi")
    ap.add_argument("--dry-run", action="store_true", help="build the folder and print the settings only")
    args = ap.parse_args(argv)
    if args.space.count("/") != 1:
        print("--space must look like owner/name")
        return 2

    folder = build()
    key = read_key()
    print(f"built {folder}  ({sum(1 for _ in folder.rglob('*') if _.is_file())} files)")
    for k, v in VARIABLES.items():
        print(f"  variable {k}={v}")
    print(f"  secret   SARVAM_API_KEY={'*' * 8 if key else '(missing: set it in .env, or in the Space settings)'}")
    if args.dry_run:
        print("dry run: nothing uploaded")
        return 0

    if api is None:
        from huggingface_hub import HfApi
        api = HfApi()
    api.create_repo(args.space, repo_type="space", space_sdk="gradio", exist_ok=True)
    for k, v in VARIABLES.items():
        api.add_space_variable(args.space, k, v)
    if key:
        api.add_space_secret(args.space, "SARVAM_API_KEY", key)
    api.upload_folder(repo_id=args.space, repo_type="space", folder_path=str(folder),
                      commit_message="Deploy Munshi", delete_patterns=["app/**", "*.py", "requirements.txt"])
    print(f"\nuploaded. The Space builds for a few minutes; watch it at https://huggingface.co/spaces/{args.space}")
    print(f"Share the direct link (the microphone works there): {direct_url(args.space)}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
