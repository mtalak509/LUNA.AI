"""Validate release inputs before building or staging artifacts."""

import argparse
import json
import os
import re
import shutil
import tarfile
import tomllib
from pathlib import Path

from scripts.build_standalone import ROOT, digest
from scripts.pack_npm import NAME, TARGETS, native_package_name


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]


def release_notes(tag: str, expected: str, changelog: str) -> str:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or tag != f"v{expected}":
        raise ValueError(f"Expected tag v{expected}, got {tag}")
    sections = re.split(r"^## ", changelog, flags=re.MULTILINE)
    (section,) = [s for s in sections if s.startswith(f"[{expected}]")]
    notes = section.partition("\n")[2].strip()
    if not notes:
        raise ValueError(f"Missing changelog notes for {tag}")
    return notes


def validate_package(path: Path, name: str, expected: str, publishable: bool) -> None:
    with tarfile.open(path) as archive:
        manifest = json.load(archive.extractfile("package/package.json"))
    if (
        manifest["name"] != name
        or manifest["version"] != expected
        or manifest["private"] is not (not publishable)
    ):
        raise ValueError(f"Unexpected package identity or publication mode: {path}")
    if manifest.get("repository") != {
        "type": "git",
        "url": "git+https://github.com/mtalak509/LUNA.AI.git",
    }:
        raise ValueError(f"Package repository does not match the GitHub source: {path}")
    if name == NAME:
        deps = {native_package_name(host): expected for host in TARGETS}
        if manifest["optionalDependencies"] != deps:
            raise ValueError("Launcher dependencies do not match native versions")
    else:
        (system,) = manifest["os"]
        (cpu,) = manifest["cpu"]
        target = f"{system}-{cpu}"
        if target not in TARGETS or name != native_package_name(target):
            raise ValueError(f"Wrong platform: {path}")


def checksums(directory: Path, files: list[str]) -> str:
    return "".join(f"{digest(directory / name)}  {name}\n" for name in sorted(files))


def stage(source: Path, output: Path, commit: str, expected: str, publishable: bool) -> None:
    native = output / "standalone"
    npm = output / "npm"
    native.mkdir(parents=True)
    npm.mkdir()
    for host, suffix in TARGETS.items():
        build = source / f"build-{host}"
        report = json.loads((build / "native/report.json").read_text(encoding="utf-8"))
        archive = f"luna-{expected}-{host}{suffix}"
        path = build / "native" / archive
        if (
            report["commit"] != commit
            or report["archive"] != archive
            or report["sha256"] != digest(path)
        ):
            raise ValueError(f"Wrong build or digest for {host}")
        shutil.copyfile(path, native / archive)
        # Windows npm pack drops the executable bit. Both smoke jobs use the Linux launcher.
        names = [native_package_name(host)]
        if host == "linux-x64":
            names.append(NAME)
        for name in names:
            package = build / "npm" / f"{name}-{expected}.tgz"
            validate_package(package, name, expected, publishable)
            shutil.copyfile(package, npm / package.name)
    for directory in (native, npm):
        hashes = checksums(directory, [p.name for p in directory.iterdir()])
        (directory / "SHA256SUMS").write_text(hashes, encoding="ascii", newline="\n")
    (npm / "commit").write_text(commit, encoding="ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "stage"])
    args = parser.parse_args()
    tag = os.environ.get("RELEASE_TAG", "")
    expected = version()
    if tag:
        notes = release_notes(tag, expected, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        if args.action == "stage":
            Path("notes.md").write_text(notes + "\n", encoding="utf-8")
    if args.action == "stage":
        stage(Path("builds"), Path("release"), os.environ["GITHUB_SHA"], expected, bool(tag))


if __name__ == "__main__":
    main()
