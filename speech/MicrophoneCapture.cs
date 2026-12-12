using NAudio.Wave;

namespace C3;

internal interface IUtteranceCapture : IDisposable
{
    bool Expired { get; }
    bool Interrupted => false;
    Task<byte[]> FinishAsync(CancellationToken cancellation);
}

internal sealed class CaptureTooLongException() : IOException("The five-second voice input limit was exceeded.") { }

internal sealed class MicrophoneCapture : IUtteranceCapture
{
    private readonly IWaveIn _input;
    private readonly MemoryStream _buffer = new();
    private readonly object _gate = new();
    private readonly TaskCompletionSource<Exception?> _stopped = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private static readonly TimeSpan MaxMissingAudio = TimeSpan.FromMilliseconds(400);
    // Allow the final WinMM callbacks and the mailbox poll to straddle the five-second release.
    // Never keep or decode more than five seconds of PCM.
    internal static readonly TimeSpan ReleaseDeadline = TimeSpan.FromSeconds(OfflineSpeech.MaxSeconds) +
        TimeSpan.FromMilliseconds(100);
    private readonly TimeProvider _clock;
    private readonly long _started;
    private bool _closed;

    public MicrophoneCapture() : this(new WaveInEvent
    {
        DeviceNumber = -1,
        WaveFormat = new WaveFormat(OfflineSpeech.SampleRate, 16, 1),
        BufferMilliseconds = 20
    }) { }

    internal MicrophoneCapture(IWaveIn input, TimeProvider? clock = null)
    {
        _input = input;
        _clock = clock ?? TimeProvider.System;
        _started = _clock.GetTimestamp();
        _input.DataAvailable += OnData;
        _input.RecordingStopped += OnStopped;
        try
        {
            _input.StartRecording();
        }
        catch
        {
            Dispose();
            throw;
        }
    }

    public bool Expired => _clock.GetElapsedTime(_started) > ReleaseDeadline;
    public bool Interrupted => _stopped.Task.IsCompleted;

    public async Task<byte[]> FinishAsync(CancellationToken cancellation)
    {
        var released = _clock.GetTimestamp();
        var elapsed = _clock.GetElapsedTime(_started, released);
        if (elapsed > ReleaseDeadline)
            throw new CaptureTooLongException();
        lock (_gate)
        {
            if (_stopped.Task.IsCompleted)
                throw new IOException("Microphone input was interrupted before release.");
        }
        _input.StopRecording();
        var error = await _stopped.Task.WaitAsync(TimeSpan.FromSeconds(2), cancellation);
        if (error is not null)
            throw new IOException("The microphone stopped with a device error.", error);
        lock (_gate)
        {
            // A resumed device can have a fresh final buffer despite missing part of the order.
            // Count audio after WinMM drains queued buffers so delayed callbacks still count.
            var delivered = TimeSpan.FromSeconds((double)_buffer.Length / _input.WaveFormat.AverageBytesPerSecond);
            if (elapsed - delivered > MaxMissingAudio)
                throw new IOException("Microphone input was interrupted during the recording.");
            return _buffer.ToArray();
        }
    }

    private void OnData(object? sender, WaveInEventArgs data)
    {
        lock (_gate)
        {
            if (_closed)
                return;
            var remaining = OfflineSpeech.MaxPcmBytes - (int)_buffer.Length;
            _buffer.Write(data.Buffer, 0, Math.Min(remaining, data.BytesRecorded));
        }
    }

    private void OnStopped(object? sender, StoppedEventArgs stopped)
    {
        lock (_gate)
            _stopped.TrySetResult(stopped.Exception);
    }

    public void Dispose()
    {
        lock (_gate)
        {
            if (_closed)
                return;
            _closed = true;
            _buffer.Dispose();
        }
        _input.DataAvailable -= OnData;
        _input.RecordingStopped -= OnStopped;
        _input.Dispose();
    }
}
