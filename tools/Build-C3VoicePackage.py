"""Build a Windows x64 voice-only mod folder from a verified retail voice pak."""

import argparse
import hashlib
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from c3_native_package import MOD_NAME, verify_pak


ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "ggml-base.en-q5_1.bin": "4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f",
    "ggml-small.en-q5_1.bin": "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30",
}
TARGETS = ("win-x64", "vulkan/win-x64")
REQUIRED = {"ggml-base-whisper.dll", "ggml-cpu-whisper.dll", "ggml-whisper.dll", "whisper.dll"}
VERSION = ET.parse(ROOT / "Directory.Build.props").findtext(".//Version")
NOTICES = {
    "dotnet-LICENSE.txt", "dotnet-ThirdPartyNotices.txt", "Microsoft.Extensions.AI.txt",
    "NAudio-2.2.1.txt", "OpenAI-Whisper.txt", "whisper.cpp.txt", "Whisper.net-1.9.1.txt",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(project, directory, work):
    subprocess.run(
        ["dotnet", "publish", str(project), "-c", "Release", "-r", "win-x64", "--self-contained",
         "true", "--artifacts-path", str(work / "obj"), "--disable-build-servers", "-o", str(directory)],
        cwd=ROOT, check=True, timeout=300,
    )


def install_notices(archive, output):
    output.mkdir()
    with ZipFile(archive) as source:
        for name in sorted(NOTICES):
            notice = PurePosixPath("Licenses") / name
            try:
                contents = source.read(str(notice))
            except KeyError:
                contents = source.read(str(PurePosixPath(MOD_NAME) / notice))
            (output / name).write_bytes(contents)


def build(args):
    if args.version != VERSION:
        raise ValueError(f"Version must match the executable version {VERSION}.")
    package = args.output.resolve()
    work = args.work.resolve()
    if package.name != MOD_NAME or package.exists():
        raise ValueError(f"Output must be a new {MOD_NAME} folder: {package}")
    if work.exists() or package.is_relative_to(work) or work.is_relative_to(package):
        raise ValueError("Use a new scratch folder apart from the final package.")

    native = args.native_package.resolve()
    pak = native / "Paks/MechWarriorC3.pak"
    metadata = native / "mod.json"
    if args.native_sha256.lower() == "4a9c3646864b218474455c095cf3ada61b0c0eee2b28977afdd2721793529cd5":
        raise ValueError("Old 0.1.3/0.1.5 bridge. Cook the current graph in the editor first.")
    if digest(pak) != args.native_sha256.lower():
        raise ValueError("The cooked voice pak does not match the verified native release.")
    verify_pak(args.unreal_pak, pak)
    manifest = json.loads(metadata.read_text(encoding="utf-8-sig"))
    manifest.update(
        displayName="C3 - Standalone",
        version=args.version,
        description="Offline English push-to-talk voice orders for your lance in single-player MW5 Mercenaries.",
        author="Dwemer Dynamics",
    )
    for model, expected in MODELS.items():
        if digest(args.models / model) != expected:
            raise ValueError(f"Unexpected voice model checksum for {model}")

    work.mkdir(parents=True)
    speech = work / "speech-publish"
    lifecycle = work / "lifecycle-publish"
    publish(ROOT / "speech/C3.Speech.csproj", speech, work)
    publish(ROOT / "lifecycle/C3.Lifecycle.csproj", lifecycle, work)
    for runtime in ("coreclr.dll", "hostpolicy.dll", "hostfxr.dll", "System.Private.CoreLib.dll"):
        if digest(speech / runtime) != digest(lifecycle / runtime):
            raise ValueError(f"The shared self-contained .NET runtime differs at {runtime}.")

    stage = work / MOD_NAME
    output_speech = stage / "Speech"
    shutil.copytree(speech, output_speech, ignore=shutil.ignore_patterns("*.pdb", "runtimes"))
    for target in TARGETS:
        origin = speech / "runtimes" / target
        expected = REQUIRED | ({"ggml-vulkan-whisper.dll"} if target.startswith("vulkan/") else set())
        actual = {path.name for path in origin.iterdir() if path.is_file()}
        if actual != expected:
            raise ValueError(f"Check the native runtime inventory for {target}: {sorted(actual)}")
        shutil.copytree(origin, output_speech / "runtimes" / target)
    for suffix in (".exe", ".dll", ".deps.json", ".runtimeconfig.json"):
        shutil.copy2(lifecycle / ("C3.Lifecycle" + suffix), output_speech)
    (output_speech / "Models").mkdir()
    for model in MODELS:
        shutil.copy2(args.models / model, output_speech / "Models" / model)
        if digest(output_speech / "Models" / model) != MODELS[model]:
            raise ValueError(f"Staged model failed verification: {model}")
    for name in ("README.txt", "C3 Diagnostics.cmd"):
        shutil.copy2(ROOT / "lifecycle" / name, stage)
    (stage / "mod.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (stage / "Paks").mkdir()
    shutil.copy2(pak, stage / "Paks")
    install_notices(args.licenses_from, stage / "Licenses")
    package.parent.mkdir(parents=True, exist_ok=True)
    stage.rename(package)
    print(package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-package", type=Path, required=True)
    parser.add_argument("--native-sha256", required=True)
    parser.add_argument("--unreal-pak", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--licenses-from", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--version", required=True)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
