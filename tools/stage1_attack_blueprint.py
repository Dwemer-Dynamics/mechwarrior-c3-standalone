"""Capture stock target context, visible hostiles, and reticle hits at release."""

from stage1_blueprint import GAMEPLAY, MATH, OBJECT, PAWN, SYSTEM, Node, Pin, _bool, _branch, _call, _world
from stage1_mailbox_blueprint import STRINGS
from stage1_release_blueprint import (
    MECH, _cast_actor, _cast_mech, _identity, _json_object, _not, _select_text, _text_to_string, _valid,
)
from stage1_roster_blueprint import JSON, JSON_LIBRARY, MW, PLAYER, _array, _foreach, _object, _property


ACTOR = "/Script/Engine.Actor"
CONTROLLER = "/Script/Engine.Controller"
CAMERA = "/Script/Engine.PlayerCameraManager"
CONTEXT = MW + "MWSquadCommandOrderContext"
HIT_RESULT = "/Script/Engine.HitResult"
VECTOR = "/Script/CoreUObject.Vector"
VECTOR2 = "/Script/CoreUObject.Vector2D"
PLAYER_CONTROLLER = "/Script/Engine.PlayerController"
WIDGET_LAYOUT = "/Script/UMG.WidgetLayoutLibrary"
BUILDING = "/Game/Objects/Environments/_common/MWDestructibleObject.MWDestructibleObject_C"


def struct_pin(name, cls, **kwargs):
    return Pin(name, "struct", value_class=cls, subcategory_type="ScriptStruct", **kwargs)


def vector(name, **kwargs):
    return struct_pin(name, VECTOR, **kwargs)


def sequence(name, count, x, y):
    return Node(name, "K2Node_ExecutionSequence", x, y,
                [Pin("execute", "exec"), *(Pin("then_" + str(i), "exec", output=True) for i in range(count))])


def hostile(name, target, player, x, y):
    check = _call(name, MW + "MWBlueprintUtils", "IsAttitudeHostile", x, y,
                  [_object("Actor1", ACTOR), _object("Actor2", ACTOR), _bool()])
    target[0].connect(target[1], check, "Actor1")
    player[0].connect(player[1], check, "Actor2")
    return check


def living_enemy(name, target, player, x, y):
    valid = _valid(name + "Valid", x, y + 135)
    target[0].connect(target[1], valid, "Object")
    died = _call(name + "Dead", MW + "MWBlueprintUtils", "IsDead", x + 210, y + 140,
                 [_object("Actor", ACTOR), _bool()], pure=True)
    target[0].connect(target[1], died, "Actor")
    alive = _not(name + "Alive", x + 430, y + 140)
    died.connect("ReturnValue", alive, "A")
    enemy = hostile(name + "Hostile", target, player, x + 660, y + 140)
    guards = [_branch(name + "Check" + str(index), x + 220 * index, y) for index in range(3)]
    for node, branch in zip((valid, alive, enemy), guards):
        node.connect("ReturnValue", branch, "Condition")
    guards[0].connect("then", guards[1], "execute")
    guards[1].connect("then", enemy, "execute")
    enemy.connect("then", guards[2], "execute")
    return guards[0], guards[-1], [valid, died, alive, enemy, *guards]


def _json_setter(name, field, obj, value, x, y):
    node = _call(name, JSON_LIBRARY, "Object_SetJsonObject", x, y,
                 [_object("JsonObject", JSON + "Object"), Pin("Key", "string", default=field),
                  _object("Value", JSON + "Object")])
    obj.connect("ReturnValue", node, "JsonObject")
    value.connect("ReturnValue", node, "Value")
    return node


def _path(name, actor, x, y):
    get = _call(name, SYSTEM, "GetPathName", x, y,
                [_object("Object", OBJECT), Pin("ReturnValue", "string", output=True)], pure=True)
    actor[0].connect(actor[1], get, "Object")
    return get


def stock_context(name, mech, x, y):
    result = _call(name, MECH, "GetSquadCommandOrderContext", x, y,
                   [struct_pin("ReturnValue", CONTEXT, output=True)], pure=True, instance=True)
    mech.connect("AsMWMech", result, "self")
    return result


def _stock_fields(mech, capture_ground):
    context = stock_context("C3ReleaseStockContext", mech, 7630, 8100)
    outputs = [_object("TargetActor", ACTOR, output=True)]
    properties = ['ShowPinForProperties(0)=(PropertyName="TargetActor",bShowPin=True,bCanToggleVisibility=True)']
    if capture_ground:
        outputs.append(vector("TargetLocation", output=True))
        properties.append('ShowPinForProperties(1)=(PropertyName="TargetLocation",bShowPin=True,bCanToggleVisibility=True)')
    target = Node("C3ReleaseStockTarget", "K2Node_BreakStruct", 7940, 8110,
                  [struct_pin("MWSquadCommandOrderContext", CONTEXT), *outputs],
                  ('StructType=ScriptStruct\'"{}"\''.format(CONTEXT), *properties))
    context.connect("ReturnValue", target, "MWSquadCommandOrderContext")
    return target, [context, target]


def _camera():
    camera = _call("C3ReleaseCamera", GAMEPLAY, "GetPlayerCameraManager", 6950, 7630,
                   [_world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", CAMERA, output=True)], pure=True)
    viewpoint = _call("C3ReleaseViewpoint", CAMERA, "GetCameraLocation", 7230, 7640,
                      [vector("ReturnValue", output=True)], pure=True, instance=True)
    camera.connect("ReturnValue", viewpoint, "self")
    return camera, viewpoint


def _camera_gate(name, camera, x, y):
    test = _valid(name + "Valid", x, y + 135)
    guard = _branch(name, x, y)
    camera.connect("ReturnValue", test, "Object")
    test.connect("ReturnValue", guard, "Condition")
    return guard, test


def line_of_sight(name, controller, viewpoint, target, x, y):
    los = _call(name, CONTROLLER, "LineOfSightTo", x, y,
                [_object("Other", ACTOR), vector("ViewPoint"), Pin("bAlternateChecks", "bool", default="false"), _bool()],
                pure=True, instance=True)
    controller.connect("ReturnValue", los, "self")
    viewpoint.connect("ReturnValue", los, "ViewPoint")
    target[0].connect(target[1], los, "Other")
    return los


def _trace(camera, viewpoint, mech, reticle, stock, ground):
    ready, camera_test = _camera_gate("C3TraceCameraGate", camera, 7500, 7120)
    aim = _call("C3ViewAim", MECH, "GetAimDirection", 7500, 7440,
                [Pin("eMechAimTarget", "byte", value_class=MW + "EMechAimTarget", subcategory_type="Enum", default="View"),
                 vector("ReturnValue", output=True)], pure=True, instance=True)
    metres = _call("C3LongTrace", MATH, "Multiply_VectorFloat", 7770, 7460,
                   [vector("A"), Pin("B", "float", default="125000.0", auto_default="0.0"),
                    vector("ReturnValue", output=True)], pure=True)
    end = _call("C3TraceEnd", MATH, "Add_VectorVector", 8040, 7460,
                [vector("A"), vector("B"), vector("ReturnValue", output=True)], pure=True)
    ignored = _array("C3IgnoreIssuer", ACTOR, 1, 8040, 7670)
    trace = _call("C3TraceReticle", SYSTEM, "LineTraceSingle", 8370, 7100, [
        _world(), vector("Start"), vector("End"),
        Pin("TraceChannel", "byte", value_class="/Script/Engine.ETraceTypeQuery", subcategory_type="Enum", default="TraceTypeQuery1"),
        Pin("bTraceComplex", "bool", default="true", auto_default="false"),
        _object("ActorsToIgnore", ACTOR, container="Array", const=True, reference=True),
        Pin("DrawDebugType", "byte", value_class="/Script/Engine.EDrawDebugTrace", subcategory_type="Enum", default="None"),
        struct_pin("OutHit", HIT_RESULT, output=True),
        Pin("bIgnoreSelf", "bool", default="true", auto_default="true"), _bool(),
    ])
    split = _call("C3ReticleHitFields", GAMEPLAY, "BreakHitResult", 8750, 7400,
                  [struct_pin("Hit", HIT_RESULT, const=True, reference=True), _object("HitActor", ACTOR, output=True),
                   *(ground.hit_fields() if ground else [])], pure=True)
    hit = _branch("C3BlockingReticleHit", 8790, 7100)
    pawn = _cast_actor("C3ReticlePawn", PAWN, 9060, 7100)
    identity, identity_nodes = _identity("C3ReticleActorRef", (pawn, "AsPawn"), 9390, 7420)
    setter = _json_setter("C3BindReticleActor", "hitActor", reticle, identity, 10230, 7100)
    mech.connect("AsMWMech", aim, "self")
    mech.connect("AsMWMech", ignored, "[0]")
    aim.connect("ReturnValue", metres, "A")
    viewpoint.connect("ReturnValue", end, "A")
    metres.connect("ReturnValue", end, "B")
    viewpoint.connect("ReturnValue", trace, "Start")
    end.connect("ReturnValue", trace, "End")
    ignored.connect("Array", trace, "ActorsToIgnore")
    ready.connect("then", trace, "execute")
    trace.connect("then", hit, "execute")
    trace.connect("ReturnValue", hit, "Condition")
    trace.connect("OutHit", split, "Hit")
    split.connect("HitActor", pawn, "Object")
    routes = sequence("C3RouteReticleHit", 2, 8970, 7100)
    hit.connect("then", routes, "execute")
    routes.connect("then_0", pawn, "execute")
    pawn.connect("then", setter, "execute")
    ground_nodes = ground.capture(pawn, split, stock, reticle) if ground else []
    return (ready, pawn, setter, routes, (split, "HitActor"),
            [ready, camera_test, aim, metres, end, ignored, trace, split, hit, routes, pawn,
             *identity_nodes, setter, *ground_nodes])


def _chassis(prefix, mech, x, y):
    asset_type = MW + "MWMechDataAsset"
    data = _call(prefix + "Data", MECH, "GetMechDataAsset", x, y + 310,
                 [_object("ReturnValue", asset_type, output=True)], pure=True, instance=True)
    valid = _valid(prefix + "HasData", x + 270, y + 360)
    gate = _branch(prefix + "NameGate", x + 330, y)
    full = _call(prefix + "FullName", asset_type, "GetFullDisplayName", x + 550, y,
                 [Pin("ReturnValue", "text", output=True)], instance=True)
    text = _text_to_string(prefix + "NameText", x + 640, y + 330)
    last_space = _call(prefix + "LastChassisSpace", STRINGS, "FindSubstring", x + 920, y + 330,
                       [Pin("SearchIn", "string"), Pin("Substring", "string", default=" "),
                        Pin("bUseCase", "bool", default="false"), Pin("bSearchFromEnd", "bool", default="true", auto_default="false"),
                        Pin("StartPosition", "int", default="-1", auto_default="-1"), Pin("ReturnValue", "int", output=True)],
                       pure=True)
    left = _call(prefix + "ChassisOnly", STRINGS, "Left", x + 1200, y + 330,
                 [Pin("SourceString", "string"), Pin("Count", "int"), Pin("ReturnValue", "string", output=True)], pure=True)
    mech.connect("AsMWMech", data, "self")
    data.connect("ReturnValue", valid, "Object")
    valid.connect("ReturnValue", gate, "Condition")
    gate.connect("then", full, "execute")
    data.connect("ReturnValue", full, "self")
    full.connect("ReturnValue", text, "InText")
    text.connect("ReturnValue", last_space, "SearchIn")
    text.connect("ReturnValue", left, "SourceString")
    last_space.connect("ReturnValue", left, "Count")
    return gate, full, left, text, [data, valid, gate, full, text, last_space, left]


def _contact(prefix, stage, target, name, visibility, contacts, memory, x, y, evidence=()):
    identity, id_nodes = _identity(prefix + "Actor", target, x, y + 360)
    payload, fields = _json_object(prefix, [("actor", "JsonObject", (identity, "ReturnValue")),
                                           ("chassis", "String", name),
                                           ("attitude", "String", "hostile"),
                                           ("visibility", "String", visibility),
                                           ("alive", "Boolean", "true"), *evidence], x + 250, y + 200)
    uid = _path(prefix + "MapKey", target, x + 20, y + 135)
    bind = memory(prefix + "Remember", "Add", x + 300, y, (uid, "ReturnValue"), target)
    add = _call(prefix + "Append", JSON_LIBRARY, "Array_AddJsonObject", x + 610, y,
                [_object("JsonArray", JSON + "Array"), _object("Value", JSON + "Object")])
    stage.connect("then", bind, "execute")
    bind.connect("then", add, "execute")
    contacts.connect("ReturnValue", add, "JsonArray")
    payload.connect("ReturnValue", add, "Value")
    return [*id_nodes, *fields, uid, bind, add]


def _reticle_actor(route, target, issuer, reticle, contacts, memory):
    x, y = 8750, 15100
    first, last, guards = living_enemy("C3DirectReticleEnemy", target, issuer, x, y)
    route.connect("then_1", first, "execute")
    identity, identity_nodes = _identity("C3DirectReticleActorRef", target, x + 730, y + 230)
    setter = _json_setter("C3BindDirectReticleActor", "hitActor", reticle, identity, x + 1650, y)
    last.connect("then", setter, "execute")

    native_class = _call("C3DirectActorClass", GAMEPLAY, "GetObjectClass", x + 690, y + 650,
                         [_object("Object", OBJECT), Pin("ReturnValue", "class", value_class=OBJECT, output=True)], pure=True)
    target[0].connect(target[1], native_class, "Object")
    tests = []
    for index, (label, path) in enumerate((("Mech", MECH), ("Tank", MW + "MWTank"),
                                           ("VTOL", MW + "MWVTOL"), ("Building", BUILDING))):
        test = _call("C3DirectIs" + label, MATH, "ClassIsChildOf", x + 970, y + 620 + 185 * index,
                     [Pin("TestClass", "class", value_class=OBJECT),
                      Pin("ParentClass", "class", value_class=OBJECT, default_object=path), _bool()], pure=True)
        native_class.connect("ReturnValue", test, "TestClass")
        tests.append(test)
    is_mech, is_tank, is_vtol, is_building = tests
    vehicle = _call("C3DirectIsVehicle", MATH, "BooleanOR", x + 1240, y + 820,
                    [Pin("A", "bool"), Pin("B", "bool"), _bool()], pure=True)
    is_tank.connect("ReturnValue", vehicle, "A")
    is_vtol.connect("ReturnValue", vehicle, "B")
    kind = _select_text("C3DirectBuildingKind", x + 1480, y + 980, "building", "unknown")
    mobile = _select_text("C3DirectVehicleKind", x + 1740, y + 800, "vehicle")
    typed = _select_text("C3DirectTargetKind", x + 2000, y + 620, "mech")
    is_building.connect("ReturnValue", kind, "bPickA")
    vehicle.connect("ReturnValue", mobile, "bPickA")
    is_mech.connect("ReturnValue", typed, "bPickA")
    kind.connect("ReturnValue", mobile, "B")
    mobile.connect("ReturnValue", typed, "B")
    rows = _contact("C3DirectReticleRow", setter, target, "", "visible", contacts, memory, x + 2300, y,
                    [("kind", "String", (typed, "ReturnValue"))])
    return [*guards, *identity_nodes, setter, native_class, *tests, vehicle, kind, mobile, typed, *rows]


def _xy(prefix, position, x, y):
    convert = _call(prefix + "Vector", MATH, "Conv_Vector2DToVector", x, y,
                    [struct_pin("InVector2D", VECTOR2), Pin("Z", "float", default="0.0", auto_default="0.0"),
                     vector("ReturnValue", output=True)], pure=True)
    split = _call(prefix + "XY", MATH, "BreakVector", x + 220, y,
                  [vector("InVec"), Pin("X", "float", output=True), Pin("Y", "float", output=True)], pure=True)
    position[0].connect(position[1], convert, "InVector2D")
    convert.connect("ReturnValue", split, "InVec")
    return [convert, split], [("x", "Float", (split, "X")), ("y", "Float", (split, "Y"))]


def _target_projection(prefix, controller, target, x, y):
    location = _call(prefix + "Position", ACTOR, "K2_GetActorLocation", x, y,
                     [vector("ReturnValue", output=True)], pure=True, instance=True)
    project = _call(prefix + "Project", GAMEPLAY, "ProjectWorldToScreen", x + 220, y,
                    [_object("Player", PLAYER_CONTROLLER), vector("WorldPosition"),
                     struct_pin("ScreenPosition", VECTOR2, output=True),
                     Pin("bPlayerViewportRelative", "bool", default="false"), _bool()], pure=True)
    target[0].connect(target[1], location, "self")
    location.connect("ReturnValue", project, "WorldPosition")
    controller.connect("ReturnValue", project, "Player")
    axes, fields = _xy(prefix + "Screen", (project, "ScreenPosition"), x + 440, y)
    payload, nodes = _json_object(prefix + "Projection", [*fields, ("projected", "Boolean", (project, "ReturnValue"))],
                                  x + 900, y)
    return payload, [location, project, *axes, *nodes]


def _visible_mech(prefix, controller, issuer, viewpoint, candidate, contacts, memory, x, y):
    mech = _cast_mech(prefix + "Mech", x, y)
    candidate[0].connect(candidate[1], mech, "Object")
    target = (mech, "AsMWMech")
    first, last, guards = living_enemy(prefix + "LivingEnemy", target, issuer, x + 280, y)
    los = line_of_sight(prefix + "LineOfSight", controller, viewpoint, target, x + 1010, y + 300)
    confirmed = _branch(prefix + "SightGate", x + 1060, y)
    gate, full, chassis, display, names = _chassis(prefix, mech, x + 1320, y)
    distance = _call(prefix + "Distance", ACTOR, "GetDistanceTo", x + 1350, y + 640,
                     [_object("OtherActor", ACTOR), Pin("ReturnValue", "float", output=True)],
                     pure=True, instance=True)
    issuer[0].connect(issuer[1], distance, "self")
    mech.connect("AsMWMech", distance, "OtherActor")
    projection, projection_nodes = _target_projection(prefix, controller, target, x + 1580, y + 650)
    mech.connect("then", first, "execute")
    last.connect("then", confirmed, "execute")
    los.connect("ReturnValue", confirmed, "Condition")
    confirmed.connect("then", gate, "execute")
    evidence = [("kind", "String", "mech"), ("displayName", "String", (display, "ReturnValue")),
                ("distanceCm", "Float", (distance, "ReturnValue")),
                ("projection", "JsonObject", (projection, "ReturnValue"))]
    rows = _contact(prefix + "Row", full, target, (chassis, "ReturnValue"), "visible", contacts, memory,
                    x + 2300, y, evidence)
    return mech, [mech, *guards, los, confirmed, *names, distance, *projection_nodes, *rows]


def _visible(controller, issuer, camera, viewpoint, contacts, memory):
    camera_gate, camera_test = _camera_gate("C3ContactsCameraGate", camera, 7640, 9100)
    visibility = _property("C3OwnVisibility", PLAYER, "TargetVisibilityComponent",
                           _object("TargetVisibilityComponent", MW + "MWPlayerTargetVisibilityComponent", output=True), 7930, 9540)
    valid = _valid("C3VisibilityValid", 8280, 9420)
    gate = _branch("C3VisibilityGate", 8010, 9100)
    actors = _call("C3VisibleActors", MW + "MWTargetVisibilityComponent", "GetVisibleActors", 8420, 9560,
                   [_object("ReturnValue", ACTOR, output=True, container="Array")], pure=True, instance=True)
    loop = _foreach("C3ObserveContacts", ACTOR, 8390, 9100)
    controller.connect("ReturnValue", visibility, "self")
    visibility.connect("TargetVisibilityComponent", valid, "Object")
    valid.connect("ReturnValue", gate, "Condition")
    visibility.connect("TargetVisibilityComponent", actors, "self")
    camera_gate.connect("then", gate, "execute")
    gate.connect("then", loop, "Exec")
    actors.connect("ReturnValue", loop, "Array")
    mech, rows = _visible_mech("C3VisibleContact", controller, issuer, viewpoint, (loop, "Array Element"),
                              contacts, memory, 8680, 9100)
    loop.connect("LoopBody", mech, "execute")
    return camera_gate, [camera_gate, camera_test, visibility, valid, gate, actors, loop, *rows]


class AttackCapture:
    def __init__(self, controller, player, memory, ground, waypoints):
        self.issuer = (player, "ReturnValue")
        mech = _cast_mech("C3TargetIssuer", 6730, 7010)
        player.connect("ReturnValue", mech, "Object")
        clear = memory("C3ClearNativeTargets", "Clear", 6950, 7010, None, None)
        slots = _array("C3EmptyContactList", JSON + "Object", 0, 7080, 7250)
        contacts = _call("C3ContactList", JSON_LIBRARY, "Array_CreateFromJsonObjectArray", 7220, 7010,
                         [_object("Value", JSON + "Object", container="Array", const=True, reference=True),
                          _object("ReturnValue", JSON + "Array", output=True)])
        slots.connect("Array", contacts, "Value")
        reticle, reticle_nodes = _json_object("C3CapturedReticle", [], 7370, 6850, pure=False)
        capture = sequence("C3CaptureTargetScene", 5, 7850, 7010)
        mech.connect("then", clear, "execute")
        clear.connect("then", ground.reset, "execute")
        ground.reset.connect("then", contacts, "execute")
        contacts.connect("then", reticle, "execute")
        reticle.connect("then", capture, "execute")
        camera, viewpoint = _camera()
        target, context_nodes = _stock_fields(mech, True)
        trace, aimed_pawn, bind_aimed, hit_route, hit_actor, trace_nodes = _trace(
            camera, viewpoint, mech, reticle, target, ground)
        aimed, aimed_nodes = _visible_mech("C3AimedContact", controller, self.issuer, viewpoint, (aimed_pawn, "AsPawn"),
                                          contacts, memory, 8680, 11300)
        bind_aimed.connect("then", aimed, "execute")
        direct_nodes = _reticle_actor(hit_route, hit_actor, self.issuer, reticle, contacts, memory)
        self.stock_target = (target, "TargetActor")
        open_stock, end_stock, stock_checks = living_enemy("C3StockEnemy", self.stock_target, self.issuer, 8260, 8170)
        remember_stock = memory("C3RememberStockTarget", "Add", 9000, 8170, "$stock", self.stock_target)
        end_stock.connect("then", remember_stock, "execute")
        stock_nodes = _contact("C3NativeRow", remember_stock, self.stock_target, "", "unknown", contacts, memory, 9280, 8170)
        lock_gate, lock_valid = _camera_gate("C3LockContactsCameraGate", camera, 8420, 13400)
        locked, locked_nodes = _visible_mech("C3LockedContact", controller, self.issuer, viewpoint, self.stock_target,
                                              contacts, memory, 8680, 13400)
        stock_nodes[-1].connect("then", lock_gate, "execute")
        lock_gate.connect("then", locked, "execute")
        visible, visible_nodes = _visible(controller, self.issuer, camera, viewpoint, contacts, memory)
        capture.connect("then_0", trace, "execute")
        capture.connect("then_1", open_stock, "execute")
        capture.connect("then_2", visible, "execute")
        self.waypoints, waypoint_nodes = waypoints.capture()
        capture.connect("then_3", self.waypoints, "execute")
        self.entry, self.end, self.contacts, self.reticle = mech, capture, contacts, reticle
        self.nodes = [mech, clear, ground.reset, slots, contacts, *reticle_nodes, capture, camera, viewpoint,
                      *trace_nodes, *aimed_nodes, *direct_nodes, *context_nodes, *stock_checks, remember_stock, *stock_nodes,
                      lock_gate, lock_valid, *locked_nodes, *visible_nodes, *waypoint_nodes]

    def connect_commit(self, loop, snapshot, writer):
        from stage1_escort_blueprint import friendly_ref

        route = sequence("C3FinishTargetSnapshot", 4, 10070, 6910)
        first, last, checks = living_enemy("C3IncludeNativeTarget", self.stock_target, self.issuer, 10180, 7820)
        ref, fields = _identity("C3ContextTargetRef", self.stock_target, 11080, 7720)
        setter = _json_setter("C3UseNativeAttackTarget", "nativeAttackTarget", snapshot, ref, 12120, 7820)
        size = _call("C3ViewportSize", WIDGET_LAYOUT, "GetViewportSize", 10400, 8500,
                     [_world(), struct_pin("ReturnValue", VECTOR2, output=True)], pure=True)
        xy, dimensions = _xy("C3Viewport", (size, "ReturnValue"), 10700, 8500)
        viewport, viewport_nodes = _json_object("C3Viewport", dimensions, 11000, 8500)
        add_viewport = _json_setter("C3UseViewport", "viewport", snapshot, viewport, 12400, 8500)
        friendly_start, friendly_end, friendly_nodes = friendly_ref(
            "C3CheckSelectedFriendly", self.stock_target, self.issuer, 10200, 8900)
        friendly_ref_node, friendly_fields = _identity("C3SelectedFriendlyId", self.stock_target, 11300, 9000)
        add_friendly = _json_setter("C3UseSelectedFriendly", "selectedFriendly", snapshot,
                                    friendly_ref_node, 12400, 8800)
        loop.connect("Completed", self.entry, "execute")
        self.end.connect("then_4", snapshot, "execute")
        snapshot.connect("then", route, "execute")
        route.connect("then_0", first, "execute")
        last.connect("then", setter, "execute")
        route.connect("then_1", add_viewport, "execute")
        route.connect("then_2", friendly_start, "execute")
        friendly_end.connect("then", add_friendly, "execute")
        route.connect("then_3", writer, "execute")
        return [*self.nodes, route, *checks, *fields, setter, size, *xy, *viewport_nodes, add_viewport,
                *friendly_nodes, *friendly_fields, add_friendly]
