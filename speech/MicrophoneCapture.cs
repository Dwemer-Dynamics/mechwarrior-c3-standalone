using System.Diagnostics;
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
    private readonly Stopwatch _age = new();
    private bool _closed;
    private bool _overflow;
    private long _lastData = Stopwatch.GetTimestamp();

    public MicrophoneCapture() : this(new WaveInEvent
    {
        DeviceNumber = -1,
        WaveFormat = new WaveFormat(OfflineSpeech.SampleRate, 16, 1),
        BufferMilliseconds = 20
    }) { }

    internal MicrophoneCapture(IWaveIn input)
    {
        _input = input;
        _input.DataAvailable += OnData;
        _input.RecordingStopped += OnStopped;
        try
        {
            _input.StartRecording();
            _age.Start();
        }
        catch
        {
            Dispose();
            throw;
        }
    }

    public bool Expired => _age.Elapsed >= TimeSpan.FromSeconds(OfflineSpeech.MaxSeconds);

    public async Task<byte[]> FinishAsync(CancellationToken cancellation)
    {
        // A device may stop delivering buffers without reporting a WinMM error. Discard the
        // partial phrase, which can be missing a pilot name or negation at the end.
        lock (_gate)
        {
            if (_stopped.Task.IsCompleted || Stopwatch.GetElapsedTime(_lastData) > TimeSpan.FromMilliseconds(400))
                throw new IOException("Microphone input was interrupted before release.");
        }
        _input.StopRecording();
        var error = await _stopped.Task.WaitAsync(TimeSpan.FromSeconds(2), cancellation);
        if (error is not null)
            throw new IOException("The microphone stopped with a device error.", error);
        lock (_gate)
            return _overflow ? [] : _buffer.ToArray();
    }

    private void OnData(object? sender, WaveInEventArgs data)
    {
        lock (_gate)
        {
            if (_closed)
                return;
            if (data.BytesRecorded > 0)
                _lastData = Stopwatch.GetTimestamp();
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
