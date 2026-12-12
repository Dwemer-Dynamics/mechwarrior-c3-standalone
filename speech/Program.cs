using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading.Channels;

namespace C3;

internal static class Program
{
    public static async Task<int> Main(string[] args)
    {
        var managedSession = args.Length > 0 && args[^1] == "--managed-session";
        if (managedSession)
            args = args[..^1];
        var cpuOnly = args.Length > 0 && args[^1] == "--cpu";
        if (cpuOnly)
            args = args[..^1];
        var traceIntent = args.Length > 0 && args[^1] == "--trace-intent";
        if (traceIntent)
            args = args[..^1];
        var traceTiming = args.Length > 0 && args[^1] == "--trace-timing";
        if (traceTiming)
            args = args[..^1];
        string? vulkanModel = null;
        if (args.Length >= 2 && args[^2] == "--vulkan-model")
        {
            vulkanModel = args[^1];
            args = args[..^2];
        }
        var intentProbe = args is ["--intent-plan", _];
        var listening = args is ["--listen" or "--listen-replay", ..];
        if (!intentProbe && args is not ["--replay" or "--replay-plan" or "--listen", _, _] and
            not ["--listen-replay", _, _, _] ||
            (managedSession || traceTiming || vulkanModel is not null) && !listening ||
            traceIntent && args is not ["--replay-plan" or "--listen" or "--listen-replay", ..])
        {
            Console.Error.WriteLine("Use --replay <model.bin> <audio.wav>, --replay-plan with a battle snapshot on stdin, --listen <model.bin> <mailbox folder>, --listen-replay <model.bin> <mailbox folder> <audio.wav>, or --intent-plan <transcript> with a battle snapshot on stdin. Optional flags in order are --vulkan-model <model.bin> and --trace-timing for mailbox modes, --trace-intent for snapshot or mailbox modes, and --cpu.");
            return 2;
        }

        using var interrupted = new CancellationTokenSource();
        using var supervisorPipe = managedSession ? Console.OpenStandardInput() : null;
        if (supervisorPipe is not null)
            _ = StopOnSupervisorExitAsync(supervisorPipe, interrupted);
        Console.CancelKeyPress += (_, eventArgs) =>
        {
            eventArgs.Cancel = true;
            interrupted.Cancel();
        };

        try
        {
            interrupted.Token.ThrowIfCancellationRequested();
            if (intentProbe)
            {
                var battle = await JsonSerializer.DeserializeAsync<BattleSnapshot>(Console.OpenStandardInput(),
                    Mailbox.Json, interrupted.Token);
                var plan = Mailbox.ResolveTranscript(args[1], Mailbox.ParseTranscript(args[1]), battle);
                Console.WriteLine(JsonSerializer.Serialize(new { plan.Source, plan.Resolution, plan.Intent }, Mailbox.Json));
                return 0;
            }

            using var speech = new OfflineSpeech(args[1], cpuOnly, vulkanModel,
                managedSession ? Console.Error.WriteLine : null);
            if (args[0] is "--listen" or "--listen-replay")
            {
                Console.Error.WriteLine($"Local speech model {Path.GetFileName(speech.ModelPath)} ({speech.Backend}).");
                Func<IUtteranceCapture> beginCapture = static () => new MicrophoneCapture();
                if (args[0] == "--listen-replay")
                {
                    var replay = OfflineSpeech.ReadReplay(args[3]);
                    beginCapture = () => new ReplayCapture(replay);
                }
                await Mailbox.ListenAsync(args[2], speech.WarmUpAsync, speech.TranscribeAsync, beginCapture,
                    traceTiming, traceIntent, interrupted.Token);
                return 0;
            }

            var pcm = OfflineSpeech.ReadReplay(args[2]);
            var snapshot = args[0] == "--replay-plan"
                ? await JsonSerializer.DeserializeAsync<BattleSnapshot>(Console.OpenStandardInput(), Mailbox.Json, interrupted.Token)
                : null;
            var watch = Stopwatch.StartNew();
            var recognition = await speech.TranscribeAsync(pcm, interrupted.Token);
            var transcript = recognition.Text;
            var decodeMs = watch.Elapsed.TotalMilliseconds;
            var command = Mailbox.ParseTranscript(transcript);
            if (args[0] == "--replay-plan")
            {
                var plan = Mailbox.ResolveTranscript(transcript, command, snapshot);
                Console.WriteLine(JsonSerializer.Serialize(new { transcript, command, plan.Source, plan.Resolution, decodeMs }, Mailbox.Json));
                if (traceIntent)
                    Mailbox.TraceIntent(transcript, plan, snapshot);
            }
            else
            {
                Console.WriteLine(JsonSerializer.Serialize(new { transcript, command, decodeMs }, Mailbox.Json));
            }
            return 0;
        }
        catch (OperationCanceledException) when (interrupted.IsCancellationRequested)
        {
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }

    private static async Task StopOnSupervisorExitAsync(Stream pipe, CancellationTokenSource interrupted)
    {
        try
        {
            // EOF also arrives if the supervisor crashes, when Windows closes its end of the pipe.
            await pipe.ReadExactlyAsync(new byte[1], interrupted.Token);
        }
        catch (OperationCanceledException) when (interrupted.IsCancellationRequested)
        {
            return;
        }
        catch (IOException)
        {
            // A broken supervisor pipe also ends the managed session.
        }
        catch (ObjectDisposedException)
        {
            return;
        }

        try { interrupted.Cancel(); }
        catch (ObjectDisposedException) { }
    }
}

// The isolated harness can exercise the real mailbox and recognizer using a known WAV.
internal sealed class ReplayCapture(byte[] pcm) : IUtteranceCapture
{
    private readonly long _start = Stopwatch.GetTimestamp();

    public bool Expired => Stopwatch.GetElapsedTime(_start) > MicrophoneCapture.ReleaseDeadline;

    public Task<byte[]> FinishAsync(CancellationToken cancellation) =>
        cancellation.IsCancellationRequested ? Task.FromCanceled<byte[]>(cancellation) : Task.FromResult(pcm);

    public void Dispose() { }
}

internal enum Phase { Unspecified, Begin, Commit, Cancel }

internal sealed record SpeechRequest(int Version, Guid Session, Guid Utterance, Phase Phase, BattleSnapshot? Snapshot = null)
{
    public (int, Guid, Guid) Key => (Version, Session, Utterance);
}

internal sealed record SpeechResponse(int Version, Guid Session, Guid Utterance, SpokenCommand? Command);
internal sealed record RuntimeSpeechResponse(int Version, Guid Session, Guid Utterance, Resolution Resolution);
internal sealed record TranscriptResolution(Resolution Resolution, IntentObservation Intent)
{
    public string Source => Resolution.Plan is null ? "rejected" : Intent.Status == IntentStatus.ExactOrder ? "local" : "intent";
}

internal sealed class MailboxGuidConverter : JsonConverter<Guid>
{
    public override Guid Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        if (reader.TokenType == JsonTokenType.String)
        {
            var value = reader.GetString();
            if (Guid.TryParseExact(value, "D", out var guid) || Guid.TryParseExact(value, "N", out guid))
                return guid;
        }
        // Unreal's Guid-to-String node omits dashes. The editor harness uses the dashed form.
        throw new JsonException("A mailbox identifier must be a GUID with or without dashes.");
    }

    public override void Write(Utf8JsonWriter writer, Guid value, JsonSerializerOptions options) =>
        writer.WriteStringValue(value);
}

internal static class Mailbox
{
    private const int MaxRequestBytes = 128 * 1024;
    private sealed record Envelope(SpeechRequest Request, string Payload);
    private sealed record CommittedCapture(Envelope Commit, byte[] Pcm, long Observed, long Captured, Reason Failure);
    internal static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        Converters = { new MailboxGuidConverter(), new JsonStringEnumConverter(JsonNamingPolicy.CamelCase, allowIntegerValues: false) }
    };

    public static async Task ListenAsync(string directory, Func<CancellationToken, Task> warmUp,
        Func<byte[], CancellationToken, Task<SpeechRecognition>> transcribe,
        Func<IUtteranceCapture> beginCapture, bool traceTiming, bool traceIntent,
        CancellationToken cancellation)
    {
        directory = Path.GetFullPath(directory);
        Directory.CreateDirectory(directory);
        using var ownership = File.Open(Path.Combine(directory, "helper.lock"), FileMode.OpenOrCreate,
            FileAccess.ReadWrite, FileShare.None);
        var requestPath = Path.Combine(directory, "request.json");
        var responsePath = Path.Combine(directory, "response.json");
        var stagingPath = Path.Combine(directory, $"response-{Guid.NewGuid():N}.tmp");
        IUtteranceCapture? capture = null;
        (int, Guid, Guid)? active = null;
        var failure = Reason.None;
        var prior = Read(requestPath);
        await warmUp(cancellation);
        cancellation.ThrowIfCancellationRequested();
        PrimeRequestPipeline();

        // A helper restart must not act on a request left behind by a previous process.
        Envelope? envelope = Read(requestPath);
        var seen = envelope?.Request.Key;
        var completed = prior?.Request is { Phase: Phase.Commit or Phase.Cancel } ? prior.Request.Key : default;
        // Never start recording half-way through a press. A release during startup gets
        // a matching negative reply rather than a decode of the tail of the sentence.
        if (envelope?.Request is { Phase: Phase.Begin } warming)
        {
            active = warming.Key;
            failure = Reason.HelperNotReady;
        }
        var lastValidRead = Stopwatch.GetTimestamp();
        var changes = Channel.CreateBounded<bool>(1);
        using var watcher = WatchRequest(directory, changes.Writer);
        var waitForChange = changes.Reader.WaitToReadAsync(cancellation).AsTask();

        using var replyStop = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        var commits = Channel.CreateBounded<CommittedCapture>(new BoundedChannelOptions(1)
        {
            SingleReader = true,
            SingleWriter = true,
            FullMode = BoundedChannelFullMode.DropOldest
        });
        var replies = PublishRepliesAsync(commits.Reader, transcribe, requestPath, responsePath, stagingPath,
            traceTiming, traceIntent, replyStop.Token);
        Console.Error.WriteLine(VoiceStartup.Ready);

        try
        {
            while (true)
            {
                // A notification is only a wake-up hint. Polling still handles missed notifications and partial writes.
                var pollMilliseconds = watcher is null || capture is not null ? 10 : 100;
                await Task.WhenAny(waitForChange, Task.Delay(pollMilliseconds, cancellation));
                cancellation.ThrowIfCancellationRequested();
                if (changes.Reader.TryRead(out _))
                    waitForChange = changes.Reader.WaitToReadAsync(cancellation).AsTask();

                if (replies.IsCompleted)
                    await replies;

                envelope = Read(requestPath, envelope);
                var request = envelope?.Request;
                if (request is not null)
                    lastValidRead = Stopwatch.GetTimestamp();

                // Victory writes the request in place. A poll can catch the file mid-write.
                var requestLost = request is null && Stopwatch.GetElapsedTime(lastValidRead).TotalMilliseconds > 50;
                var superseded = request is not null && (request.Key != active || request.Phase == Phase.Cancel);
                if (requestLost || superseded)
                {
                    if (capture is not null)
                        DiscardCapture(capture);
                    capture = null;
                    active = null;
                    failure = Reason.None;
                    if (request?.Phase == Phase.Cancel)
                        completed = request.Key;
                }
                if (capture is not null && (capture.Expired || capture.Interrupted))
                {
                    failure = capture.Expired ? Reason.CaptureExpired : Reason.CaptureInterrupted;
                    DiscardCapture(capture);
                    capture = null;
                    Console.Error.WriteLine($"Voice capture stopped: {failure}.");
                }

                if (request is { Phase: Phase.Begin } && request.Key != seen && request.Key != completed)
                {
                    seen = request.Key;
                    active = request.Key;
                    try
                    {
                        capture = beginCapture();
                        Console.Error.WriteLine("Local speech helper listening.");
                    }
                    catch (Exception error) when (IsCaptureFailure(error))
                    {
                        failure = Reason.MicrophoneUnavailable;
                        Console.Error.WriteLine($"Microphone unavailable for {request.Utterance:D}: {error.Message}");
                    }
                }
                else if (envelope is { Request: { Phase: Phase.Commit } commit } && commit.Key != completed)
                {
                    var commitObserved = traceTiming ? Stopwatch.GetTimestamp() : 0;
                    byte[] pcm = [];
                    completed = commit.Key;
                    var outcome = commit.Key == active ? failure : Reason.HelperNotReady;
                    var committedCapture = capture;
                    capture = null;
                    active = null;
                    failure = Reason.None;
                    try
                    {
                        if (committedCapture is not null && outcome == Reason.None)
                            using (committedCapture)
                                pcm = await committedCapture.FinishAsync(cancellation);
                    }
                    catch (CaptureTooLongException)
                    {
                        outcome = Reason.CaptureExpired;
                    }
                    catch (Exception error) when (IsCaptureFailure(error))
                    {
                        Console.Error.WriteLine($"Discarded interrupted recording {commit.Utterance:D}: {error.Message}");
                        outcome = Reason.CaptureInterrupted;
                    }

                    var captureFinished = traceTiming ? Stopwatch.GetTimestamp() : 0;
                    // Keep polling for new presses while the single worker owns the decoder and response file.
                    commits.Writer.TryWrite(new(envelope, pcm, commitObserved, captureFinished, outcome));
                }
            }
        }
        finally
        {
            changes.Writer.TryComplete();
            replyStop.Cancel();
            commits.Writer.TryComplete();
            try
            {
                await replies;
            }
            catch (OperationCanceledException) when (replyStop.IsCancellationRequested)
            {
            }
            finally
            {
                if (capture is not null)
                    DiscardCapture(capture);
                File.Delete(stagingPath);
            }
        }
    }

    private static bool IsCaptureFailure(Exception error) => error is NAudio.MmException or IOException
        or UnauthorizedAccessException or InvalidOperationException or TimeoutException
        or System.Runtime.InteropServices.COMException;

    private static void DiscardCapture(IUtteranceCapture capture)
    {
        try { capture.Dispose(); }
        catch (Exception error) when (IsCaptureFailure(error))
        {
            Console.Error.WriteLine($"Could not close the interrupted microphone recording: {error.Message}");
        }
    }

    private static FileSystemWatcher? WatchRequest(string directory, ChannelWriter<bool> changes)
    {
        FileSystemWatcher? watcher = null;
        try
        {
            watcher = new FileSystemWatcher(directory, "request.json")
            {
                NotifyFilter = NotifyFilters.FileName | NotifyFilters.LastWrite | NotifyFilters.Size
            };
            watcher.Changed += (_, _) => changes.TryWrite(true);
            watcher.Created += (_, _) => changes.TryWrite(true);
            watcher.Deleted += (_, _) => changes.TryWrite(true);
            watcher.Renamed += (_, _) => changes.TryWrite(true);
            watcher.Error += (_, _) => changes.TryWrite(true);
            watcher.EnableRaisingEvents = true;
            return watcher;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            watcher?.Dispose();
            return null;
        }
    }

    private static async Task PublishRepliesAsync(ChannelReader<CommittedCapture> commits,
        Func<byte[], CancellationToken, Task<SpeechRecognition>> transcribe,
        string requestPath, string responsePath, string stagingPath, bool traceTiming, bool traceIntent,
        CancellationToken cancellation)
    {
        var roster = new MissionRoster();
        await foreach (var item in commits.ReadAllAsync(cancellation))
        {
            if (!await CommitIsCurrentAsync(requestPath, item.Commit, cancellation))
                continue;

            var decodeStarted = Stopwatch.GetTimestamp();
            var recognition = item.Failure == Reason.None
                ? await transcribe(item.Pcm, cancellation)
                : new SpeechRecognition("", JsonNamingPolicy.CamelCase.ConvertName(item.Failure.ToString()), 0);
            var transcript = recognition.Text;
            var decodeFinished = Stopwatch.GetTimestamp();
            var request = item.Commit.Request;
            var command = ParseTranscript(transcript);
            var snapshot = roster.Observe(request);
            var failed = item.Failure != Reason.None ? item.Failure : recognition.AudioState switch
            {
                "tooShort" => Reason.TooShort,
                "tooQuiet" => Reason.TooQuiet,
                "noSpeechDecoded" => Reason.NoSpeechDecoded,
                "decodeFailed" => Reason.DecodeFailed,
                "invalidPcm" => Reason.CaptureInterrupted,
                _ => Reason.None
            };
            TranscriptResolution? plan = request.Version != 2 ? null :
                failed != Reason.None ? new(Resolution.Reject(failed), new(IntentStatus.Unresolved)) :
                ResolveTranscript(transcript, command, snapshot);
            var response = EncodeReply(request, command, plan?.Resolution);
            var resolutionEncoded = traceTiming ? Stopwatch.GetTimestamp() : 0;
            if (!await CommitIsCurrentAsync(requestPath, item.Commit, cancellation))
                continue;

            try
            {
                await File.WriteAllTextAsync(stagingPath, response, cancellation);
                if (!await PublishIfCurrentAsync(requestPath, item.Commit, stagingPath, responsePath, cancellation))
                    continue;
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException)
            {
                Console.Error.WriteLine($"Could not publish speech reply {request.Utterance:D}: {error.Message}");
                continue;
            }

            if (traceTiming)
            {
                var published = Stopwatch.GetTimestamp();
                Console.Error.WriteLine(JsonSerializer.Serialize(new
                {
                    activity = "speech_timing",
                    request.Session,
                    request.Utterance,
                    frequency = Stopwatch.Frequency,
                    commitObserved = item.Observed,
                    captureFinished = item.Captured,
                    captureMs = (int)(1000L * item.Pcm.Length / sizeof(short) / OfflineSpeech.SampleRate),
                    audioState = recognition.AudioState,
                    peakRms = Math.Round(recognition.PeakRms, 6),
                    decodeStarted,
                    decodeFinished,
                    resolutionEncoded,
                    published
                }, Json));
            }
            if (plan is not null)
            {
                var mailbox = Path.GetDirectoryName(responsePath)!;
                if (plan.Resolution.Plan?.OrderClass == OrderClass.GoToLocationOrder)
                    RotateTrace(mailbox, "move-jobs");
                RotateTrace(mailbox, "order-timing");
                Console.Error.WriteLine(JsonSerializer.Serialize(new
                {
                    activity = "speech_order", request.Session, request.Utterance, recognition.AudioState,
                    decodeMs = Math.Round(Stopwatch.GetElapsedTime(decodeStarted, decodeFinished).TotalMilliseconds, 1),
                    plan.Source, plan.Resolution.Reason,
                    order = plan.Resolution.Plan?.OrderClass,
                    recipients = plan.Resolution.Plan?.OrderInfo.OrderRecipients,
                }, Json));
                if (traceIntent)
                {
                    RotateTrace(mailbox, "speech-intent");
                    try
                    {
                        File.AppendAllText(Path.Combine(mailbox, "speech-intent.jsonl"),
                            FormatIntentTrace(transcript, plan, request.Snapshot, request.Utterance, request.Session)
                            + Environment.NewLine);
                    }
                    catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                    {
                        Console.Error.WriteLine($"Could not write the optional transcript trace: {error.Message}");
                    }
                }
            }
        }
    }

    private static void RotateTrace(string mailbox, string name)
    {
        const long rotationBytes = 1024 * 1024;
        var current = new FileInfo(Path.Combine(mailbox, $"{name}.jsonl"));
        try
        {
            if (current.Exists && current.Length >= rotationBytes)
                File.Move(current.FullName, Path.Combine(mailbox, $"{name}.previous.jsonl"), overwrite: true);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Console.Error.WriteLine($"Could not rotate {name} trace: {error.Message}");
        }
    }

    private static async ValueTask<bool> PublishIfCurrentAsync(string requestPath, Envelope commit,
        string stagingPath, string responsePath, CancellationToken cancellation)
    {
        for (var attempt = 0; await CommitIsCurrentAsync(requestPath, commit, cancellation); attempt++)
        {
            try
            {
                File.Move(stagingPath, responsePath, overwrite: true);
                return true;
            }
            catch (Exception error) when (attempt < 9 && error is (IOException or UnauthorizedAccessException))
            {
                // A reader can temporarily hold the destination without Windows delete sharing.
                await Task.Delay(10, cancellation);
            }
        }
        return false;
    }

    private static async ValueTask<bool> CommitIsCurrentAsync(string requestPath, Envelope commit,
        CancellationToken cancellation)
    {
        for (var attempt = 0; attempt < 3; attempt++)
        {
            cancellation.ThrowIfCancellationRequested();
            var current = Read(requestPath, commit);
            if (current is not null)
                return current == commit;

            // A failed read can be a partial in-place write. A valid different request supersedes immediately.
            if (attempt < 2)
                await Task.Delay(10, cancellation);
        }
        return false;
    }

    private static void PrimeRequestPipeline()
    {
        // Prime request metadata and the accepted reply path with in-memory fixture data.
        var controller = new ActorRef("fixture-controller", 1);
        var issuer = new ActorRef("fixture-issuer", 1);
        var pilot = new ActorRef("fixture-pilot", 1);
        var target = new ActorRef("fixture-target", 1);
        var marker = new ActorRef("fixture-marker", 1);
        var destination = new WorldPoint(100, 0, 0);
        var snapshot = new BattleSnapshot(controller, issuer, true, target, new(null, destination),
            [new(target, "Atlas", Attitude.Hostile, Visibility.Visible, true)],
            [new(3, "Rook", pilot, true, true, FireMode.WeaponsFree)],
            [], target, [new(marker, "Bravo", destination, true)]);
        var fixture = new SpeechRequest(2, Guid.NewGuid(), Guid.NewGuid(), Phase.Commit, snapshot);
        var payload = JsonSerializer.Serialize(fixture, Json);
        var request = JsonSerializer.Deserialize<SpeechRequest>(payload, Json)
            ?? throw new InvalidOperationException("Could not initialize the local request codec.");
        const string transcript = "Get this Atlas off me";
        var command = ParseTranscript(transcript);
        var plan = ResolveTranscript(transcript, command, request.Snapshot);
        _ = EncodeReply(request, command, plan.Resolution);
    }

    private static string EncodeReply(SpeechRequest request, SpokenCommand? command, Resolution? resolution) =>
        resolution is null
            ? JsonSerializer.Serialize(new SpeechResponse(1, request.Session, request.Utterance,
                command is { Aim: not ReticleAttack.None } or { UnmarkedDefense: true } ? null : command), Json)
            : JsonSerializer.Serialize(new RuntimeSpeechResponse(2, request.Session, request.Utterance, resolution), Json);

    internal static SpokenCommand? ParseTranscript(string transcript) =>
        CommandLanguage.TryParse(transcript, out var parsed, isSpeech: true) ? parsed : null;

    internal sealed class MissionRoster
    {
        private Guid _session;
        private readonly HashSet<string> _names = new(StringComparer.OrdinalIgnoreCase);

        internal BattleSnapshot? Observe(SpeechRequest request)
        {
            if (request.Session != _session)
            {
                _names.Clear();
                _session = request.Session;
            }
            if (request.Snapshot is not { } state || !IsValidSnapshot(state))
                return request.Snapshot;
            foreach (var pilot in state.Lance)
                if (_names.Count < 64 && !string.IsNullOrWhiteSpace(pilot.Callsign))
                    _names.Add(pilot.Callsign);
            return state with { ReservedCallsigns = [.. _names] };
        }
    }

    internal static TranscriptResolution ResolveTranscript(string transcript, SpokenCommand? command, BattleSnapshot? snapshot,
        IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks = null)
    {
        if (snapshot is null || !IsValidSnapshot(snapshot))
            return new(Resolution.Reject(command is null ? Reason.UnsupportedCommand : Reason.InvalidBattleSnapshot),
                new(IntentStatus.InvalidSnapshot));

        // Only the bridge observes a native post. Proposals, refusals and timeouts
        // never advance or erase the previous per-pawn target.
        lastAttacks ??= snapshot.Lance.Where(m => m.LastPostedTarget.HasValue)
            .GroupBy(m => m.Pawn).Where(g => g.Count() == 1)
            .ToDictionary(g => g.Key, g => g.First().LastPostedTarget!.Value);
        var exact = command is { } spoken
            ? CommandResolver.Resolve(spoken, snapshot, isSpeech: true, lastAttacks)
            : Resolution.Reject(Reason.UnsupportedCommand);
        if (exact.Plan is not null)
            return new(exact, new(IntentStatus.ExactOrder));
        if (exact.Reason != Reason.UnknownCallsign &&
            command is { Aim: not ReticleAttack.None } or { NativeAttackTarget: true })
            return new(exact, new(IntentStatus.Unresolved));

        var intent = LocalIntentProbe.Inspect(transcript, snapshot, lastAttacks);
        var alternative = intent.Resolution;
        if (command is null)
            return new(alternative ?? exact, intent);

        if (alternative?.Plan is not null && intent.Candidate is { } proposed)
        {
            var original = command.Value;
            var sameAddress = original.Recipient == proposed.Recipient;
            // An unpunctuated trailing slot can narrow an otherwise unaddressed
            // order. A different leading recipient must never be replaced.
            var trailingSlot = original.Recipient == "lance" &&
                CommandResolver.AlphaSlot(proposed.Recipient, true) is not null;
            if (exact.Reason is Reason.UnsupportedCommand or Reason.UnknownCallsign)
                return new(alternative, intent);
            var bareAttack = sameAddress && original.Chassis is "please" or "now" or "right now" &&
                proposed is { OrderClass: OrderClass.ToggleHoldFireWeaponsFreeOrder, RequestedFireMode: FireMode.WeaponsFree };
            if (exact.Reason == Reason.NoVisibleHostile && (proposed.OrderClass == OrderClass.AttackOrder || bareAttack) &&
                (sameAddress || trailingSlot) && !snapshot.Contacts.Any(c =>
                    string.Equals(c.Chassis, original.Chassis, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(c.DisplayName, original.Chassis, StringComparison.OrdinalIgnoreCase)))
                return new(alternative, intent);

            // Open-ended names can swallow a courtesy/radio ending, or the final
            // slot. Try the shorter interpretation only if the literal is absent,
            // including unavailable pilots and inactive mission labels.
            var literal = original.Waypoint ?? original.EscortTarget;
            if (literal is not null && (sameAddress || trailingSlot) &&
                !snapshot.Waypoints.Any(w => w.Name.Equals(literal, StringComparison.OrdinalIgnoreCase)) &&
                !CommandResolver.IsReservedCallsign(snapshot, literal, true) &&
                CommandResolver.MatchingCallsigns(snapshot, literal, true).Length == 0)
            {
                if (exact.Reason == Reason.UnknownWaypoint && alternative.Plan.Waypoint is not null &&
                    original.OrderClass == proposed.OrderClass && original.RequestedFireMode == proposed.RequestedFireMode)
                    return new(alternative, intent);
                if (exact.Reason == Reason.TargetUnavailable && sameAddress && original.OrderClass == OrderClass.EscortOrder &&
                    (proposed.OrderClass == OrderClass.EscortOrder ||
                     proposed.UnmarkedDefense && alternative.Plan.Waypoint is not null &&
                     proposed.RequestedFireMode == FireMode.WeaponsFree))
                    return new(alternative, intent);
            }
        }
        return new(exact, intent);
    }

    internal static void TraceIntent(string transcript, TranscriptResolution plan, BattleSnapshot? snapshot,
        Guid? utterance = null) =>
        Console.Error.WriteLine(FormatIntentTrace(transcript, plan, snapshot, utterance, null));

    private static string FormatIntentTrace(string transcript, TranscriptResolution plan, BattleSnapshot? snapshot,
        Guid? utterance, Guid? session)
    {
        var attackContext = snapshot is not null &&
            plan.Resolution.Reason is Reason.NoVisibleHostile or Reason.AmbiguousTarget
            ? new
            {
                lockedTargetPresent = snapshot.NativeAttackTarget is not null,
                reticleActorPresent = snapshot.Reticle.HitActor is not null,
                contacts = snapshot.Contacts.Select(contact => new
                {
                    contact.Chassis, contact.DisplayName, contact.DistanceCm, contact.Attitude, contact.Visibility, contact.Alive,
                    isLocked = contact.Actor == snapshot.NativeAttackTarget,
                    underReticle = contact.Actor == snapshot.Reticle.HitActor
                }).ToArray()
            }
            : null;
        return JsonSerializer.Serialize(new
        {
            activity = "intent_observation", session, utterance, transcript, actualSource = plan.Source,
            actualReason = plan.Resolution.Reason,
            actualOrder = plan.Resolution.Plan?.OrderClass,
            recipients = plan.Resolution.Plan?.OrderInfo.OrderRecipients,
            waypoint = plan.Resolution.Plan?.Waypoint?.Name,
            requestedFireMode = plan.Resolution.Plan?.RequestedFireMode,
            escortTarget = plan.Resolution.Plan is { OrderClass: OrderClass.EscortOrder } escort
                ? escort.OrderInfo.OrderContext.TargetActor : null,
            plan.Intent, attackContext,
            attackTarget = plan.Resolution.Plan is { OrderClass: OrderClass.AttackOrder } order
                ? order.OrderInfo.OrderContext.TargetActor : null
        }, Json);
    }

    private static bool IsValidSnapshot(BattleSnapshot snapshot) =>
        HasIdentity(snapshot.Instigator) && HasIdentity(snapshot.IssuerPawn) && snapshot.Reticle is not null &&
        (snapshot.SelectedFriendly is not { } selectedFriendly || HasIdentity(selectedFriendly)) &&
        snapshot.ReservedCallsigns is not { Length: > 64 } && snapshot.ReservedCallsigns?.Any(string.IsNullOrWhiteSpace) != true &&
        !(snapshot.Contacts.IsDefault || snapshot.Lance.IsDefault || snapshot.Lance.Length > 8 ||
            snapshot.Waypoints.IsDefault ||
            snapshot.Contacts.Any(contact => contact is null || !HasIdentity(contact.Actor) || contact.Chassis is null) ||
            snapshot.Lance.Any(member => member is null || !HasIdentity(member.Pawn) || member.Callsign is null ||
                member.LastPostedTarget is { } previous && !HasIdentity(previous)) ||
            snapshot.Waypoints.Any(waypoint => waypoint is null || !HasIdentity(waypoint.Marker) || waypoint.Name is null));

    private static bool HasIdentity(ActorRef actor) => actor.Generation > 0 && !string.IsNullOrWhiteSpace(actor.Id);

    private static Envelope? Read(string path, Envelope? previous = null)
    {
        try
        {
            // The game overwrites this file on release. Close it before parsing the snapshot.
            string payload;
            using (var stream = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                if (stream.Length > MaxRequestBytes)
                    return null;
                using var reader = new StreamReader(stream);
                payload = reader.ReadToEnd();
            }
            if (payload == previous?.Payload)
                return previous;
            var request = JsonSerializer.Deserialize<SpeechRequest>(payload, Json);
            if (request is not { Version: 1 or 2, Phase: Phase.Begin or Phase.Commit or Phase.Cancel } ||
                request.Session == Guid.Empty || request.Utterance == Guid.Empty ||
                (request.Version == 1 && request.Snapshot is not null) ||
                (request.Version == 2 && (request.Phase == Phase.Commit) != (request.Snapshot is not null)))
                return null;
            return new(request, payload);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;
        }
    }
}
