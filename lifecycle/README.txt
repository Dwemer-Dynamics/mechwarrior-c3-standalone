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

MW5 starts the offline voice helper when the mission initializes. Both
C3 processes exit with the game. The speech runtime uses Small English
on Vulkan and Base English on CPU as a fallback.

When replacing the earlier watcher preview, run that preview's Disable
Automatic Voice.cmd once and close any manually started C3 voice helper.
Exit MW5 before replacing or removing the mod folder.

Reporting a voice problem

1. To capture what Whisper heard, open C3 Diagnostics.cmd in this mod
   folder and select option 3 before starting MW5. This is optional.
2. Reproduce the issue in a mission, exit MW5, then run C3 Diagnostics.cmd.
   Select option 1 for startup, recognition outcome and game dispatch logs.
   Select option 2 to include saved Whisper text from opted-in sessions.
   Both exports contain text diagnostics for you to review and share.
3. Review the ZIP on your desktop and attach it to your report in the
   Dwemer Dynamics C3 Discord channel. Include what you said, the action
   you expected, and which pilot, target, or waypoint you meant.
   https://discord.com/channels/1109612896482246826/1578193567757901935
4. Choose option 4 to turn transcript recording off again. Existing text
   stays in speech-intent.jsonl and speech-intent.previous.jsonl in the
   log folder. You can remove those files to clear saved transcripts.

Logs are in %LOCALAPPDATA%\MW5Mercs\Saved\C3Voice.
Third-party notices are in the Licenses folder.
