C3 - Standalone for MechWarrior 5: Mercenaries (Windows x64)

1. Copy this MechWarriorC3 folder into MW5Mercs\Mods.
2. Enable C3 - Standalone in the game's Mods menu and apply the change.
   Restart MW5 if the game asks.
3. In a single-player mission, hold Left Alt, say one lance order in English,
   then release Left Alt. Use the Windows default microphone. If Left Alt
   also triggers MASC, change the MASC binding in MW5.

Try "Form on me", "Alpha Two, attack my target", or "Hold fire".
An order without a pilot name or slot applies to the full lance.
"Regroup" follows the commander. "Hold position" or "Stop" cancels
travel by assigning each addressed pilot their own current position.
You may also say "Attack that, Alpha Two." Select a friendly and say
"Alpha Two, guard" to assign an escort. "Check your fire" stops
shooting. "Go weapons hot" permits firing. If a name is unclear or
shared by two pilots, address the pilot by their Alpha slot.

MW5 starts the offline voice helper when the mission initializes. Both
C3 processes exit with the game. The speech runtime uses Small English
on Vulkan and Base English on CPU as a fallback. Wait for the helper
to finish starting. Keep each order within five seconds. If a device
disconnects, reconnect it, then press again to start a new recording.

When replacing the earlier watcher preview, run that preview's Disable
Automatic Voice.cmd once and close any manually started C3 voice helper.
Exit MW5 before replacing or removing the mod folder.

Reporting a voice problem

Double-click C3 Diagnostics.cmd in this mod folder. It creates a
C3-Report ZIP on your Windows desktop and selects it in File Explorer.
Read diagnostics.txt inside for the installation, startup and order
summary. The standard report excludes recordings, battle snapshots
and transcripts. Attach the ZIP to your report
in the Dwemer Dynamics C3 Discord channel and include what you said
and what you expected to happen.
https://discord.com/channels/1109612896482246826/1578193567757901935

Logs are in %LOCALAPPDATA%\MW5Mercs\Saved\C3Voice.
Third-party notices are in the Licenses folder.
