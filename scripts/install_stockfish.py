"""Install the official Stockfish 19 release for this platform."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path


RELEASE_API = (
    "https://api.github.com/repos/official-stockfish/Stockfish/"
    "releases/tags/sf_19"
)

ASSETS = {
    ("Linux", "x86_64"): "stockfish-linux-x86-64-universal.tar.gz",
    ("Linux", "amd64"): "stockfish-linux-x86-64-universal.tar.gz",
    ("Linux", "aarch64"): "stockfish-linux-arm64-universal.tar.gz",
    ("Linux", "arm64"): "stockfish-linux-arm64-universal.tar.gz",
    ("Linux", "riscv64"): "stockfish-linux-riscv64-universal.tar.gz",
    ("Darwin", "x86_64"): "stockfish-macos-universal.tar.gz",
    ("Darwin", "arm64"): "stockfish-macos-universal.tar.gz",
}


def download(url: str, destination: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Sacrifice-bot-installer/1.0"},
    )
    with urllib.request.urlopen(request) as response, destination.open("wb") as output:
        shutil.copyfileobj(response, output)


def select_asset() -> tuple[str, str]:
    key = (platform.system(), platform.machine().lower())
    asset_name = ASSETS.get(key)
    if asset_name is None:
        raise RuntimeError(f"Unsupported platform: {key[0]} {key[1]}")

    request = urllib.request.Request(
        RELEASE_API,
        headers={"User-Agent": "Sacrifice-bot-installer/1.0"},
    )
    with urllib.request.urlopen(request) as response:
        release = json.load(response)

    for asset in release["assets"]:
        if asset["name"] == asset_name:
            digest = asset["digest"]
            if not digest or not digest.startswith("sha256:"):
                raise RuntimeError(f"Release asset has no SHA-256 digest: {asset_name}")
            return asset["browser_download_url"], digest.removeprefix("sha256:")
    raise RuntimeError(f"Official release asset not found: {asset_name}")


def find_stockfish(root: Path) -> Path:
    candidates = [
        path
        for path in root.rglob("*")
        if path.is_file() and "stockfish" in path.name.lower()
    ]
    if not candidates:
        raise RuntimeError("The release archive contained no Stockfish binary")

    preferred = [
        path
        for path in candidates
        if path.name.lower() in (
            "stockfish",
            "stockfish-ubuntu-x86-64",
            "stockfish-ubuntu-arm64",
            "stockfish-macos-universal",
        )
    ]
    return preferred[0] if preferred else candidates[0]


def install(target: Path) -> None:
    url, expected_sha256 = select_asset()
    target.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temporary:
        temporary_path = Path(temporary)
        archive = temporary_path / "stockfish.tar.gz"
        download(url, archive)

        actual_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
        if actual_sha256 != expected_sha256:
            raise RuntimeError(
                "SHA-256 mismatch: "
                f"expected {expected_sha256}, got {actual_sha256}"
            )

        extract_root = temporary_path / "extracted"
        extract_root.mkdir()
        with tarfile.open(archive, "r:*") as tar:
            tar.extractall(extract_root, filter="data")

        source = find_stockfish(extract_root)
        if target.exists() or target.is_symlink():
            target.unlink()
        shutil.copy2(source, target)
        target.chmod(target.stat().st_mode | 0o111)

    print(f"Installed official Stockfish 19 to {target}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--target",
        type=Path,
        default=Path("engine/stockfish"),
    )
    args = parser.parse_args()
    install(args.target)


if __name__ == "__main__":
    main()
