using C3;
using System.Text.Json;

internal static class MailboxChecks
{
    internal static async Task Verify()
    {
        var root = Directory.CreateTempSubdirectory("C3-AudioChecks-").FullName;
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(12));
        var session = Guid.NewGuid();
        var pilot = new LanceMember(2, "Charlie", new("pilot", 1), true, true);
        var state = new BattleSnapshot(new("instigator", 1), new("issuer", 1), true, null,
            new(null, null), [], [pilot], [], null, []);
        var request = Path.Combine(root, "request.json");
        var response = Path.Combine(root, "response.json");
        var calls = 0;
        var decodes = 0;
        var signal = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var warm = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var listener = Mailbox.ListenAsync(root, ct => warm.Task.WaitAsync(ct), (pcm, ct) =>
        {
            ++decodes;
            return Task.FromResult(new SpeechRecognition("Follow me", "decoded", .08));
        }, () =>
        {
            var count = ++calls;
            signal.TrySetResult();
            return count switch
            {
                1 => throw new IOException("No device"),
                2 => new TestCapture(true, false),
                3 => new TestCapture(false, true),
                _ => new TestCapture(false, false)
            };
        }, false, false, deadline.Token);

        void Write(Guid id, Phase phase)
        {
            var value = new SpeechRequest(2, session, id, phase, phase == Phase.Commit ? state : null);
            File.WriteAllText(request + ".tmp", JsonSerializer.Serialize(value, Mailbox.Json));
            File.Move(request + ".tmp", request, true);
        }
        try
        {
            foreach (var expected in new[] {Reason.HelperNotReady, Reason.MicrophoneUnavailable,
                Reason.CaptureExpired, Reason.CaptureInterrupted, Reason.None})
            {
                var id = Guid.NewGuid();
                signal = new(TaskCreationOptions.RunContinuationsAsynchronously);
                Write(id, Phase.Begin);
                if (expected == Reason.HelperNotReady)
                    warm.SetResult();
                else
                    await signal.Task.WaitAsync(deadline.Token);
                Write(id, Phase.Commit);
                while (true)
                {
                    await Task.Delay(10, deadline.Token);
                    if (!File.Exists(response))
                        continue;
                    using var stream = File.Open(response, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                    var result = JsonSerializer.Deserialize<RuntimeSpeechResponse>(stream, Mailbox.Json)!;
                    if (result.Utterance != id)
                        continue;
                    if (result.Session != session || result.Resolution.Reason != expected ||
                        (result.Resolution.Plan != null) != (expected == Reason.None))
                        throw new InvalidOperationException($"Expected {expected}, received {result.Resolution.Reason}");
                    break;
                }
            }
            if (decodes != 1 || calls != 4)
                throw new InvalidOperationException("Unexpected microphone or decode during a rejected press.");
            var memory = new Mailbox.MissionRoster();
            var current = new SpeechRequest(2, session, Guid.NewGuid(), Phase.Commit, state);
            memory.Observe(current);
            var lost = current with { Snapshot = state with { Lance = [] } };
            if (memory.Observe(lost)!.ReservedCallsigns is not ["Charlie"] ||
                memory.Observe(lost with { Session = Guid.NewGuid() })!.ReservedCallsigns is not [])
                throw new InvalidOperationException("Pilot reservations must last exactly one mission.");
        }
        finally
        {
            await deadline.CancelAsync();
            try { await listener; } catch (OperationCanceledException) { }
            foreach (var file in new[] { request, response, request + ".tmp", Path.Combine(root, "helper.lock") })
                File.Delete(file);
            Directory.Delete(root);
        }
    }

    private sealed record TestCapture(bool Expired, bool Interrupted) : IUtteranceCapture
    {
        public Task<byte[]> FinishAsync(CancellationToken ct) => Task.FromResult(new byte[16000]);
        public void Dispose() { }
    }
}
