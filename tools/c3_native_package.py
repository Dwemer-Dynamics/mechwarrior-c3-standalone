"""Validate the layout of a cooked Standalone pak before distributing it."""

import re
import subprocess
from pathlib import Path


MOD_NAME = "MechWarriorC3"
GAME_MOUNT = "../../../MW5Mercs/"
PLUGIN = f"Plugins/{MOD_NAME}"
PACKAGE_CONTENTS = {
    f"Config/Input/{MOD_NAME}Input.ini",
    f"Config/Tags/{MOD_NAME}Tags.ini",
    f"{PLUGIN}/AssetRegistry.bin",
    f"{PLUGIN}/Content/Runtime/BP_C3LocalVoiceBridge.uasset",
    f"{PLUGIN}/Content/Runtime/BP_C3LocalVoiceBridge.uexp",
    f"{PLUGIN}/Content/Runtime/C3LocalVoiceBridgeRegistration.uasset",
    f"{PLUGIN}/Content/Runtime/C3LocalVoiceBridgeRegistration.uexp",
}


def verify_pak(unreal_pak: Path, pak: Path):
    listing = subprocess.run(
        [str(unreal_pak.resolve(strict=True)), str(pak.resolve(strict=True)), "-List"],
        check=True, capture_output=True, text=True, errors="replace",
    ).stdout
    mount = re.findall(r"^LogPakFile: Display: Mount point (.+)$", listing, re.MULTILINE)
    if mount != [GAME_MOUNT]:
        raise ValueError(f"Expected the MW5 game-root mount {GAME_MOUNT}; found {mount!r}.")
    entries = re.findall(r'^LogPakFile: Display: "([^"]+)" offset:', listing, re.MULTILINE)
    if len(entries) != len(PACKAGE_CONTENTS) or set(entries) != PACKAGE_CONTENTS:
        raise ValueError(
            f"Unexpected native package contents. Missing: {sorted(PACKAGE_CONTENTS - set(entries))}. "
            f"Extra: {sorted(set(entries) - PACKAGE_CONTENTS)}."
        )
    subprocess.run([str(unreal_pak), str(pak), "-Test"], check=True)
    return listing
