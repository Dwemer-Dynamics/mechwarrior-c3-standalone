# Build C3 - Standalone

Use Windows x64, the .NET 10 SDK, Python 3.12 or later, and PGI’s MW5 Mod Editor. Work in a disposable mod project named `MechWarriorC3`. The internal plugin name and folder are part of the game launch path.

## Native bridge

The 0.1.6 bridge was compiled with MW5 Mod Editor 1.16.0 on Windows x64. Rebuild the Event Graph from this checkout. The earlier 0.1.3 and 0.1.5 pak lacks the per-pilot history, escort changes, input cancellation and movement traces needed by this version.

1. Use the C3 authoring templates under `mod/MechWarriorC3`. In the editor, open `BP_C3LocalVoiceBridge` under `/MechWarriorC3/Runtime`.
2. Generate the current graph from the repository root with `python -B -c "import sys; sys.path.insert(0, 'tools'); from c3_bridge_graph import generate_bridge_graph; print(generate_bridge_graph())"`. Replace the existing Event Graph nodes with the generated Blueprint text via the editor clipboard, then compile and save.
3. Verify that the runtime registration points at the compiled bridge and is set to Auto Spawn, Unique, and Server. In single-player Play In Editor, confirm the bridge initializes and test a voice order.
4. Keep the two shipped config templates in the plugin's `Config/Input` and `Config/Tags` folders. Package through **Manage Mods → Package Mod**. Editor automation may call `c3_editor_package.start_packaging()` after installing the template files and compiling the graph. Use the stock packager's staged result after it reports success.
5. List the pak with the editor's `UnrealPak.exe -List`. The mount must be `../../../MW5Mercs/`. Both config entries must be under `Config/`, and the registration, bridge and asset registry must be under `Plugins/MechWarriorC3/`. A plugin-only root can pass editor Play In Editor tests and still fail to spawn the bridge in the retail game.

## Windows package

Use the version in `Directory.Build.props`. Packaging verifies each quantized model by SHA-256 and checks the CPU and Vulkan Windows x64 DLL sets. Keep the 1.16.0 game-version stamp from the new cook. Run `dotnet run --project tools/AudioChecks -c Release` for simulated microphone failures, release timing and noise rejection. An optional folder of mono 16 kHz WAV files after `--` checks the input filter. Run `python -B -m unittest discover -s tools -p test_stage1_escort.py` for the escort graph regression checks.

`tools/Build-C3VoicePackage.py` publishes self-contained x64 executables and stages the voice-only mod folder. Run it with `--help` for the required inputs. Supply the cooked mod folder, verified native pak SHA-256, the installed editor's `UnrealPak.exe`, local Base and Small model files, and an archive containing the seven required notices under `Licenses/` or `MechWarriorC3/Licenses/`. The builder checks the retail mount and inventory and runs `UnrealPak -Test` before publishing any binaries. Use a fresh staging folder and separate build scratch. The builder keeps the supplied game's version stamp and writes the chosen public version into `mod.json`.

Verify the final executable with `python tools/verify_voice_phrases.py <path-to-C3.Speech.exe>`. Use `python tools/verify_voice_lifecycle.py <path-to-MechWarriorC3-folder> <new-scratch-folder>` to check the packaged processes against a disposable Windows game fixture. Install the exact archive in a clean retail profile with C3 as its only enabled mod. Enter a Career mission, check for a fresh `C3-bridge-started.txt` in the game's Saved directory, verify the helper startup and an order, and confirm both helper processes exit with MW5 before releasing the archive to players.

For a targeted speech investigation, `Speech\C3.Lifecycle.exe diagnostics enable` enables local transcript capture on the next game launch. With the player's approval, `Speech\C3.Lifecycle.exe diagnostics collect --include-transcripts` includes the recorded text in a report. `Speech\C3.Lifecycle.exe diagnostics disable` turns off future capture.
