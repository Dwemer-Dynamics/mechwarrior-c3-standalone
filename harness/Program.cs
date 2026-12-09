using System.Collections.Immutable;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace C3;

internal static class Program
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        WriteIndented = true,
        Converters = { new JsonStringEnumConverter() }
    };
    private static readonly JsonSerializerOptions RuntimeJsonOptions = new(JsonOptions)
    {
        Converters = { [0] = new JsonStringEnumConverter(JsonNamingPolicy.CamelCase) }
    };

    public static int Main(string[] args)
    {
        try
        {
            return Run(args);
        }
        catch (Exception error) when (error is IOException or JsonException or InvalidDataException)
        {
            Console.Error.WriteLine(error.Message);
            return 2;
        }
    }

    private static int Run(string[] args)
    {
        if (args is ["--resolve-stdin" or "--resolve-runtime-stdin"])
        {
            var request = JsonSerializer.Deserialize<EditorRequest>(Console.In.ReadToEnd(), JsonOptions)
                ?? throw new InvalidDataException("Missing editor request.");
            if (request.Version != 1 || request.Id == Guid.Empty || request.Snapshot is null ||
                (request.Text is null && request.Command is null) ||
                (request.Text is not null && request.Command is not null))
                throw new InvalidDataException("Provide a version 1 request ID, a battle snapshot and one typed or recognized command.");

            var resolution = request.Command is { } spoken
                ? CommandResolver.Resolve(spoken, request.Snapshot, isSpeech: true)
                : CommandResolver.Resolve(request.Text!, request.Snapshot);
            var responseOptions = args[0] == "--resolve-runtime-stdin" ? RuntimeJsonOptions : JsonOptions;
            Console.WriteLine(JsonSerializer.Serialize(new { request.Version, request.Id, Resolution = resolution }, responseOptions));
            return 0;
        }

        var fixturePath = Path.Combine(AppContext.BaseDirectory, "scenarios.json");
        var fixture = JsonSerializer.Deserialize<Fixtures>(File.ReadAllText(fixturePath), JsonOptions)
            ?? throw new InvalidDataException("Missing scenario fixtures.");

        if (args is ["--verify"])
            return Verify(fixture);
        if (args is ["--list"])
        {
            foreach (var scenario in fixture.Scenarios)
                Console.WriteLine($"{scenario.Name,-28} {scenario.Command}");
            return 0;
        }

        if (args is ["--run", var caseName])
        {
            var scenario = SelectScenario(fixture, caseName);
            var run = Execute(fixture.Baseline, scenario, scenario.Command);
            Write(run);
            return Matches(run, scenario.Expected) ? 0 : 1;
        }

        if (args is ["--command", var transcript, "--scene", var sceneName])
        {
            var scenario = SelectScenario(fixture, sceneName);
            var run = Execute(fixture.Baseline, scenario, transcript);
            Write(run);
            return run.Result.Outcome is Outcome.Dispatched or Outcome.Unchanged ? 0 : 1;
        }

        if (args is ["--command", var command])
        {
            var battle = new SimulatedSquad(fixture.Baseline);
            var resolution = CommandResolver.Resolve(command, fixture.Baseline);
            var run = new RunResult(battle.Execute(resolution), battle, fixture.Baseline);
            Write(run);
            return run.Result.Outcome is Outcome.Dispatched or Outcome.Unchanged ? 0 : 1;
        }

        Console.WriteLine("Use --verify, --list, --run <scenario>, or --command <text> [--scene <scenario>].");
        return args.Length == 0 ? 0 : 2;
    }

    private static Scenario SelectScenario(Fixtures fixture, string name) =>
        fixture.Scenarios.FirstOrDefault(item => item.Name == name)
        ?? throw new InvalidDataException($"Unknown scenario '{name}'. Use --list.");

    private static int Verify(Fixtures fixture)
    {
        var correctlyDispatched = 0;
        var correctlyClarified = 0;
        var correctlyRejected = 0;
        var correctlyUnchanged = 0;
        var wrongOrders = 0;
        var missedOutcomes = 0;
        foreach (var scenario in fixture.Scenarios)
        {
            var run = Execute(fixture.Baseline, scenario, scenario.Command);
            if (!Matches(run, scenario.Expected))
            {
                Console.Error.WriteLine($"FAIL {scenario.Name}: expected {scenario.Expected.Outcome}/{scenario.Expected.Reason}");
                Write(run);
                if (run.Battle.Posts.Count > 0)
                    wrongOrders++;
                else
                    missedOutcomes++;
                continue;
            }

            Console.WriteLine($"PASS {scenario.Name}: {run.Result.Outcome}/{run.Result.Reason}");
            if (run.Result.Outcome == Outcome.Dispatched)
                correctlyDispatched++;
            else if (run.Result.Outcome == Outcome.Clarification)
                correctlyClarified++;
            else if (run.Result.Outcome == Outcome.Unchanged)
                correctlyUnchanged++;
            else
                correctlyRejected++;
        }

        Console.WriteLine($"Simulated cases: {fixture.Scenarios.Length}. Correct orders: {correctlyDispatched}. " +
            $"Clarified: {correctlyClarified}. Rejected: {correctlyRejected}. Unchanged: {correctlyUnchanged}. " +
            $"Wrong orders: {wrongOrders}. Misses: {missedOutcomes}.");
        return fixture.Scenarios.IsEmpty || wrongOrders + missedOutcomes != 0 ? 1 : 0;
    }

    private static RunResult Execute(BattleSnapshot baseline, Scenario scenario, string command)
    {
        var phraseTime = scenario.PhraseTime?.Apply(baseline) ?? baseline;
        var resolution = CommandResolver.Resolve(command, phraseTime);
        var dispatchTime = scenario.BeforeDispatch?.Apply(phraseTime) ?? phraseTime;
        var battle = new SimulatedSquad(dispatchTime);
        return new(battle.Execute(resolution), battle, dispatchTime);
    }

    private static bool Matches(RunResult run, Expectation expected)
    {
        var battle = run.Battle;
        if (run.Result.Outcome != expected.Outcome || run.Result.Reason != expected.Reason ||
            battle.PlayerLock != run.DispatchTime.PlayerLock ||
            !run.Result.Candidates.SequenceEqual(expected.Candidates.IsDefault ? [] : expected.Candidates))
            return false;

        if (expected.Outcome != Outcome.Dispatched)
            return battle.Posts.Count == 0 && battle.Jobs.Count == 0 &&
                battle.FireModeChanges.Count == 0 && battle.EcmCycles.Count == 0;

        if (battle.Posts.Count != 1 || expected.Recipients.IsDefaultOrEmpty)
            return false;
        var post = battle.Posts[0];
        var info = post.OrderInfo;
        if (post.OrderClass != expected.OrderClass || !info.OrderRecipients.SequenceEqual(expected.Recipients) ||
            info.Instigator != run.DispatchTime.Instigator || info.Priority != JobPriority.Medium || info.Persistent ||
            info.OrderContext.IssuerPawn != run.DispatchTime.IssuerPawn ||
            info.OrderContext.TargetActor != expected.TargetActor || info.OrderContext.TargetLocation != expected.TargetLocation)
            return false;

        if (expected.OrderClass == OrderClass.ToggleHoldFireWeaponsFreeOrder)
            return battle.Jobs.Count == 0 && battle.EcmCycles.Count == 0 &&
                battle.FireModeChanges.Count == expected.Recipients.Length && expected.WorkerFireMode is { } mode &&
                expected.Recipients.All(id => battle.FireModeChanges.TryGetValue(id, out var actual) && actual == mode);
        if (expected.OrderClass == OrderClass.ToggleECMMode)
            return battle.Jobs.Count == 0 && battle.FireModeChanges.Count == 0 && !expected.EcmCycles.IsDefaultOrEmpty &&
                battle.EcmCycles.SequenceEqual(expected.EcmCycles);

        if (battle.Jobs.Count != expected.Recipients.Length || battle.FireModeChanges.Count != 0 || battle.EcmCycles.Count != 0)
            return false;
        foreach (var id in expected.Recipients)
        {
            if (!battle.Jobs.TryGetValue(id, out var job) || job.OrderClass != expected.OrderClass ||
                job.Actor != expected.WorkerActor || job.Location != expected.WorkerLocation)
                return false;
        }
        return true;
    }

    private static void Write(RunResult run) =>
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            evidence = "standalone simulation",
            run.Result,
            playerLockBefore = run.DispatchTime.PlayerLock,
            playerLockAfter = run.Battle.PlayerLock,
            run.Battle.Posts,
            run.Battle.Jobs,
            run.Battle.FireModeChanges,
            run.Battle.EcmCycles
        }, JsonOptions));

    private sealed record RunResult(OrderResult Result, SimulatedSquad Battle, BattleSnapshot DispatchTime);
    private sealed record EditorRequest(int Version, Guid Id, BattleSnapshot? Snapshot, string? Text, SpokenCommand? Command);
}

internal sealed record Fixtures(BattleSnapshot Baseline, ImmutableArray<Scenario> Scenarios);
internal sealed record Scenario(string Name, string Command, SceneChange? PhraseTime, SceneChange? BeforeDispatch, Expectation Expected);

internal sealed record SceneChange(
    bool? IssuerOperational,
    ActorRef? PlayerLock,
    Reticle? Reticle,
    ImmutableArray<Contact>? Contacts,
    ImmutableArray<LanceMember>? Lance,
    ImmutableArray<NavigationPoint>? Navigation,
    ActorRef? NativeAttackTarget,
    ImmutableArray<Waypoint>? Waypoints,
    ViewportSize? Viewport)
{
    public BattleSnapshot Apply(BattleSnapshot snapshot) => snapshot with
    {
        IssuerOperational = IssuerOperational ?? snapshot.IssuerOperational,
        PlayerLock = PlayerLock ?? snapshot.PlayerLock,
        Reticle = Reticle ?? snapshot.Reticle,
        Contacts = Contacts ?? snapshot.Contacts,
        Lance = Lance ?? snapshot.Lance,
        Navigation = Navigation ?? snapshot.Navigation,
        NativeAttackTarget = NativeAttackTarget ?? snapshot.NativeAttackTarget,
        Waypoints = Waypoints ?? snapshot.Waypoints,
        Viewport = Viewport ?? snapshot.Viewport
    };
}

internal sealed record Expectation(
    Outcome Outcome,
    Reason Reason,
    OrderClass? OrderClass,
    ImmutableArray<int> Recipients,
    ActorRef? TargetActor,
    WorldPoint? TargetLocation,
    ActorRef? WorkerActor,
    WorldPoint? WorkerLocation,
    ImmutableArray<ActorRef> Candidates,
    FireMode? WorkerFireMode,
    ImmutableArray<int> EcmCycles);
