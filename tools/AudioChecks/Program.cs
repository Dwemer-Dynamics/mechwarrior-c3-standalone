using System.Buffers.Binary;
using C3;
using NAudio.Wave;

// Run with dotnet run --project tools/AudioChecks. No microphone or speech model is needed.
foreach (var start in new[] { 1600, 1912, 1919 })
{
    var clip = new byte[OfflineSpeech.SampleRate * sizeof(short)];
    for (var i = start; i < start + 16; i++)
        BinaryPrimitives.WriteInt16LittleEndian(clip.AsSpan(i * sizeof(short)), short.MaxValue);
    Check(OfflineSpeech.PrepareAudio(clip).Rejection == "tooQuiet", $"1 ms impulse at sample {start}");
}

// A quiet voiced tone amid silence exercises the gain and the gate independently of the model.
var quiet = new byte[OfflineSpeech.MaxPcmBytes];
for (var i = 0; i < OfflineSpeech.SampleRate / 8; i++)
{
    var sample = (short)(210 * Math.Sin(2 * Math.PI * i * 220 / OfflineSpeech.SampleRate));
    BinaryPrimitives.WriteInt16LittleEndian(quiet.AsSpan(2 * (i + 15000)), sample);
}
var analysis = OfflineSpeech.PrepareAudio(quiet);
Check(analysis.Rejection is null && analysis.Samples.Max() > 210f / 32768, "quiet voiced input with silence");
Check(OfflineSpeech.PrepareAudio(new byte[32000]).Rejection == "tooQuiet", "silence");
Check(OfflineSpeech.PrepareAudio(new byte[320]).Rejection == "tooShort", "short press");
Check(OfflineSpeech.PrepareAudio(new byte[6411]).Rejection == "invalidPcm", "incomplete sample");
foreach (var pattern in new[] { "dc120", "isolated clicks", "split clicks", "partial window" })
{
    var clip = new byte[pattern == "partial window" ? 20 * 320 + 318 : 32000];
    if (pattern == "dc120")
        for (var i = 0; i < clip.Length; i += 2)
            BinaryPrimitives.WriteInt16LittleEndian(clip.AsSpan(i), 120);
    else if (pattern == "partial window")
        for (var i = 17 * 320; i < clip.Length; i += 2)
            BinaryPrimitives.WriteInt16LittleEndian(clip.AsSpan(i), (short)(i % 4 == 0 ? 500 : -500));
    else
        foreach (var sample in pattern == "isolated clicks" ? new[] { 1600, 3200, 4800, 6400 } : new[] { 1599, 1600, 12799, 12800 })
            BinaryPrimitives.WriteInt16LittleEndian(clip.AsSpan(sample * 2), 1800);
    Check(OfflineSpeech.PrepareAudio(clip, OfflineSpeech.SampleRate / 5).Rejection == "tooQuiet", pattern);
}

var minimum = new byte[6400];
for (var i = 0; i < 4 * 320; i += 2)
    BinaryPrimitives.WriteInt16LittleEndian(minimum.AsSpan(i), (short)(i % 4 == 0 ? 116 : -116));
Check(OfflineSpeech.PrepareAudio(minimum).Rejection is null, "four adjacent quiet windows");
Check(OfflineSpeech.PrepareAudio(minimum, 3200).Rejection is null, "CPU lead-in excluded from activity");

// Optional in-memory checks on a private set of known spoken commands, without decoding or logging their names.
if (args is [var recordings])
{
    var count = 0;
    foreach (var recording in Directory.EnumerateFiles(recordings, "*.wav"))
    {
        var pcm = OfflineSpeech.ReadReplay(recording);
        Check(OfflineSpeech.PrepareAudio(pcm).Rejection is null &&
              OfflineSpeech.PrepareAudio(pcm, 3200).Rejection is null, $"saved clip {++count}");
    }
    Check(count > 0, "saved commands present");
    Console.WriteLine($"Accepted {count} saved commands.");
}

foreach (var scenario in new[] { "continuous", "interrupted", "resumed", "delayed callbacks" })
{
    var clock = new ManualClock();
    var device = new TestInput();
    using var capture = new MicrophoneCapture(device, clock);
    clock.Advance(200);
    device.Deliver(200);
    clock.Advance(550);
    if (scenario is "continuous")
        device.Deliver(550);
    if (scenario is "resumed")
    {
        clock.Advance(20);
        device.Deliver(20);
    }
    if (scenario is "delayed callbacks")
        device.FlushMilliseconds = 550;

    if (scenario is "interrupted" or "resumed")
    {
        try { await capture.FinishAsync(CancellationToken.None); }
        catch (IOException) { continue; }
        throw new Exception($"Partial microphone recording accepted: {scenario}");
    }
    var recorded = await capture.FinishAsync(CancellationToken.None);
    Check(recorded.Length == 750 * device.WaveFormat.AverageBytesPerSecond / 1000, scenario);
}
foreach (var duration in new[] { 5000, 5020, 5200 })
{
    var clock = new ManualClock();
    var device = new TestInput { FlushMilliseconds = 20 };
    using var capture = new MicrophoneCapture(device, clock);
    clock.Advance(duration);
    device.Deliver(duration);
    Check(capture.Expired == (duration == 5200), $"release deadline at {duration} ms");
    if (capture.Expired)
    {
        try { await capture.FinishAsync(CancellationToken.None); }
        catch (CaptureTooLongException) { continue; }
        throw new Exception("An expired capture reached transcription.");
    }
    Check((await capture.FinishAsync(CancellationToken.None)).Length == OfflineSpeech.MaxPcmBytes,
          $"bounded release at {duration} ms");
}
{
    var device = new TestInput();
    using var capture = new MicrophoneCapture(device);
    device.StopRecording();
    Check(capture.Interrupted, "device disconnected before release");
}
await MailboxChecks.Verify();
Console.WriteLine("All audio preparation, capture and mailbox checks passed.");

static void Check(bool passed, string name)
{
    if (!passed)
        throw new Exception($"Audio check failed: {name}");
}

sealed class ManualClock : TimeProvider
{
    private long _ticks;
    public override long TimestampFrequency => TimeSpan.TicksPerSecond;
    public override long GetTimestamp() => _ticks;
    public void Advance(int milliseconds) => _ticks += TimeSpan.FromMilliseconds(milliseconds).Ticks;
}

sealed class TestInput : IWaveIn
{
    public event EventHandler<WaveInEventArgs>? DataAvailable;
    public event EventHandler<StoppedEventArgs>? RecordingStopped;
    public WaveFormat WaveFormat { get; set; } = new(OfflineSpeech.SampleRate, 16, 1);
    public int FlushMilliseconds { get; set; }
    public void StartRecording() { }
    public void Deliver(int milliseconds)
    {
        var buffer = new byte[milliseconds * WaveFormat.AverageBytesPerSecond / 1000];
        DataAvailable?.Invoke(this, new(buffer, buffer.Length));
    }
    public void StopRecording()
    {
        if (FlushMilliseconds > 0)
            Deliver(FlushMilliseconds);
        RecordingStopped?.Invoke(this, new(null));
    }
    public void Dispose() { }
}
