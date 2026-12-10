using NAudio.Wave;

namespace C3;

internal interface IUtteranceCapture : IDisposable
{
    bool Expired { get; }
    Task<byte[]> FinishAsync(CancellationToken cancellation);
}

internal sealed class MicrophoneCapture : IUtteranceCapture
{
    private readonly IWaveIn _input;
    private readonly MemoryStream _buffer = new();
    private readonly object _gate = new();
    private readonly TaskCompletionSource<Exception?> _stopped = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private static readonly TimeSpan MaxMissingAudio = TimeSpan.FromMilliseconds(400);
    private readonly TimeProvider _clock;
    private readonly long _started;
    private bool _closed;
    private bool _overflow;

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

    public bool Expired => _clock.GetElapsedTime(_started) >= TimeSpan.FromSeconds(OfflineSpeech.MaxSeconds);

    public async Task<byte[]> FinishAsync(CancellationToken cancellation)
    {
        var released = _clock.GetTimestamp();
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
            if (!_overflow && _clock.GetElapsedTime(_started, released) - delivered > MaxMissingAudio)
                throw new IOException("Microphone input was interrupted during the recording.");
            return _overflow ? [] : _buffer.ToArray();
        }
    }

    private void OnData(object? sender, WaveInEventArgs data)
    {
        lock (_gate)
        {
            if (_closed)
                return;
            if (_buffer.Length + data.BytesRecorded > OfflineSpeech.MaxPcmBytes)
                _overflow = true;
            if (!_overflow)
                _buffer.Write(data.Buffer, 0, data.BytesRecorded);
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
