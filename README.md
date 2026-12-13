<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/c3-title-dark.png">
    <img src="assets/readme/c3-title-light.png" alt="C3" height="96">
  </picture>
</p>

<p align="center"><b>Offline voice commands for MechWarrior 5: Mercenaries.</b></p>

<p align="center">
  <a href="https://github.com/Dwemer-Dynamics/mechwarrior-c3-standalone/releases/latest"><img src="https://img.shields.io/github/v/release/Dwemer-Dynamics/mechwarrior-c3-standalone?style=for-the-badge&label=Download%20C3&color=d98f40" alt="Download C3"></a>
  <a href="#get-started"><img src="https://img.shields.io/badge/Install%20guide-555?style=for-the-badge" alt="Install guide"></a>
  <a href="https://discord.gg/NDn9qud2ug"><img src="https://img.shields.io/badge/Discord-Join-5865F2?style=for-the-badge&logo=discord&logoColor=white" alt="Discord"></a>
  <a href="https://www.patreon.com/DwemerDynamics"><img src="https://img.shields.io/badge/Patreon-Support-F96854?style=for-the-badge&logo=patreon&logoColor=white" alt="Patreon"></a>
</p>

## What is C3?

C3 lets you give your lance spoken orders in single-player missions. Hold **Left Alt**, say “Form on me,” and release. Your whole lance will regroup.

- **Address one pilot.** Say “Alpha Two, follow me” or use a pilot’s callsign.
- **Send pilots to a waypoint.** Try “Go to waypoint Charlie” or “Defend waypoint Charlie.”
- **Assign an escort.** Select a friendly unit and say “Alpha Two, guard.”
- **Play offline.** Speech recognition runs on your PC. You don’t need a server, account, or API key.

## Get started

You need MechWarrior 5: Mercenaries on Windows x64 and a working microphone. C3 recognizes spoken English through your default microphone.

1. **[Download C3](https://github.com/Dwemer-Dynamics/mechwarrior-c3-standalone/releases/latest).** Choose the mod ZIP under **Assets**.
2. **Extract the ZIP** with the game closed.
3. **Copy `MechWarriorC3` into `MW5Mercs\Mods`.** Replace the previous C3 folder if you’re updating.
4. **Enable C3 - Standalone** in the **Mods** menu and restart the game if prompted.
5. **Try a voice order** in a single-player mission. Hold **Left Alt** for one order at a time, up to five seconds.

**Testing status for 0.1.6** — Four editor play checks passed. Retail Career verification is pending.

## Help

- **[Orders to try](docs/NEXUS-PAGE.md#orders-to-try)** lists supported commands and examples.
- **[Microphone and troubleshooting](docs/NEXUS-PAGE.md#microphone-and-troubleshooting)** covers input and recognition issues.
- **Report a missed order.** Run **C3 Diagnostics.cmd** in the mod folder. Review the **C3-Report** ZIP on your desktop before sharing it in the [C3 Discord channel](https://discord.com/channels/1109612896482246826/1578193567757901935). Include what you said and what you expected.

<details>
<summary><b>Changes in 0.1.6</b></summary>

- “Alpha2, follow me” and “Follow me Alpha Two” address the same pilot. Alpha One belongs to the player. Missing or conflicting slots stay unassigned.
- “Attack” permits firing. “Attack that” needs a hostile under the crosshair. “Attack that mech” can also use a nearby visible ’Mech when the reticle is clear. A friendly under the reticle blocks this fallback.
- “Attack the nearest Jenner” picks by range. “Attack another Jenner” needs a matching previous C3 attack or lock and a different visible match. The mission bridge remembers only orders it posts.
- “Guard the selected target” needs a friendly. “Defend waypoint Charlie” explicitly names a marker when Charlie could also be a pilot. A new movement, follow or attack order replaces the affected pilot’s escort.
- Short repeated commands, polite endings and “don’t fire” with a pilot address are recognized. Give one distinct order per press, up to five seconds.
- A disconnected microphone or long press now produces a specific diagnostic outcome. The helper retries on Base CPU after supported Vulkan failures. The diagnostic report distinguishes speech recognition, native posting, assignment and observed movement.

</details>

<details>
<summary><b>For developers</b></summary>

Read [AGENTS.md](AGENTS.md) before contributing. Target `unstable` for development. Changes move through `dev` for testing and `c3` for releases.

- `speech/` contains the microphone capture and offline recognizer. `shared/` resolves phrases against the mission snapshot.
- `lifecycle/` contains the Windows game-session host.
- `mod/` contains the MW5 voice bridge authoring templates. `tools/c3_bridge_graph.py` generates the current Blueprint Event Graph, including the game-triggered launch node.
- `harness/` and `tools/verify_voice_*.py` exercise orders, phrase coverage, and the bundled processes.

Build and run the resolver with `dotnet run --project harness/C3.Harness.csproj -c Release` using the .NET 10 SDK. For game-side authoring and packaging, see the [build notes](docs/BUILD.md). [Third-party notices and sources](docs/THIRD-PARTY.md) describe the bundled components.

</details>

## License

C3 Standalone is licensed under the [GNU General Public License v3.0](LICENSE). Bundled dependencies retain their [own licenses](docs/THIRD-PARTY.md).

<p align="center"><a href="https://dwemerdynamics.com"><sub>A Dwemer Dynamics project</sub></a></p>
