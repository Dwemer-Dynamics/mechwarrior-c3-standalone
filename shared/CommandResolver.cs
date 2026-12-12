using System.Collections.Immutable;
using System.Globalization;
using System.Text;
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
        var callsignMatches = 0;
        var spokenCallsign = wholeLance || radioSlot is not null ? null : NormalizeCallsign(recipient, isSpeech);
        LanceMember[] matchingNames = spokenCallsign is null ? [] : MatchingCallsigns(snapshot, recipient, isSpeech);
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
                if (!matchingNames.Contains(member))
                    continue;
            }

            callsignMatches++;
            if (member.Pawn == snapshot.IssuerPawn || !member.IsAi || !member.Operational)
                continue;
            if (!UniqueBinding(snapshot, member))
                return Resolution.Reject(Reason.InvalidRoster);

            ids.Add(member.SquadMemberId);
            bindings.Add(member);
        }

        if (spokenCallsign is not null && callsignMatches == 0)
            return Resolution.Reject(Reason.UnknownCallsign);
        if (!wholeLance && callsignMatches > 1)
            return Resolution.Reject(Reason.AmbiguousCallsign);
        if (bindings.Count == 0)
            return Resolution.Reject(Reason.NoEligibleRecipients);
        if (bindings.Count > 3)
            return Resolution.Reject(Reason.InvalidRoster);

        ActorRef? target = null;
        WorldPoint? location = null;
        Waypoint? waypoint = null;
        var markers = command.Waypoint is { } label ? MatchingWaypoints(snapshot, label, isSpeech) : [];
        if (command.UnmarkedDefense && command.Waypoint is { } sharedLabel)
        {
            // A named pilot can still be what the player meant after that pilot becomes unavailable.
            var namedPilots = MatchingCallsigns(snapshot, sharedLabel, isSpeech);
            if (namedPilots.Length > 0 || IsReservedCallsign(snapshot, sharedLabel, isSpeech))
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
                or "selected target" or "my current target" or "my selected unit" or "selected unit"
                or "the unit i selected" or "the unit i have selected" or "the unit i've selected"
                or "the selected unit" or "the highlighted pilot" or "the friendly i've selected" or "the friendly i have selected"
                or "the friendly i selected" or "the friendly i'm locked on")
            {
                target = snapshot.SelectedFriendly;
            }
            else if (!string.IsNullOrWhiteSpace(command.EscortTarget))
            {
                var slot = AlphaSlot(command.EscortTarget, isSpeech);
                var matches = slot is { } targetSlot
                    ? snapshot.Lance.Where(member => targetSlot > 1 &&
                        member.SquadMemberId == targetSlot).Take(2).ToArray()
                    : MatchingCallsigns(snapshot, command.EscortTarget, isSpeech);
                if (matches.Length > 1)
                    return Resolution.Reject(Reason.AmbiguousTarget);
                if (matches is [var escort] && !UniqueBinding(snapshot, escort))
                    return Resolution.Reject(Reason.InvalidRoster);
                target = matches is [{ Operational: true } member] ? member.Pawn : null;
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
                hit != snapshot.IssuerPawn && hit != snapshot.SelectedFriendly && !snapshot.Lance.Any(m => m.Pawn == hit) &&
                snapshot.Contacts.Any(contact => contact.Actor == hit && IsVisibleHostile(contact) && IsAimKind(contact, command.Aim)))
                target = hit;
            else if (command.Aim == ReticleAttack.Target && snapshot.Reticle.HitActor is null)
            {
                target = LockedHostile(snapshot);
                if (target is null)
                    return Resolution.Reject(Reason.TargetUnavailable);
            }
            // Only an empty reticle can fall back to a nearby projected mech. Never aim
            // around a friendly or another positive hit, or relax explicit "under" wording.
            else if (command.Aim != ReticleAttack.None &&
                (command.Aim != ReticleAttack.Mech || snapshot.Reticle.HitActor is not null))
                return Resolution.Reject(Reason.NoVisibleHostile);
        }
        if (orderClass == OrderClass.AttackOrder && target is null)
        {
            var candidates = AttackCandidates(command, snapshot, bindings, lastAttacks, isSpeech);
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

    // The bridge indexes by ID. Check against every row, including a dead or
    // differently named duplicate that could otherwise replace the selected pawn.
    private static bool UniqueBinding(BattleSnapshot snapshot, LanceMember member) =>
        member.SquadMemberId > 0 && snapshot.Lance.Count(row =>
            row.SquadMemberId == member.SquadMemberId || row.Pawn == member.Pawn) == 1;

    private static Waypoint[] ActiveWaypoints(BattleSnapshot snapshot, string name) => snapshot.Waypoints.IsDefaultOrEmpty
        ? [] : snapshot.Waypoints.Where(marker => marker.Active &&
            string.Equals(marker.Name, name, StringComparison.OrdinalIgnoreCase)).ToArray();

    private static Waypoint[] MatchingWaypoints(BattleSnapshot snapshot, string name, bool isSpeech)
    {
        var matches = ActiveWaypoints(snapshot, name);
        // An inactive literal still owns its name. "Seven" must not silently become "7".
        if (matches.Length > 0 || snapshot.Waypoints.IsDefaultOrEmpty ||
            snapshot.Waypoints.Any(point => string.Equals(point.Name, name, StringComparison.OrdinalIgnoreCase)))
            return matches;
        if (isSpeech)
        {
            var canonical = name switch
            {
                "alfa" => "alpha", "charley" => "charlie", "juliett" => "juliet",
                "whisky" => "whiskey", "fox trot" => "foxtrot", _ => null
            };
            if (canonical is not null)
                return ActiveWaypoints(snapshot, canonical);
        }
        if (CommandLanguage.SpokenWaypointNumber(name) is { } number && number != name)
            return ActiveWaypoints(snapshot, number);
        return matches;
    }

    private readonly record struct AimCandidate(float? Distance, double? ScreenOffset);

    private static bool IsVisibleHostile(Contact contact) =>
        contact is { Alive: true, Attitude: Attitude.Hostile, Visibility: Visibility.Visible };

    private static ActorRef? LockedHostile(BattleSnapshot snapshot) => snapshot.NativeAttackTarget is { } target &&
        snapshot.Contacts.Any(contact => contact.Actor == target && contact is { Alive: true, Attitude: Attitude.Hostile })
        ? target : null;

    private static bool IsAimKind(Contact contact, ReticleAttack aim) => aim switch
    {
        ReticleAttack.Any or ReticleAttack.Target => true,
        ReticleAttack.Mech or ReticleAttack.DirectMech => contact.Kind == ContactKind.Mech || (contact.Kind == ContactKind.Unknown &&
            (!string.IsNullOrWhiteSpace(contact.Chassis) || !string.IsNullOrWhiteSpace(contact.DisplayName))),
        ReticleAttack.Vehicle => contact.Kind == ContactKind.Vehicle,
        ReticleAttack.Building => contact.Kind == ContactKind.Building,
        _ => false
    };

    private static Dictionary<ActorRef, AimCandidate> AttackCandidates(SpokenCommand command, BattleSnapshot snapshot,
        ImmutableArray<LanceMember>.Builder bindings, IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks, bool isSpeech)
    {
        var candidates = new Dictionary<ActorRef, AimCandidate>();
        var aimAtMech = command.Aim == ReticleAttack.Mech;
        var requested = command.Chassis;
        var nearest = false;
        var next = false;
        if (!aimAtMech && !string.IsNullOrEmpty(requested))
        {
            var names = snapshot.Contacts.Where(c => c.Kind is ContactKind.Mech or ContactKind.Unknown)
                .SelectMany(c => new[] { c.Chassis, c.DisplayName }).OfType<string>().ToArray();
            // Keep an actual unit name intact even when it begins with a modifier.
            if (!names.Contains(requested, StringComparer.OrdinalIgnoreCase))
            {
                var split = requested.IndexOf(' ');
                if (split > 0)
                {
                    var qualifier = requested[..split];
                    nearest = qualifier is "nearest" or "closest";
                    next = qualifier is "next" or "another";
                    if (nearest || next || qualifier is "a" or "an")
                    {
                        requested = requested[(split + 1)..];
                        if (requested.StartsWith("hostile ", StringComparison.Ordinal) ||
                            requested.StartsWith("enemy ", StringComparison.Ordinal))
                            requested = requested[(requested.IndexOf(' ') + 1)..];
                    }
                }
            }
            if (isSpeech && GetJennerModel(requested) == JennerModel.Other &&
                !names.Contains(requested, StringComparer.OrdinalIgnoreCase))
            {
                var key = requested.Equals("adless", StringComparison.OrdinalIgnoreCase) ? "atlas" : ChassisKey(requested);
                var alternatives = names.Where(n => key.Length > 0 && key.Equals(ChassisKey(n), StringComparison.OrdinalIgnoreCase))
                    .Distinct(StringComparer.OrdinalIgnoreCase).Take(2).ToArray();
                if (alternatives.Length == 1)
                    requested = alternatives[0];
            }
        }
        var requestedJenner = GetJennerModel(requested);
        var viewport = aimAtMech && snapshot.Viewport is { X: > 0 and < float.MaxValue, Y: > 0 and < float.MaxValue }
            ? snapshot.Viewport : null;
        foreach (var contact in snapshot.Contacts)
        {
            if (!IsVisibleHostile(contact) ||
                (aimAtMech ? !IsAimKind(contact, ReticleAttack.Mech)
                    : !MatchesChassis(requested, requestedJenner, contact)))
                continue;

            var distance = contact.DistanceCm is >= 0 and < float.MaxValue ? contact.DistanceCm : null;
            var offset = viewport is { } size && contact.Projection is { Projected: true } point
                ? ScreenOffset(point, size) : null;
            if (aimAtMech && offset is null)
                continue;
            if (candidates.TryGetValue(contact.Actor, out var duplicate))
                candidates[contact.Actor] = new(duplicate.Distance ?? distance, duplicate.ScreenOffset ?? offset);
            else
                candidates.Add(contact.Actor, new(distance, offset));
        }

        if (nearest || (requestedJenner == JennerModel.Other && !next))
            return candidates;
        ActorRef? shared = lastAttacks is not null && lastAttacks.TryGetValue(bindings[0].Pawn, out var previous) &&
            bindings.All(member => lastAttacks.TryGetValue(member.Pawn, out var current) && current == previous)
            ? previous : null;
        var currentLock = snapshot.NativeAttackTarget ?? snapshot.PlayerLock;
        if (next)
        {
            // An explicit "next" advances through the complete matching set, including
            // variants, without guessing a reference when the recipients disagree.
            var anchor = shared is { } last && candidates.ContainsKey(last) ? shared : currentLock;
            if (anchor is not { } from || !candidates.ContainsKey(from) || candidates.Count < 2)
                return [];
            var sorted = candidates.OrderBy(c => c.Value.Distance ?? float.MaxValue)
                .ThenBy(c => c.Key.Id, StringComparer.Ordinal).ThenBy(c => c.Key.Generation)
                .Select(c => c.Key).ToArray();
            var chosen = sorted[(Array.IndexOf(sorted, from) + 1) % sorted.Length];
            return new() { [chosen] = candidates[chosen] };
        }
        if (candidates.Count > 1 && shared is { } prior)
            candidates.Remove(prior);
        if (candidates.Count > 1 && currentLock is { } locked)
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
        // A circular 10% radius based on the shorter side also bounds ultrawide displays.
        var radius = Math.Min(viewport.X, viewport.Y) / 10d;
        var squared = x * x + y * y;
        return squared <= radius * radius ? squared : null;
    }

    private static ActorRef? ChooseAttackTarget(Dictionary<ActorRef, AimCandidate> candidates, ActorRef? reticle,
        bool aimAtMech)
    {
        if (aimAtMech)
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
            return string.Equals(requested, contact.Chassis, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(requested, contact.DisplayName, StringComparison.OrdinalIgnoreCase);

        var chassis = GetJennerModel(contact.Chassis, allowUnitCard: true);
        var display = GetJennerModel(contact.DisplayName ?? "", allowUnitCard: true);
        var model = chassis == JennerModel.Iic || display == JennerModel.Iic ? JennerModel.Iic :
            chassis == JennerModel.Jenner || display == JennerModel.Jenner ? JennerModel.Jenner : JennerModel.Other;
        return requestedJenner == JennerModel.Jenner ? model != JennerModel.Other : model == JennerModel.Iic;
    }

    private static string ChassisKey(string name) => name.Replace(" ", "").Replace("-", "");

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
        "alpha 1" or "alfa 1" or "alpha1" or "alfa1" or "alphaone" or "alfaone" => 1,
        "alpha 2" or "alfa 2" or "alpha2" or "alfa2" or "alphatwo" or "alfatwo" => 2,
        "alpha 3" or "alfa 3" or "alpha3" or "alfa3" or "alphathree" or "alfathree" => 3,
        "alpha 4" or "alfa 4" or "alpha4" or "alfa4" or "alphafour" or "alfafour" => 4,
        "alpha won" or "alfa won" when isSpeech => 1,
        "alpha tree" or "alfa tree" when isSpeech => 3,
        "alpha for" or "alfa for" or "alpha fore" or "alfa fore" when isSpeech => 4,
        _ => null
    };

    internal static LanceMember[] MatchingCallsigns(BattleSnapshot snapshot, string spoken, bool isSpeech)
    {
        var matches = MatchCallsignName(snapshot, spoken, isSpeech);
        if (isSpeech && matches.Length > 0)
        {
            // Whisper's "to" could start the next phrase. Test the base name with the
            // same spelling rules as the numbered name, including for escort targets.
            var words = spoken.ToLowerInvariant().Replace('-', ' ').Trim();
            var split = words.LastIndexOf(' ');
            if (split > 0 && words[(split + 1)..] is "to" or "too")
                return [.. matches, .. MatchCallsignName(snapshot, words[..split], true)];
        }
        return matches;
    }

    // A vanished pilot is never a recipient. Their former name can still make
    // a bare "protect Charlie" unsafe until the next mission.
    internal static bool IsReservedCallsign(BattleSnapshot snapshot, string spoken, bool isSpeech)
    {
        if (snapshot.ReservedCallsigns is not { Length: > 0 } names)
            return false;
        string Key(string value) => isSpeech ? SpeechCallsignKey(NormalizeCallsign(value, true))
            : NormalizeCallsign(value, false);
        var key = Key(spoken);
        return key.Length > 0 && names.Any(name => !string.IsNullOrWhiteSpace(name) && Key(name) == key);
    }

    private static LanceMember[] MatchCallsignName(BattleSnapshot snapshot, string spoken, bool isSpeech)
    {
        var name = NormalizeCallsign(spoken, isSpeech);
        if (name.Length == 0)
            return [];
        var exact = snapshot.Lance.Where(member => NormalizeCallsign(member.Callsign, isSpeech) == name).ToArray();
        if (!isSpeech || exact.Length > 0)
            return exact;

        var spelling = SpeechCallsignKey(name);
        if (spelling.Length == 0)
            return [];
        return snapshot.Lance.Where(member => SpeechCallsignKey(NormalizeCallsign(member.Callsign, true)) == spelling)
            .ToArray();
    }

    // Compare the full name. Retain digits and word order, and let the resolver reject collisions.
    private static string SpeechCallsignKey(string normalized)
    {
        if (normalized.Contains('-'))
            normalized = NormalizeCallsign(normalized.Replace('-', ' '), isSpeech: true);
        // Noisy recordings produced both spellings. Preserve any spoken slot suffix.
        var end = normalized.IndexOf(' ');
        var first = end < 0 ? normalized : normalized[..end];
        if (first is "javlyn" or "javlin")
            normalized = end < 0 ? "javelin" : "javelin" + normalized[end..];
        var key = new StringBuilder(normalized.Length);
        foreach (var c in normalized.Normalize(NormalizationForm.FormD))
        {
            if (CharUnicodeInfo.GetUnicodeCategory(c) == UnicodeCategory.NonSpacingMark ||
                c is ' ' or '-' or '\'' or '’')
                continue;
            if (key.Length > 0 && key[^1] == c && "bcdfghjklmnpqrstvwxyz".Contains(c))
                continue;
            key.Append(c);
        }
        return key.ToString() switch
        {
            "busch" => "bush", "mcmahan" => "mcmahon", "charley" => "charlie", var name => name
        };
    }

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
