using System.Text.Json;

namespace C3.Lifecycle;

// Join the game and helper records for each release. Unreal writes undashed GUIDs and the helper
// uses dashed GUIDs. A proposed order, a native post and observed movement are separate evidence.
internal sealed class VoiceReport
{
    private const string Unknown = "unknown";
    private readonly Dictionary<(Guid Session, Guid Utterance), Release> _releases = [];
    private readonly Dictionary<string, DateTimeOffset> _files = [];
    private int _helper;
    private DateTimeOffset _started;
    private string _version = Unknown;
    private string _backend = Unknown;
    private string _startup = "no startup evidence";
    private string _launch = "no launch marker";
    private bool _ready;
    private bool _ended;
    private bool _retried;
    private int _invalid;

    internal string CurrentBackend(int id, DateTimeOffset started) =>
        id == _helper && _ready && !_ended && (_started - started).Duration() < TimeSpan.FromSeconds(5)
            ? _backend : Unknown;

    internal void RecordFile(string name, DateTimeOffset written) => _files[name] = written;

    internal void Read(string name, string raw)
    {
        var line = raw.Trim().TrimStart('\ufeff');
        if (line.Length == 0)
            return;
        if (name == "C3-voice-launch.txt")
        {
            if (line is "missingHost" or "launchRequested" or "launchFailed")
                _launch = line;
            return;
        }
        if (name.StartsWith("lifecycle.", StringComparison.Ordinal))
        {
            var split = line.IndexOf(' ');
            if (split < 0 || !DateTimeOffset.TryParse(line[..split], out var time))
                return;
            line = line[(split + 1)..];
            if (!line.StartsWith('{'))
            {
                ReadStartup(line, time);
                return;
            }
        }
        else if (!name.EndsWith(".jsonl", StringComparison.Ordinal))
            return;

        try
        {
            using var data = JsonDocument.Parse(line);
            var row = data.RootElement;
            var move = Field(row, "move");
            var context = move.ValueKind == JsonValueKind.Object ? move : row;
            if (!Guid.TryParse(Text(context, "session"), out var session) || session == Guid.Empty ||
                !Guid.TryParse(Text(context, "utterance"), out var utterance) || utterance == Guid.Empty)
                return;
            if (!_releases.TryGetValue((session, utterance), out var release))
                _releases[(session, utterance)] = release = new();
            if (move.ValueKind == JsonValueKind.Object)
                release.ReadMove(row, move);
            else
                release.ReadEvent(row);
        }
        catch (JsonException)
        {
            // A writer can still be appending the final line while the report is collected.
            _invalid++;
        }
    }

    private void ReadStartup(string line, DateTimeOffset time)
    {
        if (line.StartsWith("Session host ", StringComparison.Ordinal) ||
            line.StartsWith("Started voice helper ", StringComparison.Ordinal))
        {
            if (line.StartsWith("Session host ", StringComparison.Ordinal))
                _retried = false;
            _helper = 0;
            if (line.Split(' ') is ["Started", "voice", "helper", var pid, ..])
                int.TryParse(pid, out _helper);
            _started = time;
            _backend = _version = Unknown;
            _ready = _ended = false;
            _startup = "started, readiness unconfirmed";
        }
        else if (line.StartsWith(VoiceStartup.VersionPrefix, StringComparison.Ordinal) &&
                 Version.TryParse(line[VoiceStartup.VersionPrefix.Length..], out var version))
            _version = version.ToString();
        else if (line == VoiceStartup.VulkanModel)
            _backend = "Vulkan / Small";
        else if (line == VoiceStartup.CpuModel)
            _backend = "CPU / Base";
        else if (line == VoiceStartup.Ready)
        {
            _ready = true;
            _startup = "ready";
        }
        else if (line.Contains("Retrying on CPU", StringComparison.Ordinal))
            _retried = true;
        else if (line == "Voice session ended." ||
                 (line.StartsWith("Voice helper ", StringComparison.Ordinal) && line.Contains(" stopped (")))
            _ended = true;
        else if (line.StartsWith("Another listener owns", StringComparison.Ordinal))
            _startup = "blocked by another listener";
        else if (line.StartsWith("Startup failed.", StringComparison.Ordinal) ||
                 line.StartsWith("Startup skipped.", StringComparison.Ordinal) ||
                 line.StartsWith("Startup stopped.", StringComparison.Ordinal) ||
                 line.StartsWith("C3 is disabled", StringComparison.Ordinal) ||
                 line.StartsWith("Voice recovery stopped", StringComparison.Ordinal) ||
                 line.StartsWith("Could not start the voice helper", StringComparison.Ordinal))
        {
            _startup = line;
            _ready = false;
        }
    }

    internal void Write(TextWriter writer)
    {
        writer.WriteLine();
        writer.WriteLine("Startup and log age");
        writer.WriteLine($"Game launch marker: {_launch}");
        writer.WriteLine($"Last recorded startup: {_startup}{(_ended ? " (session or helper stopped)" : "")}");
        writer.WriteLine($"Last recorded helper version: {_version}. Backend: {_backend}. CPU retry: {_retried}.");
        var runtimeFiles = _files.Where(pair => !pair.Key.StartsWith("C3-", StringComparison.Ordinal)).ToList();
        if (runtimeFiles.Count == 0)
            writer.WriteLine("No runtime logs found. Check installation, mod enablement and mission startup.");
        else if (runtimeFiles.Max(pair => pair.Value) < DateTimeOffset.UtcNow.AddDays(-1))
            writer.WriteLine("Stale logs. The most recent runtime record is over 24 hours old.");
        else if (_files.TryGetValue("C3-bridge-started.txt", out var bridge) &&
                 runtimeFiles.Max(pair => pair.Value) < bridge.AddSeconds(-5))
            writer.WriteLine("Stale logs. Runtime evidence predates the latest bridge marker.");
        foreach (var (name, written) in _files)
            writer.WriteLine($"{name} written {written.UtcDateTime:u}");
        if (_invalid > 0)
            writer.WriteLine($"Incomplete or unreadable event lines: {_invalid}");

        writer.WriteLine();
        writer.WriteLine("Recorded orders");
        if (_releases.Count == 0)
        {
            writer.WriteLine("No recorded releases. No speech outcome can be inferred.");
            return;
        }
        writer.WriteLine("Requested and posted slots are reported separately. ? means unrecorded.");
        writer.WriteLine("Movement means a position change of at least one metre between post and progress samples.");
        writer.WriteLine("A post alone cannot confirm job assignment, motion or arrival.");
        foreach (var session in _releases.GroupBy(pair => pair.Key.Session))
        {
            writer.WriteLine();
            writer.WriteLine($"Session {session.Key:D}  |  Distinct releases: {session.Count()}");
            foreach (var outcome in session.GroupBy(pair => pair.Value.Outcome))
                writer.WriteLine($"  {outcome.Key}: {outcome.Count()}");
            foreach (var (id, release) in session)
                writer.WriteLine($"  {id.Utterance:D}  {release}");
        }
    }

    private sealed class Release
    {
        private readonly SortedSet<int> _requested = [], _posted = [], _assigned = [], _moved = [];
        private readonly Dictionary<(int Slot, string Pawn), Point> _positions = [];
        private readonly HashSet<string> _reasons = [];
        private string _order = "";
        private string _audio = "";
        private string _terminal = "";
        private bool _native;
        private bool _proposed;
        private bool _rejected;
        private bool _hasMove;

        internal string Outcome => _native ? "Native post" :
            _terminal.Length > 0 ? _terminal :
            _audio is "tooShort" or "tooQuiet" or "noSpeechDecoded" ? "No speech" :
            _audio is not ("" or "decoded") ? "Capture or decode failed" :
            _reasons.Overlaps(["alreadyInRequestedState", "noEligibleModeChange", "selectorAlreadyClosed"]) ? "No change" :
            _rejected || _reasons.Count > 0 ? "Refused" :
            _proposed ? "Reply only" : "No reply recorded";

        internal void ReadEvent(JsonElement row)
        {
            var phase = Token(row, "phase");
            if (Token(row, "order") is { Length: > 0 } order)
                _order = order;
            if (Token(row, "reason") is not ("" or "none") and var reason)
                _reasons.Add(reason);
            if (Token(row, "audioState") is { Length: > 0 } audio)
                _audio = audio;
            if (Token(row, "activity") == "speech_order")
            {
                _proposed = true;
                _rejected |= Token(row, "source") == "rejected";
                AddIds(_requested, Field(row, "recipients"));
            }
            AddIds(_requested, Field(row, "requestedRecipients"));
            if (phase == "nativePosted")
            {
                _native = true;
                AddIds(_posted, Field(row, "postedRecipients"));
                AddIds(_posted, Field(row, "recipient"));
                // These routes post the entire validated set or nothing. In contrast,
                // mode changes and holds can post a different subset of that set.
                if (Token(row, "route") is "attack" or "follow" or "pointedMove" or "waypointMove" or "escortStart")
                    AddIds(_posted, Field(row, "requestedRecipients"));
            }
            else if (phase == "replyMatched") _proposed = true;
            else if (phase == "gameRejected") _rejected = true;
            else if (phase == "timedOut") _terminal = "Timed out";
            else if (phase == "superseded") _terminal = "Superseded";
            else if (phase == "hudApplied") _terminal = "HUD action";
        }

        internal void ReadMove(JsonElement row, JsonElement move)
        {
            _hasMove = true;
            var phase = Token(row, "phase");
            var ids = new HashSet<int>();
            AddIds(ids, Field(move, "recipientIds"));
            _requested.UnionWith(ids);
            if (Field(row, "lance") is not { ValueKind: JsonValueKind.Array } lance)
                return;
            foreach (var member in lance.EnumerateArray())
            {
                if (Id(Field(member, "squadMemberId")) is not int id ||
                    !(ids.Contains(id) || ids.Count == 0 && Field(member, "requested").ValueKind == JsonValueKind.True) ||
                    Field(member, "squadMemberDead").ValueKind == JsonValueKind.True ||
                    Text(member, "pawn") is not { Length: > 0 } pawn || pawn == "None")
                    continue;
                var job = Text(member, "job");
                if (phase is "assigned" or "progress" && job is not ("" or "None") &&
                    (job.Contains("GoToLocation", StringComparison.OrdinalIgnoreCase) ||
                     job.Contains("Travel", StringComparison.OrdinalIgnoreCase) ||
                     job.Contains("MoveTo", StringComparison.OrdinalIgnoreCase) ||
                     Point.Read(move, "requestedLocation") is { } goal &&
                     Point.Read(member, "travelLocation") is { } travel && goal.DistanceSquared(travel) <= 10000))
                    _assigned.Add(id);
                if (Point.Read(member, "position") is not { } position)
                    continue;
                if (phase == "posted")
                    _positions[(id, pawn)] = position;
                else if (phase == "progress" && _positions.TryGetValue((id, pawn), out var initial)
                    && initial.DistanceSquared(position) >= 10000)
                    _moved.Add(id);
            }
        }

        public override string ToString()
        {
            var reasons = _reasons.Count > 0 ? $" ({string.Join(", ", _reasons)})" : "";
            var audio = _audio.Length > 0 ? $"  audio={_audio}" : "";
            var movement = _hasMove ? $"  move job observed={Slots(_assigned)}  movement={Slots(_moved)}" : "";
            return $"{Outcome}{reasons}  {_order}{audio}  requested={Slots(_requested)}  posted={Slots(_posted)}{movement}";
        }

        private static string Slots(SortedSet<int> values) => values.Count == 0 ? "?" : string.Join(",", values);

        private static void AddIds(ISet<int> ids, JsonElement value)
        {
            if (value.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in value.EnumerateArray())
                    if (Id(item) is int slot)
                        ids.Add(slot);
            }
            else if (Id(value) is int id)
                ids.Add(id);
        }

        private static int? Id(JsonElement value) => value.ValueKind == JsonValueKind.Number &&
            value.TryGetDouble(out var id) && id is > 0 and <= int.MaxValue && id == (int)id ? (int)id : null;
    }

    private readonly record struct Point(double X, double Y, double Z)
    {
        public double DistanceSquared(Point p) =>
            (X - p.X) * (X - p.X) + (Y - p.Y) * (Y - p.Y) + (Z - p.Z) * (Z - p.Z);

        public static Point? Read(JsonElement row, string name)
        {
            var point = Field(row, name);
            return Axis(point, "x") is double x && Axis(point, "y") is double y && Axis(point, "z") is double z
                ? new(x, y, z) : null;
        }

        private static double? Axis(JsonElement point, string axis) =>
            Field(point, axis) is { ValueKind: JsonValueKind.Number } value &&
            value.TryGetDouble(out var number) && Math.Abs(number) < float.MaxValue ? number : null;
    }

    private static JsonElement Field(JsonElement row, string name) =>
        row.ValueKind == JsonValueKind.Object && row.TryGetProperty(name, out var value) ? value : default;

    private static string Text(JsonElement row, string name) =>
        Field(row, name) is { ValueKind: JsonValueKind.String } field ? field.GetString() ?? "" : "";

    private static string Token(JsonElement row, string name)
    {
        var text = Text(row, name);
        return text.Length <= 80 && text.All(c => char.IsAsciiLetterOrDigit(c) || c is '_' or '-') ? text : "";
    }
}
