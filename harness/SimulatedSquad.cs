namespace C3;

internal sealed record WorkerJob(OrderClass OrderClass, ActorRef? Actor, WorldPoint? Location);
internal sealed record PostedOrder(OrderClass OrderClass, SquadCommandOrderInfo OrderInfo);

internal sealed class SimulatedSquad(BattleSnapshot world)
{
    private readonly List<PostedOrder> _posts = [];
    private readonly Dictionary<int, WorkerJob> _jobs = [];
    private readonly Dictionary<int, FireMode> _fireModeChanges = [];
    private readonly List<int> _ecmCycles = [];

    public ActorRef? PlayerLock { get; } = world.PlayerLock;
    public IReadOnlyList<PostedOrder> Posts => _posts;
    public IReadOnlyDictionary<int, WorkerJob> Jobs => _jobs;
    public IReadOnlyDictionary<int, FireMode> FireModeChanges => _fireModeChanges;
    public IReadOnlyList<int> EcmCycles => _ecmCycles;

    public OrderResult Execute(Resolution resolution)
    {
        if (resolution.Plan is not { } plan)
        {
            var outcome = resolution.Reason is Reason.AmbiguousTarget or Reason.AmbiguousWaypoint
                ? Outcome.Clarification : Outcome.Rejected;
            return new(outcome, resolution.Reason, resolution.Candidates);
        }

        var order = plan.OrderInfo;
        var context = order.OrderContext;
        if (!world.IssuerOperational || world.IssuerPawn != context.IssuerPawn || world.Instigator != order.Instigator)
            return Reject(Reason.IssuerUnavailable);

        // The standalone scene has no cockpit selector and closing it never posts a squad order.
        if (plan.OrderClass == OrderClass.CloseLanceSelector)
            return new(Outcome.Unchanged, Reason.None, []);

        var currentBindings = new List<LanceMember>(plan.Bindings.Length);
        foreach (var binding in plan.Bindings)
        {
            LanceMember? current = null;
            foreach (var member in world.Lance)
            {
                if (member.SquadMemberId != binding.SquadMemberId)
                    continue;
                if (current is not null)
                    return Reject(Reason.InvalidRoster);
                current = member;
            }

            if (current is not { IsAi: true, Operational: true } || current.Pawn != binding.Pawn)
                return Reject(Reason.RecipientUnavailable);
            currentBindings.Add(current);
        }

        if (plan.OrderClass == OrderClass.ToggleHoldFireWeaponsFreeOrder)
            return ApplyFireMode(plan, currentBindings);

        if (plan.OrderClass == OrderClass.ToggleECMMode)
        {
            var capableIds = currentBindings.Where(member => member.HasEcm).Select(member => member.SquadMemberId).ToArray();
            if (capableIds.Length == 0)
                return Reject(Reason.NoEcmRecipients);
            _posts.Add(new(plan.OrderClass, order));
            _ecmCycles.AddRange(capableIds);
            return new(Outcome.Dispatched, Reason.None, []);
        }

        WorkerJob job;
        switch (plan.OrderClass)
        {
            case OrderClass.AttackOrder:
                if (context.TargetActor is not { } target || !IsLiveHostile(target))
                    return Reject(Reason.TargetUnavailable);
                job = new(plan.OrderClass, target, null);
                break;
            case OrderClass.FollowOrder:
                job = new(plan.OrderClass, context.IssuerPawn, null);
                break;
            case OrderClass.HoldPositionOrder:
                job = new(plan.OrderClass, null, null);
                break;
            case OrderClass.EscortOrder:
                if (context.TargetActor is not { } protectedPawn ||
                    protectedPawn != world.SelectedFriendly &&
                    !world.Lance.Any(member => member.Operational && member.Pawn == protectedPawn))
                    return Reject(Reason.TargetUnavailable);
                job = new(plan.OrderClass, protectedPawn, null);
                break;
            case OrderClass.GoToLocationOrder:
                if (plan.Waypoint is { } waypoint && (world.Waypoints.IsDefaultOrEmpty ||
                    world.Waypoints.Count(marker => marker.Active && marker.Marker == waypoint.Marker) != 1 ||
                    !world.Waypoints.Contains(waypoint)))
                    return Reject(Reason.WaypointUnavailable);
                if (context.TargetLocation is not { } raw || ProjectToNavigation(raw) is not { } projected)
                    return Reject(Reason.DestinationUnreachable);
                job = new(plan.OrderClass, null, projected);
                break;
            default:
                throw new InvalidOperationException($"Unknown order class {plan.OrderClass}.");
        }

        // Perform all movement checks before issuing the optional defense fire-mode change.
        _posts.Add(new(plan.OrderClass, order));
        foreach (var id in order.OrderRecipients)
            _jobs[id] = job;
        if (plan.OrderClass == OrderClass.GoToLocationOrder && plan.Waypoint is not null &&
            plan.RequestedFireMode == FireMode.WeaponsFree)
            ApplyFireMode(plan with { OrderClass = OrderClass.ToggleHoldFireWeaponsFreeOrder },
                currentBindings.Where(member => member.FireMode == FireMode.HoldFire).ToList());

        return new(Outcome.Dispatched, Reason.None, []);
    }

    private OrderResult ApplyFireMode(OrderPlan plan, List<LanceMember> members)
    {
        FireMode? ReadMode(LanceMember member) => _fireModeChanges.TryGetValue(member.SquadMemberId, out var mode)
            ? mode : member.FireMode;

        if (members.Any(member => ReadMode(member) is null))
            return Reject(Reason.FireModeUnknown);

        var requested = plan.RequestedFireMode;
        var recipients = members.Where(member => requested is null || ReadMode(member) != requested).ToArray();
        if (recipients.Length == 0)
            return new(Outcome.Unchanged, Reason.AlreadyInRequestedState, []);

        // Stock toggling releases the selected group if any selected controller is holding fire.
        var result = recipients.Any(member => ReadMode(member) == FireMode.HoldFire)
            ? FireMode.WeaponsFree : FireMode.HoldFire;
        var order = plan.OrderInfo with { OrderRecipients = [.. recipients.Select(member => member.SquadMemberId)] };
        _posts.Add(new(plan.OrderClass, order));
        foreach (var id in order.OrderRecipients)
            _fireModeChanges[id] = result;
        return new(Outcome.Dispatched, Reason.None, []);
    }

    private bool IsLiveHostile(ActorRef target)
    {
        foreach (var contact in world.Contacts)
        {
            if (contact.Actor == target)
                return contact is { Alive: true, Attitude: Attitude.Hostile };
        }
        return false;
    }

    private WorldPoint? ProjectToNavigation(WorldPoint requested)
    {
        foreach (var point in world.Navigation)
        {
            if (point.Requested == requested && point.Projected.IsUsable)
                return point.Projected;
        }
        return null;
    }

    private static OrderResult Reject(Reason reason) => new(Outcome.Rejected, reason, []);
}
