"""Sample the stock worker and blackboard after a C3 move posts."""

from stage1_attack_blueprint import _path, sequence, vector
from stage1_blueprint import GAMEPLAY, MATH, SYSTEM, Pin, _bool, _branch, _call, _world, _writer
from stage1_dispatch_blueprint import CONTROLLER, _binary, _get_json, _guards, _link, _obj_eq, _real_time
from stage1_escort_blueprint import BLACKBOARD, _blackboard, _literal_name
from stage1_mailbox_blueprint import STRINGS, _concat
from stage1_move_blueprint import _axes
from stage1_release_blueprint import MECH, _cast_actor, _cast_mech, _json_object, _not, _select_text, _text_to_string, _valid
from stage1_roster_blueprint import JSON, JSON_LIBRARY, MEMBER, MW, PLAYER, _array, _foreach, _object, _property
from stage1_waypoint_blueprint import _foreach_label, _location


PHASES = ("posted", "assigned", "progress")
AI = MW + "MWAIController"
WORKER = MW + "MWWorkerComponent"
JOB = MW + "MWJob"
PAWN = "/Script/Engine.Pawn"


def _point(prefix, source, x, y):
    axes = _axes(prefix + "Axes", source, x, y, "XYZ")
    obj, fields = _json_object(prefix, [(axis.lower(), "Float", (axes, axis)) for axis in "XYZ"], x + 240, y)
    return obj, [axes, *fields]


def _setter(prefix, field, data_type, row, source, x, y):
    value = Pin("Value", "string") if data_type == "String" else _object("Value", JSON + "Object")
    node = _call(prefix + "Set" + field, JSON_LIBRARY, "Object_Set" + data_type, x, y, [
        _object("JsonObject", JSON + "Object"), Pin("Key", "string", default=field), value,
    ])
    row.connect("ReturnValue", node, "JsonObject")
    source[0].connect(source[1], node, "Value")
    return node


class MoveJobTrace:
    def __init__(self, memory, session, utterance):
        self.memory = memory
        self.session = session
        self.utterance = utterance

    def schedule(self, kind, posted, destination, recipients, waypoint, x, y):
        prefix = "C3" + kind + "MoveTrace"
        now = _real_time(prefix + "PostClock", x, y + 180)
        goal, goal_nodes = _point(prefix + "RequestedPoint", destination, x + 250, y + 350)
        record, fields = _json_object(prefix, [
            ("session", "String", self.session), ("utterance", "String", self.utterance),
            ("moveKind", "String", kind.lower()), ("waypoint", "String", waypoint),
            ("recipientIds", "JsonArray", recipients), ("postedAt", "Float", (now, "ReturnValue")),
            ("requestedLocation", "JsonObject", (goal, "ReturnValue")),
        ], x + 530, y + 240, pure=False)
        # One map per bridge session. A single immutable release stores all requested pilots.
        # Keep at most 24 samples and never let diagnostic pressure block an order.
        count = self.memory(prefix + "Size", "Length", x, y + 480, None, None)
        room = _binary(prefix + "HasSpace", MATH, "LessEqual_IntInt", (count, "ReturnValue"), "21", "int",
                       x + 240, y + 530)
        gate = _guards(prefix + "CanQueue", [room], x + 250, y)[0]
        _link(posted[0], gate, posted[1])
        _link(gate, record)
        prior = record
        entries = []
        for index, phase in enumerate(PHASES):
            key = _concat(prefix + phase + "Key", x + 1110 + index * 230, y + 370, b=phase)
            self.utterance[0].connect(self.utterance[1], key, "A")
            set_phase = self.memory(prefix + phase, "Add", x + 1110 + index * 230, y,
                                    (key, "ReturnValue"), (record, "ReturnValue"))
            _link(prior, set_phase)
            prior = set_phase
            entries.extend([key, set_phase])
        return [now, *goal_nodes, *fields, count, room, gate, *entries]

    def pulse(self):
        x, y = 3800, 19900
        count = self.memory("C3QueuedMoveSamples", "Length", x, y + 200, None, None)
        more = _binary("C3MoveSamplesRemain", MATH, "Greater_IntInt", (count, "ReturnValue"), "0", "int", x + 240, y + 200)
        active = _branch("C3MoveTraceTick", x, y)
        more.connect("ReturnValue", active, "Condition")
        # Snapshot the keys so completed entries can be removed while the loop runs.
        phases = self.memory("C3MoveTraceKeys", "Keys", x + 245, y + 430, None, None)
        loop = _foreach_label("C3EachMoveTracePhase", x + 480, y)
        _link(active, phases)
        phases.connect("Keys", loop, "Array")
        phases.connect("then", loop, "Exec")
        key = (loop, "Array Element")
        context = self.memory("C3MoveTraceContext", "Find", x + 730, y + 210, key, None)
        has_context = _guards("C3MoveTraceContextPresent", [context], x + 740, y)[0]
        _link(loop, has_context, "LoopBody")
        record = (context, "Value")
        posted = _get_json("C3TracePostedAt", "Float", "postedAt", record, x + 970, y + 240)
        now = _real_time("C3TraceReadTime", x + 965, y + 400)
        elapsed = _call("C3TraceElapsed", MATH, "Subtract_FloatFloat", x + 1210, y + 250, [
            Pin("A", "float"), Pin("B", "float"), Pin("ReturnValue", "float", output=True),
        ], pure=True)
        now.connect("ReturnValue", elapsed, "A")
        posted.connect("ReturnValue", elapsed, "B")
        token = _get_json("C3SampleToken", "String", "utterance", record, x + 710, y + 640)
        tests = []
        for index, name in enumerate(PHASES[:2]):
            expected = _concat("C3SampleKey" + name, x + 940, y + 650 + 190 * index, b=name)
            token.connect("ReturnValue", expected, "A")
            matches = _binary("C3SampleIs" + name, STRINGS, "EqualEqual_StrStr", key,
                              (expected, "ReturnValue"), "string", x + 1180, y + 680 + 190 * index)
            tests.extend([expected, matches])
        first, next_sample = tests[1], tests[3]
        later = _select_text("C3LaterSampleName", x + 1250, y + 1040, PHASES[1], PHASES[2])
        next_sample.connect("ReturnValue", later, "bPickA")
        name = _select_text("C3SampleName", x + 1490, y + 1040, PHASES[0])
        first.connect("ReturnValue", name, "bPickA")
        later.connect("ReturnValue", name, "B")
        phase = (name, "ReturnValue")
        select_later = _call("C3TraceLaterDelay", MATH, "SelectFloat", x + 1230, y + 670, [
            Pin("A", "float", default="0.35"), Pin("B", "float", default="3.0"),
            Pin("bPickA", "bool"), Pin("ReturnValue", "float", output=True),
        ], pure=True)
        next_sample.connect("ReturnValue", select_later, "bPickA")
        delay = _call("C3TraceDelay", MATH, "SelectFloat", x + 1460, y + 550, [
            Pin("A", "float", default="0.0"), Pin("B", "float"), Pin("bPickA", "bool"),
            Pin("ReturnValue", "float", output=True),
        ], pure=True)
        first.connect("ReturnValue", delay, "bPickA")
        select_later.connect("ReturnValue", delay, "B")
        elapsed_enough = _binary("C3MoveTraceDue", MATH, "GreaterEqual_FloatFloat",
                                 (elapsed, "ReturnValue"), (delay, "ReturnValue"), "float", x + 1460, y + 250)
        due = _guards("C3MoveTraceSampleDue", [elapsed_enough], x + 1220, y)[0]
        _link(has_context, due)
        samples, completed, completion_pin, roster_nodes = self._roster(due, record, x + 1480, y)
        output, nodes = _json_object("C3MoveTraceSample", [
            ("move", "JsonObject", record), ("phase", "String", phase),
            ("elapsedSeconds", "Float", (elapsed, "ReturnValue")), ("lance", "JsonArray", (samples, "ReturnValue")),
        ], x + 2800, y - 420)
        encode = _call("C3EncodeMoveTrace", JSON_LIBRARY, "Object_Pure_ToJsonString", x + 3670, y - 240, [
            _object("JsonObject", JSON + "Object"), Pin("PrettyPrint", "bool", default="false", auto_default="true"),
            Pin("ReturnValue", "string", output=True),
        ], pure=True)
        output.connect("ReturnValue", encode, "JsonObject")
        line = _concat("C3MoveTraceLine", x + 3910, y - 240, b="\n")
        encode.connect("ReturnValue", line, "A")
        saved = _call("C3MoveTraceSaved", SYSTEM, "GetProjectSavedDirectory", x + 3660, y - 420,
                      [Pin("ReturnValue", "string", output=True)], pure=True)
        folder = _concat("C3MoveTraceDirectory", x + 3925, y - 420, b="C3Voice/")
        saved.connect("ReturnValue", folder, "A")
        writer = _writer("C3WriteMoveTrace", x + 4200, y - 240, "move-jobs.jsonl", "")
        next(pin for pin in writer.pins if pin.name == "AllowAppend").default = "true"
        folder.connect("ReturnValue", writer, "SaveDirectory")
        line.connect("ReturnValue", writer, "SaveText")
        _link(completed, writer, completion_pin)
        forget = self.memory("C3CompleteMoveTraceSample", "Remove", x + 4480, y - 240, key, None)
        _link(writer, forget)
        return active, [count, more, active, phases, loop, context, has_context, posted, now, elapsed, token,
                        *tests, later, name, select_later, delay, elapsed_enough, due, *roster_nodes, *nodes,
                        encode, line, saved, folder, writer, forget]

    def _roster(self, entry, record, x, y):
        empty = _array("C3TraceEmptyLance", JSON + "Object", 0, x, y + 180)
        samples = _call("C3TraceLance", JSON_LIBRARY, "Array_CreateFromJsonObjectArray", x, y, [
            _object("Value", JSON + "Object", container="Array", const=True, reference=True),
            _object("ReturnValue", JSON + "Array", output=True),
        ])
        empty.connect("Array", samples, "Value")
        _link(entry, samples)
        pc = _call("C3MoveTracePlayer", MW + "MWBlueprintUtils", "GetLocalController", x + 250, y + 225,
                   [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
        pc_valid = _valid("C3MoveTracePlayerAvailable", x + 505, y + 225)
        pc.connect("ReturnValue", pc_valid, "Object")
        squad = _property("C3MoveTraceSquad", PLAYER, "Squad", _object("Squad", MW + "MWSquad", output=True), x + 245, y + 410)
        pc.connect("ReturnValue", squad, "self")
        has_squad = _valid("C3MoveTraceSquadAvailable", x + 490, y + 405)
        squad.connect("Squad", has_squad, "Object")
        display = _call("C3MoveTraceDisplay", MW + "MWSquad", "GetSquadDisplayInfo", x + 750, y + 225,
                        [_object("ReturnValue", MW + "MWSquadDisplayInfo", output=True)], pure=True, instance=True)
        squad.connect("Squad", display, "self")
        has_display = _valid("C3MoveTraceDisplayAvailable", x + 995, y + 225)
        display.connect("ReturnValue", has_display, "Object")
        reads = _guards("C3MoveTraceRosterAvailable", [pc_valid, has_squad, has_display], x + 250, y)
        _link(samples, reads[0])
        rows = _call("C3MoveTraceDisplayRows", MW + "MWSquadDisplayInfo", "GetAllMemberDisplayInfo", x + 1000, y + 405,
                     [_object("ReturnValue", MEMBER, output=True, container="Array")], pure=True, instance=True)
        display.connect("ReturnValue", rows, "self")
        members = _foreach("C3TraceEachLancemate", MEMBER, x + 985, y)
        reads[-1].connect("then", members, "Exec")
        rows.connect("ReturnValue", members, "Array")
        member_nodes = self._member(members, samples, record, x + 1240, y)
        finished = _branch("C3MoveTraceRosterFinished", x + 1080, y - 220)
        _link(members, finished, "Completed")
        for guard in reads:
            _link(guard, finished, "else")
        return samples, finished, "then", [empty, samples, pc, pc_valid, squad, has_squad, display,
                                           has_display, *reads, rows, members, *member_nodes, finished]

    def _member(self, members, samples, record, x, y):
        member = (members, "Array Element")
        valid = _valid("C3TraceMemberAvailable", x, y + 230)
        member[0].connect(member[1], valid, "Object")
        slot = _property("C3TraceSlot", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True), x + 240, y + 230)
        pawn = _property("C3TracePawn", MEMBER, "PlayerPawn", _object("PlayerPawn", PAWN, output=True), x + 240, y + 410)
        dead = _property("C3TraceMemberDead", MEMBER, "SquadMemberDead", Pin("SquadMemberDead", "bool", output=True),
                         x + 240, y + 570)
        for field in (slot, pawn, dead):
            member[0].connect(member[1], field, "self")
        actor = (pawn, "PlayerPawn")
        player = _call("C3TraceIssuerPawn", GAMEPLAY, "GetPlayerPawn", x + 500, y + 410, [
            _world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", PAWN, output=True),
        ], pure=True)
        is_player = _obj_eq("C3TraceIsPlayer", actor, (player, "ReturnValue"), x + 760, y + 410)
        lancemate = _not("C3TraceIsLancemate", x + 1000, y + 410)
        is_player.connect("ReturnValue", lancemate, "A")
        guards = _guards("C3TraceVisibleLanceRow", [valid, lancemate], x, y)
        _link(members, guards[0], "LoopBody")
        path = _path("C3TracePawnIdentity", actor, x + 760, y + 585)
        ids = _get_json("C3TraceRecipientIds", "JsonArray", "recipientIds", record, x + 240, y + 720)
        checks = []
        for index in range(3):
            item = _get_json("C3TraceId" + str(index), "Integer", None, (ids, "ReturnValue"),
                             x + 480, y + 720 + index * 175, index=index)
            match = _binary("C3TraceSelectedId" + str(index), MATH, "EqualEqual_IntInt",
                            (item, "ReturnValue"), (slot, "SquadMemberId"), "int", x + 740, y + 720 + index * 175)
            checks.extend((item, match))
        first_two = _binary("C3TraceSelectedFirstTwo", MATH, "BooleanOR", (checks[1], "ReturnValue"),
                            (checks[3], "ReturnValue"), "bool", x + 1010, y + 760)
        selected = _binary("C3TraceSelected", MATH, "BooleanOR", (first_two, "ReturnValue"),
                          (checks[5], "ReturnValue"), "bool", x + 1250, y + 780)
        row, fields = _json_object("C3TraceMember", [
            ("squadMemberId", "Integer", (slot, "SquadMemberId")), ("requested", "Boolean", (selected, "ReturnValue")),
            ("squadMemberDead", "Boolean", (dead, "SquadMemberDead")), ("pawn", "String", (path, "ReturnValue")),
        ], x + 1290, y + 240, pure=False)
        _link(guards[-1], row)
        enrich = sequence("C3TraceReadWorkerState", 2, x + 2080, y)
        _link(row, enrich)
        pawn_valid = _valid("C3TracePawnValid", x + 2250, y + 270)
        actor[0].connect(actor[1], pawn_valid, "Object")
        with_pawn = _guards("C3TraceHasPawn", [pawn_valid], x + 2280, y)[0]
        _link(enrich, with_pawn, "then_0")
        detail = self._worker_fields(with_pawn, row, actor, x + 2530, y)
        append = _call("C3AppendMoveTraceLancemate", JSON_LIBRARY, "Array_AddJsonObject", x + 2330, y - 230,
                       [_object("JsonArray", JSON + "Array"), _object("Value", JSON + "Object")])
        _link(enrich, append, "then_1")
        samples.connect("ReturnValue", append, "JsonArray")
        row.connect("ReturnValue", append, "Value")
        return [valid, slot, pawn, dead, player, is_player, lancemate, *guards, path, ids, *checks,
                first_two, selected, *fields, enrich, pawn_valid, with_pawn, *detail, append]

    def _worker_fields(self, entry, row, actor, x, y):
        stages = sequence("C3TracePawnDetails", 3, x, y)
        _link(entry, stages)
        position = _location("C3TraceMechLocation", actor, x + 240, y + 215)
        location, loc_nodes = _point("C3TraceWorldPosition", (position, "ReturnValue"), x + 470, y + 215)
        write_location = _setter("C3Trace", "position", "JsonObject", row, (location, "ReturnValue"), x + 1220, y)
        _link(stages, write_location, "then_0")

        mech = _cast_mech("C3TraceReadMech", x + 245, y + 730)
        actor[0].connect(actor[1], mech, "Object")
        _link(stages, mech, "then_1")
        data = _call("C3TraceMechData", MECH, "GetMechDataAsset", x + 480, y + 965,
                     [_object("ReturnValue", MW + "MWMechDataAsset", output=True)], pure=True, instance=True)
        mech.connect("AsMWMech", data, "self")
        data_valid = _valid("C3TraceMechDataValid", x + 735, y + 965)
        data.connect("ReturnValue", data_valid, "Object")
        has_data = _guards("C3TraceHasMechData", [data_valid], x + 490, y + 730)[0]
        _link(mech, has_data)
        full = _call("C3TraceMechFullName", MW + "MWMechDataAsset", "GetFullDisplayName", x + 800, y + 730,
                     [Pin("ReturnValue", "text", output=True)], instance=True)
        data.connect("ReturnValue", full, "self")
        _link(has_data, full)
        display = _text_to_string("C3TraceMechName", x + 1030, y + 975)
        full.connect("ReturnValue", display, "InText")
        write_mech = _setter("C3Trace", "mech", "String", row, (display, "ReturnValue"), x + 1220, y + 730)
        _link(full, write_mech)

        ai = _call("C3TracePawnController", PAWN, "GetController", x + 220, y + 1335,
                   [_object("ReturnValue", CONTROLLER, output=True)], pure=True, instance=True)
        actor[0].connect(actor[1], ai, "self")
        cast = _cast_actor("C3TraceAiController", AI, x + 470, y + 1335)
        ai.connect("ReturnValue", cast, "Object")
        _link(stages, cast, "then_2")
        ai_stages = sequence("C3ReadMoveJobAndDestination", 2, x + 710, y + 1335)
        _link(cast, ai_stages)
        worker = _property("C3TraceWorker", AI, "WorkerComponent", _object("WorkerComponent", WORKER, output=True),
                           x + 950, y + 1590)
        cast.connect("AsMWAIController", worker, "self")
        valid_worker = _valid("C3TraceWorkerValid", x + 1200, y + 1590)
        worker.connect("WorkerComponent", valid_worker, "Object")
        has_worker = _guards("C3TraceHasWorker", [valid_worker], x + 960, y + 1340)[0]
        _link(ai_stages, has_worker, "then_0")
        job = _call("C3TraceCurrentNativeJob", WORKER, "GetJob", x + 1450, y + 1590,
                    [_object("ReturnValue", JOB, output=True)], pure=True, instance=True)
        worker.connect("WorkerComponent", job, "self")
        job_path = _path("C3TraceJobPath", (job, "ReturnValue"), x + 1680, y + 1590)
        write_job = _setter("C3Trace", "job", "String", row, (job_path, "ReturnValue"), x + 1910, y + 1340)
        _link(has_worker, write_job)

        board = _blackboard("C3TraceBlackboard", actor, x + 955, y + 1880)
        good_board = _valid("C3TraceBlackboardValid", x + 1215, y + 1880)
        board.connect("ReturnValue", good_board, "Object")
        has_board = _guards("C3TraceHasBlackboard", [good_board], x + 950, y + 2110)[0]
        _link(ai_stages, has_board, "then_1")
        key = _literal_name("C3TraceTravelKey", "TravelLocation", x + 1200, y + 2120)
        travel = _call("C3TraceTravelLocation", BLACKBOARD, "GetValueAsVector", x + 1470, y + 2110, [
            Pin("KeyName", "name", reference=True, const=True), vector("ReturnValue", output=True),
        ], pure=True, instance=True)
        board.connect("ReturnValue", travel, "self")
        key.connect("ReturnValue", travel, "KeyName")
        destination, dest_nodes = _point("C3TraceNativeDestination", (travel, "ReturnValue"), x + 1660, y + 2100)
        write_travel = _setter("C3Trace", "travelLocation", "JsonObject", row, (destination, "ReturnValue"), x + 2500, y + 1880)
        _link(has_board, write_travel)
        return [stages, position, *loc_nodes, write_location, mech, data, data_valid, has_data, full, display,
                write_mech, ai, cast, ai_stages, worker, valid_worker, has_worker, job, job_path, write_job,
                board, good_board, has_board, key, travel, *dest_nodes, write_travel]
