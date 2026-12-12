using System.Globalization;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace C3;

internal enum OrderClass { AttackOrder, FollowOrder, GoToLocationOrder, ToggleHoldFireWeaponsFreeOrder, ToggleECMMode, CloseLanceSelector, EscortOrder, HoldPositionOrder }

internal enum FireMode { HoldFire, WeaponsFree }
internal enum ReticleAttack { None, Mech, Vehicle, Building, Any, Target, DirectMech }

internal readonly record struct SpokenCommand(
    string Recipient, OrderClass OrderClass, string Chassis = "", bool NativeAttackTarget = false,
    string? Waypoint = null, FireMode? RequestedFireMode = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)] ReticleAttack Aim = ReticleAttack.None,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? EscortTarget = null,
    [property: JsonIgnore] bool UnmarkedDefense = false);

internal static class CommandLanguage
{
    private const string SpokenWaypointLabels = "alpha|bravo|charlie|delta|echo|foxtrot|golf|hotel|india|juliet|kilo|" +
        "lima|mike|november|oscar|papa|quebec|romeo|sierra|tango|uniform|victor|whiskey|x-ray|x ray|yankee|zulu";
    private const string WaypointLabel = SpokenWaypointLabels + "|alfa|charley|juliett|whisky|fox trot|[0-9]+";
    private const string MarkerWord = @"way ?point|check ?point|nav(?:[ -]point|point| marker)?|navigation (?:point|marker)|point";
    private static readonly Regex BlockedWording = new(
        """["“”‘;:()\[\]]|\b(?:not|never|don't|dont|cannot|can't|cant|unless|until|if|instead|excluding|without|belay|abort|scratch that|cancel (?:the )?attack|(?:i|he|she|they|you) (?:said|heard|told))\b""",
        RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
    private static readonly Regex JoinedOrders = new(
        @"\b(?:(?<!\btarget )(?<!\bgo )(?<!\bgo ahead )and|or|then) (?:attack|engage|shoot|fire|move|follow|hold|stop|dismiss|toggle|switch|close|escort|defend|guard|protect|cover)\b",
        RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
    private static readonly Regex PoliteQuestion = new(
        @"\b(?:can|could|would|will) you (?:please )?[^!?]+\?$",
        RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
    private static readonly Regex SpeechLead = new(
        @"^(?:(?:ok(?:ay)?|all right|alright|uh|um)[,.]? )+", RegexOptions.CultureInvariant);
    private static readonly Regex SpeechTail = new(
        @"(?:,? (?:guys|folks))$", RegexOptions.CultureInvariant);
    private static readonly Regex RepeatedSpeech = new(@"^(.{1,160}) \1$", RegexOptions.CultureInvariant);
    private static readonly Regex RepeatedOrder = new(@"^(.{1,160})[!,.] \1[.!]?$", RegexOptions.CultureInvariant);
    private static readonly Regex NegativeFireImperative = new(
        @"^(?:(?<prefix>[\p{L}\d '-]{1,48}?)(?:[,.] *| - | ))??(?:please,? )?(?:don['’]?t|do not) (?:shoot|fire|open fire)(?:,? (?:please|now))?(?:(?<pause>,)? (?<suffix>[\p{L}\d '-]{1,48}))?[.!]?$",
        RegexOptions.CultureInvariant);
    private static readonly Dictionary<string, SpokenCommand> ExactOrders = BuildExactOrders();
    private static readonly string[] WaypointMoveLeads =
    [
        "go to", "move to", "head to", "head over to", "advance to", "proceed to", "get to", "make for",
        "push to", "reposition to", "relocate to", "travel to", "rally at", "rendezvous at",
        "regroup at", "move up to", "set course for", "navigate to", "vector to", "route to", "make tracks for",
        "advance straight to", "make your way over to", "make your way to", "head for", "roll to",
        "swing to", "advance on", "push toward", "head toward", "rally to"
    ];
    private static readonly Regex LabeledDestination = new(
        $@"^(?:the )?(?<name>{WaypointLabel})(?: (?:{MarkerWord}))?$", RegexOptions.CultureInvariant);
    private static readonly Regex MarkerDestination = new(
        $@"^(?:the )?(?:{MarkerWord}) (?<name>.+)$", RegexOptions.CultureInvariant);
    private static readonly Regex MarkerAfterName = new(
        $@"^(?:the )?(?<name>.+?) (?:{MarkerWord})$", RegexOptions.CultureInvariant);
    private static readonly Regex DefenseMarker = new(
        $@"^(?:the )?(?:(?:{MarkerWord}|marker|point) (?<name>.+)|(?<name>.+?) (?:{MarkerWord}|marker|point))$",
        RegexOptions.CultureInvariant);
    private static readonly string[] SmallNumbers =
    [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"
    ];
    private static readonly string[] Tens =
        ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
    private static readonly Regex DefenseWording = new(
        @"^(?:(?:go (?:and )?)?(?:(?<alsoEscort>defend|guard|cover|protect)|secure|hold)|move to defend|set up (?:a )?defen[cs]e at|take up defen[cs]es? at|lock down|dig in at|hold the line at) (?<destination>.+)$",
        RegexOptions.CultureInvariant);
    private static readonly Regex EscortUnit = new(
        @"^(?:(?:go (?:and )?)?(?:escort|guard|protect|cover|defend|shadow|bodyguard|screen(?: for)?|shepherd|watch over|provide cover for|give cover to|run escort for) (?<unit>.+)|keep (?<unit>.+) safe|stay with (?<unit>.+?) and keep (?:him|her|them) safe|watch (?<unit>.+?)(?:'s|s') (?:back|six|6))$",
        RegexOptions.CultureInvariant);
    private static readonly Regex AimedType = new(
        @"^(?:enemy |hostile )?(?<kind>mech|battlemech|vehicle|tank|building|structure) (?:right there|(?:in|under) (?:my |the )(?:sights|crosshairs?|reticle)|(?:i'm|i am) (?:pointing (?:at|to)|aiming at))$",
        RegexOptions.CultureInvariant);
    private static readonly string[] ChassisPrefixes =
    [
        "attack ", "hit ", "engage ", "fire on ", "fire at ", "fire upon ", "open fire on ", "open up on ",
        "focus fire on ", "concentrate fire on ", "take out ", "take down ", "bring down ", "go after ",
        "shoot at ", "destroy ", "kill ", "light up ", "target and attack ",
        "put your fire on ", "put your fire into ", "scrap ", "hammer ", "burn down ", "shoot ",
        "go hit ", "go and hit ", "go attack ", "go and attack ", "go engage ", "go and engage ",
        "go shoot ", "go and shoot ", "put rounds into ", "pour fire into ",
        "drop ", "focus ", "smash ", "burn ", "whack ", "blast ", "switch fire to ",
        "prioritize ", "put fire on ", "put rounds on ", "knock out ", "fire into "
    ];

    public static bool TryParse(string input, out SpokenCommand command, bool isSpeech = false)
    {
        command = default;
        if (input.Length > 640)
            return false;
        if (isSpeech)
        {
            input = Normalize(input);
            // Collapse identical utterances before testing internal punctuation.
            // Keep "Attack. My target." and all non-identical pairs separate.
            if (RepeatedOrder.Match(input) is { Success: true } repeat)
                input = repeat.Groups[1].Value;
            if (NegativeFireImperative.Match(input) is { Success: true } negative)
            {
                var prefix = negative.Groups["prefix"].Value;
                var suffix = negative.Groups["suffix"].Value;
                if (suffix.Length > 0 && (prefix.Length > 0 ||
                    !negative.Groups["pause"].Success && CommandResolver.AlphaSlot(suffix, true) is null))
                    return false;
                var address = prefix.Length > 0 ? prefix : suffix;
                input = address.Length > 0 ? address + ", hold fire" : "hold fire";
            }
        }
        if (IsBlocked(input))
            return false;
        var normalized = Normalize(input).TrimEnd('.', '!', '?');
        if (isSpeech)
            normalized = NormalizeSpeechTranscript(normalized);
        if (isSpeech && (normalized == "attack, my target" || normalized.EndsWith(" attack, my target", StringComparison.Ordinal)))
            normalized = normalized[..^"attack, my target".Length] + "attack my target";

        var separator = normalized.IndexOf(',');
        if (separator >= 0)
            return TryParseOrder(normalized[..separator].TrimEnd(), normalized[(separator + 1)..].TrimStart(), out command, isSpeech);

        // Whisper can punctuate a spoken address as a sentence before the command.
        var pause = isSpeech ? normalized.IndexOf(". ", StringComparison.Ordinal) : -1;
        if (pause >= 0 && normalized.IndexOf('.') == pause && normalized.LastIndexOf('.') == pause)
            return TryParsePause(normalized, pause, 2, out command, isSpeech);

        var dash = isSpeech ? normalized.IndexOf(" - ", StringComparison.Ordinal) : -1;
        if (dash >= 0 && normalized.IndexOf(" - ", dash + 3, StringComparison.Ordinal) < 0)
            return TryParsePause(normalized, dash, 3, out command, isSpeech);

        if (TryParseOrder("lance", normalized, out command, isSpeech))
            return true;

        // Preserve the full spoken prefix as the recipient. Only split at a complete order phrase.
        for (var split = normalized.IndexOf(' '); split >= 0; split = normalized.IndexOf(' ', split + 1))
        {
            if (TryParseOrder(normalized[..split], normalized[(split + 1)..], out command, isSpeech))
                return true;
        }
        return false;
    }

    private static bool TryParsePause(string text, int pause, int length, out SpokenCommand command, bool isSpeech)
    {
        var address = text[..pause].TrimEnd();
        command = default;
        return !TryParseOrder("lance", address, out _, isSpeech) &&
            TryParseOrder(address, text[(pause + length)..], out command, isSpeech);
    }

    internal static bool IsBlocked(string input)
    {
        var value = Normalize(input).Replace('’', '\'');
        var body = value.TrimEnd('.', '!', '?');
        return value.StartsWith('\'') || value.EndsWith('\'') || value.EndsWith("...", StringComparison.Ordinal) ||
            value.EndsWith('…') || value.EndsWith('-') || value.EndsWith('—') ||
            (value.EndsWith('?') && !PoliteQuestion.IsMatch(value)) || body.IndexOfAny(['!', '?']) >= 0 ||
            BlockedWording.IsMatch(value) || JoinedOrders.IsMatch(value);
    }

    private static string Normalize(string input) => string.Join(' ', input
        .Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)).ToLowerInvariant();

    internal static bool TryParseOrder(string recipient, string normalized, out SpokenCommand command, bool isSpeech)
    {
        command = default;
        if (isSpeech && normalized.StartsWith("please, ", StringComparison.Ordinal))
            normalized = normalized["please, ".Length..];
        if (recipient.Length == 0 || normalized.Contains(','))
            return false;

        // Normalize known transcriptions in fixed order words without rewriting names in slots.
        if (normalized.StartsWith("go ahead and ", StringComparison.Ordinal))
            normalized = normalized["go ahead and ".Length..];
        var exact = NormalizeCrosshair(normalized).Replace('’', '\'')
            .Replace("weapons-free", "weapons free", StringComparison.Ordinal)
            .Replace("hold-fire", "hold fire", StringComparison.Ordinal);
        if (exact is "on my 6" or "form on my 6" or "stick to my 6")
            exact = exact[..^1] + "six";
        if (isSpeech && exact is "seas fire" or "seize fire")
            exact = "cease fire";
        if (ExactOrders.TryGetValue(exact, out var order))
        {
            if (order.OrderClass == OrderClass.CloseLanceSelector && !IsLance(recipient))
                return false;
            command = order with { Recipient = recipient };
            return true;
        }
        if (isSpeech && exact is "guard" or "protect" or "escort")
        {
            command = new(recipient, OrderClass.EscortOrder, EscortTarget: "my target");
            return true;
        }
        if (isSpeech && IsLance(recipient) && exact is ("close lans orders" or "close lands orders" or "close lens orders"))
        {
            command = new(recipient, OrderClass.CloseLanceSelector);
            return true;
        }
        var defend = DefenseWording.Match(exact);
        if (defend.Success)
        {
            var destination = defend.Groups["destination"].Value;
            var marker = DefenseMarker.Match(destination);
            var bare = !marker.Success;
            if (bare)
                marker = LabeledDestination.Match(destination);
            if (marker.Success)
            {
                command = new(recipient, OrderClass.GoToLocationOrder,
                    Waypoint: NormalizeWaypointLabel(marker.Groups["name"].Value),
                    RequestedFireMode: FireMode.WeaponsFree,
                    UnmarkedDefense: bare && defend.Groups["alsoEscort"].Success);
                return true;
            }
        }
        var escort = EscortUnit.Match(exact);
        if (escort.Success)
        {
            command = new(recipient, OrderClass.EscortOrder, EscortTarget: escort.Groups["unit"].Value);
            return true;
        }

        foreach (var lead in WaypointMoveLeads)
        {
            if (exact.Length > lead.Length && exact[lead.Length] == ' ' &&
                exact.StartsWith(lead, StringComparison.Ordinal) &&
                TryWaypointDestination(exact[(lead.Length + 1)..], out var waypoint))
            {
                command = new(recipient, OrderClass.GoToLocationOrder, Waypoint: waypoint);
                return true;
            }
        }

        foreach (var prefix in ChassisPrefixes)
        {
            if (!normalized.StartsWith(prefix, StringComparison.Ordinal))
                continue;

            return TryParseAttackTarget(recipient, normalized[prefix.Length..], out command);
        }
        return false;
    }

    internal static bool TryParseAttackTarget(string recipient, string target, out SpokenCommand command)
    {
        command = default;
        var separator = target.IndexOf(' ');
        var article = separator > 0 ? target[..separator] : "";
        var noun = article is "that" or "this" or "the" ? target[(separator + 1)..] : target;
        if (noun.StartsWith("hostile ", StringComparison.Ordinal) || noun.StartsWith("enemy ", StringComparison.Ordinal))
            noun = noun[(noun.IndexOf(' ') + 1)..];
        var aimedType = AimedType.Match(NormalizeCrosshair(noun).Replace('’', '\''));
        var aim = (aimedType.Success ? aimedType.Groups["kind"].Value : noun) switch
        {
            "mech" or "battlemech" => aimedType.Success ? ReticleAttack.DirectMech : ReticleAttack.Mech,
            "vehicle" or "tank" => ReticleAttack.Vehicle,
            "building" or "structure" => ReticleAttack.Building,
            "thing" when article is "that" or "this" or "the" => ReticleAttack.Any,
            "target" when article is "that" or "this" or "the" => ReticleAttack.Target,
            _ => NormalizeCrosshair(target).Replace('’', '\'') is "that" or "what i'm pointing at" or "what i am pointing at" or
                "what i'm aiming at" or "what i am aiming at" or "what's under my reticle" or "what's under my crosshair" or
                "the target under my reticle" or "the target under my crosshair" or "the target in my crosshair" or
                "the target in my crosshairs" or "this one" or "the one under the sight" or "whatever my reticle is over" or
                "the thing i'm aiming at" or "the thing i am aiming at" or
                "whatever i'm looking at" or "whatever i am looking at" ? ReticleAttack.Any : ReticleAttack.None
        };
        if (aim != ReticleAttack.None)
        {
            command = new(recipient, OrderClass.AttackOrder, Aim: aim);
            return true;
        }
        if (noun is "" or "attack" or "this" or "that" or "the" or "it" or "them" or "him" or "her" or
            "target" or "one" or "enemy" or "thing" or "anything" or "everything" or "whatever")
            return false;
        command = new(recipient, OrderClass.AttackOrder, noun);
        return true;
    }

    private static Dictionary<string, SpokenCommand> BuildExactOrders()
    {
        var orders = new Dictionary<string, SpokenCommand>(StringComparer.Ordinal);

        void Add(SpokenCommand order, params string[] phrases)
        {
            foreach (var phrase in phrases)
                orders.Add(phrase, order);
        }

        Add(new("", OrderClass.CloseLanceSelector),
            "close orders", "close the orders", "close lance order", "close the lance order", "cancel lance orders",
            "cancel the lance orders", "dismiss orders", "dismiss the orders", "close lance commands",
            "cancel orders", "cancel order", "close lance orders", "dismiss the squad orders panel",
            "put away the lance command menu", "close the lance orders", "close the order menu",
            "close order menu", "close lance menu", "close the lance menu", "close orders menu",
            "close the orders menu", "close the squad orders menu", "close the command menu",
            "close command menu", "close the lance command menu", "close the lance selector",
            "close lance selector", "close the order selector", "dismiss lance orders",
            "dismiss the lance orders", "dismiss the lance orders menu", "dismiss the lance command menu",
            "dismiss the order menu", "dismiss the orders menu", "dismiss orders menu",
            "dismiss the command menu", "dismiss the lance selector", "dismiss lance selector",
            "hide the order menu", "hide the orders menu", "hide the lance menu", "hide the lance orders",
            "hide the lance command menu", "hide the lance selector", "hide the orders panel",
            "exit the lance menu", "exit the order menu", "exit the lance orders menu", "lance menu close",
            "lance orders close", "close that orders panel", "close the squad order selector",
            "dismiss squad selector", "stow the order wheel", "shut the lance order panel",
            "put away the command wheel", "close the order wheel", "dismiss the command wheel",
            "get the order menu off my screen", "clear the lance menu", "exit the squad orders panel",
            "close out the pilot order list", "dismiss the orders picker", "back out of the list of lance orders",
            "exit the cockpit command selector", "clear the squad commands panel from my view");

        Add(new("", OrderClass.AttackOrder, NativeAttackTarget: true),
            "attack my target", "hit my target", "attack target", "engage my target",
            "engage my current target", "focus fire on my target", "hit the one i've locked",
            "attack my current target", "hit my current target", "fire on my target",
            "concentrate fire on my target", "take out my target", "take down my target",
            "go after my target", "attack my selected target", "attack selected target",
            "attack the selected target", "engage the selected target", "engage my selected target",
            "attack the target i've selected", "engage the target i've selected",
            "attack the target i selected", "attack my locked target", "engage my locked target",
            "attack the target i'm locked on to", "attack the target i'm locked onto",
            "hit the target i've locked onto", "attack the target i have locked",
            "engage the contact i have locked", "fire on the target i have locked", "light up my target",
            "destroy my target", "kill my target", "open fire on my target",
            "give my target everything you've got", "shoot at my target", "bring down my target",
            "attack my lock", "engage my lock", "fire at the target i have selected",
            "attack the one i've locked on to", "fire at my target", "shoot my selected target",
            "take out my selected target", "focus fire on my selected target", "fire on my selected target",
            "engage the target i have selected", "engage the target i am locked onto",
            "attack the target i am locked onto", "engage the selected hostile", "engage my locked hostile",
            "prosecute the locked contact", "light up what i have selected", "focus fire on my current lock",
            "put your fire on my target", "put your fire into my target", "shoot my target",
            "go hit my target", "go and hit my target", "go attack my target", "go and attack my target",
            "go engage my target", "go and engage my target", "go shoot my target", "go and shoot my target",
            "put rounds into my target", "pour fire into my target", "hit the target i have locked",
            "hit what i've locked onto", "shoot what i'm targeting", "engage what i've got locked",
            "dump the locked target", "focus my target", "go after my target please", "target the mech i'm locked on to",
            "target the mech i am locked on to", "put fire on the hostile i have locked",
            "fire on the hostile i'm locked to", "make my locked target your priority");

        Add(new("", OrderClass.AttackOrder, Aim: ReticleAttack.Mech),
            "take out the nearest hostile mech to my reticle", "put rounds into the mech nearest my sights",
            "scrap the mech by my crosshairs", "get the mech at my crosshair");
        Add(new("", OrderClass.AttackOrder, Aim: ReticleAttack.Building),
            "knock that structure down", "knock down that building", "bring that emplacement down");

        Add(new("", OrderClass.FollowOrder),
            "form up", "form on me", "follow me", "stick with me", "fall in on me", "get in behind my mech",
            "on me", "form up on me", "fall in", "fall in behind me", "follow my lead", "on my six",
            "form on my position", "stay on me", "stay with me", "tail me", "form up behind me",
            "regroup", "regroup on me", "rally on me", "keep close behind my mech", "follow my mech",
            "keep following me", "stay in formation with me", "fall into formation with me",
            "form up around me", "get into formation with me", "get in formation with me",
            "get in formation", "form up with me", "form up on my mech", "form up behind my mech",
            "fall in behind my mech", "take up formation on me", "join my formation", "back in formation",
            "get back in formation", "get back into formation", "rejoin my formation", "rejoin formation",
            "stick close to my mech", "keep pace with my mech", "move with me", "stay in formation",
            "follow behind my mech", "follow behind me", "fall in on my mech", "tuck in behind me",
            "get into formation on me", "form on my mech", "form on my six", "get in formation on my position",
            "stick to my six", "come to me", "come back to me", "come on back to me", "get back to me", "regroup with me",
            "head back to me", "get back here", "come back here", "head back here", "come back over here", "get back over here",
            "rally to me", "return to me", "return to formation", "get back on me", "rejoin me",
            "come over to me", "come back on me", "regroup at my position", "rally at my position",
            "rally around me", "get back behind me", "close up on me", "tighten up on me",
            "take my six", "keep up with me", "fall back to me", "fall back on me",
            "follow my path", "stay on my tail", "stack up behind me", "come with me",
            "back to me", "come-to-me", "tuck in behind the lead mech", "tail me for a bit",
            "fall in on my tail", "fall back in with me", "come on over and join up with me",
            "trail my mech", "trail me", "rejoin the formation", "get back in line", "rally back to me",
            "form back up", "form up on the commander", "stick to my wing", "keep station on me",
            "reform behind my mech", "fall back onto my position", "return to the commander's position");

        Add(new("", OrderClass.HoldPositionOrder),
            "stop", "hold position", "hold your position", "stay put", "stop moving", "hold here",
            "halt", "halt here", "hold where you are", "stay where you are", "stay right there",
            "hold your ground", "maintain position", "maintain your position", "stop where you are", "hold still");

        Add(new("", OrderClass.ToggleHoldFireWeaponsFreeOrder, RequestedFireMode: FireMode.HoldFire),
            "hold fire", "cease fire", "ceasefire", "stop shooting", "stop shooting for now",
            "cease all firing", "hold your fire", "hold all fire", "hold your weapons fire", "cease firing",
            "cease all fire", "weapons hold", "set weapons hold", "set weapons to hold", "weapons on hold",
            "fire on hold", "set fire to hold", "stop firing", "stop firing for now", "stop all fire",
            "stop all firing", "weapons cold", "go weapons cold", "keep weapons cold",
            "keep your weapons cold", "guns cold", "keep your guns cold", "keep your guns quiet",
            "keep those guns quiet", "go weapons hold", "switch to weapons hold", "set hold fire",
            "switch to hold fire", "set fire mode to hold fire", "set fire mode to hold", "suspend fire",
            "suspend firing", "cut your fire", "cease weapons fire", "stand down on weapons",
            "keep your barrels cold", "guns down", "keep the guns quiet", "hold all weapons fire",
            "set weapons to hold fire", "put your guns on hold", "stand down your weapons",
            "keep every weapon on hold", "hold your shots", "keep the weapons quiet for me",
            "cut the shooting", "cease any shooting right now", "check your fire", "hold all shots",
            "keep your finger off the trigger", "cease shooting", "check fire");

        Add(new("", OrderClass.ToggleHoldFireWeaponsFreeOrder, RequestedFireMode: FireMode.WeaponsFree),
            "weapons free", "resume fire", "fire at will", "all fire", "attack", "you are cleared to fire",
            "start shooting again", "go weapons free", "set weapons free", "set weapons to free",
            "weapons are free", "cleared to fire", "you're cleared to fire", "engage at will",
            "you're free to engage", "you are free to engage", "free to engage", "fire freely",
            "resume firing", "resume weapons fire", "you may resume firing", "you can resume firing",
            "you may fire at will", "you're free to fire", "you are free to fire", "free to fire",
            "you have permission to fire", "weapons free authorized", "authorize weapons free",
            "allow weapons free", "switch to weapons free", "set fire mode to weapons free",
            "set fire permission to weapons free", "set fire mode to free", "lift the hold fire order",
            "release hold fire", "start firing again", "you can start firing again", "you can fire at will",
            "fire as needed", "clear to fire", "clear to engage", "you are clear to engage", "shoot at will",
            "unrestricted fire", "you're weapons free", "you are weapons free", "guns free",
            "permission to fire granted", "take the safeties off", "open fire", "guns hot", "free fire",
            "you may open fire", "resume engaging", "cleared hot", "weapons hot", "go weapons hot",
            "fire at your discretion", "engage at discretion", "engage at your discretion",
            "return to weapons free", "weapons are clear to fire");

        Add(new("", OrderClass.ToggleHoldFireWeaponsFreeOrder),
            "toggle fire mode", "switch fire mode", "cycle fire mode", "cycle firing authorization",
            "toggle fire permission", "toggle fire permissions", "toggle firing permission",
            "toggle firing permissions", "toggle weapons permission", "toggle weapons permissions",
            "toggle fire status", "toggle fire setting", "toggle firing mode", "toggle the fire mode",
            "toggle between hold fire and weapons free", "toggle between weapons free and hold fire",
            "switch the fire mode", "switch firing mode", "switch fire permission",
            "switch fire permissions", "switch between hold fire and weapons free",
            "switch between weapons free and hold fire", "flip fire mode", "flip the fire mode",
            "flip fire permission", "flip your fire setting", "reverse fire permission", "change fire mode",
            "cycle fire permission", "cycle the fire mode", "cycle between hold fire and weapons free",
            "cycle fire state", "invert the fire state", "switch fire state",
            "toggle weapons hold", "change firing permission", "switch weapons status", "flip fire status",
            "toggle fire", "flip your fire state", "change to the opposite fire setting",
            "switch your current weapons permission");

        var ecm = new SpokenCommand("", OrderClass.ToggleECMMode);
        string[] ecmPhrases =
        [
            "switch ecm", "switch ecm mode", "toggle ecm", "toggle ecm mode", "cycle ecm", "cycle ecm mode",
            "cycle the ecm operating mode", "put ecm in its other mode", "ecm cycle", "cycle the ecm",
            "next ecm mode", "ecm mode next", "change ecm mode", "change the ecm mode", "swap ecm modes",
            "swap ecm mode", "step ecm mode", "flip ecm mode", "advance to the next ecm mode",
            "use the next ecm mode", "select the next ecm mode", "switch to the next ecm mode",
            "switch to the other ecm mode", "switch the ecm mode", "toggle the ecm mode",
            "cycle electronic countermeasures", "cycle electronic countermeasures mode",
            "switch electronic countermeasures mode", "toggle electronic countermeasures mode",
            "change electronic countermeasures mode", "rotate ecm mode", "step ecm", "advance ecm mode",
            "cycle countermeasures", "cycle counter-measures", "next countermeasures mode",
            "toggle your ecm", "cycle your ecm", "swap your ecm mode", "switch ecm settings",
            "cycle your countermeasures", "change up your ecm mode", "next ecm setting",
            "cycle up to the next ecm setting", "switch the countermeasures to the other mode",
            "cycle the jammer setting", "cycle your ecm mode", "change your ecm mode",
            "go to the next setting on countermeasures", "step to the next electronic countermeasures mode"
        ];
        foreach (var phrase in ecmPhrases)
        {
            orders.Add(phrase, ecm);
            if (phrase.Contains("ecm", StringComparison.Ordinal))
                orders.Add(phrase.Replace("ecm", "e c m", StringComparison.Ordinal), ecm);
        }

        var move = new SpokenCommand("", OrderClass.GoToLocationOrder);
        Add(move,
            "go to location", "move yourselves to that spot", "go right here", "go right there",
            "move right here", "move right there",
            "take up positions at the spot under my crosshair", "move to my crosshair",
            "move to my reticle", "go to my crosshair", "go to my reticle", "move up there",
            "move to the spot i'm pointing at", "move to the spot i am pointing at",
            "go to the spot i'm pointing at", "go to the spot i am pointing at",
            "move to the point i'm aiming at", "move to the point i am aiming at",
            "go to the point i'm aiming at", "go to the point i am aiming at",
            "move to the ground under my crosshair", "move to the ground under my reticle",
            "head to the spot i'm pointing at", "head to the spot i am pointing at", "move here", "go here",
            "move over here", "go over here", "head to the spot i'm aiming at", "head to the spot i am aiming at",
            "push to my crosshair", "advance to my reticle", "make for the ground under the reticle",
            "push out to where i'm aiming", "push out to where i am aiming",
            "shift to where i'm pointing", "shift to where i am pointing",
            "head for my crosshair", "push up to my reticle", "move to the ground i'm aiming at",
            "move to location", "park on the reticle", "shift to the ground i'm looking at",
            "take that spot i'm pointing at", "take that spot i am pointing at",
            "move up to the spot i'm indicating", "move up to the spot i am indicating",
            "move up on the spot i'm showing you", "proceed to that bit of ground",
            "go straight over where i've got my reticle", "go where the sight is resting");

        foreach (var marker in SpokenWaypointLabels.Split('|'))
            Add(move with { Waypoint = NormalizeWaypointLabel(marker) }, "nav " + marker, "waypoint " + marker,
                "nav point " + marker, "navpoint " + marker,
                "go to " + marker, "head checkpoint " + marker, "head to checkpoint " + marker);

        string[] bareMoveVerbs =
        [
            "go", "move", "head", "get", "advance", "proceed", "reposition", "relocate", "travel", "push"
        ];
        AddCombinations(bareMoveVerbs, ["there", "over there"]);

        string[] pointedLeads =
        [
            "go to", "move to", "head to", "head over to", "advance to", "proceed to", "get to", "make for",
            "push to", "reposition to", "relocate to", "travel to", "rally at",
            "get over to", "push up to", "head for"
        ];
        string[] pointedObjects =
        [
            "this location", "this point", "this position", "this spot", "that location", "that point",
            "that position", "that spot", "the target location", "the point under my crosshair", "the spot under my crosshair",
            "the point under my reticle", "the spot under my reticle", "the spot i'm marking",
            "this marked spot", "that marked position"
        ];
        AddCombinations(pointedLeads, pointedObjects);

        string[] aimLeads =
        [
            "go", "go to", "move", "move to", "head to", "advance to", "proceed to"
        ];
        string[] aimObjects =
        [
            "where i'm pointing", "where i am pointing", "where i'm aiming", "where i am aiming",
            "where my crosshair is pointing", "where my reticle is pointing", "where i'm looking", "where i am looking"
        ];
        AddCombinations(aimLeads, aimObjects);

        return orders;

        void AddCombinations(string[] leads, string[] destinations)
        {
            foreach (var lead in leads)
            foreach (var destination in destinations)
                orders.Add($"{lead} {destination}", move);
        }
    }

    internal static bool TryWaypointDestination(string destination, out string name)
    {
        var marker = LabeledDestination.Match(destination);
        if (!marker.Success)
            marker = MarkerDestination.Match(destination);
        if (!marker.Success)
            marker = MarkerAfterName.Match(destination);
        name = NormalizeWaypointLabel(marker.Groups["name"].Value);
        return marker.Success;
    }

    private static string NormalizeWaypointLabel(string label) => label == "x ray" ? "x-ray" : label;

    internal static string? SpokenWaypointNumber(string label)
    {
        if (label.StartsWith("number ", StringComparison.Ordinal))
            label = label["number ".Length..];
        if (int.TryParse(label, NumberStyles.None, CultureInfo.InvariantCulture, out var number))
            return number.ToString(CultureInfo.InvariantCulture);

        var words = label.Split([' ', '-'], StringSplitOptions.RemoveEmptyEntries);
        if (words.Length == 0)
            return null;
        if (words.Length >= 2 && words[1] == "hundred")
        {
            var hundreds = Array.IndexOf(SmallNumbers, words[0]);
            if (hundreds is < 1 or > 9)
                return null;
            var tailAt = words.Length > 2 && words[2] == "and" ? 3 : 2;
            var tail = words.Length == 2 ? 0 : BelowOneHundred(words.AsSpan(tailAt));
            return tail < 0 ? null : (100 * hundreds + tail).ToString(CultureInfo.InvariantCulture);
        }

        var cardinal = BelowOneHundred(words);
        if (cardinal >= 0)
            return cardinal.ToString(CultureInfo.InvariantCulture);
        // Accept read-back digits, for example “nav two seven.”
        var digits = words.Select(word => Array.IndexOf(SmallNumbers, word)).ToArray();
        if (digits.Any(digit => digit is < 0 or > 9))
            return null;
        var joined = string.Concat(digits.Select(digit => (char)('0' + digit))).TrimStart('0');
        return joined.Length == 0 ? "0" : joined;
    }

    private static int BelowOneHundred(ReadOnlySpan<string> words)
    {
        if (words.Length is < 1 or > 2)
            return -1;
        var tens = Array.IndexOf(Tens, words[0]);
        if (words.Length == 1)
            return tens >= 2 ? tens * 10 : Array.IndexOf(SmallNumbers, words[0]);
        var units = Array.IndexOf(SmallNumbers, words[1]);
        return tens >= 2 && units is >= 1 and <= 9 ? tens * 10 + units : -1;
    }

    internal static string NormalizeCrosshair(string text) =>
        text.Replace("cross hair", "crosshair", StringComparison.Ordinal)
            .Replace("cross-hair", "crosshair", StringComparison.Ordinal);

    internal static string NormalizeSpeechTranscript(string text)
    {
        text = SpeechTail.Replace(SpeechLead.Replace(text, ""), "");
        if (RepeatedSpeech.Match(text) is { Success: true } repeated)
            text = repeated.Groups[1].Value;
        var segments = text.Split(". ", StringSplitOptions.None);
        if (segments.Length > 1)
        {
            if (segments.All(part => part == segments[0]))
                text = segments[0];
            else
            {
                var joined = string.Join(' ', segments);
                // Repair a pause inside a known phrase while preserving any complete
                // order with a different meaning, such as "Attack. My target."
                if (ExactOrders.TryGetValue(joined, out var order) &&
                    segments.All(part => !ExactOrders.TryGetValue(part, out var other) || other == order))
                    text = joined;
            }
        }
        return NormalizeSpeechLead(text);
    }

    private static string NormalizeSpeechLead(string text)
    {
        if (text.StartsWith("please, ", StringComparison.Ordinal))
            return "please " + text["please, ".Length..];
        const string groupRequest = "could you all ";
        if (text.StartsWith(groupRequest, StringComparison.Ordinal))
            return "all of you, " + text[groupRequest.Length..];
        return text.StartsWith("go ahead, ", StringComparison.Ordinal)
            ? "go ahead and " + text["go ahead, ".Length..]
            : text;
    }

    internal static bool IsLance(string recipient) => recipient is "everyone" or "everybody" or "the whole lance"
        or "the entire lance" or "lance" or "all lancemates"
        or "all of you" or "whole lance" or "entire lance" or "lancemates" or "all of the lance" or "squad" or "all units";
}
