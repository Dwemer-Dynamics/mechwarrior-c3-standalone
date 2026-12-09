# Third-party components

The install ZIP carries the upstream licenses and applicable third-party notices in `MechWarriorC3/Licenses`. The release contains C3’s cooked bridge and registration. It uses stock classes already present in the game.

| Component | Upstream |
| --- | --- |
| .NET runtime and notices | [dotnet/runtime](https://github.com/dotnet/runtime) |
| NAudio WinMM 2.2.1 | [NAudio](https://github.com/naudio/NAudio/tree/v2.2.1) |
| Whisper.net 1.9.1 and native runtime packages | [Whisper.net](https://github.com/sandrohanea/whisper.net) |
| whisper.cpp and GGML quantization | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) |
| Original Whisper models | [OpenAI Whisper](https://github.com/openai/whisper) |
| English Q5_1 model weights | [whisper.cpp model distribution](https://huggingface.co/ggerganov/whisper.cpp) |

The two bundled model files match the upstream SHA-1 digests `d26d7ce5a1b6e57bea5d0431b9c20ae49423c94a` (Base) and `20f54878d608f94e4a8ee3ae56016571d47cba34` (Small). For the game and editor materials, see the [MW5 Mod Editor EULA](https://static.mw5mercs.com/docs/MW5_Mod_Editor_EULA.pdf).
