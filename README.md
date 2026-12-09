# C3 - Standalone

C3 adds offline English voice orders to single-player MechWarrior 5: Mercenaries on Windows x64. Hold **Left Alt**, give your lance an order, and release. MW5 starts speech recognition when you enter a mission and shuts it down when the game exits. The game supplies its usual order feedback.

1. Extract the release ZIP. Copy `MechWarriorC3` into `MW5Mercs/Mods`.
2. Enable **C3 - Standalone** in the Mods menu and restart MW5 if prompted.
3. In a single-player mission, hold **Left Alt**, speak, and release. C3 uses the Windows default microphone.

Say “Form on me” to address the entire lance or “Alpha Two, follow me” to address slot two. See the [Nexus page draft](docs/NEXUS-PAGE.md) for more orders, setup details, and troubleshooting.

## Report an order that failed

After exiting MW5, run **C3 Diagnostics.cmd** in the mod folder to collect a ZIP on your desktop. For recognition issues, turn on transcript recording in that tool before launching MW5, then choose to include the transcript when collecting logs. Review the ZIP and share it with the phrase you said and what you expected in the [Dwemer Dynamics C3 Discord channel](https://discord.com/channels/1109612896482246826/1578193567757901935).

## Development

- `speech/` contains the microphone capture and offline recognizer. `shared/` resolves phrases against the mission snapshot.
- `lifecycle/` contains the Windows game-session host.
- `mod/` contains the MW5 voice bridge authoring templates. `tools/c3_bridge_graph.py` generates the current Blueprint Event Graph, including the game-triggered launch node.
- `harness/` and `tools/verify_voice_*.py` exercise orders, phrase coverage, and the bundled processes.

Build and run the resolver with `dotnet run --project harness/C3.Harness.csproj -c Release` using the .NET 10 SDK. For game-side authoring and packaging, see the [build notes](docs/BUILD.md). [Third-party notices and sources](docs/THIRD-PARTY.md) describe the bundled components.

This repository tracks the voice-only edition. [C3 - Command](https://github.com/Dwemer-Dynamics/mechwarrior-c3) is the full project.
