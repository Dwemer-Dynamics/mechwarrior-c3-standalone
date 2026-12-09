using System.Collections.Immutable;
using System.Text.RegularExpressions;

namespace C3;

internal static class CommandResolver
{
    private enum JennerModel { Other, Jenner, Iic }

    private static readonly Regex JennerIic = new(@"^jenner[ -]?(?:(?:i[ -]?i|2|two)[ -]?c|two see)$",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly Regex JennerUnitCard = new(@"^jr7-[a-z0-9-]+$",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    public static Resolution Resolve(string utterance, BattleSnapshot snapshot)
    {
        if (!CommandLanguage.TryParse(utterance, out var command))
            return Resolution.Reject(Reason.UnsupportedCommand);
        return Resolve(command, snapshot);
    }

    public static Resolution Resolve(SpokenCommand command, BattleSnapshot snapshot, bool isSpeech = false,
        IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks = null)
    {
        if (!snapshot.IssuerOperational)
            return Resolution.Reject(Reason.IssuerUnavailable);

        var recipient = command.Recipient;
        var orderClass = command.OrderClass;
        var wholeLance = CommandLanguage.IsLance(recipient);
        var radioSlot = wholeLance ? null : AlphaSlot(recipient, isSpeech);
        if (radioSlot == 1)
            return Resolution.Reject(Reason.NoEligibleRecipients);
        if (orderClass == OrderClass.CloseLanceSelector)
        {
            if (!wholeLance)
                return Resolution.Reject(Reason.UnsupportedCommand);

            var close = new SquadCommandOrderInfo(snapshot.Instigator, [], JobPriority.Medium, false,
                new(snapshot.IssuerPawn, null, null));
            return new(new(orderClass, close, [], null, null), Reason.None, []);
        }
        var bindings = ImmutableArray.CreateBuilder<LanceMember>();
        var ids = ImmutableArray.CreateBuilder<int>();
        var seenIds = new HashSet<int>();
        var seenPawns = new HashSet<ActorRef>();
        var callsignMatches = 0;
        var baseCallsignPresent = false;
        var spokenCallsign = wholeLance || radioSlot is not null ? null : NormalizeCallsign(recipient, isSpeech);
        LanceMember[] matchingNames = spokenCallsign is null ? [] : MatchingCallsigns(snapshot, recipient, isSpeech);
        // A trailing "to" or "too" may be part of the utterance, so a pilot with just the base
        // callsign prevents recovery of a numbered callsign from that transcription.
        var suffixStart = isSpeech && spokenCallsign is not null ? recipient.LastIndexOf(' ') : -1;
        var unnumbered = suffixStart > 0 && (recipient[(suffixStart + 1)..] is "to" or "too")
            ? NormalizeCallsign(recipient[..suffixStart], isSpeech: false) : null;
        foreach (var member in snapshot.Lance)
        {
            if (radioSlot is { } slot)
            {
                if (member.SquadMemberId != slot)
                    continue;
                if (callsignMatches != 0)
                    return Resolution.Reject(Reason.InvalidRoster);
            }
            else if (!wholeLance)
            {
                baseCallsignPresent |= unnumbered is not null &&
                    NormalizeCallsign(member.Callsign, isSpeech: false) == unnumbered;
                if (!matchingNames.Contains(member))
                    continue;
            }

            callsignMatches++;
            if (member.Pawn == snapshot.IssuerPawn || !member.IsAi || !member.Operational)
                continue;
            if (!seenIds.Add(member.SquadMemberId) || !seenPawns.Add(member.Pawn))
                return Resolution.Reject(Reason.InvalidRoster);

            ids.Add(member.SquadMemberId);
            bindings.Add(member);
        }

        if (spokenCallsign is not null && callsignMatches == 0)
            return Resolution.Reject(Reason.UnknownCallsign);
        if (!wholeLance && (callsignMatches > 1 || baseCallsignPresent))
            return Resolution.Reject(Reason.AmbiguousCallsign);
        if (bindings.Count == 0)
            return Resolution.Reject(Reason.NoEligibleRecipients);
        if (bindings.Count > 3)
            return Resolution.Reject(Reason.InvalidRoster);

        ActorRef? target = null;
        WorldPoint? location = null;
        Waypoint? waypoint = null;
        var markers = command.Waypoint is { } label ? MatchingWaypoints(snapshot, label) : [];
        if (command.UnmarkedDefense && command.Waypoint is { } sharedLabel)
        {
            // A named pilot can still be what the player meant after that pilot becomes unavailable.
            var namedPilots = MatchingCallsigns(snapshot, sharedLabel, isSpeech);
            if (namedPilots.Length > 0)
            {
                if (markers.Length > 0)
                    return new(null, Reason.AmbiguousTarget,
                        [.. namedPilots.Select(member => member.Pawn), .. markers.Select(marker => marker.Marker)]);

                orderClass = OrderClass.EscortOrder;
                command = command with { EscortTarget = sharedLabel, RequestedFireMode = null };
            }
        }
        if (orderClass == OrderClass.EscortOrder)
        {
            if (command.EscortTarget is "that" or "that unit" or "that friendly" or "that ally" or "that friendly unit"
                or "that friendly contact" or "that target" or "this target" or "the target" or "the selected target"
                or "my target" or "my selected target" or "my friendly target"
                or "my selected friendly" or "the selected friendly" or "the selected friendly unit"
                or "the selected unit" or "the highlighted pilot" or "the friendly i've selected" or "the friendly i have selected"
                or "the friendly i selected" or "the friendly i'm locked on")
            {
                target = snapshot.SelectedFriendly;
            }
            else if (!string.IsNullOrWhiteSpace(command.EscortTarget))
            {
                var slot = AlphaSlot(command.EscortTarget, isSpeech);
                var matches = slot is { } targetSlot
                    ? snapshot.Lance.Where(member => member.Operational && targetSlot > 1 &&
                        member.SquadMemberId == targetSlot).Take(2).ToArray()
                    : MatchingCallsigns(snapshot, command.EscortTarget, isSpeech).Where(member => member.Operational).Take(2).ToArray();
                if (matches.Length > 1)
                    return Resolution.Reject(Reason.AmbiguousTarget);
                target = matches.Length == 1 ? matches[0].Pawn : null;
            }
            if (target is null)
                return Resolution.Reject(Reason.TargetUnavailable);
            for (var i = bindings.Count - 1; i >= 0; i--)
            {
                if (bindings[i].Pawn != target)
                    continue;
                if (!wholeLance)
                    return Resolution.Reject(Reason.TargetUnavailable);
                bindings.RemoveAt(i);
                ids.RemoveAt(i);
            }
            if (bindings.Count == 0)
                return Resolution.Reject(Reason.NoEligibleRecipients);
        }
        else if (command.NativeAttackTarget)
        {
            target = LockedHostile(snapshot);
            if (target is null)
                return Resolution.Reject(Reason.TargetUnavailable);
        }
        else if (orderClass == OrderClass.AttackOrder)
        {
            if (command.Aim != ReticleAttack.None && snapshot.Reticle.HitActor is { } hit &&
                snapshot.Contacts.Any(contact => contact.Actor == hit && IsVisibleHostile(contact) && IsAimKind(contact, command.Aim)))
                target = hit;
            else if (command.Aim == ReticleAttack.Target && snapshot.Reticle.HitActor is null)
            {
                target = LockedHostile(snapshot);
                if (target is null)
                    return Resolution.Reject(Reason.TargetUnavailable);
            }
            else if (command.Aim is ReticleAttack.Any or ReticleAttack.Target or ReticleAttack.Building or ReticleAttack.Vehicle)
                return Resolution.Reject(Reason.NoVisibleHostile);
        }
        if (orderClass == OrderClass.AttackOrder && target is null)
        {
            var candidates = AttackCandidates(command, snapshot, bindings, lastAttacks);
            target = ChooseAttackTarget(candidates, snapshot.Reticle.HitActor, command.Aim == ReticleAttack.Mech);
            if (target is null)
                return candidates.Count == 0 ? Resolution.Reject(Reason.NoVisibleHostile)
                    : new(null, Reason.AmbiguousTarget, [.. candidates.Keys]);
        }

        if (orderClass == OrderClass.GoToLocationOrder)
        {
            if (command.Waypoint is not null)
            {
                if (markers.Length == 0)
                    return Resolution.Reject(Reason.UnknownWaypoint);
                if (markers.Length > 1)
                    return new(null, Reason.AmbiguousWaypoint, [.. markers.Select(marker => marker.Marker)]);
                waypoint = markers[0];
                if (!waypoint.Location.IsUsable)
                    return Resolution.Reject(Reason.WaypointUnavailable);
                location = waypoint.Location;
            }
            else
            {
                if (snapshot.Reticle.HitActor is not null || snapshot.Reticle.GroundHit is not { IsUsable: true } ground)
                    return Resolution.Reject(Reason.MissingGroundHit);
                location = ground;
            }
        }

        var context = new SquadCommandOrderContext(snapshot.IssuerPawn, target, location);
        var info = new SquadCommandOrderInfo(snapshot.Instigator, ids.ToImmutable(), JobPriority.Medium, false, context);
        return new(new(orderClass, info, bindings.ToImmutable(), waypoint, command.RequestedFireMode), Reason.None, []);
    }

    private static Waypoint[] ActiveWaypoints(BattleSnapshot snapshot, string name) => snapshot.Waypoints.IsDefaultOrEmpty
        ? [] : snapshot.Waypoints.Where(marker => marker.Active &&
            string.Equals(marker.Name, name, StringComparison.OrdinalIgnoreCase)).ToArray();

    private static Waypoint[] MatchingWaypoints(BattleSnapshot snapshot, string name)
    {
        var matches = ActiveWaypoints(snapshot, name);
        if (matches.Length == 0 && CommandLanguage.SpokenWaypointNumber(name) is { } number && number != name)
            return ActiveWaypoints(snapshot, number);
        return matches;
    }

    private readonly record struct AimCandidate(float? Distance, double? ScreenOffset, bool HasProjection);

    private static bool IsVisibleHostile(Contact contact) =>
        contact is { Alive: true, Attitude: Attitude.Hostile, Visibility: Visibility.Visible };

    private static ActorRef? LockedHostile(BattleSnapshot snapshot) => snapshot.NativeAttackTarget is { } target &&
        snapshot.Contacts.Any(contact => contact.Actor == target && contact is { Alive: true, Attitude: Attitude.Hostile })
        ? target : null;

    private static bool IsAimKind(Contact contact, ReticleAttack aim) => aim switch
    {
        ReticleAttack.Any or ReticleAttack.Target => true,
        ReticleAttack.Mech => contact.Kind == ContactKind.Mech || (contact.Kind == ContactKind.Unknown &&
            (!string.IsNullOrWhiteSpace(contact.Chassis) || !string.IsNullOrWhiteSpace(contact.DisplayName))),
        ReticleAttack.Vehicle => contact.Kind == ContactKind.Vehicle,
        ReticleAttack.Building => contact.Kind == ContactKind.Building,
        _ => false
    };

    private static Dictionary<ActorRef, AimCandidate> AttackCandidates(SpokenCommand command, BattleSnapshot snapshot,
        ImmutableArray<LanceMember>.Builder bindings, IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks)
    {
        var candidates = new Dictionary<ActorRef, AimCandidate>();
        var requestedJenner = GetJennerModel(command.Chassis);
        var aimAtMech = command.Aim == ReticleAttack.Mech;
        var viewport = aimAtMech && snapshot.Viewport is { X: > 0 and < float.MaxValue, Y: > 0 and < float.MaxValue }
            ? snapshot.Viewport : null;
        foreach (var contact in snapshot.Contacts)
        {
            if (!IsVisibleHostile(contact) ||
                (aimAtMech ? !IsAimKind(contact, ReticleAttack.Mech)
                    : !MatchesChassis(command.Chassis, requestedJenner, contact)))
                continue;

            var distance = contact.DistanceCm is >= 0 and < float.MaxValue ? contact.DistanceCm : null;
            var offset = viewport is { } size && contact.Projection is { Projected: true } point
                ? ScreenOffset(point, size) : null;
            var hasProjection = viewport is not null && contact.Projection is not null;
            if (candidates.TryGetValue(contact.Actor, out var duplicate))
                candidates[contact.Actor] = new(duplicate.Distance ?? distance, duplicate.ScreenOffset ?? offset,
                    duplicate.HasProjection || hasProjection);
            else
                candidates.Add(contact.Actor, new(distance, offset, hasProjection));
        }

        if (aimAtMech)
        {
            if (candidates.Values.Any(candidate => candidate.HasProjection))
                foreach (var actor in candidates.Where(candidate => candidate.Value.ScreenOffset is null).Select(candidate => candidate.Key).ToArray())
                    candidates.Remove(actor);
            return candidates;
        }
        if (requestedJenner == JennerModel.Other)
            return candidates;
        if (candidates.Count > 1 && lastAttacks is not null &&
            lastAttacks.TryGetValue(bindings[0].Pawn, out var previous) &&
            bindings.All(member => lastAttacks.TryGetValue(member.Pawn, out var current) && current == previous))
            candidates.Remove(previous);
        if (candidates.Count > 1 && (snapshot.NativeAttackTarget ?? snapshot.PlayerLock) is { } locked)
            candidates.Remove(locked);
        return candidates;
    }

    private static double? ScreenOffset(ScreenProjection point, ViewportSize viewport)
    {
        if (!float.IsFinite(point.X) || !float.IsFinite(point.Y) ||
            point.X < 0 || point.Y < 0 || point.X > viewport.X || point.Y > viewport.Y)
            return null;
        var x = point.X - viewport.X / 2d;
        var y = point.Y - viewport.Y / 2d;
        return x * x + y * y;
    }

    private static ActorRef? ChooseAttackTarget(Dictionary<ActorRef, AimCandidate> candidates, ActorRef? reticle,
        bool aimAtMech)
    {
        if (aimAtMech && candidates.Values.Any(candidate => candidate.HasProjection))
        {
            var onScreen = candidates.Where(candidate => candidate.Value.ScreenOffset is not null);
            return onScreen.OrderBy(candidate => candidate.Value.ScreenOffset)
                .ThenBy(candidate => candidate.Value.Distance ?? float.MaxValue)
                .ThenBy(candidate => candidate.Key.Id, StringComparer.Ordinal)
                .ThenBy(candidate => candidate.Key.Generation)
                .Select(candidate => (ActorRef?)candidate.Key).FirstOrDefault();
        }
        if (candidates.Count == 1)
            return candidates.First().Key;
        if (candidates.Count == 0)
            return null;
        if (candidates.Values.Any(candidate => candidate.Distance is null))
            return reticle is { } hit && candidates.ContainsKey(hit) ? hit : null;

        return candidates.OrderBy(candidate => candidate.Value.Distance)
            .ThenByDescending(candidate => candidate.Key == reticle)
            .ThenBy(candidate => candidate.Key.Id, StringComparer.Ordinal)
            .ThenBy(candidate => candidate.Key.Generation)
            .First().Key;
    }

    private static bool MatchesChassis(string requested, JennerModel requestedJenner, Contact contact)
    {
        if (contact.Kind is not (ContactKind.Mech or ContactKind.Unknown))
            return false;
        if (requestedJenner == JennerModel.Other)
            return string.Equals(contact.Chassis, requested, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(contact.DisplayName, requested, StringComparison.OrdinalIgnoreCase);

        var chassis = GetJennerModel(contact.Chassis, allowUnitCard: true);
        var display = GetJennerModel(contact.DisplayName ?? "", allowUnitCard: true);
        var model = chassis == JennerModel.Iic || display == JennerModel.Iic ? JennerModel.Iic :
            chassis == JennerModel.Jenner || display == JennerModel.Jenner ? JennerModel.Jenner : JennerModel.Other;
        return requestedJenner == JennerModel.Jenner ? model != JennerModel.Other : model == JennerModel.Iic;
    }

    private static JennerModel GetJennerModel(string name, bool allowUnitCard = false)
    {
        var label = name.Trim();
        var unitStart = allowUnitCard ? label.LastIndexOf(' ') : -1;
        if (unitStart > 0 && JennerUnitCard.IsMatch(label[(unitStart + 1)..]))
        {
            if (label[..unitStart].Equals("jenner", StringComparison.OrdinalIgnoreCase) &&
                (label[(unitStart + 1)..].Equals("jr7-iic", StringComparison.OrdinalIgnoreCase) ||
                    label[(unitStart + 1)..].StartsWith("jr7-iic-", StringComparison.OrdinalIgnoreCase)))
                return JennerModel.Iic;
            label = label[..unitStart];
        }
        if (label.Equals("jenner", StringComparison.OrdinalIgnoreCase))
            return JennerModel.Jenner;
        return JennerIic.IsMatch(label) ? JennerModel.Iic : JennerModel.Other;
    }

    internal static int? AlphaSlot(string name, bool isSpeech) => NormalizeCallsign(name.Replace('-', ' '), isSpeech) switch
    {
        "alpha 1" or "alfa 1" => 1,
        "alpha 2" or "alfa 2" => 2,
        "alpha 3" or "alfa 3" => 3,
        "alpha 4" or "alfa 4" => 4,
        _ => null
    };

    internal static LanceMember[] MatchingCallsigns(BattleSnapshot snapshot, string spoken, bool isSpeech)
    {
        var name = NormalizeCallsign(spoken, isSpeech);
        var exact = snapshot.Lance.Where(member => NormalizeCallsign(member.Callsign, isSpeech) == name).ToArray();
        if (!isSpeech || exact.Length > 0)
            return exact;

        var spelling = SpeechCallsignKey(name);
        return snapshot.Lance.Where(member => SpeechCallsignKey(NormalizeCallsign(member.Callsign, true)) == spelling)
            .ToArray();
    }

    // Keep aliases limited to observed transcriptions. Never guess a pilot by edit distance.
    private static string SpeechCallsignKey(string normalized) => normalized switch
    {
        "busch" => "bush",
        "wolff" => "wolf",
        "mcmahan" => "mcmahon",
        _ => normalized
    };

    internal static string NormalizeCallsign(string name, bool isSpeech)
    {
        var tokens = name.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
        for (var i = 0; i < tokens.Length; i++)
        {
            var token = tokens[i].ToLowerInvariant();
            tokens[i] = token switch
            {
                "zero" => "0", "one" => "1", "two" => "2", "three" => "3", "four" => "4",
                "five" => "5", "six" => "6", "seven" => "7", "eight" => "8", "nine" => "9",
                "to" or "too" when isSpeech && i > 0 && i == tokens.Length - 1 => "2",
                _ => token
            };
        }
        return string.Join(' ', tokens);
    }
}
