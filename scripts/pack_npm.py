"""Prepare npm tarballs from a trusted standalone build directory."""

import argparse
import json
import shutil
import subprocess
import tarfile
import tomllib
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_standalone import ROOT, check_member, digest, inventory

NAME = "luna-core"
TARGETS = {"linux-x64": ".tar.gz", "win32-x64": ".zip"}


def native_package_name(target: str) -> str:
    # npm flags the win32-x64 suffix as spam. Keep win32 for Node platform checks.
    suffix = "windows-x64" if target == "win32-x64" else target
    return f"{NAME}-{suffix}"


def unpack(source: Path, dest: Path, version: str) -> str:
    report = json.loads((source / "report.json").read_text(encoding="utf-8"))
    names = {f"luna-{version}-{target}{ext}": target for target, ext in TARGETS.items()}
    name = report["archive"]
    if name not in names:
        raise ValueError(f"Expected a supported standalone archive for {version}")
    archive = source / name
    if digest(archive) != report["sha256"]:
        raise ValueError("Archive SHA-256 differs from report.json")
    target = names[name]
    windows = target == "win32-x64"
    dest.mkdir()
    if windows:
        with ZipFile(archive) as zipped:
            for member_name in zipped.namelist():
                check_member(member_name.rstrip("/"))
            zipped.extractall(dest)
    else:
        with tarfile.open(archive, "r:gz") as bundle:
            for member in bundle:
                check_member(member.name)
                if not (member.isfile() or member.isdir() or member.issym()):
                    raise ValueError(f"Unexpected archive entry: {member.name}")
            bundle.extractall(dest, filter="data")

    payload = dest / "luna"
    inventory(payload, windows)
    # npm omits symbolic links. Materialize validated in-tree library aliases.
    for path in payload.rglob("*"):
        if path.is_symlink():
            original = path.resolve(strict=True)
            path.unlink()
            shutil.copy2(original, path)
    (metadata,) = (payload / "_internal").glob("luna_agent-*.dist-info/METADATA")
    info = BytesParser().parsebytes(metadata.read_bytes(), headersonly=True)
    if info["Name"] != "luna-agent" or info["Version"] != version:
        raise ValueError("Bundled luna-agent metadata does not match the package")
    return target


def npm_pack(directory: Path, output: Path, manifest: dict) -> None:
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("Install Node.js and npm before packing LUNA")
    shutil.copyfile(ROOT / "LICENSE", directory / "LICENSE")
    (directory / "package.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    result = subprocess.run(
        [npm, "pack", "--json", "--offline", "--ignore-scripts", "--pack-destination", str(output)],
        cwd=directory,
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    (record,) = json.loads(result.stdout)
    expected = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
    actual = {item["path"] for item in record["files"]}
    if actual != expected:
        raise ValueError(f"Unexpected npm pack contents: {sorted(expected ^ actual)}")
    print(record["filename"])


def pack(source: Path, output: Path, version: str, *, publishable: bool = False) -> None:
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp).resolve()
        native = work / "native"
        target = unpack(source, native, version)
        system, cpu = target.split("-")
        launcher = work / "launcher"
        (launcher / "bin").mkdir(parents=True)
        entry = launcher / "bin/luna.cjs"
        shutil.copyfile(ROOT / "npm/luna.cjs", entry)
        entry.chmod(0o755)
        dist = work / "dist"
        dist.mkdir()
        common = {
            "version": version,
            "license": "MIT",
            "private": not publishable,
            "repository": {"type": "git", "url": "git+https://github.com/mtalak509/LUNA.AI.git"},
        }
        npm_pack(
            native,
            dist,
            {
                **common,
                "name": native_package_name(target),
                "os": [system],
                "cpu": [cpu],
                "files": ["luna"],
            },
        )
        npm_pack(
            launcher,
            dist,
            {
                **common,
                "name": NAME,
                "bin": {"luna": "bin/luna.cjs"},
                "files": ["bin"],
                "optionalDependencies": {native_package_name(key): version for key in TARGETS},
            },
        )
        dist.rename(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="024 output directory containing report.json")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/npm")
    parser.add_argument("--publishable", action="store_true", help="Prepare a release candidate")
    args = parser.parse_args()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pack(args.source, args.output, project["project"]["version"], publishable=args.publishable)


if __name__ == "__main__":
    main()
