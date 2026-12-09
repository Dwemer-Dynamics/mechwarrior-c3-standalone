C3 - Standalone for MechWarrior 5: Mercenaries (Windows x64)

1. Copy this MechWarriorC3 folder into MW5Mercs\Mods.
2. Enable C3 - Standalone in the game's Mods menu and apply the change.
   Restart MW5 if the game asks.
3. In a single-player mission, hold Left Alt, say one lance order in English,
   then release Left Alt. Use the Windows default microphone. If Left Alt
   also triggers MASC, change the MASC binding in MW5.

Try "Form on me", "Alpha Two, attack my target", or "Hold fire".
An order without a pilot name or slot applies to the full lance.

MW5 starts the offline voice helper when the mission initializes. Both
C3 processes exit with the game. The speech runtime uses Small English
on Vulkan and Base English on CPU as a fallback.

When replacing the earlier watcher preview, run that preview's Disable
Automatic Voice.cmd once and close any manually started C3 voice helper.
Exit MW5 before replacing or removing the mod folder.

Startup and shutdown diagnostics are in
%LOCALAPPDATA%\MW5Mercs\Saved\C3Voice\lifecycle.log.
Third-party notices are in the Licenses folder.
