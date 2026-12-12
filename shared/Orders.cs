using System.Collections.Immutable;
using System.Text.Json.Serialization;

namespace C3;

internal readonly record struct ActorRef(string Id, int Generation)
{
    public override string ToString() => $"{Id}#{Generation}";
}

// UE 4.26 FVector values are in world-space centimeters.
internal readonly record struct WorldPoint(float X, float Y, float Z)
{
    [JsonIgnore]
    public bool IsUsable => IsCoordinate(X) && IsCoordinate(Y) && IsCoordinate(Z);

    // MW5 initializes an unset native TargetLocation with float.MaxValue on all three axes.
    private static bool IsCoordinate(float value) => float.IsFinite(value) && MathF.Abs(value) < float.MaxValue;
}

internal enum Attitude { Friendly, Neutral, Hostile }
internal enum Visibility { Unknown, RadarOnly, Occluded, Visible }
internal enum ContactKind { Unknown, Mech, Vehicle, Building }
internal enum JobPriority { Low = 0, Medium = 1, High = 2, Critical = 3 }
internal enum Outcome { Dispatched, Clarification, Rejected, Unchanged }

internal enum Reason
{
    None,
    UnsupportedCommand,
    UnknownCallsign,
    AmbiguousCallsign,
    NoEligibleRecipients,
    InvalidRoster,
    IssuerUnavailable,
    NoVisibleHostile,
    AmbiguousTarget,
    MissingGroundHit,
    TargetUnavailable,
    RecipientUnavailable,
    DestinationUnreachable,
    UnknownWaypoint,
    AmbiguousWaypoint,
    WaypointUnavailable,
    FireModeUnknown,
    AlreadyInRequestedState,
    NoEcmRecipients,
    InvalidBattleSnapshot,
    EscortNeedsOnePilot,
    MicrophoneUnavailable,
    CaptureInterrupted,
    CaptureExpired,
    HelperNotReady,
    TooQuiet,
    TooShort,
    NoSpeechDecoded,
    DecodeFailed
}

internal sealed record Contact(ActorRef Actor, string Chassis, Attitude Attitude, Visibility Visibility, bool Alive,
    float? DistanceCm = null, string? DisplayName = null, ScreenProjection? Projection = null,
    ContactKind Kind = ContactKind.Unknown);
internal readonly record struct ScreenProjection(float X, float Y, bool Projected);
internal readonly record struct ViewportSize(float X, float Y);
internal sealed record LanceMember(int SquadMemberId, string Callsign, ActorRef Pawn, bool IsAi, bool Operational,
    FireMode? FireMode = null, bool HasEcm = false, ActorRef? LastPostedTarget = null);
internal sealed record Reticle(ActorRef? HitActor, WorldPoint? GroundHit);
internal sealed record NavigationPoint(WorldPoint Requested, WorldPoint Projected);
internal sealed record Waypoint(ActorRef Marker, string Name, WorldPoint Location, bool Active);

internal sealed record BattleSnapshot(
    ActorRef Instigator,
    ActorRef IssuerPawn,
    bool IssuerOperational,
    ActorRef? PlayerLock,
    Reticle Reticle,
    ImmutableArray<Contact> Contacts,
    ImmutableArray<LanceMember> Lance,
    ImmutableArray<NavigationPoint> Navigation,
    ActorRef? NativeAttackTarget,
    ImmutableArray<Waypoint> Waypoints,
    ViewportSize? Viewport = null,
    ActorRef? SelectedFriendly = null,
    string[]? ReservedCallsigns = null);

// Values are shaped after the stock order structs. ActorRef stands in for an Unreal object reference.
internal sealed record SquadCommandOrderContext(ActorRef IssuerPawn, ActorRef? TargetActor, WorldPoint? TargetLocation);

internal sealed record SquadCommandOrderInfo(
    ActorRef Instigator,
    ImmutableArray<int> OrderRecipients,
    JobPriority Priority,
    bool Persistent,
    SquadCommandOrderContext OrderContext);

// Bind the selected squad IDs to the pawns that occupied them when the command was spoken.
internal sealed record OrderPlan(OrderClass OrderClass, SquadCommandOrderInfo OrderInfo,
    ImmutableArray<LanceMember> Bindings, Waypoint? Waypoint, FireMode? RequestedFireMode);

internal sealed record Resolution(OrderPlan? Plan, Reason Reason, ImmutableArray<ActorRef> Candidates)
{
    public static Resolution Reject(Reason reason) => new(null, reason, []);
}

internal sealed record OrderResult(Outcome Outcome, Reason Reason, ImmutableArray<ActorRef> Candidates);
