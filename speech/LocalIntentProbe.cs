using System.Text.RegularExpressions;

namespace C3;

internal enum IntentStatus { ExactOrder, InvalidSnapshot, BlockedWording, NoMatch, AmbiguousAddress, Proposed, Unresolved }

internal sealed record IntentObservation(IntentStatus Status, Resolution? Resolution = null, OrderClass? CandidateOrder = null)
{
    // Keep the parsed scope for recovery checks without adding spoken text to diagnostics.
    internal SpokenCommand? Candidate { get; init; }
}

internal static class LocalIntentProbe
{
    private const int MaxTranscriptLength = 640;
    private static readonly Regex FlexibleWording = new(
        """\b(?:no|when|before|after|except|only|said|told|heard|quote|then|or|and(?! (?:attack|engage|hit|shoot)\b)|(?<!\bgo )and)\b""",
        RegexOptions.CultureInvariant);
    private static readonly Regex AddressPause = new(@"[,]|\. | - ", RegexOptions.CultureInvariant);
    private static readonly Regex RequestLead = new(
        @"^(?:(?:could|can|would|will) you (?:please )?|please |kindly |let's |go ahead and |i (?:need|want) you to )",
        RegexOptions.CultureInvariant);
    private static readonly Regex RequestTail = new(
        @",? (?:right now|now|please)$", RegexOptions.CultureInvariant);
    private static readonly Regex RadioTail = new(@",? (?:over|out)$", RegexOptions.CultureInvariant);
    private static readonly Regex Move = new(
        @"^(?:get|head|move|go|proceed|advance|travel|reposition|relocate) (?:straight |directly )?(?:(?:over |on )?to )?(?<destination>.+)$",
        RegexOptions.CultureInvariant);
    private static readonly Regex Pointed = new(
        @"^(?:here|there|the target location|(?:this|that) (?:location|point|spot|position|place)|(?:where |the (?:ground|location|point|spot|position|place) (?:where |that )?)(?:(?:i'm|i am) (?:pointing|aiming)(?: at)?|my (?:reticle|crosshairs?) (?:is|are) (?:on|aimed at|pointed at))|(?:the )?(?:point|spot|ground|position) (?:under|beneath) my (?:reticle|crosshairs?))$",
        RegexOptions.CultureInvariant);
    private static readonly Regex Attack = new(
        @"^(?:put your fire (?:on|into)|(?:direct|focus) your fire (?:at|on)|unload on|attack|hit|engage|fire (?:at|on)) (?<article>(?:the|that|this) )?(?<target>.+)$",
        RegexOptions.CultureInvariant);
    private static readonly Regex AttackThreat = new(
        @"^(?:get|take) (?<target>(?:this|that|the) .+) (?:off (?:of )?(?:me|my mech|my back)|out of the fight)(?: please)?$",
        RegexOptions.CultureInvariant);
    private static readonly Regex Selected = new(
        @"^(?:my (?:(?:currently )?selected |current |locked )?target|my lock|(?:target|mecha?|hostile|contact) (?:i'm|i am) (?:locked on(?:to| to)?|targeting)|(?:target|mecha?|hostile|contact) (?:i have|i've) (?:selected|locked(?: on(?:to| to)?)?))$",
        RegexOptions.CultureInvariant);
    private static readonly (Regex Pattern, SpokenCommand Command)[] Actions =
    [
        (new(@"^(?:(?:stay|keep) (?:in formation|close) (?:behind|with|on) (?:me|my mech|my six)|follow (?:along )?behind (?:me|my mech)|get into formation (?:on|behind) (?:me|my mech))$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.FollowOrder)),
        (new(@"^(?:(?:keep|leave|put) (?:your )?weapons on hold|bring (?:your )?(?:guns|weapons) to a ceasefire|stop (?:all |your )?(?:gunfire|weapons fire))$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.ToggleHoldFireWeaponsFreeOrder, RequestedFireMode: FireMode.HoldFire)),
        (new(@"^(?:(?:you are |you're )?cleared to (?:start firing again|resume firing)|give yourselves permission to (?:fire at will|resume firing)|lift (?:the )?hold on (?:your )?(?:weapons|fire))$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.ToggleHoldFireWeaponsFreeOrder, RequestedFireMode: FireMode.WeaponsFree)),
        (new(@"^(?:(?:switch|toggle|flip|cycle|change) (?:your|the) (?:fire|firing) (?:mode|permissions?|settings?)|(?:switch|flip) to the other (?:fire|firing) (?:setting|mode))$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.ToggleHoldFireWeaponsFreeOrder)),
        (new(@"^(?:cycle|switch|advance|go) to the (?:next|other) (?:ecm|e c m|electronic countermeasures) (?:mode|setting)$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.ToggleECMMode)),
        (new(@"^(?:close|hide|dismiss) (?:the )?(?:on[- ]?screen )?(?:lance |squad )?(?:orders? (?:menu|panel|selector)|command menu|lance selector)(?: for the lance)?$",
            RegexOptions.CultureInvariant), new("lance", OrderClass.CloseLanceSelector))
    ];

    internal static IntentObservation Inspect(string transcript, BattleSnapshot snapshot,
        IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks)
    {
        if (transcript.Length > MaxTranscriptLength || CommandLanguage.IsBlocked(transcript))
            return new(IntentStatus.BlockedWording);
        var text = string.Join(' ', transcript.Trim().TrimEnd('.', '!', '?')
            .Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)).ToLowerInvariant().Replace('’', '\'');
        text = CommandLanguage.NormalizeSpeechTranscript(text);
        text = RequestTail.Replace(text, "", 1);
        var radioText = RadioTail.Replace(text, "", 1);
        var usedRadioTail = text != radioText;
        text = radioText;
        if (FlexibleWording.IsMatch(text))
            return new(IntentStatus.BlockedWording);

        var pauses = AddressPause.Matches(text);
        if (pauses.Count > 0)
        {
            var pause = pauses[0];
            var address = text[..pause.Index].TrimEnd();
            var body = text[(pause.Index + pause.Length)..].TrimStart();
            if (IsKnownAddress(address, snapshot))
                body = CommandLanguage.NormalizeSpeechTranscript(body);
            if (AddressPause.IsMatch(body))
                return new(IntentStatus.BlockedWording);
            // A final vocative must match the live roster or an explicit group/slot.
            // A bare escort verb followed by a name could instead name the protected unit.
            if (pause.Value == "," && IsKnownAddress(body, snapshot) && !IsKnownAddress(address, snapshot) &&
                address is not ("protect" or "guard" or "escort") &&
                (address != "attack" || CommandResolver.AlphaSlot(body, true) is not null || CommandLanguage.IsLance(body)) &&
                MatchBody(address) is { } trailing)
                return ResolveChecked(trailing with { Recipient = body });
            if (pause.Value != "," && MatchBody(address) is not null)
                return new(IntentStatus.BlockedWording);
            return address.Length > 0 && MatchBody(body) is { } addressed
                ? ResolveChecked(addressed with { Recipient = address })
                : new(IntentStatus.NoMatch);
        }

        var candidate = MatchBody(text);
        // Whisper often omits the final comma. Only an explicit radio slot can
        // follow a complete order without one. "Guard Alpha Two" names the
        // protected unit, and "Attack Alpha Two" cannot mean weapons free.
        var last = text.LastIndexOf(' ');
        if (last > 0)
        {
            var prior = text.LastIndexOf(' ', last - 1);
            var splitAt = CommandResolver.AlphaSlot(text[(last + 1)..], true) is not null ? last : prior;
            if (splitAt > 0 && CommandResolver.AlphaSlot(text[(splitAt + 1)..], true) is not null &&
                MatchBody(text[..splitAt]) is { } body &&
                !(candidate is { OrderClass: OrderClass.AttackOrder } && body.OrderClass != OrderClass.AttackOrder) &&
                body.OrderClass is not (OrderClass.EscortOrder or OrderClass.CloseLanceSelector))
                candidate = body with { Recipient = text[(splitAt + 1)..] };
        }
        // An unpunctuated prefix can become a recipient only if it matches this release's roster.
        for (var split = text.IndexOf(' '); split > 0; split = text.IndexOf(' ', split + 1))
        {
            var address = text[..split];
            if (!IsKnownAddress(address, snapshot) || MatchBody(text[(split + 1)..]) is not { } addressed)
                continue;
            var named = addressed with { Recipient = address };
            if (candidate is { } previous && previous != named)
                return new(IntentStatus.AmbiguousAddress);
            candidate = named;
        }
        return candidate is { } order ? ResolveChecked(order) : new(IntentStatus.NoMatch);

        IntentObservation ResolveChecked(SpokenCommand order) =>
            !usedRadioTail || order is { OrderClass: OrderClass.EscortOrder } or
                { OrderClass: OrderClass.GoToLocationOrder, RequestedFireMode: FireMode.WeaponsFree }
                ? Resolve(order, snapshot, lastAttacks)
                : new(IntentStatus.NoMatch);
    }

    private static bool IsKnownAddress(string address, BattleSnapshot snapshot)
    {
        if (CommandLanguage.IsLance(address) || CommandResolver.AlphaSlot(address, isSpeech: true) is not null)
            return true;
        return CommandResolver.MatchingCallsigns(snapshot, address, isSpeech: true).Length > 0;
    }

    private static IntentObservation Resolve(SpokenCommand order, BattleSnapshot snapshot,
        IReadOnlyDictionary<ActorRef, ActorRef>? lastAttacks)
    {
        var resolution = CommandResolver.Resolve(order, snapshot, isSpeech: true, lastAttacks);
        return new(resolution.Plan is null ? IntentStatus.Unresolved : IntentStatus.Proposed, resolution, order.OrderClass)
        {
            Candidate = order
        };
    }

    private static SpokenCommand? MatchBody(string text)
    {
        if (text.IndexOfAny(['.', '!', '?']) >= 0)
            return null;
        var body = RequestLead.Replace(text, "", 1);
        var hasExact = CommandLanguage.TryParseOrder("lance", body, out var exact, isSpeech: true);
        if (hasExact && (exact.OrderClass != OrderClass.AttackOrder || exact.NativeAttackTarget || exact.Aim != ReticleAttack.None))
            return exact;

        var move = Move.Match(body);
        if (move.Success)
        {
            var destination = move.Groups["destination"].Value;
            if (CommandLanguage.TryWaypointDestination(destination, out var waypoint))
                return new("lance", OrderClass.GoToLocationOrder, Waypoint: waypoint);
            if (Pointed.IsMatch(CommandLanguage.NormalizeCrosshair(destination)))
                return new("lance", OrderClass.GoToLocationOrder);
        }

        var attack = Attack.Match(body);
        if (attack.Success)
        {
            var target = attack.Groups["target"].Value;
            if (Selected.IsMatch(target))
                return new("lance", OrderClass.AttackOrder, NativeAttackTarget: true);
            return AttackTarget(attack.Groups["article"].Value + target);
        }
        var threat = AttackThreat.Match(body);
        if (threat.Success)
            return AttackTarget(threat.Groups["target"].Value);
        if (hasExact)
            return exact;

        foreach (var (pattern, command) in Actions)
            if (pattern.IsMatch(body))
                return command;
        return null;
    }

    private static SpokenCommand? AttackTarget(string target) =>
        CommandLanguage.TryParseAttackTarget("lance", target, out var command) ? command : null;
}
