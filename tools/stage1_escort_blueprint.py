"""Compile the offline escort assignment and its native follow/attack loop into C3."""

from stage1_attack_blueprint import ACTOR, CONTEXT, hostile, line_of_sight, living_enemy, struct_pin, vector
from stage1_blueprint import GAMEPLAY, MATH, OBJECT, PAWN, SYSTEM, Node, Pin, _bool, _branch, _call, _world
from stage1_dispatch_blueprint import CONTROLLER, _alive, _binary, _get_json, _guards, _int_array, _link, _map, _obj_eq, _persistent_map, _stock_post
from stage1_release_blueprint import _cast_actor, _not, _valid
from stage1_roster_blueprint import DISPLAY, MEMBER, MW, PLAYER, SQUAD, _foreach, _object, _property


BLACKBOARD = "/Script/AIModule.BlackboardComponent"
GROUP_MOVEMENT = MW + "MWGroupMovementComponent"
THREAT_RANGE_CM = "50000.0"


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


def _distance(label, lhs, rhs, x, y):
    measure = _call(label + "Distance", ACTOR, "GetDistanceTo", x, y,
                    [_object("OtherActor", ACTOR), Pin("ReturnValue", "float", output=True)],
                    pure=True, instance=True)
    lhs[0].connect(lhs[1], measure, "self")
    rhs[0].connect(rhs[1], measure, "OtherActor")
    near = _binary(label + "InRange", MATH, "LessEqual_FloatFloat", (measure, "ReturnValue"),
                   THREAT_RANGE_CM, "float", x + 270, y)
    return near, [measure, near]


class EscortRuntime:
    def __init__(self):
        self.protected = _persistent_map("C3EscortProtectedByPilot", "int", ACTOR, "object", 2500, 15000)
        self.escorts = _persistent_map("C3EscortPawnByPilot", "int", ACTOR, "object", 2500, 15180)
        self.threats = _persistent_map("C3EscortThreatByPilot", "int", ACTOR, "object", 2500, 15360)
        self.pending = _persistent_map("C3EscortPendingByPilot", "int", ACTOR, "object", 2500, 15540)

    @staticmethod
    def _entry(state, label, action, x, y, key, value=None):
        node = _map(label, action, x, y, key, value)
        state.connect("Variable", node, "TargetMap")
        return node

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
        remember = self._entry(self.protected, "C3EscortRememberProtected", "Add", x + 2870, y, key, actor)
        bind = self._entry(self.escorts, "C3EscortRememberWorker", "Add", x + 3150, y, key, (actual, "Value"))
        reset = self._entry(self.threats, "C3EscortResetThreat", "Remove", x + 3410, y, key)
        pending = self._entry(self.pending, "C3EscortPendingStart", "Add", x + 3680, y, key, actor)
        _link(authorize[-1], remember)
        _link(remember, bind)
        _link(bind, reset)
        _link(reset, pending)
        add = _int_array("C3EscortAddAssignedPilot", "AddUnique", filtered, x + 3880, y, key)
        _link(pending, add)
        count = _int_array("C3EscortBoundCount", "Length", filtered, x + 3940, y + 500)
        some = _binary("C3EscortHasAssignment", MATH, "Greater_IntInt", (count, "ReturnValue"), "0", "int", x + 4150, y + 500)
        post = _guards("C3EscortHasWorker", [some], x + 4210, y)[0]
        _link(loop, post, "Completed")
        follow = _context("C3EscortInitialContext", (pawn, "ReturnValue"), x + 3920, y + 250)
        return [context, ref, path, all_actors, loop, name, match, fit, *live, protected,
                pilots, actual, same, distinct, *authorize, remember, bind, reset, pending,
                add, count, some, post, follow,
                *_stock_post("FollowOrder", (post, "then"), controller, follow, filtered,
                             x + 4510, y, suffix="EscortStart")]

    def pulse(self):
        x, y = 4000, 15300
        size = _call("C3EscortActiveCount", "/Script/Engine.BlueprintMapLibrary", "Map_Length", x, y + 180,
                     [Pin("TargetMap", "int", container="Map", reference=True, const=True, map_value_class=ACTOR),
                      Pin("ReturnValue", "int", output=True)], pure=True)
        self.protected.connect("Variable", size, "TargetMap")
        exists = _binary("C3HasEscortWork", MATH, "Greater_IntInt", (size, "ReturnValue"), "0", "int", x + 250, y + 180)
        entry = _guards("C3EscortPulseGate", [exists], x, y)[0]
        delay = _call("C3EscortPulseDelay", SYSTEM, "Delay", x + 235, y,
                      [_world(), Pin("Duration", "float", default="0.45", auto_default="0.2"),
                       struct_pin("LatentInfo", "/Script/Engine.LatentActionInfo")])
        _link(entry, delay)
        controller = _call("C3EscortPlayerController", MW + "MWBlueprintUtils", "GetLocalController", x + 490, y + 230,
                           [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
        pawn = _call("C3EscortPlayerPawn", GAMEPLAY, "GetPlayerPawn", x + 490, y + 420,
                     [_world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", PAWN, output=True)],
                     pure=True)
        squad = _property("C3EscortSquad", PLAYER, "Squad", _object("Squad", SQUAD, output=True), x + 730, y + 230)
        display = _call("C3EscortDisplay", SQUAD, "GetSquadDisplayInfo", x + 960, y + 230,
                        [_object("ReturnValue", DISPLAY, output=True)], pure=True, instance=True)
        rows = _call("C3EscortRows", DISPLAY, "GetAllMemberDisplayInfo", x + 1240, y + 230,
                     [_object("ReturnValue", MEMBER, output=True, container="Array")], pure=True, instance=True)
        controller.connect("ReturnValue", squad, "self")
        squad.connect("Squad", display, "self")
        display.connect("ReturnValue", rows, "self")
        valid = [_valid_ref("C3EscortValid" + label, ref, x + 750 + i * 250, y + 420)
                 for i, (label, ref) in enumerate((("Issuer", (pawn, "ReturnValue")), ("Squad", (squad, "Squad")),
                                                   ("Display", (display, "ReturnValue"))))]
        ready = _guards("C3EscortCanReadSquad", valid, x + 540, y)
        _link(delay, ready[0])
        loop = _foreach("C3EscortLiveWorkers", MEMBER, x + 1300, y)
        ready[-1].connect("then", loop, "Exec")
        rows.connect("ReturnValue", loop, "Array")
        body, more = self._service(loop, controller, pawn, x + 1650, y)
        _link(loop, body, "LoopBody")
        return (entry, "execute"), [self.protected, self.escorts, self.threats, self.pending, size, exists, entry, delay,
                                     controller, pawn, squad, display, rows, *valid, *ready, loop, *more]

    def _service(self, loop, controller, pawn, x, y):
        row = (loop, "Array Element")
        row_ok = _valid_ref("C3EscortValidRow", row, x, y + 160)
        slot = _property("C3EscortLiveSlot", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True), x, y + 330)
        mech = _property("C3EscortLivePawn", MEMBER, "PlayerPawn", _object("PlayerPawn", PAWN, output=True), x, y + 500)
        for node in (slot, mech):
            row[0].connect(row[1], node, "self")
        key, worker = (slot, "SquadMemberId"), (mech, "PlayerPawn")
        escort = self._entry(self.escorts, "C3EscortExpectedWorker", "Find", x + 240, y + 220, key)
        protected = self._entry(self.protected, "C3EscortRememberedFriendly", "Find", x + 240, y + 415, key)
        threat = self._entry(self.threats, "C3EscortActiveThreat", "Find", x + 240, y + 610, key)
        protected_ref, threat_ref = (protected, "Value"), (threat, "Value")
        same = _obj_eq("C3EscortLiveWorkerMatches", worker, (escort, "Value"), x + 520, y + 260)
        live = _valid_ref("C3EscortWorkerIsLive", worker, x + 520, y + 420)
        dead, alive = _alive("C3EscortWorkerState", worker, x + 510, y + 570)
        entry = _guards("C3EscortCurrentAssignment", [row_ok, protected, same, live, alive], x, y)
        first, last, friendly = friendly_ref("C3EscortKeepFriendly", protected_ref, (pawn, "ReturnValue"), x + 1360, y + 200)
        _link(entry[-1], first)
        protected_pawn = _cast_actor("C3EscortKeepFriendlyPawn", PAWN, x + 2310, y)
        protected_ref[0].connect(protected_ref[1], protected_pawn, "Object")
        _link(last, protected_pawn)
        board = _blackboard("C3EscortReadWorkerBoard", worker, x + 2310, y + 240)
        valid_board = _valid_ref("C3EscortBoardValid", (board, "ReturnValue"), x + 2560, y + 240)
        valid_worker = _guards("C3EscortCanReadWorker", [valid_board], x + 2550, y)[0]
        _link(protected_pawn, valid_worker)
        clear = self._entry(self.protected, "C3EscortForgetProtected", "Remove", x + 2550, y + 900, key)
        clear_worker = self._entry(self.escorts, "C3EscortForgetWorker", "Remove", x + 2790, y + 900, key)
        clear_threat = self._entry(self.threats, "C3EscortForgetThreat", "Remove", x + 3030, y + 900, key)
        clear_pending = self._entry(self.pending, "C3EscortForgetPending", "Remove", x + 3270, y + 900, key)
        for verdict in (entry[2], entry[3], entry[4], *[n for n in friendly if n.kind == "K2Node_IfThenElse"]):
            _link(verdict, clear, "else")
        _link(clear, clear_worker)
        _link(clear_worker, clear_threat)
        _link(clear_threat, clear_pending)
        fighting = _guards("C3EscortFighting", [threat], x + 2800, y)[0]
        travel, travel_key = _key_value("C3EscortWorkerTravel", board, "TravelActor", x + 3050, y + 220)
        rebind_gate, rebind_nodes = self._rebind(valid_worker, board, travel, worker, protected_pawn, pawn, key, clear, x, y)
        _link(rebind_gate, fighting, "else")
        still = _obj_eq("C3EscortStillFollowing", (travel, "ReturnValue"), protected_ref, x + 3300, y + 230)
        own_follow = _guards("C3EscortOwnFollow", [still], x + 3330, y + 40)[0]
        _link(fighting, own_follow, "else")
        _link(own_follow, clear, "else")
        recipient = Node("C3EscortPulseRecipient", "K2Node_MakeArray", x + 2820, y + 610,
                         [Pin("Array", "int", container="Array", output=True), Pin("[0]", "int")], ("NumInputs=1",))
        key[0].connect(key[1], recipient, "[0]")

        active = _valid_ref("C3EscortThreatStillExists", threat_ref, x + 3260, y - 560)
        threat_dead, threat_alive = _alive("C3EscortThreatStatus", threat_ref, x + 3540, y - 560)
        near, range_nodes = _distance("C3EscortActiveThreat", threat_ref, protected_ref, x + 3780, y - 570)
        assess = _guards("C3EscortContinueThreat", [active, threat_alive, near], x + 3270, y - 770)
        _link(fighting, assess[0])
        assigned, attack_key = _key_value("C3EscortWorkerAttack", board, "TargetActor", x + 4210, y - 560)
        attacking, attacking_key = _key_value("C3EscortWorkerAttackFlag", board, "Attack", x + 4410, y - 380, boolean=True)
        matched = _obj_eq("C3EscortOwnAttack", (assigned, "ReturnValue"), threat_ref, x + 4460, y - 560)
        same_attack = _guards("C3EscortAttackStillAssigned", [attacking, matched], x + 4500, y - 770)
        escort_enemy = hostile("C3EscortStillHostile", threat_ref, protected_ref, x + 4010, y - 810)
        faction_check = _guards("C3EscortThreatFaction", [escort_enemy], x + 4260, y - 810)[0]
        _link(assess[-1], escort_enemy)
        _link(escort_enemy, faction_check)
        _link(faction_check, same_attack[0])
        for check in same_attack:
            _link(check, clear, "else")
        release = self._entry(self.threats, "C3EscortDropFinishedThreat", "Remove", x + 4210, y - 320, key)
        for test in (*assess, faction_check):
            _link(test, release, "else")
        pending = self._entry(self.pending, "C3EscortPendingResume", "Add", x + 4460, y - 320, key, protected_ref)
        _link(release, pending)
        follow = _context("C3EscortResumeContext", (pawn, "ReturnValue"), x + 4460, y - 120)
        resume = _stock_post("FollowOrder", (pending, "then"), controller, follow, recipient,
                             x + 4700, y - 320, suffix="EscortResume")

        scan = self._scan(own_follow, controller, pawn, worker, protected_ref, recipient, key, x + 3660, y + 300)
        return entry[0], [row_ok, slot, mech, escort, protected, threat, same, live, dead, alive, *entry, *friendly,
                          protected_pawn, board, valid_board, valid_worker, clear, clear_worker, clear_threat, clear_pending,
                          fighting, travel, travel_key, still, own_follow, recipient, active, threat_dead, threat_alive,
                          *range_nodes, *assess, assigned, attack_key, attacking, attacking_key, matched,
                          escort_enemy, faction_check, *same_attack, release, pending, follow,
                          *rebind_nodes, *resume, *scan]

    def _rebind(self, valid_worker, board, travel, worker, protected, pawn, key, clear, x, y):
        pending = self._entry(self.pending, "C3EscortNeedsRebinding", "Find", x + 2470, y + 1180, key)
        gate = _guards("C3EscortRebindPending", [pending], x + 2780, y + 1200)[0]
        _link(valid_worker, gate)
        # The stock job initializes group movement to the local commander regardless of
        # the follow context. Rebind only after it owns the worker's TravelActor.
        initialized = _obj_eq("C3EscortStockFollowInitialized", (travel, "ReturnValue"), (pawn, "ReturnValue"),
                              x + 3000, y + 1380)
        accepted = _guards("C3EscortFollowCanRebind", [initialized], x + 3050, y + 1200)[0]
        _link(gate, accepted)
        _link(accepted, clear, "else")
        comp = _call("C3EscortGroupComponent", ACTOR, "GetComponentByClass", x + 3300, y + 1370,
                     [Pin("ComponentClass", "class", value_class="/Script/Engine.ActorComponent", default_object=GROUP_MOVEMENT),
                      _object("ReturnValue", "/Script/Engine.ActorComponent", output=True)], pure=True, instance=True)
        worker[0].connect(worker[1], comp, "self")
        cast = _cast_actor("C3EscortGroupMovement", GROUP_MOVEMENT, x + 3320, y + 1200)
        comp.connect("ReturnValue", cast, "Object")
        _link(accepted, cast)
        _link(cast, clear, "CastFailed")
        group_follow = _call("C3EscortSetGroupLeader", GROUP_MOVEMENT, "FollowUnit", x + 3570, y + 1200,
                             [_object("InLeader", PAWN)], instance=True)
        cast.connect("AsMWGroupMovementComponent", group_follow, "self")
        protected.connect("AsPawn", group_follow, "InLeader")
        _link(cast, group_follow)
        store = _call("C3EscortSetTravelActor", BLACKBOARD, "SetValueAsObject", x + 3860, y + 1200,
                      [Pin("KeyName", "name", reference=True, const=True), _object("ObjectValue", OBJECT)], instance=True)
        store_key = _literal_name("C3EscortTravelStoreKey", "TravelActor", x + 3680, y + 1390)
        store_key.connect("ReturnValue", store, "KeyName")
        board.connect("ReturnValue", store, "self")
        protected.connect("AsPawn", store, "ObjectValue")
        _link(group_follow, store)
        complete = self._entry(self.pending, "C3EscortFinishBinding", "Remove", x + 4130, y + 1200, key)
        _link(store, complete)
        return gate, [pending, gate, initialized, accepted, comp, cast, group_follow, store, store_key, complete]

    def _scan(self, entry, controller, pawn, worker, protected, recipient, key, x, y):
        actors = _actors("C3EscortThreatCandidates", x, y)
        loop = _foreach("C3EscortScanThreats", ACTOR, x + 280, y)
        _link(entry, actors)
        actors.connect("then", loop, "Exec")
        actors.connect("OutActors", loop, "Array")
        previous = self._entry(self.threats, "C3EscortCheckScanStillOpen", "Find", x + 540, y + 170, key)
        empty = _not("C3EscortNoThreatPicked", x + 780, y + 175)
        previous.connect("ReturnValue", empty, "A")
        unseen = _guards("C3EscortFirstEligible", [empty], x + 550, y)[0]
        _link(loop, unseen, "LoopBody")
        actor = (loop, "Array Element")
        hostile_start, hostile_end, hostile_nodes = living_enemy("C3EscortThreatToFriendly", actor, protected, x + 820, y)
        _link(unseen, hostile_start)
        near, distance = _distance("C3EscortThreat", actor, protected, x + 1630, y + 220)
        escort_pc = _call("C3EscortAIController", PAWN, "GetController", x + 1630, y + 355,
                          [_object("ReturnValue", CONTROLLER, output=True)], pure=True, instance=True)
        worker[0].connect(worker[1], escort_pc, "self")
        position = _call("C3EscortWatchPosition", ACTOR, "K2_GetActorLocation", x + 1880, y + 530,
                         [vector("ReturnValue", output=True)], pure=True, instance=True)
        worker[0].connect(worker[1], position, "self")
        los = line_of_sight("C3EscortStillVisible", escort_pc, position, actor, x + 2160, y + 440)
        scope = _guards("C3EscortThreatInReach", [near, los], x + 1840, y)
        _link(hostile_end, scope[0])
        player_start, player_end, player_nodes = living_enemy("C3EscortThreatToPlayer", actor, (pawn, "ReturnValue"),
                                                              x + 2350, y)
        _link(scope[-1], player_start)
        save = self._entry(self.threats, "C3EscortRememberThreat", "Add", x + 3100, y, key, actor)
        _link(player_end, save)
        context = _context("C3EscortAttackContext", (pawn, "ReturnValue"), x + 3120, y + 270, actor)
        attack = _stock_post("AttackOrder", (save, "then"), controller, context, recipient, x + 3410, y,
                             suffix="EscortThreat")
        return [actors, loop, previous, empty, unseen, *hostile_nodes, *distance, escort_pc, position, los, *scope,
                *player_nodes, save, context, *attack]
