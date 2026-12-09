# Build C3 - Standalone

Use Windows x64, the .NET 10 SDK, Python 3.12 or later, and PGI’s MW5 Mod Editor. Work in a disposable mod project named `MechWarriorC3`. The internal plugin name and folder are part of the game launch path.

## Native bridge

1. Use the C3 authoring templates under `mod/MechWarriorC3`. In the editor, open `BP_C3LocalVoiceBridge` under `/MechWarriorC3/Runtime`.
2. Generate the current graph from the repository root with `python -B -c "import sys; sys.path.insert(0, 'tools'); from c3_bridge_graph import generate_bridge_graph; print(generate_bridge_graph())"`. Replace the existing Event Graph nodes with the generated Blueprint text via the editor clipboard, then compile and save.
3. Verify that the runtime registration points at the compiled bridge and is set to Auto Spawn, Unique, and Server. In single-player Play In Editor, confirm the bridge initializes and test a voice order. Use the editor's Manage Mods tool to cook/package the voice plugin.

## Windows package

`tools/Build-C3VoicePackage.py` publishes self-contained x64 executables and stages the voice-only mod folder. Run it with `--help` for the required inputs. Supply the cooked mod folder, verified native pak SHA-256, local Base and Small model files, and a previous voice archive containing the seven required notices at `Licenses/` at archive root. Use a fresh staging folder and separate build scratch. The builder keeps the supplied game's version stamp and writes the chosen public version into `mod.json`.

Verify the final executable with `python tools/verify_voice_phrases.py <path-to-C3.Speech.exe>`. Use `python tools/verify_voice_lifecycle.py <path-to-MechWarriorC3-folder> <new-scratch-folder>` to check the packaged processes against a disposable Windows game fixture. Complete a retail single-player mission with the exact archive before publishing a stable version.
