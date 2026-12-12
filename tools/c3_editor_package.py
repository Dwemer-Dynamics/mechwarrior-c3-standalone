"""Invoke the stock Manage Mods packager from the installed MW5 Mod Editor."""

import unreal

from stage1_editor import open_packager


def start_packaging():
    widget = open_packager()
    widget.package_mod(unreal.ModPackageArgs(
        mod_name="MechWarriorC3",
        skip_packaging=False,
        output_to_folder=False,
        publish_to_steam=False,
    ))
