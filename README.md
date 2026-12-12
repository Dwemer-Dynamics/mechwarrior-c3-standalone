# C3 - Standalone

C3 adds offline English voice orders to single-player MechWarrior 5: Mercenaries on Windows x64. Hold **Left Alt**, give your lance an order, and release. MW5 starts speech recognition when you enter a mission and shuts it down when the game exits. The game supplies its usual order feedback.

1. Extract the release ZIP. Copy `MechWarriorC3` into `MW5Mercs/Mods`.
2. Enable **C3 - Standalone** in the Mods menu and restart MW5 if prompted.
3. In a single-player mission, hold **Left Alt**, speak, and release. C3 uses the Windows default microphone.

Say “Form on me” to address the entire lance or “Alpha Two, follow me” to address slot two. See the [Nexus page draft](docs/NEXUS-PAGE.md) for more orders, setup details, and troubleshooting.

You can also say the address last, as in “Attack that, Alpha Two.” With a friendly selected, “Alpha Two, guard” assigns an escort. “Hold your ground” stops movement, “Check your fire” stops shooting, and “Go weapons hot” permits firing. “Go to waypoint Charlie” moves to a marker. “Defend waypoint Charlie” also sets weapons free there.

C3 checks pilot names and waypoint labels against the current mission. If two pilots sound alike, use **Alpha Two**, **Alpha Three**, or **Alpha Four**. Say the slot number clearly. If you use “to” and both a numbered pilot and their unnumbered namesake are present, C3 skips the order.

### Changes in 0.1.6

- “Alpha2, follow me” and “Follow me Alpha Two” address the same pilot. Alpha One belongs to the player. Missing or conflicting slots stay unassigned.
- “Attack” permits firing. “Attack that” needs a hostile under the crosshair. “Attack that mech” can also use a nearby visible ’Mech when the reticle is clear. A friendly under the reticle blocks this fallback.
- “Attack the nearest Jenner” picks by range. “Attack another Jenner” needs a matching previous C3 attack or lock and a different visible match. The mission bridge remembers only orders it posts.
- “Guard the selected target” needs a friendly. “Defend waypoint Charlie” explicitly names a marker when Charlie could also be a pilot. A new movement, follow or attack order replaces the affected pilot’s escort.
- Short repeated commands, polite endings and “don’t fire” with a pilot address are recognized. Give one distinct order per press, up to five seconds.
- A disconnected microphone or long press now produces a specific diagnostic outcome. The helper retries on Base CPU after supported Vulkan failures. The diagnostic report distinguishes speech recognition, native posting, assignment and observed movement.

## Report an order that failed

Double-click **C3 Diagnostics.cmd** in the mod folder. Attach the **C3-Report** ZIP from your Windows desktop and include what you said and what you expected. [Dwemer Dynamics C3 Discord channel](https://discord.com/channels/1109612896482246826/1578193567757901935)

## Development

- `speech/` contains the microphone capture and offline recognizer. `shared/` resolves phrases against the mission snapshot.
- `lifecycle/` contains the Windows game-session host.
- `mod/` contains the MW5 voice bridge authoring templates. `tools/c3_bridge_graph.py` generates the current Blueprint Event Graph, including the game-triggered launch node.
- `harness/` and `tools/verify_voice_*.py` exercise orders, phrase coverage, and the bundled processes.

Build and run the resolver with `dotnet run --project harness/C3.Harness.csproj -c Release` using the .NET 10 SDK. For game-side authoring and packaging, see the [build notes](docs/BUILD.md). [Third-party notices and sources](docs/THIRD-PARTY.md) describe the bundled components.

This repository tracks the voice-only edition. [C3 - Command](https://github.com/Dwemer-Dynamics/mechwarrior-c3) is the full project.
