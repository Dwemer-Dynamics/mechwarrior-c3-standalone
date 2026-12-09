# C3 - Standalone

### Short description

Give your lance orders by voice in MechWarrior 5: Mercenaries. Hold Left Alt to speak. Recognition runs offline and starts automatically when you enter a single-player mission.

## About this mod

“Alpha Two, attack my target.” “Everyone, move where I’m pointing.” “Form on me.” C3 turns spoken English orders into lance commands in single-player MW5. You can address a lancemate by callsign or by lance slot. Leave out the name to address the whole lance. The game supplies its usual feedback for supported stock orders.

## Installation

1. Download the main ZIP and extract it.
2. Copy the **MechWarriorC3** folder into the game's **MW5Mercs\Mods** folder. The resulting path should end in `MW5Mercs\Mods\MechWarriorC3\mod.json`.
3. Open the **Mods** menu, enable **C3 - Standalone**, apply the change, and restart MW5 if prompted.
4. Load a single-player mission. Hold **Left Alt**, speak one order, then release it. C3 uses the Windows default microphone. If Left Alt activates MASC, change the MASC binding in MW5.

### Requirements

MechWarrior 5: Mercenaries on Windows x64, a working microphone, and English voice input. The Windows speech runtime and both models come in the ZIP. C3 tries the Small English model on Vulkan and uses the Base English model on CPU if Vulkan is unavailable. Voice recognition runs on your PC. Setup requires no account, API key, or separate voice-control app.

### Compatibility

This is a single-player preview. The native mod was cooked with MW5 Mod Editor 1.15.73. Co-op, other launchers, and compatibility with mods that change lance AI, targeting, cockpit input, or mission HUD behavior are unverified for this release. Report your MW5 version and mod list if an order behaves differently.

## Orders to try

| Say | Result |
| --- | --- |
| “Form on me” | All available lancemates follow you. |
| “Alpha Two, follow me” | The ’Mech in lance slot two follows you. Alpha Three and Alpha Four address the other slots. |
| “Attack my target” | Attack the hostile currently selected in MW5. |
| “Attack that” | Attack an eligible hostile under the crosshair. |
| “Attack that Jenner” | Look for a visible hostile matching the spoken chassis. |
| “Move where I’m pointing” | Move to the navigable ground point at the crosshair. |
| “Proceed to nav Charlie” | Move to the matching active mission waypoint. |
| “Defend waypoint Alpha” | Move to the named active waypoint and enable weapons free there. |
| “Alpha Two, escort that unit” | With a friendly target selected, Alpha Two follows it, engages threats, then resumes the escort. |
| “Weapons free” or “Hold fire” | Set the lance’s fire permission. “Attack” by itself also means weapons free. |
| “Alpha Two, switch ECM mode” | Cycle ECM on the addressed ’Mech when it has ECM equipped. |
| “Close lance orders” | Close the stock order selector while active orders continue. |

Alpha One is the player. Fixed slot names work when several pilots share the generic “AI Pilot” label. If a pilot and a waypoint are both named Charlie, “Escort Charlie” addresses the pilot as the escort target and “Defend waypoint Charlie” points to the waypoint. Unresolved orders leave current orders in place.

## Microphone and troubleshooting

- If there’s no response in the hangar or menu, enter a single-player mission and try “Form on me.” The helper starts when the mission initializes.
- If the microphone disconnects, release Left Alt, reconnect it or select a working default microphone in Windows, then retry.
- For a startup problem, find `lifecycle.log` under `%LOCALAPPDATA%\MW5Mercs\Saved\C3Voice`. For an order that failed, report what you said, the pilot slot, the visible target or waypoint, and what happened.
- To uninstall, disable the mod, close MW5, then remove the **MechWarriorC3** folder you copied. For testers upgrading from the earlier sign-in watcher preview, run that preview’s disable script once before replacing it.

## Privacy and credits

Push-to-talk audio is processed locally. C3 starts two bundled executables, `C3.Lifecycle.exe` and `C3.Speech.exe`. They exit when MW5 closes. Local diagnostics and order exchange files live in the MW5 Saved directory.

C3 is a Dwemer Dynamics project. Credits for the bundled components go to the .NET, NAudio, Whisper.net, whisper.cpp, and OpenAI Whisper contributors. The ZIP includes their license notices. This is an unofficial mod and requires a copy of MechWarrior 5: Mercenaries.
