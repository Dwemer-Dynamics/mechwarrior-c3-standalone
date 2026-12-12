"""Compile the offline escort assignment and its native follow/attack loop into C3."""

from stage1_attack_blueprint import ACTOR, CONTEXT, hostile, line_of_sight, struct_pin
from stage1_blueprint import GAMEPLAY, MATH, OBJECT, PAWN, SYSTEM, Node, Pin, _bool, _call, _world
from stage1_dispatch_blueprint import (
    CONTROLLER, MAP_LIBRARY, _alive, _binary, _get_json, _guards, _int_array, _link, _map,
    _obj_eq, _persistent_map, _real_time, _stock_post,
)
from stage1_move_blueprint import _axes
from stage1_release_blueprint import _cast_actor, _not, _valid
from stage1_roster_blueprint import DISPLAY, MEMBER, MW, PLAYER, SQUAD, _foreach, _object, _property
from stage1_waypoint_blueprint import _location


BLACKBOARD = "/Script/AIModule.BlackboardComponent"
GROUP_MOVEMENT = MW + "MWGroupMovementComponent"
THREAT_RANGE_CM = "50000.0"
PULSE_SECONDS = "0.45"
WORKER = MW + "MWWorkerComponent"
JOB = MW + "MWJob"
FOLLOW_JOB = "/Game/AI/Jobs/Ally_FollowJob.Ally_FollowJob_C"
ATTACK_JOB = "/Game/AI/Jobs/Ally_TargetAttackJob.Ally_TargetAttackJob_C"
# Live squad IDs are positive. These flags belong only to the per-pulse roster scratch map.
SCAN_DUE, CANDIDATES_READY, HAS_FOCUSED_THREAT = -1, -2, -3


def _valid_ref(label, ref, x, y):
    valid = _valid(label, x, y)
    ref[0].connect(ref[1], valid, "Object")
    return valid


def friendly_ref(label, actor, player, x, y):
    valid = _valid_ref(label + "Valid", actor, x, y)
    dead, alive = _alive(label, actor, x + 230, y)
    friendly = _call(label + "Friendly", MW + "MWBlueprintUtils", "IsAttitudeFriendly", x + 460, y,
                     [_object("Actor1", ACTOR), _object("Actor2", ACTOR), _bool()])
    actor[0].connect(actor[1], friendly, "Actor1")
    player[0].connect(player[1], friendly, "Actor2")
    checks = _guards(label + "Ready", [valid, alive], x, y - 200)
    answer = _guards(label + "Confirmed", [friendly], x + 690, y - 200)[0]
    _link(checks[-1], friendly)
    _link(friendly, answer)
    return checks[0], answer, [valid, dead, alive, friendly, *checks, answer]


def _actors(label, x, y):
    return _call(label, GAMEPLAY, "GetAllActorsOfClass", x, y,
                 [_world(), Pin("ActorClass", "class", value_class=ACTOR, default_object=PAWN),
                  _object("OutActors", ACTOR, output=True, container="Array")])


def _context(label, issuer, x, y, target=None):
    fields = [_object("IssuerPawn", PAWN)]
    properties = ['ShowPinForProperties(0)=(PropertyName="IssuerPawn",bShowPin=True,bCanToggleVisibility=True)']
    if target is not None:
        fields.append(_object("TargetActor", ACTOR))
        properties.append('ShowPinForProperties(1)=(PropertyName="TargetActor",bShowPin=True,bCanToggleVisibility=True)')
    ctx = Node(label, "K2Node_MakeStruct", x, y,
               [struct_pin("MWSquadCommandOrderContext", CONTEXT, output=True), *fields],
               ('StructType=ScriptStruct\'"{}"\''.format(CONTEXT), *properties))
    issuer[0].connect(issuer[1], ctx, "IssuerPawn")
    if target is not None:
        target[0].connect(target[1], ctx, "TargetActor")
    return ctx


def _blackboard(label, pawn, x, y):
    node = _call(label, "/Script/AIModule.AIBlueprintHelperLibrary", "GetBlackboard", x, y,
                 [_object("Target", ACTOR), _object("ReturnValue", BLACKBOARD, output=True)], pure=True)
    pawn[0].connect(pawn[1], node, "Target")
    return node


def _literal_name(label, key, x, y):
    return _call(label, SYSTEM, "MakeLiteralName", x, y,
                 [Pin("Value", "name", default=key), Pin("ReturnValue", "name", output=True)], pure=True)


def _key_value(label, board, key, x, y, boolean=False):
    literal = _literal_name(label + "Key", key, x - 200, y + 140)
    result = _bool() if boolean else _object("ReturnValue", OBJECT, output=True)
    node = _call(label, BLACKBOARD, "GetValueAsBool" if boolean else "GetValueAsObject", x, y,
                 [Pin("KeyName", "name", reference=True, const=True), result],
                 pure=True, instance=True)
    board.connect("ReturnValue", node, "self")
    literal.connect("ReturnValue", node, "KeyName")
    return node, literal


def _measure(label, lhs, rhs, x, y):
    measure = _call(label, ACTOR, "GetDistanceTo", x, y,
                    [_object("OtherActor", ACTOR), Pin("ReturnValue", "float", output=True)],
                    pure=True, instance=True)
    lhs[0].connect(lhs[1], measure, "self")
    rhs[0].connect(rhs[1], measure, "OtherActor")
    return measure


def _distance(label, lhs, rhs, x, y):
    measure = _measure(label + "Distance", lhs, rhs, x, y)
    near = _binary(label + "InRange", MATH, "LessEqual_FloatFloat", (measure, "ReturnValue"),
                   THREAT_RANGE_CM, "float", x + 270, y)
    return near, [measure, near]


def _rank_threat(actor, prior, distance, protected, worker, prefer, x, y):
    # Compare only within a priority tier. Break equidistant formations by world
    # coordinates so reversing actor enumeration does not change the chosen side.
    best = _measure("C3EscortBestDistance", prior, protected, x, y + 220)
    candidate_range = _measure("C3EscortWorkerRange", actor, worker, x, y + 450)
    best_range = _measure("C3EscortBestWorkerRange", prior, worker, x, y + 640)
    criteria = [("Closer", "NoFarther", (distance, "ReturnValue"), (best, "ReturnValue")),
                ("NearerWorker", "NoFartherWorker", (candidate_range, "ReturnValue"), (best_range, "ReturnValue"))]
    nodes = [best, candidate_range, best_range]
    axes = []
    for i, (name, ref) in enumerate((("Candidate", actor), ("Best", prior))):
        point = _location("C3Escort" + name + "Point", ref, x + 470, y + 340 + 220 * i)
        coords = _axes("C3Escort" + name + "Axes", (point, "ReturnValue"), x + 710, y + 340 + 220 * i, "XYZ")
        axes.append(coords)
        nodes.extend((point, coords))
    criteria.extend(("Earlier" + axis, "NoLater" + axis, (axes[0], axis), (axes[1], axis)) for axis in "XYZ")
    start = previous = None
    for i, (lt, le, a, b) in enumerate(criteria):
        left = x + i * 490
        better = _binary("C3Escort" + lt, MATH, "Less_FloatFloat", a, b, "float", left, y + 190)
        choose = _guards("C3EscortPrefer" + lt, [better], left, y)[0]
        _link(choose, prefer)
        if previous is None:
            start = choose
        else:
            _link(previous, choose)
        nodes.extend((better, choose))
        if i + 1 < len(criteria):
            equal = _binary("C3Escort" + le, MATH, "LessEqual_FloatFloat", a, b, "float", left + 240, y + 190)
            previous = _guards("C3EscortTied" + lt, [equal], left + 240, y)[0]
            _link(choose, previous, "else")
            nodes.extend((equal, previous))
    return start, nodes


def _worker_job(label, pawn, x, y):
    # Same MWAIController -> WorkerComponent -> GetJob chain as the native move trace.
    ai = MW + "MWAIController"
    controller = _call(label + "Controller", PAWN, "GetController", x, y + 210,
                       [_object("ReturnValue", CONTROLLER, output=True)], pure=True, instance=True)
    pawn[0].connect(pawn[1], controller, "self")
    cast = _cast_actor(label + "AI", ai, x, y)
    controller.connect("ReturnValue", cast, "Object")
    worker = _property(label + "Worker", ai, "WorkerComponent",
                       _object("WorkerComponent", WORKER, output=True), x + 250, y + 210)
    cast.connect("AsMWAIController", worker, "self")
    valid = _valid_ref(label + "WorkerValid", (worker, "WorkerComponent"), x + 510, y + 210)
    ready = _guards(label + "ReadWorker", [valid], x + 260, y)[0]
    _link(cast, ready)
    job = _call(label + "Job", WORKER, "GetJob", x + 750, y + 210,
                [_object("ReturnValue", JOB, output=True)], pure=True, instance=True)
    worker.connect("WorkerComponent", job, "self")
    return cast, ready, (job, "ReturnValue"), [controller, cast, worker, valid, ready, job]


def _chain(nodes):
    for left, right in zip(nodes, nodes[1:]):
        _link(left, right)
    return nodes


class EscortRuntime:
    def __init__(self):
        self.protected = _persistent_map("C3EscortProtectedByPilot", "int", ACTOR, "object", 2500, 15000)
        self.escorts = _persistent_map("C3EscortPawnByPilot", "int", ACTOR, "object", 2500, 15180)
        self.threats = _persistent_map("C3EscortThreatByPilot", "int", ACTOR, "object", 2500, 15360)
        self.pending = _persistent_map("C3EscortPendingByPilot", "int", None, "float", 2500, 15540)
        self.jobs = _persistent_map("C3EscortJobByPilot", "int", JOB, "object", 2500, 15720)
        self.state = (self.protected, self.escorts, self.threats, self.pending, self.jobs)
        self.replacement_tails = []

    @staticmethod
    def _entry(state, label, action, x, y, key=None, value=None):
        pin = state.pins[0]
        node = _map(label, action, x, y, key, value, value_class=pin.map_value_class,
                    value_category=pin.map_value_category)
        state.connect("Variable", node, "TargetMap")
        return node

    def _forget(self, prefix, key, x, y):
        action = "Clear" if key is None else "Remove"
        names = ("Protected", "Worker", "Threat", "Pending", "Job")
        return _chain([self._entry(state, prefix + name, action, x + 230 * i, y, key)
                       for i, (state, name) in enumerate(zip(self.state, names))])

    def _arm(self, tag, key, x, y):
        now = _real_time("C3Escort" + tag + "Clock", x, y + 200)
        deadline = _binary("C3Escort" + tag + "Deadline", MATH, "Add_FloatFloat",
                           (now, "ReturnValue"), PULSE_SECONDS, "float", x + 245, y + 200)
        pending = self._entry(self.pending, "C3EscortPending" + tag, "Add", x, y, key, (deadline, "ReturnValue"))
        return [now, deadline, pending]

    def attach_replacements(self, orders):
        """Update only the pilots in each actual native post, including successful individual holds."""
        named = {node.name: node for node in orders}
        nodes = []
        for index, (tag, route) in enumerate((
            ("Follow", "FollowOrder"), ("Attack", "AttackOrder"),
            ("Pointed", "GoToLocationOrderPointed"), ("Waypoint", "GoToLocationOrderWaypoint"),
            ("HoldPosition", "GoToLocationOrderHoldPosition"), ("EscortStart", "FollowOrderEscortStart"),
        )):
            post = named["C3Post" + route]
            info = named["C3" + route + "Info"]
            (source, output), = next(pin for pin in info.pins if pin.name == "OrderRecipients").links
            x, y = 20600, 4100 + index * 520
            loop = _foreach("C3EscortPosted" + tag, None, x, y, category="int")
            named[source].connect(output.name, loop, "Array")
            # Preserve the movement trace and any defense follow-up after the per-pilot loop.
            then = next(pin for pin in post.pins if pin.name == "then")
            for name, successor in then.links[:]:
                successor.links.remove((post.name, then))
                then.links.remove((name, successor))
                loop.connect("Completed", named[name], successor.name)
            post.connect("then", loop, "Exec")
            key = (loop, "Array Element")
            if tag == "EscortStart":
                actions = self._arm("Start", key, x + 260, y)
                _link(loop, actions[-1], "LoopBody")
            else:
                actions = self._forget("C3EscortReplace" + tag, key, x + 260, y)
                _link(loop, actions[0], "LoopBody")
            self.replacement_tails.append((tag, key, actions[-1]))
            nodes.extend([loop, *actions])
        return nodes

    def assign(self, route, controller, pawn, recipients, filtered, info, release_bindings):
        x, y = 14800, 5100
        context = _get_json("C3EscortOrderContext", "JsonObject", "orderContext", (info, "ReturnValue"), x, y + 490)
        ref = _get_json("C3EscortOrderTarget", "JsonObject", "targetActor", (context, "ReturnValue"), x + 280, y + 490)
        path = _get_json("C3EscortOrderPath", "String", "id", (ref, "ReturnValue"), x + 560, y + 490)
        all_actors = _actors("C3EscortLocateActor", x + 360, y)
        loop = _foreach("C3EscortFindProtectedPawn", ACTOR, x + 690, y)
        _link(route, all_actors)
        all_actors.connect("then", loop, "Exec")
        all_actors.connect("OutActors", loop, "Array")
        actor = (loop, "Array Element")
        name = _call("C3EscortActorPath", SYSTEM, "GetPathName", x + 950, y + 410,
                     [_object("Object", OBJECT), Pin("ReturnValue", "string", output=True)], pure=True)
        actor[0].connect(actor[1], name, "Object")
        match = _binary("C3EscortPathMatches", "/Script/Engine.KismetStringLibrary", "EqualEqual_StrStr",
                        (name, "ReturnValue"), (path, "ReturnValue"), "string", x + 1220, y + 410)
        fit = _guards("C3EscortSelectedIdentity", [match], x + 970, y)[0]
        _link(loop, fit, "LoopBody")
        first, last, live = friendly_ref("C3EscortProtected", actor, (pawn, "ReturnValue"), x + 1660, y + 240)
        _link(fit, first)
        protected = _cast_actor("C3EscortProtectedPawn", PAWN, x + 2600, y)
        actor[0].connect(actor[1], protected, "Object")
        _link(last, protected)
        pilots = _foreach("C3EscortAssignPilots", None, x + 2700, y, category="int")
        recipients.connect(recipients.pins[0].name, pilots, "Array")
        protected.connect("then", pilots, "Exec")
        key = (pilots, "Array Element")
        actual = self._entry(release_bindings, "C3EscortReleasePilot", "Find", x + 2810, y + 240, key)
        same = _obj_eq("C3EscortSelf", (actual, "Value"), actor, x + 3070, y + 410)
        distinct = _not("C3EscortDistinct", x + 3280, y + 410)
        same.connect("ReturnValue", distinct, "A")
        authorize = _guards("C3EscortBindDistinctPilot", [actual, distinct], x + 2950, y)
        _link(pilots, authorize[0], "LoopBody")
        pilot = _cast_actor("C3EscortPilotPawn", PAWN, x + 3470, y)
        actual.connect("Value", pilot, "Object")
        _link(authorize[-1], pilot)
        ai, ready, job, read = _worker_job("C3EscortBefore", (pilot, "AsPawn"), x + 3720, y)
        _link(pilot, ai)
        # GetJob may still be the previous follow when the asynchronous post returns.
        # Snapshot its object before posting so a stale follow can never authorize a rebind.
        remember = self._entry(self.protected, "C3EscortRememberProtected", "Add", x + 4250, y, key, actor)
        bind = self._entry(self.escorts, "C3EscortRememberWorker", "Add", x + 4500, y, key, (actual, "Value"))
        reset = self._entry(self.threats, "C3EscortResetThreat", "Remove", x + 4750, y, key)
        previous = self._entry(self.jobs, "C3EscortPreviousJob", "Add", x + 5000, y, key, job)
        add = _int_array("C3EscortAddAssignedPilot", "AddUnique", filtered, x + 5250, y, key)
        _chain([ready, remember, bind, reset, previous, add])
        count = _int_array("C3EscortBoundCount", "Length", filtered, x + 3940, y + 500)
        some = _binary("C3EscortHasAssignment", MATH, "Greater_IntInt", (count, "ReturnValue"), "0", "int", x + 4150, y + 500)
        post = _guards("C3EscortHasWorker", [some], x + 4210, y + 720)[0]
        _link(loop, post, "Completed")
        follow = _context("C3EscortInitialContext", (pawn, "ReturnValue"), x + 3920, y + 920)
        return [context, ref, path, all_actors, loop, name, match, fit, *live, protected,
                pilots, actual, same, distinct, *authorize, pilot, *read, remember, bind, reset, previous,
                add, count, some, post, follow,
                *_stock_post("FollowOrder", (post, "then"), controller, follow, filtered,
                             x + 4510, y + 720, suffix="EscortStart")]

    def pulse(self):
        x, y = 4000, 15300
        size = self._entry(self.protected, "C3EscortActiveCount", "Length", x, y + 180)
        exists = _binary("C3HasEscortWork", MATH, "Greater_IntInt", (size, "ReturnValue"), "0", "int", x + 240, y + 180)
        entry = _guards("C3EscortPulseGate", [exists], x, y)[0]
        # Observe native assignment on the first tick it is visible. Keep expensive world
        # searches at the normal pulse rate while the job board is handing over a worker.
        waiting = self._entry(self.pending, "C3EscortWaitingCount", "Length", x, y + 370)
        idle = _binary("C3EscortNoPendingJobs", MATH, "EqualEqual_IntInt", (waiting, "ReturnValue"),
                       "0", "int", x + 260, y + 370)
        slow = _guards("C3EscortUseNormalDelay", [idle], x + 245, y)[0]
        delay = _call("C3EscortPulseDelay", SYSTEM, "Delay", x + 490, y,
                      [_world(), Pin("Duration", "float", default=PULSE_SECONDS, auto_default="0.2"),
                       struct_pin("LatentInfo", "/Script/Engine.LatentActionInfo")])
        _chain([entry, slow, delay])
        controller = _call("C3EscortPlayerController", MW + "MWBlueprintUtils", "GetLocalController", x + 705, y + 230,
                           [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
        pawn = _call("C3EscortPlayerPawn", GAMEPLAY, "GetPlayerPawn", x + 705, y + 420,
                     [_world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", PAWN, output=True)],
                     pure=True)
        squad = _property("C3EscortSquad", PLAYER, "Squad", _object("Squad", SQUAD, output=True), x + 980, y + 230)
        display = _call("C3EscortDisplay", SQUAD, "GetSquadDisplayInfo", x + 1210, y + 230,
                        [_object("ReturnValue", DISPLAY, output=True)], pure=True, instance=True)
        rows = _call("C3EscortRows", DISPLAY, "GetAllMemberDisplayInfo", x + 1480, y + 230,
                     [_object("ReturnValue", MEMBER, output=True, container="Array")], pure=True, instance=True)
        controller.connect("ReturnValue", squad, "self")
        squad.connect("Squad", display, "self")
        display.connect("ReturnValue", rows, "self")
        issuer = (pawn, "ReturnValue")
        refs = (("Controller", (controller, "ReturnValue")), ("Issuer", issuer), ("Squad", (squad, "Squad")),
                ("Display", (display, "ReturnValue")))
        valid = [_valid_ref("C3EscortValid" + label, ref, x + 950 + i * 250, y + 420)
                 for i, (label, ref) in enumerate(refs)]
        dead, alive = _alive("C3EscortIssuer", issuer, x + 1500, y + 600)
        ready = _guards("C3EscortCanReadSquad", [*valid, alive], x + 730, y)
        _link(delay, ready[0])
        _link(slow, ready[0], "else")
        reset = self._forget("C3EscortLostSquad", None, x + 1050, y - 280)
        for check in ready:
            _link(check, reset[0], "else")

        # Index the roster once. Iterate a separate copy of the *saved* keys so a worker
        # that vanished entirely still gets pruned, and removals cannot skip the next one.
        live = _persistent_map("C3EscortLiveByPilot", "int", PAWN, "object", x + 1870, y + 480)
        roster, finished = self._live_workers(ready[-1], rows, live, idle, issuer, x + 1900, y)
        keys = _call("C3EscortAssignedSlots", MAP_LIBRARY, "Map_Keys", x + 2270, y - 340,
                     [Pin("TargetMap", "int", container="Map", reference=True, const=True, map_value_class=ACTOR),
                      Pin("Keys", "int", output=True, container="Array")])
        self.protected.connect("Variable", keys, "TargetMap")
        _link(finished, keys, "Completed")
        loop = _foreach("C3EscortAssignedPilots", None, x + 2550, y - 340, category="int")
        keys.connect("then", loop, "Exec")
        keys.connect("Keys", loop, "Array")
        done = self._entry(live, "C3EscortReleaseLiveRows", "Clear", x + 2830, y - 150)
        _link(loop, done, "Completed")
        service = self._service(loop, controller, pawn, live, x + 2870, y - 340)
        return (entry, "execute"), [*self.state, size, exists, entry, waiting, idle, slow, delay,
                                     controller, pawn, squad, display, rows, *valid, dead, alive, *ready,
                                     *reset, live, *roster, keys, loop, done, *service]

    def _live_workers(self, entry, rows, live, idle, issuer, x, y):
        reset = self._entry(live, "C3EscortResetLiveRows", "Clear", x, y)
        _link(entry, reset)
        # Snapshot the cadence before the loop. One pilot posting an attack must
        # not prevent the remaining pilots from sharing this pulse's candidate list.
        scan = _guards("C3EscortScanPulse", [idle], x, y + 200)[0]
        _link(reset, scan)
        enable = self._entry(live, "C3EscortEnableScan", "Add", x + 240, y + 220, SCAN_DUE, issuer)
        _link(scan, enable)
        loop = _foreach("C3EscortLiveWorkers", MEMBER, x + 245, y)
        enable.connect("then", loop, "Exec")
        scan.connect("else", loop, "Exec")
        rows.connect("ReturnValue", loop, "Array")
        row = (loop, "Array Element")
        row_ok = _valid_ref("C3EscortValidRow", row, x + 480, y + 220)
        slot = _property("C3EscortLiveSlot", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True),
                         x + 480, y + 390)
        mech = _property("C3EscortLivePawn", MEMBER, "PlayerPawn", _object("PlayerPawn", PAWN, output=True),
                         x + 480, y + 560)
        dead = _property("C3EscortLiveDead", MEMBER, "SquadMemberDead", Pin("SquadMemberDead", "bool", output=True),
                         x + 480, y + 730)
        for node in (slot, mech, dead):
            loop.connect("Array Element", node, "self")
        key = (slot, "SquadMemberId")
        assigned = self._entry(self.protected, "C3EscortAssignedRow", "Find", x + 730, y + 220, key)
        duplicate = self._entry(live, "C3EscortDuplicateRow", "Find", x + 975, y + 220, key)
        available = _not("C3EscortRowAlive", x + 975, y + 560)
        dead.connect("SquadMemberDead", available, "A")
        checks = _guards("C3EscortReadLiveRow", [row_ok, assigned, available], x + 495, y)
        _link(loop, checks[0], "LoopBody")
        seen = _guards("C3EscortSeenRow", [duplicate], x + 1210, y)[0]
        _link(checks[-1], seen)
        # Keep a null entry for a duplicate or dead row, even if another matching row follows.
        invalid = self._entry(live, "C3EscortInvalidRow", "Add", x + 1480, y + 240, key)
        _link(checks[-1], invalid, "else")
        _link(seen, invalid)
        bind = self._entry(live, "C3EscortIndexWorker", "Add", x + 1480, y, key, (mech, "PlayerPawn"))
        _link(seen, bind, "else")
        return [reset, scan, enable, loop, row_ok, slot, mech, dead, assigned, duplicate, available,
                *checks, seen, invalid, bind], loop

    def _service(self, loop, controller, pawn, live, x, y):
        key = (loop, "Array Element")
        clear_nodes = self._forget("C3EscortForget", key, x + 2820, y - 480)
        clear = clear_nodes[0]
        actual = self._entry(live, "C3EscortCurrentPilot", "Find", x, y + 190, key)
        escort = self._entry(self.escorts, "C3EscortExpectedWorker", "Find", x + 240, y + 220, key)
        protected = self._entry(self.protected, "C3EscortRememberedFriendly", "Find", x + 240, y + 415, key)
        threat = self._entry(self.threats, "C3EscortActiveThreat", "Find", x + 240, y + 610, key)
        worker, protected_ref, threat_ref = (actual, "Value"), (protected, "Value"), (threat, "Value")
        same = _obj_eq("C3EscortLiveWorkerMatches", worker, (escort, "Value"), x + 520, y + 260)
        available = _valid_ref("C3EscortWorkerIsLive", worker, x + 520, y + 420)
        dead, alive = _alive("C3EscortWorkerState", worker, x + 510, y + 570)
        entry = _guards("C3EscortCurrentAssignment", [actual, escort, same, available, alive], x, y)
        _link(loop, entry[0], "LoopBody")
        first, last, friendly = friendly_ref("C3EscortKeepFriendly", protected_ref, (pawn, "ReturnValue"),
                                             x + 1250, y + 200)
        _link(entry[-1], first)
        protected_pawn = _cast_actor("C3EscortKeepFriendlyPawn", PAWN, x + 2210, y)
        protected.connect("Value", protected_pawn, "Object")
        _link(last, protected_pawn)
        ai, has_worker, job, read = _worker_job("C3EscortCurrent", worker, x + 2460, y)
        _link(protected_pawn, ai)
        board = _blackboard("C3EscortReadWorkerBoard", worker, x + 2920, y + 450)
        valid_board = _valid_ref("C3EscortBoardValid", (board, "ReturnValue"), x + 3170, y + 450)
        saved = self._entry(self.jobs, "C3EscortSavedJob", "Find", x + 2920, y + 635, key)
        ready = _guards("C3EscortCanReadWorker", [valid_board, saved], x + 3010, y)
        _link(has_worker, ready[0])
        for verdict in (*entry, *[n for n in friendly if n.kind == "K2Node_IfThenElse"], has_worker, *ready):
            _link(verdict, clear, "else")
        for cast in (protected_pawn, ai):
            _link(cast, clear, "CastFailed")

        pending = self._entry(self.pending, "C3EscortAwaitingJob", "Find", x + 3470, y + 250, key)
        waiting = _guards("C3EscortAwaitAssignment", [pending], x + 3480, y)[0]
        _link(ready[-1], waiting)
        valid_job = _valid_ref("C3EscortJobValid", job, x + 3700, y + 230)
        same_job = _obj_eq("C3EscortJobMatches", job, (saved, "Value"), x + 3950, y + 240)
        # A subsequent keyboard order can leave the old blackboard values behind. Never
        # interpret them without first proving the exact worker job is still ours.
        owner = _guards("C3EscortOwnJob", [valid_job, same_job], x + 3740, y)
        _link(waiting, owner[0], "else")
        for check in owner:
            _link(check, clear, "else")
        fighting = _guards("C3EscortFighting", [threat], x + 4240, y)[0]
        _link(owner[-1], fighting)
        travel, travel_key = _key_value("C3EscortWorkerTravel", board, "TravelActor", x + 4110, y + 540)
        still = _obj_eq("C3EscortStillFollowing", (travel, "ReturnValue"), protected_ref, x + 4390, y + 360)
        due = self._entry(live, "C3EscortScanDue", "Find", x + 4630, y + 320, SCAN_DUE)
        own_follow = _guards("C3EscortOwnFollow", [still, due], x + 4480, y + 80)
        _link(fighting, own_follow[0], "else")
        _link(own_follow[0], clear, "else")
        recipient = Node("C3EscortPulseRecipient", "K2Node_MakeArray", x + 3810, y + 650,
                         [Pin("Array", "int", container="Array", output=True), Pin("[0]", "int")], ("NumInputs=1",))
        loop.connect("Array Element", recipient, "[0]")

        assigned, attack_key = _key_value("C3EscortWorkerAttack", board, "TargetActor", x + 4240, y - 560)
        attacking, attacking_key = _key_value("C3EscortWorkerAttackFlag", board, "Attack", x + 4500, y - 380, boolean=True)
        matched = _obj_eq("C3EscortOwnAttack", (assigned, "ReturnValue"), threat_ref, x + 4500, y - 560)
        same_attack = _guards("C3EscortAttackStillAssigned", [attacking, matched], x + 4480, y - 780)
        _link(fighting, same_attack[0])
        for check in same_attack:
            _link(check, clear, "else")

        active = _valid_ref("C3EscortThreatStillExists", threat_ref, x + 4980, y - 570)
        threat_dead, threat_alive = _alive("C3EscortThreatStatus", threat_ref, x + 5200, y - 570)
        near, range_nodes = _distance("C3EscortActiveThreat", threat_ref, protected_ref, x + 5400, y - 390)
        assess = _guards("C3EscortContinueThreat", [active, threat_alive, near], x + 4980, y - 780)
        _link(same_attack[-1], assess[0])
        escort_enemy = hostile("C3EscortStillHostile", threat_ref, protected_ref, x + 5710, y - 780)
        faction_check = _guards("C3EscortThreatFaction", [escort_enemy], x + 5980, y - 780)[0]
        player_enemy = hostile("C3EscortStillEnemyToPlayer", threat_ref, (pawn, "ReturnValue"), x + 6240, y - 780)
        player_check = _guards("C3EscortThreatPlayerFaction", [player_enemy], x + 6500, y - 780)[0]
        _chain([assess[-1], escort_enemy, faction_check, player_enemy, player_check])
        release = self._entry(self.threats, "C3EscortDropFinishedThreat", "Remove", x + 6100, y - 320, key)
        for test in (*assess, faction_check, player_check):
            _link(test, release, "else")
        follow = _context("C3EscortResumeContext", (pawn, "ReturnValue"), x + 6330, y - 120)
        resume = _stock_post("FollowOrder", (release, "then"), controller, follow, recipient,
                             x + 6410, y - 320, suffix="EscortResume")
        arm = self._arm("Resume", key, x + 7310, y - 320)
        _link(resume[-1], arm[-1])

        handoff = self._observe(waiting, key, pending, job, valid_job, same_job, threat, attacking, matched,
                                board, travel, worker, protected_pawn, pawn, clear, x + 3550, y + 970)
        scan = self._scan(own_follow[-1], controller, pawn, worker, protected_ref, recipient, key, live,
                          x + 5100, y + 200)
        return [*clear_nodes, actual, escort, protected, threat, same, available, dead, alive, *entry, *friendly,
                protected_pawn, *read, board, valid_board, saved, *ready, pending, waiting, valid_job, same_job, *owner,
                fighting, travel, travel_key, still, due, *own_follow, recipient, assigned, attack_key, attacking, attacking_key,
                matched, *same_attack, active, threat_dead, threat_alive, *range_nodes, *assess, escort_enemy,
                faction_check, player_enemy, player_check, release, follow, *resume, *arm, *handoff, *scan]

    def _observe(self, waiting, key, pending, job, valid_job, same_job, threat, attacking, matched,
                 board, travel, worker, protected, pawn, clear, x, y):
        # Stock jobs start asynchronously. Only claim the first new job of the right
        # class with the expected blackboard state. A different job terminates the wait.
        now = _real_time("C3EscortWaitClock", x, y + 200)
        before = _binary("C3EscortBeforeDeadline", MATH, "Less_FloatFloat", (now, "ReturnValue"),
                         (pending, "Value"), "float", x + 235, y + 200)
        fresh = _not("C3EscortFreshJob", x + 465, y + 200)
        same_job.connect("ReturnValue", fresh, "A")
        checks = _guards("C3EscortObserveJob", [before, valid_job, fresh], x, y)
        _link(waiting, checks[0])
        _link(checks[0], clear, "else")
        kind = _call("C3EscortJobClass", GAMEPLAY, "GetObjectClass", x + 730, y + 200,
                     [_object("Object", OBJECT), Pin("ReturnValue", "class", output=True, value_class=OBJECT)], pure=True)
        job[0].connect(job[1], kind, "Object")
        classes = []
        for index, (tag, path) in enumerate((("Attack", ATTACK_JOB), ("Follow", FOLLOW_JOB))):
            check = _call("C3EscortIs" + tag + "Job", MATH, "ClassIsChildOf", x + 950, y + 220 + index * 190,
                          [Pin("TestClass", "class", value_class=OBJECT),
                           Pin("ParentClass", "class", value_class=OBJECT, default_object=path), _bool()], pure=True)
            kind.connect("ReturnValue", check, "TestClass")
            classes.append(check)
        fight = _guards("C3EscortExpectAttack", [threat], x + 720, y)[0]
        _link(checks[-1], fight)
        attack = _guards("C3EscortAcceptAttack", [classes[0], attacking, matched], x + 970, y)
        follow = _guards("C3EscortAcceptFollow", [classes[1]], x + 970, y + 650)[0]
        _link(fight, attack[0])
        _link(fight, follow, "else")
        for check in attack:
            _link(check, clear, "else")
        _link(follow, clear, "else")
        initialized = _obj_eq("C3EscortStockFollowInitialized", (travel, "ReturnValue"), (pawn, "ReturnValue"),
                              x + 1200, y + 840)
        accepted = _guards("C3EscortFollowCanRebind", [initialized], x + 1210, y + 650)[0]
        _link(follow, accepted)
        _link(accepted, clear, "else")
        claim = self._entry(self.jobs, "C3EscortClaimJob", "Add", x + 1710, y, key, job)
        finish = self._entry(self.pending, "C3EscortFinishBinding", "Remove", x + 1950, y, key)
        rebind = _guards("C3EscortClaimedAttack", [threat], x + 2200, y)[0]
        _link(attack[-1], claim)
        _chain([accepted, claim, finish, rebind])
        # The pure GetJob and Map_Find are evaluated again after storing the new job.
        confirm = _guards("C3EscortVerifyFollowJob", [valid_job, same_job], x + 2250, y + 650)
        _link(rebind, confirm[0], "else")
        for check in confirm:
            _link(check, clear, "else")
        bind = self._rebind(confirm[-1], board, worker, protected, clear, x + 2750, y + 650)
        return [now, before, fresh, *checks, kind, *classes, fight, *attack, follow, initialized,
                accepted, claim, finish, rebind, *confirm, *bind]

    @staticmethod
    def _rebind(entry, board, worker, protected, clear, x, y):
        # The stock follow initializes group movement to the commander. Change it
        # only in the same execution chain that observed our fresh follow job.
        comp = _call("C3EscortGroupComponent", ACTOR, "GetComponentByClass", x, y + 180,
                     [Pin("ComponentClass", "class", value_class="/Script/Engine.ActorComponent", default_object=GROUP_MOVEMENT),
                      _object("ReturnValue", "/Script/Engine.ActorComponent", output=True)], pure=True, instance=True)
        worker[0].connect(worker[1], comp, "self")
        cast = _cast_actor("C3EscortGroupMovement", GROUP_MOVEMENT, x, y)
        comp.connect("ReturnValue", cast, "Object")
        _link(entry, cast)
        _link(cast, clear, "CastFailed")
        group_follow = _call("C3EscortSetGroupLeader", GROUP_MOVEMENT, "FollowUnit", x + 250, y,
                             [_object("InLeader", PAWN)], instance=True)
        cast.connect("AsMWGroupMovementComponent", group_follow, "self")
        protected.connect("AsPawn", group_follow, "InLeader")
        _link(cast, group_follow)
        store = _call("C3EscortSetTravelActor", BLACKBOARD, "SetValueAsObject", x + 540, y,
                      [Pin("KeyName", "name", reference=True, const=True), _object("ObjectValue", OBJECT)], instance=True)
        store_key = _literal_name("C3EscortTravelStoreKey", "TravelActor", x + 345, y + 190)
        store_key.connect("ReturnValue", store, "KeyName")
        board.connect("ReturnValue", store, "self")
        protected.connect("AsPawn", store, "ObjectValue")
        _link(group_follow, store)
        return [comp, cast, group_follow, store, store_key]

    def _scan(self, entry, controller, pawn, worker, protected, recipient, key, live, x, y):
        reset = self._entry(live, "C3EscortResetFocus", "Remove", x, y, HAS_FOCUSED_THREAT)
        _link(entry, reset)
        cached = self._entry(live, "C3EscortHasCandidateList", "Find", x + 220, y + 180, CANDIDATES_READY)
        loaded = _guards("C3EscortReuseCandidates", [cached], x + 235, y)[0]
        _link(reset, loaded)
        actors = _actors("C3EscortThreatCandidates", x + 475, y + 180)
        _link(loaded, actors, "else")
        mark = self._entry(live, "C3EscortCandidatesReady", "Add", x + 745, y + 180, CANDIDATES_READY,
                           (pawn, "ReturnValue"))
        _link(actors, mark)
        loop = _foreach("C3EscortScanThreats", ACTOR, x + 985, y)
        loaded.connect("then", loop, "Exec")
        mark.connect("then", loop, "Exec")
        actors.connect("OutActors", loop, "Array")
        actor = (loop, "Array Element")
        valid = _valid_ref("C3EscortCandidateValid", actor, x + 1220, y + 190)
        near, distance = _distance("C3EscortThreat", actor, protected, x + 1410, y + 190)
        dead, alive = _alive("C3EscortCandidate", actor, x + 1760, y + 370)
        scope = _guards("C3EscortThreatInReach", [valid, near, alive], x + 1220, y)
        _link(loop, scope[0], "LoopBody")
        enemy = hostile("C3EscortThreatToFriendlyHostile", actor, protected, x + 1930, y)
        to_friend = _guards("C3EscortThreatToFriendly", [enemy], x + 2170, y)[0]
        hostile_player = hostile("C3EscortThreatToPlayerHostile", actor, (pawn, "ReturnValue"), x + 2410, y)
        escort_pc = _call("C3EscortAIController", PAWN, "GetController", x + 2420, y + 355,
                          [_object("ReturnValue", CONTROLLER, output=True)], pure=True, instance=True)
        worker[0].connect(worker[1], escort_pc, "self")
        position = _location("C3EscortWatchPosition", worker, x + 2650, y + 530)
        los = line_of_sight("C3EscortStillVisible", escort_pc, position, actor, x + 2870, y + 440)
        eligible = _guards("C3EscortCandidateHostile", [hostile_player], x + 2660, y)[0]
        _chain([scope[-1], enemy, to_friend, hostile_player, eligible])

        # Prefer a confirmed focus on the protected pawn. A hostile without a
        # readable blackboard is still eligible for the ordinary proximity rule.
        board = _blackboard("C3EscortThreatBoard", actor, x + 3050, y + 215)
        readable = _valid_ref("C3EscortThreatBoardValid", (board, "ReturnValue"), x + 3290, y + 215)
        target, target_key = _key_value("C3EscortEnemyTarget", board, "TargetActor", x + 3290, y + 390)
        aimed = _obj_eq("C3EscortFocusedOnFriendly", (target, "ReturnValue"), protected, x + 3530, y + 390)
        focus = _guards("C3EscortCheckFocus", [readable, aimed], x + 3150, y)
        _link(eligible, focus[0])
        preferred = self._entry(live, "C3EscortAlreadyFocused", "Find", x + 3670, y + 190, HAS_FOCUSED_THREAT)
        high = _guards("C3EscortRankFocused", [preferred], x + 3660, y)[0]
        normal = _guards("C3EscortRankOther", [preferred], x + 3660, y + 550)[0]
        _link(focus[-1], high)
        for guard in focus:
            _link(guard, normal, "else")
        # Trace only a candidate that would displace the current best. An occluded
        # attacker must not suppress visible candidates from the lower tier.
        seen = _guards("C3EscortFocusedVisible", [los], x + 3930, y + 250)[0]
        promote = self._entry(live, "C3EscortPreferFocused", "Add", x + 4160, y + 250, HAS_FOCUSED_THREAT, worker)
        _link(high, seen, "else")
        _link(seen, promote)
        best = self._entry(self.threats, "C3EscortBestThreat", "Find", x + 3950, y + 740, key)
        previous = _guards("C3EscortCompareThreats", [best], x + 3920, y + 550)[0]
        _link(normal, previous, "else")
        save = self._entry(self.threats, "C3EscortRememberThreat", "Add", x + 5120, y + 280, key, actor)
        visible = _guards("C3EscortCandidateVisible", [los], x + 4920, y + 520)[0]
        _link(previous, visible, "else")
        _link(visible, save)
        _link(promote, save)

        prior = (best, "Value")
        better, ranking = _rank_threat(actor, prior, distance[0], protected, worker, visible, x + 4380, y - 160)
        _link(high, better)
        _link(previous, better)

        # Post once, after the scan completes.
        found = _guards("C3EscortFoundThreat", [best], x + 1450, y + 930)[0]
        _link(loop, found, "Completed")
        context = _context("C3EscortAttackContext", (pawn, "ReturnValue"), x + 1720, y + 1170, prior)
        attack = _stock_post("AttackOrder", (found, "then"), controller, context, recipient, x + 1850, y + 930,
                             suffix="EscortThreat")
        arm = self._arm("Threat", key, x + 2740, y + 930)
        _link(attack[-1], arm[-1])
        return [reset, cached, loaded, actors, mark, loop, valid, *distance, dead, alive, *scope,
                enemy, to_friend, hostile_player, escort_pc, position, los, eligible, board, readable, target,
                target_key, aimed, *focus, preferred, high, normal, seen, promote, best, previous, visible, save,
                *ranking,
                found, context, *attack, *arm]
