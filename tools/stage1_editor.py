"""Author and inspect C3-owned Stage 1 content inside the MW5 mod editor."""

import unreal


MOD_ROOT = "/MechWarriorC3"
RUNTIME = MOD_ROOT + "/Runtime"
BRIDGE_NAME = "BP_C3LocalVoiceBridge"
REGISTRATION_NAME = "C3LocalVoiceBridgeRegistration"
MANAGE_MODS = "/Game/UI/Editor/Mods/ManageModEditorWidget.ManageModEditorWidget"


def _asset(name, asset_class, factory):
    path = RUNTIME + "/" + name
    existing = unreal.EditorAssetLibrary.load_asset(path) if unreal.EditorAssetLibrary.does_asset_exist(path) else None
    if existing is not None:
        if not isinstance(existing, asset_class):
            raise RuntimeError("An unrelated asset already occupies " + path)
        return existing
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, RUNTIME, asset_class, factory)
    if asset is None:
        raise RuntimeError("Could not create " + path)
    return asset


def create():
    if unreal.EditorLevelLibrary.get_pie_worlds(False):
        raise RuntimeError("End Play In Editor before editing Stage 1 assets.")
    if not unreal.EditorAssetLibrary.does_directory_exist(MOD_ROOT):
        raise RuntimeError("Create the MechWarriorC3 mod using the MW5 editor first.")
    unreal.EditorAssetLibrary.make_directory(RUNTIME)
    factory = unreal.BlueprintFactory()
    factory.set_editor_property("parent_class", unreal.MWCampaignInstancedActor.static_class())
    bridge = _asset(BRIDGE_NAME, unreal.Blueprint, factory)
    registration = _asset(REGISTRATION_NAME, unreal.MWCampaignInstancedActorAsset,
                          unreal.MWCampaignInstancedActorAssetFactory())
    for asset in (bridge, registration):
        if not unreal.EditorAssetLibrary.save_loaded_asset(asset):
            raise RuntimeError("Could not save " + asset.get_path_name())
    return bridge, registration


def _bridge_class():
    native = unreal.load_class(None, "{0}/{1}.{1}_C".format(RUNTIME, BRIDGE_NAME))
    if native is None:
        raise RuntimeError("Compile the C3 bridge Blueprint.")
    return native


def verify_registration(require_asset_manager=True):
    """Check the fields authored in the stock Campaign Instanced Actor asset editor."""
    registration = unreal.EditorAssetLibrary.load_asset(RUNTIME + "/" + REGISTRATION_NAME)
    if registration is None:
        raise RuntimeError("Create the C3 registration asset.")
    if (registration.actor_class != _bridge_class() or not registration.auto_spawn or
            not registration.unique or registration.spawn_type != unreal.SpawnType.SERVER):
        raise RuntimeError("Set Actor Class to BP_C3LocalVoiceBridge and enable Auto Spawn, Unique, and Server.")
    if (require_asset_manager and
            unreal.MWCampaignInstancedActorAsset.get_asset(registration.get_asset_id()) != registration):
        raise RuntimeError("The native asset manager could not resolve C3's registration id.")
    unreal.log("C3_STAGE1 registration verified: " + registration.get_path_name())
    return registration


def open_packager():
    """Open the stock widget for a local, explicitly selected package destination."""
    if unreal.EditorLevelLibrary.get_pie_worlds(False):
        raise RuntimeError("End Play In Editor before packaging C3.")
    verify_registration()
    blueprint = unreal.EditorAssetLibrary.load_asset(MANAGE_MODS)
    widgets = unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem)
    widget = widgets.spawn_and_register_tab(blueprint)
    if not isinstance(widget, unreal.MWModEditorWidget):
        raise RuntimeError("Could not open the stock Manage Mods widget.")
    unreal.log("C3_STAGE1 Select Package in Manage Mods and choose the isolated C3 output folder.")
    return widget


def copy_input_fragment():
    """Extend a copy of the original C3 Event Graph on the clipboard."""
    if unreal.EditorLevelLibrary.get_pie_worlds(False):
        raise RuntimeError("End Play In Editor before editing Stage 1 assets.")
    from stage1_blueprint import input_graph
    source = unreal.VictoryBPFunctionLibrary.victory_get_string_from_os_clipboard()
    unreal.VictoryBPFunctionLibrary.victory_save_string_to_os_clipboard(input_graph(source))
    unreal.log("C3_STAGE1 Replace the selected original C3 Event Graph nodes with the generated graph.")


def inspect():
    """Report whether the native stock lifecycle created a bridge in the current PIE world."""
    worlds = unreal.EditorLevelLibrary.get_pie_worlds(False)
    if len(worlds) != 1 or not unreal.SystemLibrary.is_standalone(worlds[0]):
        raise RuntimeError("Use one standalone PIE mission.")
    world = worlds[0]
    actors = unreal.GameplayStatics.get_all_actors_of_class(world, _bridge_class())
    unreal.log("C3_STAGE1 bridge count={} world={}".format(len(actors), world.get_path_name()))
    if len(actors) != 1:
        raise RuntimeError("Expected one native auto-spawned C3 bridge.")
    return actors
