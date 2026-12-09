using System.Buffers.Binary;
using NAudio.Wave;
using Whisper.net;
using Whisper.net.LibraryLoader;

namespace C3;

internal readonly record struct SpeechRecognition(string Text, string AudioState, double PeakRms);

internal sealed class OfflineSpeech : IDisposable
{
    public const int SampleRate = 16000;
    public const int MaxSeconds = 5;
    public const int MaxPcmBytes = SampleRate * MaxSeconds * sizeof(short);
    private readonly WhisperFactory _factory;
    private readonly WhisperProcessor _processor;
    public string ModelPath { get; }
    public RuntimeLibrary? Backend { get; }

    public OfflineSpeech(string modelPath, bool cpuOnly, string? vulkanModelPath = null)
    {
        RuntimeOptions.RuntimeLibraryOrder = cpuOnly
            ? [RuntimeLibrary.Cpu]
            : [RuntimeLibrary.Vulkan, RuntimeLibrary.Cpu];
        _ = WhisperFactory.GetRuntimeInfo();
        Backend = RuntimeOptions.LoadedLibrary;
        var useVulkan = !cpuOnly && Backend is RuntimeLibrary.Vulkan;
        ModelPath = Path.GetFullPath(useVulkan && vulkanModelPath is not null ? vulkanModelPath : modelPath);
        if (!File.Exists(ModelPath))
            throw new FileNotFoundException($"The local speech model is missing: {ModelPath}", ModelPath);

        _factory = WhisperFactory.FromPath(ModelPath, new()
        {
            UseGpu = useVulkan,
            UseFlashAttention = useVulkan
        });
        try
        {
            _processor = _factory.CreateBuilder()
                .WithLanguage("en")
                .WithThreads(Math.Clamp(Environment.ProcessorCount / 2, 1, 6))
                // Leave room for the full five-second capture and reduce encoder padding.
                .WithAudioContextSize(1024)
                .WithNoContext()
                .Build();
        }
        catch
        {
            _factory.Dispose();
            throw;
        }
    }

    public async Task<SpeechRecognition> TranscribeAsync(byte[] pcm, CancellationToken cancellation)
    {
        if (pcm.Length > MaxPcmBytes || pcm.Length % sizeof(short) != 0)
            return new("", "invalidPcm", 0);
        if (pcm.Length < SampleRate * sizeof(short) / 5)
            return new("", "tooShort", 0);

        var samples = new float[pcm.Length / sizeof(short)];
        const int window = SampleRate / 25;
        const double activeWindow = .00001225;
        var totalPower = 0d;
        var windowPower = 0d;
        var peakMean = 0d;
        var activeWindows = 0;
        for (var i = 0; i < samples.Length; i++)
        {
            var sample = BinaryPrimitives.ReadInt16LittleEndian(pcm.AsSpan(i * sizeof(short))) / 32768f;
            samples[i] = sample;
            var square = sample * sample;
            totalPower += square;
            windowPower += square;
            if ((i + 1) % window == 0)
            {
                var mean = windowPower / window;
                peakMean = Math.Max(peakMean, mean);
                if (mean >= activeWindow)
                    activeWindows++;
                windowPower = 0;
            }
        }

        // Silence before and after a soft phrase should not suppress the phrase. Require more
        // than one active window for quiet input so a single click cannot trigger the decoder.
        var peakRms = Math.Sqrt(peakMean);
        if (activeWindows < 2 && totalPower / samples.Length < .000016)
            return new("", "tooQuiet", peakRms);
        if (peakRms is > 0 and < .022)
        {
            var gain = (float)Math.Min(4d, .022 / peakRms);
            for (var i = 0; i < samples.Length; i++)
                samples[i] = Math.Clamp(samples[i] * gain, -1f, 1f);
        }

        var segments = new List<string>();
        await foreach (var segment in _processor.ProcessAsync(samples, cancellation))
            segments.Add(segment.Text.Trim());
        var text = string.Join(' ', segments).Trim();
        return new(text, text.Length == 0 ? "noSpeechDecoded" : "decoded", peakRms);
    }

    public async Task WarmUpAsync(CancellationToken cancellation)
    {
        // Prime the native backend before opening the first press-to-talk capture.
        await foreach (var _ in _processor.ProcessAsync(new float[SampleRate], cancellation))
        {
        }
    }

    public static byte[] ReadReplay(string path)
    {
        using var wave = new WaveFileReader(path);
        var format = wave.WaveFormat;
        if (format.Encoding != WaveFormatEncoding.Pcm || format.SampleRate != SampleRate ||
            format.Channels != 1 || format.BitsPerSample != 16 || wave.Length > MaxPcmBytes)
            throw new InvalidDataException("Replay requires a mono 16 kHz, 16-bit PCM WAV of at most five seconds.");

        using var buffer = new MemoryStream();
        wave.CopyTo(buffer);
        return buffer.ToArray();
    }

    public void Dispose()
    {
        _processor.Dispose();
        _factory.Dispose();
    }
}
