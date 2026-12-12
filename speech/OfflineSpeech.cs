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
    private readonly Action<string>? _report;
    private readonly Action<string>? _reportVulkanStartup;
    public string ModelPath { get; }
    public RuntimeLibrary? Backend { get; }

    public OfflineSpeech(string modelPath, bool cpuOnly, string? vulkanModelPath = null,
        Action<string>? reportStartup = null)
    {
        RuntimeOptions.RuntimeLibraryOrder = cpuOnly
            ? [RuntimeLibrary.Cpu]
            : [RuntimeLibrary.Vulkan, RuntimeLibrary.Cpu];
        _report = reportStartup;
        _report?.Invoke(VoiceStartup.VersionPrefix + typeof(OfflineSpeech).Assembly.GetName().Version);
        var reportPreferredStartup = cpuOnly ? null : reportStartup;
        reportPreferredStartup?.Invoke(VoiceStartup.BeginVulkan);
        _ = WhisperFactory.GetRuntimeInfo();
        Backend = RuntimeOptions.LoadedLibrary;
        var useVulkan = !cpuOnly && Backend is RuntimeLibrary.Vulkan;
        _reportVulkanStartup = useVulkan ? reportPreferredStartup : null;
        if (!useVulkan)
            reportPreferredStartup?.Invoke(VoiceStartup.EndVulkan);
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
        _reportVulkanStartup?.Invoke(VoiceStartup.EndVulkan);
    }

    public async Task<SpeechRecognition> TranscribeAsync(byte[] pcm, CancellationToken cancellation)
    {
        // Give the CPU decoder a short lead-in before the first spoken consonant.
        // Synthetic silence is excluded from the activity and gain measurements.
        var (samples, rejection, peakRms) = PrepareAudio(pcm, Backend == RuntimeLibrary.Cpu ? SampleRate / 5 : 0);
        if (rejection is not null)
            return new("", rejection, peakRms);

        var segments = new List<string>();
        _report?.Invoke(VoiceStartup.BeginDecode);
        try
        {
            await foreach (var segment in _processor.ProcessAsync(samples, cancellation))
                segments.Add(segment.Text.Trim());
        }
        catch (Exception error) when (_report is not null && !cancellation.IsCancellationRequested &&
            error is not (OperationCanceledException or OutOfMemoryException))
        {
            // Do not publish partial words or retry a command against a later mission snapshot.
            _report(VoiceStartup.DecodeFailed);
            return new("", "decodeFailed", peakRms);
        }
        _report?.Invoke(VoiceStartup.DecodeRecovered);
        var text = string.Join(' ', segments).Trim();
        return new(text, text.Length == 0 ? "noSpeechDecoded" : "decoded", peakRms);
    }

    internal static (float[] Samples, string? Rejection, double PeakRms) PrepareAudio(byte[] pcm, int leadIn = 0)
    {
        if (pcm.Length > MaxPcmBytes || pcm.Length % sizeof(short) != 0)
            return ([], "invalidPcm", 0);
        if (pcm.Length < SampleRate * sizeof(short) / 5)
            return ([], "tooShort", 0);

        var count = pcm.Length / sizeof(short);
        var samples = new float[leadIn + count];
        double sum = 0;
        for (var i = 0; i < count; i++)
        {
            var sample = BinaryPrimitives.ReadInt16LittleEndian(pcm.AsSpan(i * sizeof(short))) / 32768f;
            samples[leadIn + i] = sample;
            sum += sample;
        }
        // Remove the device's DC offset from the activity measurement only.
        // Exclude the optional synthetic lead-in from both the mean and the windows.
        var mean = sum / count;
        const int activityWindow = SampleRate / 100; // 10 ms
        const int peakWindow = SampleRate / 25;      // 40 ms
        const double activeMeanPower = .00001225;
        var activityPower = 0d;
        var peakWindowPower = 0d;
        var peakMean = 0d;
        var consecutive = 0;
        var longestRun = 0;
        for (var i = 0; i < count; i++)
        {
            var sample = samples[leadIn + i];
            var centered = sample - mean;
            activityPower += centered * centered;
            peakWindowPower += sample * sample;
            if ((i + 1) % activityWindow != 0 && i != count - 1)
                continue;
            if ((i + 1) % activityWindow == 0)
            {
                consecutive = activityPower >= activityWindow * activeMeanPower ? consecutive + 1 : 0;
                longestRun = Math.Max(longestRun, consecutive);
            }
            activityPower = 0;
            if ((i + 1) % peakWindow == 0 || i == count - 1)
            {
                peakMean = Math.Max(peakMean, peakWindowPower / peakWindow);
                peakWindowPower = 0;
            }
        }

        // Isolated clicks can span two windows. Require four adjacent, complete 10 ms frames.
        var peakRms = Math.Sqrt(peakMean);
        if (longestRun < 4)
            return ([], "tooQuiet", peakRms);
        if (peakRms is > 0 and < .022)
        {
            var gain = (float)Math.Min(4d, .022 / peakRms);
            for (var i = 0; i < samples.Length; i++)
                samples[i] = Math.Clamp(samples[i] * gain, -1f, 1f);
        }

        return (samples, null, peakRms);
    }

    public async Task WarmUpAsync(CancellationToken cancellation)
    {
        // Prime the native backend before opening the first press-to-talk capture.
        _reportVulkanStartup?.Invoke(VoiceStartup.BeginVulkan);
        await foreach (var _ in _processor.ProcessAsync(new float[SampleRate], cancellation))
        {
        }
        _reportVulkanStartup?.Invoke(VoiceStartup.EndVulkan);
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
