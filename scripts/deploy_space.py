"""Publish Munshi to a Hugging Face Space as a public demo.

    uv run --with huggingface_hub python scripts/deploy_space.py --space <your-hf-name>/<space-name>
    uv run --with huggingface_hub python scripts/deploy_space.py --dry-run      # HF_SPACE=owner/name in .env

It uses the Space if it already exists (one made on huggingface.co with the Gradio SDK is fine: its template
app.py is replaced) and creates it otherwise. It uploads the app and sets the Space's settings: your
SARVAM_API_KEY from .env as a SECRET (never uploaded as a file), and the demo settings below as variables.
Log in first with a write token: `uv run --with huggingface_hub hf auth login`, or set HF_TOKEN.

--dry-run only builds the folder that would be uploaded (in deploy/huggingface/build) and prints the
settings, with the key masked. Nothing is contacted.
"""
import argparse
import shutil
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
    # 0 = no limit. Off for the finale demo, so the judges never meet a "try again later"; set them back
    # (120 an hour, 300 a day, 60 sample books an hour) when the link is shared widely again.
    "DEMO_MAX_PER_HOUR": "0",
    "DEMO_MAX_PER_DAY": "0",
    "DEMO_MAX_SAMPLES_PER_HOUR": "0",
    "DEMO_NOTICE": "Public demo: please do not enter real financial details.",   # + "data resets" without DATABASE_URL
    "DEMO_DATA": "new_users",       # each new visitor's book starts with four weeks of sample entries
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
    (BUILD / "requirements.txt").write_text(space_requirements(), encoding="utf-8")
    return BUILD


def _env(name: str) -> str | None:
    from dotenv import dotenv_values
    return (dotenv_values(ROOT / ".env").get(name) or "").strip() or None


def space_requirements() -> str:
    """The app's DIRECT dependencies with their minimum versions, from pyproject.toml - not the exact pins in
    uv.lock. A Space installs them next to its own Gradio, on whatever Python version it picks (it built on 3.10
    even when asked for 3.11), and exact pins made for one Python version can fail on another."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib                                   # Python 3.11+
        deps = tomllib.loads(text)["project"]["dependencies"]
    except ImportError:                                  # older Python: read the one list we need
        import re
        block = re.search(r"^dependencies\s*=\s*\[(.*?)^\]", text, flags=re.S | re.M).group(1)
        deps = re.findall(r'"([^"]+)"', block)
    return ("# Direct dependencies of the app (from pyproject.toml); pip chooses versions that fit the Space's\n"
            "# Python and its Gradio.\n" + "\n".join(deps) + "\n")


def read_key() -> str | None:
    return _env("SARVAM_API_KEY")


def direct_url(space: str) -> str:
    owner, name = space.split("/", 1)
    return f"https://{owner.lower()}-{name.lower().replace('_', '-').replace('.', '-')}.hf.space"


def main(argv=None, api=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--space", help="owner/name, e.g. bishnu/munshi (default: HF_SPACE in .env)")
    ap.add_argument("--dry-run", action="store_true", help="build the folder and print the settings only")
    args = ap.parse_args(argv)
    args.space = (args.space or _env("HF_SPACE") or "").strip().strip("/")
    for prefix in ("https://huggingface.co/spaces/", "huggingface.co/spaces/"):   # a pasted Space URL is fine
        if args.space.startswith(prefix):
            args.space = args.space[len(prefix):]
    if args.space.count("/") != 1:
        print("Name the Space as owner/name: --space <your-hf-name>/<space-name>, or HF_SPACE=... in .env")
        return 2

    folder = build()
    key = read_key()
    print(f"Space: {args.space}")
    print(f"built {folder}  ({sum(1 for _ in folder.rglob('*') if _.is_file())} files)")
    for k, v in VARIABLES.items():
        print(f"  variable {k}={v}")
    print(f"  secret   SARVAM_API_KEY={'*' * 8 if key else '(missing: set it in .env, or in the Space settings)'}")
    print("  secret   GEOAPIFY_API_KEY: set it in the Space settings only; without it \"how far\" questions are off")
    print("  secret   DATABASE_URL: set it in the Space settings only (never uploaded); without it the books "
          "are on the Space's disk and reset on restart")
    if args.dry_run:
        print("dry run: nothing uploaded")
        return 0

    if api is None:
        from huggingface_hub import HfApi
        api = HfApi()
    if api.repo_exists(args.space, repo_type="space"):
        print(f"using your existing Space {args.space}")
    else:
        api.create_repo(args.space, repo_type="space", space_sdk="gradio")
        print(f"created the Space {args.space}")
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
