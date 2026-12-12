"""Retain native release bindings and consume matching speech responses in MW5."""

from stage1_attack_blueprint import (
    AttackCapture, CAMERA, CONTEXT, VECTOR, line_of_sight, living_enemy, sequence, stock_context, struct_pin, vector,
)
from stage1_blueprint import GAMEPLAY, MATH, OBJECT, PAWN, SYSTEM, VICTORY, Node, Pin, _bool, _branch, _call, _world
from stage1_mailbox_blueprint import SESSION, STRINGS, UTTERANCE, _concat, _find_node, _variable, bind_push_to_talk
from stage1_move_blueprint import GroundCapture, _project, move_destination
from stage1_release_blueprint import MECH, _cast_actor, _cast_mech, _ecm_probe, _is_nonempty, _not, _valid, release_nodes
from stage1_roster_blueprint import JSON, JSON_LIBRARY, MEMBER, MW, PLAYER, _foreach, _insert_after_marker, _object, _property
from stage1_waypoint_blueprint import WaypointCapture, _location


ACTOR = "/Script/Engine.Actor"
CONTROLLER = "/Script/Engine.Controller"
MAP_LIBRARY = "/Script/Engine.BlueprintMapLibrary"
ARRAY_LIBRARY = "/Script/Engine.KismetArrayLibrary"
WIDGET_LIBRARY = "/Script/UMG.WidgetBlueprintLibrary"
USER_WIDGET = "/Script/UMG.UserWidget"
LANCE_STATUS = "/Game/UI/Mech/Components/LanceStatus/LanceStatusWidget.LanceStatusWidget_C"
STOCK_ORDER_DIR = "/Game/Modes/MissionDirectorSystem/MissionComponents/SquadOrders/"
PENDING = "C3Pending"
DEADLINE = "C3Deadline"
RECIPIENTS = "C3Recipients"


def _link(source, destination, output="then"):
    source.connect(output, destination, "execute")


def _insert(source, pin, end, additions):
    output = next(p for p in source.pins if p.name == pin)
    inp = next(p for p in end.pins if p.name == "execute")
    output.links.remove((end.name, inp))
    inp.links.remove((source.name, output))
    _link(source, additions[0], pin)
    for left, right in zip(additions, additions[1:]):
        _link(left, right)
    _link(additions[-1], end)


def _state(label, field, x, y, set_value=False):
    def input_pin(output=False):
        if field == RECIPIENTS:
            return Pin(field, "int", output=output, container="Array")
        return Pin(field, "float", output=output, default="0.0", auto_default="0.0")
    ref = 'VariableReference=(MemberName="{}",bSelfContext=True)'.format(field)
    if set_value:
        return Node(label, "K2Node_VariableSet", x, y,
                    [Pin("execute", "exec"), Pin("then", "exec", output=True), input_pin()], (ref,))
    return Node(label, "K2Node_VariableGet", x, y, [input_pin(True)], (ref, "bIsPureGet=True"))


def _persistent_map(name, key_type, value_class, value_category, x, y):
    # This single persistent Event Graph variable is shared by release and poll.
    terminal_type = "ScriptStruct" if value_category == "struct" else "Class"
    subtype = '{}\'"{}"\''.format(terminal_type, value_class) if value_class else "None"
    value_type = ('VariableType=(PinCategory="{}",ContainerType=Map,'
                  'PinValueType=(TerminalCategory="{}",TerminalSubCategoryObject={}))').format(
                      key_type, value_category, subtype)
    return Node(name, "K2Node_TemporaryVariable", x, y,
                [Pin("Variable", key_type, output=True, container="Map",
                     map_value_class=value_class, map_value_category=value_category)],
                (value_type, "bIsPersistent=True"))


def _filtered_recipients():
    return Node("C3ModeRecipients", "K2Node_TemporaryVariable", 10760, 5030,
                [Pin("Variable", "int", output=True, container="Array")],
                ('VariableType=(PinCategory="int",ContainerType=Array)',))


def _map(label, action, x, y, key=None, value=None, key_type="int", value_class=ACTOR, value_category="object"):
    inputs = [Pin("TargetMap", key_type, container="Map", reference=True, const=action in ("Find", "Length", "Values", "Keys"),
                  map_value_class=value_class, map_value_category=value_category)]
    if action not in ("Clear", "Length", "Values", "Keys"):
        literal = str(key) if isinstance(key, (int, str)) else None
        inputs.append(Pin("Key", key_type, default=literal, auto_default="0" if key_type == "int" else None,
                          reference=True, const=True))
        if action in ("Add", "Find"):
            inputs.append(Pin("Value", value_category, value_class=value_class,
                              subcategory_type="ScriptStruct" if value_category == "struct" else "Class",
                              output=action == "Find", reference=action == "Add", const=action == "Add"))
    if action in ("Find", "Remove"):
        inputs.append(_bool())
    if action == "Length":
        inputs.append(Pin("ReturnValue", "int", output=True))
    if action == "Values":
        inputs.append(Pin("Values", value_category, value_class=value_class, output=True, container="Array"))
    if action == "Keys":
        inputs.append(Pin("Keys", key_type, output=True, container="Array"))
    node = _call(label, MAP_LIBRARY, "Map_" + action, x, y, inputs, pure=action in ("Find", "Length"))
    if isinstance(key, tuple):
        key[0].connect(key[1], node, "Key")
    if value is not None:
        value[0].connect(value[1], node, "Value")
    return node


def _int_array(label, action, state, x, y, source=None):
    pins = [Pin("TargetArray", "int", container="Array", reference=True, const=action == "Length")]
    if action == "AddUnique":
        pins.extend((Pin("NewItem", "int", reference=True, const=True), Pin("ReturnValue", "int", output=True)))
    if action == "Length":
        pins.append(Pin("ReturnValue", "int", output=True))
    node = _call(label, ARRAY_LIBRARY, "Array_" + action, x, y, pins, pure=action == "Length")
    node.kind = "K2Node_CallArrayFunction"
    state.connect(state.pins[0].name, node, "TargetArray")
    if source:
        source[0].connect(source[1], node, "NewItem")
    return node


def _binary(label, owner, operation, a, b, kind, x, y):
    result = kind if operation in ("Add_FloatFloat", "Subtract_FloatFloat") else "bool"
    def operand(name, source):
        defaults = {"int": "0", "byte": "0", "float": "0.0", "bool": "false"}
        return Pin(name, kind, default=source if isinstance(source, str) else None, auto_default=defaults.get(kind))
    node = _call(label, owner, operation, x, y,
                 [operand("A", a), operand("B", b), Pin("ReturnValue", result, output=True)], pure=True)
    for name, source in (("A", a), ("B", b)):
        if isinstance(source, tuple):
            source[0].connect(source[1], node, name)
    return node


def _get_json(label, kind, key, source, x, y, index=None):
    names = {"JsonObject": JSON + "Object", "JsonArray": JSON + "Array"}
    category = {"Integer": "int", "String": "string", "Float": "float"}
    if kind in names:
        default = _object("Default", names[kind])
        result = _object("ReturnValue", names[kind], output=True)
    else:
        default = Pin("Default", category[kind], default={"Integer": "-1", "Float": "0.0", "String": ""}[kind])
        result = Pin("ReturnValue", category[kind], output=True)
    if index is None:
        selector = Pin("Key", "string", default=key)
        source_name, source_class, prefix = "JsonObject", JSON + "Object", "Object"
    else:
        selector = Pin("Index", "int", default=str(index), auto_default="0")
        source_name, source_class, prefix = "JsonArray", JSON + "Array", "Array"
    node = _call(label, JSON_LIBRARY, prefix + "_GetAs" + kind + "OrDefault", x, y,
                 [_object(source_name, source_class), selector, default, result], pure=True)
    source[0].connect(source[1], node, source_name)
    return node


def _obj_eq(label, a, b, x, y):
    node = _call(label, MATH, "EqualEqual_ObjectObject", x, y,
                 [_object("A", OBJECT), _object("B", OBJECT), _bool()], pure=True)
    a[0].connect(a[1], node, "A")
    b[0].connect(b[1], node, "B")
    return node


def _real_time(label, x, y):
    return _call(label, GAMEPLAY, "GetRealTimeSeconds", x, y,
                 [_world(), Pin("ReturnValue", "float", output=True)], pure=True)


def _alive(label, actor, x, y):
    dead = _call(label + "Dead", MW + "MWBlueprintUtils", "IsDead", x, y,
                 [_object("Actor", ACTOR), _bool()], pure=True)
    actor[0].connect(actor[1], dead, "Actor")
    alive = _not(label + "Alive", x + 240, y)
    dead.connect("ReturnValue", alive, "A")
    return dead, alive


def _arm_release(nodes, bound):
    from stage1_order_timing_blueprint import REPLY_WINDOW_SECONDS

    named = {node.name: node for node in nodes}
    reset = _map("C3ClearReleaseRefs", "Clear", 6030, 2100)
    pc = _map("C3BindIssuingController", "Add", 6280, 2100, -1, (named["C3RosterController"], "ReturnValue"))
    pawn = _map("C3BindIssuingPawn", "Add", 6540, 2100, -2, (named["C3IssuingPawn"], "ReturnValue"))
    member = _map("C3RememberMemberPawn", "Add", 10000, 840,
                  (named["C3BoundId"], "SquadMemberId"), (named["C3BindMech"], "AsMWMech"))
    for item in (reset, pc, pawn, member):
        bound.connect("Variable", item, "TargetMap")
    _insert(named["C3RosterGuard"], "then", named["C3BindingsCreate"], [reset, pc, pawn])
    _insert(named["C3BindingEquipment"], "then_2", named["C3AddBinding"], [member])
    time = _real_time("C3ArmedTime", 10800, 2740)
    deadline = _binary("C3Expiry", MATH, "Add_FloatFloat", (time, "ReturnValue"), REPLY_WINDOW_SECONDS, "float", 11050, 2740)
    store_deadline = _state("C3StoreDeadline", DEADLINE, 11100, 2200, set_value=True)
    store_pending = _variable("C3ArmPending", "Set", PENDING, 11400, 2200)
    deadline.connect("ReturnValue", store_deadline, DEADLINE)
    named["C3SnapshotCommitUtterance"].connect(UTTERANCE, store_pending, PENDING)
    _insert(named["C3CommitStored"], "then", named["C3CommitClose"], [store_deadline, store_pending])
    return [reset, pc, pawn, member, time, deadline, store_deadline, store_pending]


def _normalized_match(label, actual, field, x, y):
    replace = _call(label + "Digits", STRINGS, "Replace", x, y,
                    [Pin("SourceString", "string"), Pin("From", "string", default="-"),
                     Pin("To", "string", default=""), Pin("ReturnValue", "string", output=True)], pure=True)
    upper = _call(label + "Upper", STRINGS, "ToUpper", x + 250, y,
                  [Pin("SourceString", "string"), Pin("ReturnValue", "string", output=True)], pure=True)
    expected = _variable(label + "Expected", "Get", field, x + 280, y + 100)
    equal = _binary(label + "Equal", STRINGS, "EqualEqual_StrStr", (upper, "ReturnValue"), (expected, field),
                    "string", x + 500, y)
    actual.connect("ReturnValue", replace, "SourceString")
    replace.connect("ReturnValue", upper, "SourceString")
    return equal, [replace, upper, expected, equal]


def _guards(prefix, tests, x, y):
    nodes = []
    for index, test in enumerate(tests):
        branch = _branch(prefix + str(index), x + 240 * index, y)
        test.connect("ReturnValue", branch, "Condition")
        if nodes:
            _link(nodes[-1], branch)
        nodes.append(branch)
    return nodes


def _response_reader():
    pending = _variable("C3PollingToken", "Get", PENDING, 1400, 3890)
    has_token = _is_nonempty("C3HasPending", 1610, 3890)
    pending.connect(PENDING, has_token, "A")
    alive = _branch("C3Poll", 1800, 3670)
    has_token.connect("ReturnValue", alive, "Condition")
    now = _real_time("C3Now", 1810, 4010)
    deadline = _state("C3CurrentDeadline", DEADLINE, 1810, 4170)
    time_remaining = _binary("C3BeforeDeadline", MATH, "Less_FloatFloat", (now, "ReturnValue"),
                             (deadline, DEADLINE), "float", 2060, 4010)
    expiry = _branch("C3ExpiryGate", 2070, 3670)
    time_remaining.connect("ReturnValue", expiry, "Condition")
    expired = _variable("C3ExpirePending", "Set", PENDING, 2380, 3520, default="")
    _link(alive, expiry)
    _link(expiry, expired, "else")
    saved = _call("C3ResponseSaved", SYSTEM, "GetProjectSavedDirectory", 2250, 3900,
                  [Pin("ReturnValue", "string", output=True)], pure=True)
    path = _concat("C3ResponsePath", 2520, 3920, b="C3Voice/response.json")
    read = _call("C3ReadResponse", VICTORY, "LoadStringFromFile", 2690, 3670,
                 [Pin("FullFilePath", "string"), Pin("Result", "string", output=True), _bool()])
    file_ready = _branch("C3ResponseFileReady", 3000, 3670)
    parse = _call("C3ParseResponse", JSON_LIBRARY, "Json_ParseJsonString", 3300, 3670,
                  [Pin("JsonString", "string"), _object("ReturnJsonObjectValue", JSON + "Object", output=True),
                   _object("ReturnJsonArrayValue", JSON + "Array", output=True)])
    parse.pins = [p for p in parse.pins if p.name != "then"]
    parse.pins.extend(Pin(name, "exec", output=True) for name in ("FoundObject", "FoundArray", "StringIsEmpty", "UnableToParse"))
    outer = (parse, "ReturnJsonObjectValue")
    version = _get_json("C3ResponseVersion", "Integer", "version", outer, 3500, 3930)
    same_version = _binary("C3ExpectedVersion", MATH, "EqualEqual_IntInt", (version, "ReturnValue"), "2", "int", 3780, 3930)
    session = _get_json("C3ResponseSession", "String", "session", outer, 3500, 4150)
    utterance = _get_json("C3ResponseUtterance", "String", "utterance", outer, 3500, 4400)
    session_ok, session_nodes = _normalized_match("C3CheckSession", session, SESSION, 3770, 4150)
    utterance_ok, utterance_nodes = _normalized_match("C3CheckUtterance", utterance, PENDING, 3770, 4400)
    checked = _guards("C3MatchResponse", [same_version, session_ok, utterance_ok], 4540, 3670)
    consume = _variable("C3ConsumePending", "Set", PENDING, 5320, 3670, default="")
    resolution = _get_json("C3Resolution", "JsonObject", "resolution", outer, 4810, 4780)
    plan = _get_json("C3ResponsePlan", "JsonObject", "plan", (resolution, "ReturnValue"), 5140, 4780)
    saved.connect("ReturnValue", path, "A")
    path.connect("ReturnValue", read, "FullFilePath")
    read.connect("Result", parse, "JsonString")
    read.connect("ReturnValue", file_ready, "Condition")
    _link(expiry, read)
    _link(read, file_ready)
    _link(file_ready, parse)
    _link(parse, checked[0], "FoundObject")
    _link(checked[-1], consume)
    return alive, consume, plan, session, utterance, [
        pending, has_token, alive, now, deadline, time_remaining, expiry, expired, saved, path, read, file_ready,
        parse, version, same_version, session, utterance, *session_nodes, *utterance_nodes, *checked, consume,
        resolution, plan]


def _dispatch_order(consume, plan, bound, target_memory, ground, waypoints, escort, trace):
    kind = _get_json("C3OrderKind", "String", "orderClass", (plan, "ReturnValue"), 5520, 4780)
    modes = [
        _binary("C3Is" + tag, STRINGS, "EqualEqual_StrStr", (kind, "ReturnValue"), value,
                "string", 5820, 4740 + index * 130)
        for index, (tag, value) in enumerate((
            ("Follow", "followOrder"), ("Fire", "toggleHoldFireWeaponsFreeOrder"), ("ECM", "toggleECMMode"),
            ("Attack", "attackOrder"), ("Move", "goToLocationOrder"), ("CloseSelector", "closeLanceSelector"),
            ("Escort", "escortOrder"), ("HoldPosition", "holdPositionOrder"),
        ))
    ]
    nonfollow = _binary("C3IsEquipmentOrFire", MATH, "BooleanOR", (modes[1], "ReturnValue"),
                        (modes[2], "ReturnValue"), "bool", 6110, 4740)
    local_action = _binary("C3IsModeOrSelector", MATH, "BooleanOR", (nonfollow, "ReturnValue"),
                           (modes[5], "ReturnValue"), "bool", 6390, 4590)
    attack_or_follow = _binary("C3IsAttackOrFollow", MATH, "BooleanOR", (modes[0], "ReturnValue"),
                               (modes[3], "ReturnValue"), "bool", 6170, 4890)
    jobs = _binary("C3IsJobOrder", MATH, "BooleanOR", (attack_or_follow, "ReturnValue"),
                   (modes[4], "ReturnValue"), "bool", 6420, 5070)
    basic = _binary("C3SupportedBasicOrder", MATH, "BooleanOR", (jobs, "ReturnValue"),
                    (local_action, "ReturnValue"), "bool", 6650, 4740)
    extended = _binary("C3ExtendedOrder", MATH, "BooleanOR", (modes[6], "ReturnValue"),
                       (modes[7], "ReturnValue"), "bool", 6650, 4930)
    supported = _binary("C3SupportedOrder", MATH, "BooleanOR", (basic, "ReturnValue"),
                        (extended, "ReturnValue"), "bool", 6940, 4740)
    info = _get_json("C3ResponseOrderInfo", "JsonObject", "orderInfo", (plan, "ReturnValue"), 5520, 4940)
    ids = _get_json("C3ResponseRecipients", "JsonArray", "orderRecipients", (info, "ReturnValue"), 5830, 4940)
    size = _call("C3ResponseSize", JSON_LIBRARY, "Array_Length", 6110, 4940,
                 [_object("JsonArray", JSON + "Array"), Pin("ReturnValue", "int", output=True)], pure=True)
    ids.connect("ReturnValue", size, "JsonArray")
    minimum = _binary("C3HasRecipients", MATH, "Greater_IntInt", (size, "ReturnValue"), "0", "int", 6430, 4940)
    maximum = _binary("C3HasAtMostThree", MATH, "Less_IntInt", (size, "ReturnValue"), "4", "int", 6430, 5110)
    controller = _call("C3DispatchController", MW + "MWBlueprintUtils", "GetLocalController", 5620, 5220,
                       [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
    pawn = _call("C3DispatchPawn", GAMEPLAY, "GetPlayerPawn", 5620, 5390,
                 [_world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", PAWN, output=True)], pure=True)
    expected_pc = _map("C3ExpectedController", "Find", 5800, 5380, -1)
    expected_pawn = _map("C3ExpectedIssuer", "Find", 5800, 5590, -2)
    pc_current = _obj_eq("C3UnchangedController", (expected_pc, "Value"), (controller, "ReturnValue"), 6150, 5380)
    pawn_current = _obj_eq("C3UnchangedPawn", (expected_pawn, "Value"), (pawn, "ReturnValue"), 6150, 5600)
    for previous in (expected_pc, expected_pawn):
        bound.connect("Variable", previous, "TargetMap")
    issuer_dead, issuer_alive = _alive("C3CurrentIssuer", (pawn, "ReturnValue"), 6100, 5810)
    validated = _guards("C3AuthorizeOrder", [supported, expected_pc, pc_current,
                                            expected_pawn, pawn_current, issuer_alive], 5580, 3670)
    _link(consume, validated[0])
    selector = _branch("C3IsSelectorAction", 6980, 3480)
    modes[5].connect("ReturnValue", selector, "Condition")
    _link(validated[-1], selector)
    recipient_count = _guards("C3AuthorizeRecipientCount", [minimum, maximum], 7240, 3400)
    _link(selector, recipient_count[0], "else")
    selector_nodes = _close_selector(selector, controller, ids, size)
    filtered = _filtered_recipients()
    nodes, ready, recipients = _check_live_recipients(controller, bound, ids, size, filtered, plan, modes)
    _link(recipient_count[-1], ready)
    escort_route = _branch("C3RouteEscort", 8790, 5870)
    modes[6].connect("ReturnValue", escort_route, "Condition")
    _link(nodes[-1], escort_route)
    hold_route = _branch("C3RouteHoldPosition", 9060, 5870)
    modes[7].connect("ReturnValue", hold_route, "Condition")
    _link(escort_route, hold_route, "else")
    post_nodes = _stock_orders(hold_route, controller, pawn, recipients, filtered, modes,
                               info, plan, target_memory, ground, waypoints, trace)
    escort_nodes = escort.assign(escort_route, controller, pawn, recipients, filtered, info, bound)
    hold_nodes = _hold_position(hold_route, controller, pawn, recipients, bound)
    return [kind, *modes, nonfollow, local_action, attack_or_follow, jobs, basic, extended, supported, info, ids, size, minimum, maximum, controller, pawn,
            expected_pc, expected_pawn, pc_current, pawn_current, issuer_dead, issuer_alive,
            *validated, selector, *recipient_count, *selector_nodes, filtered, *nodes, escort_route, hold_route,
            *post_nodes, *escort_nodes, *hold_nodes]


def _hold_position(entry, controller, pawn, recipients, bound):
    x, y = 10900, 9200
    loop = _foreach("C3HoldPositionRecipients", None, x, y, category="int")
    entry.connect("then", loop, "Exec")
    recipients.connect(RECIPIENTS, loop, "Array")
    slot = (loop, "Array Element")
    binding = _map("C3HoldPositionMember", "Find", x + 260, y + 350, slot)
    bound.connect("Variable", binding, "TargetMap")
    position = _location("C3HoldPositionCurrentPoint", (binding, "Value"), x + 540, y + 350)
    projected = _project("C3HoldPositionNavPoint", (position, "ReturnValue"), "2000, 2000, 2000", x + 800, y + 350)
    valid = _guards("C3HoldPositionAvailable", [binding, projected], x + 280, y)
    _link(loop, valid[0], "LoopBody")
    single = Node("C3HoldPositionOnePilot", "K2Node_MakeArray", x + 1100, y + 300,
                  [Pin("Array", "int", output=True, container="Array"), Pin("[0]", "int")], ("NumInputs=1",))
    loop.connect("Array Element", single, "[0]")
    context = _location_context("C3HoldPositionContext", pawn, (projected, "ProjectedLocation"), x + 1350, y + 340)
    post = _stock_post("GoToLocationOrder", (valid[-1], "then"), controller, context, single,
                       x + 1700, y, suffix="HoldPosition")
    return [loop, binding, position, projected, *valid, single, context, *post]


def _close_selector(entry, controller, ids, size):
    has_array = _valid("C3SelectorRecipientField", 7220, 2890)
    ids.connect("ReturnValue", has_array, "Object")
    empty = _binary("C3SelectorHasNoRecipients", MATH, "EqualEqual_IntInt", (size, "ReturnValue"), "0", "int", 7480, 2890)
    allowed = _guards("C3AuthorizeSelector", [has_array, empty], 7220, 2650)
    _link(entry, allowed[0])
    widgets = _call("C3FindKeyboardSelectors", WIDGET_LIBRARY, "GetAllWidgetsOfClass", 7720, 2650,
                    [_world(), _object("FoundWidgets", USER_WIDGET, container="Array", output=True),
                     Pin("WidgetClass", "class", value_class=USER_WIDGET, default_object=LANCE_STATUS),
                     Pin("TopLevelOnly", "bool", default="false", auto_default="true")])
    _link(allowed[-1], widgets)
    count = _call("C3CountKeyboardSelectors", ARRAY_LIBRARY, "Array_Length", 7990, 2880,
                  [_object("TargetArray", USER_WIDGET, container="Array", reference=True, const=True),
                   Pin("ReturnValue", "int", output=True)], pure=True)
    count.kind = "K2Node_CallArrayFunction"
    widgets.connect("FoundWidgets", count, "TargetArray")
    one = _binary("C3OneKeyboardSelector", MATH, "EqualEqual_IntInt", (count, "ReturnValue"), "1", "int", 8260, 2880)
    unique, = _guards("C3RequireUniqueSelector", [one], 8050, 2650)
    _link(widgets, unique)
    loop = _foreach("C3GetKeyboardSelector", USER_WIDGET, 8310, 2650)
    unique.connect("then", loop, "Exec")
    widgets.connect("FoundWidgets", loop, "Array")
    cast = _cast_actor("C3KeyboardSelector", LANCE_STATUS, 8580, 2650)
    result = "AsLanceStatusWidget_C"
    cast.properties = ('TargetType=WidgetBlueprintGeneratedClass\'"{}"\''.format(LANCE_STATUS),)
    next(pin for pin in cast.pins if pin.name == result).subcategory_type = "WidgetBlueprintGeneratedClass"
    loop.connect("LoopBody", cast, "execute")
    loop.connect("Array Element", cast, "Object")
    owner = _call("C3KeyboardSelectorOwner", USER_WIDGET, "GetOwningPlayer", 8890, 2880,
                  [_object("ReturnValue", "/Script/Engine.PlayerController", output=True)], pure=True, instance=True)
    cast.connect(result, owner, "self")
    owned = _obj_eq("C3KeyboardSelectorIsLocal", (owner, "ReturnValue"), (controller, "ReturnValue"), 9160, 2880)
    opened = _property("C3IsLanceSelectorOpen", LANCE_STATUS, "bIsOrderWindowOpen",
                       Pin("bIsOrderWindowOpen", "bool", output=True), 8890, 3140)
    opened.properties = tuple(prop.replace("MemberParent=Class'", "MemberParent=WidgetBlueprintGeneratedClass'") for prop in opened.properties)
    opened.pins[0].subcategory_type = "WidgetBlueprintGeneratedClass"
    cast.connect(result, opened, "self")
    local = _branch("C3IsLocalSelector", 8890, 2650)
    owned.connect("ReturnValue", local, "Condition")
    open_gate = _branch("C3OpenSelector", 9130, 2650)
    opened.connect("bIsOrderWindowOpen", open_gate, "Condition")
    _link(cast, local)
    _link(local, open_gate)
    close = _call("C3CloseStockSelector", LANCE_STATUS, "CloseOrderWindow", 9420, 2650, [], instance=True)
    close.properties = tuple(prop.replace("MemberParent=Class'", "MemberParent=WidgetBlueprintGeneratedClass'") for prop in close.properties)
    next(pin for pin in close.pins if pin.name == "self").subcategory_type = "WidgetBlueprintGeneratedClass"
    cast.connect(result, close, "self")
    _link(open_gate, close)
    return [has_array, empty, *allowed, widgets, count, one, unique, loop, cast, owner, owned, opened, local, open_gate, close]


def _check_live_recipients(controller, bound, ids, size, filtered, plan, modes):
    squad = _property("C3DispatchSquad", PLAYER, "Squad", _object("Squad", MW + "MWSquad", output=True), 6960, 3950)
    display = _call("C3DispatchDisplay", MW + "MWSquad", "GetSquadDisplayInfo", 7230, 3950,
                    [_object("ReturnValue", MW + "MWSquadDisplayInfo", output=True)], pure=True, instance=True)
    rows = _call("C3DispatchRows", MW + "MWSquadDisplayInfo", "GetAllMemberDisplayInfo", 7490, 3950,
                 [_object("ReturnValue", MEMBER, output=True, container="Array")], pure=True, instance=True)
    has_squad = _valid("C3DispatchSquadValid", 7170, 4140)
    has_display = _valid("C3DispatchDisplayValid", 7470, 4140)
    controller.connect("ReturnValue", squad, "self")
    squad.connect("Squad", has_squad, "Object")
    squad.connect("Squad", display, "self")
    display.connect("ReturnValue", has_display, "Object")
    display.connect("ReturnValue", rows, "self")
    live = _guards("C3DispatchCanRead", [has_squad, has_display], 6960, 3670)
    recipients = _state("C3SelectedRecipients", RECIPIENTS, 7420, 4440)
    clear = _int_array("C3ClearRecipients", "Clear", recipients, 7480, 3670)
    clear_filtered = _int_array("C3ClearModeRecipients", "Clear", filtered, 7720, 3670)
    loop = _foreach("C3SelectLiveRows", MEMBER, 7720, 3650)
    _link(live[-1], clear)
    _link(clear, clear_filtered)
    clear_filtered.connect("then", loop, "Exec")
    rows.connect("ReturnValue", loop, "Array")
    row_ok = _valid("C3DispatchRowValid", 8010, 3950)
    loop.connect("Array Element", row_ok, "Object")
    slot = _property("C3LiveSlot", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True), 8030, 4280)
    live_pawn = _property("C3LivePawn", MEMBER, "PlayerPawn", _object("PlayerPawn", PAWN, output=True), 8070, 4480)
    row_dead = _property("C3LiveDead", MEMBER, "SquadMemberDead", Pin("SquadMemberDead", "bool", output=True), 8090, 4680)
    for node in (slot, live_pawn, row_dead):
        loop.connect("Array Element", node, "self")
    expected = _map("C3CapturedMember", "Find", 8400, 4370, (slot, "SquadMemberId"))
    bound.connect("Variable", expected, "TargetMap")
    same_pawn = _obj_eq("C3SameMemberPawn", (expected, "Value"), (live_pawn, "PlayerPawn"), 8670, 4370)
    available = _valid("C3LivePawnValid", 8700, 4550)
    live_pawn.connect("PlayerPawn", available, "Object")
    known = _binary("C3ValidSlot", MATH, "Greater_IntInt", (slot, "SquadMemberId"), "0", "int", 8400, 4190)
    active = _not("C3LiveRowActive", 8430, 4670)
    row_dead.connect("SquadMemberDead", active, "A")
    is_dead, is_alive = _alive("C3MemberNow", (live_pawn, "PlayerPawn"), 8720, 4760)
    # The current controller also guards against mech switching and ejection.
    current_controller = _call("C3RecipientController", PAWN, "GetController", 8730, 4950,
                               [_object("ReturnValue", CONTROLLER, output=True)], pure=True, instance=True)
    controller_class = _call("C3RecipientControllerClass", GAMEPLAY, "GetObjectClass", 9000, 4950,
                             [_object("Object", OBJECT), Pin("ReturnValue", "class", output=True, value_class=OBJECT)],
                             pure=True)
    ai = _call("C3RecipientIsAI", MATH, "ClassIsChildOf", 9280, 4950,
               [Pin("TestClass", "class", value_class=OBJECT),
                Pin("ParentClass", "class", value_class=OBJECT, default_object=MW + "MWAIController"), _bool()], pure=True)
    live_pawn.connect("PlayerPawn", current_controller, "self")
    current_controller.connect("ReturnValue", controller_class, "Object")
    controller_class.connect("ReturnValue", ai, "TestClass")
    matching = []
    for index in range(3):
        item = _get_json("C3RequestedId" + str(index), "Integer", None, (ids, "ReturnValue"), 7430, 5380 + 160 * index, index=index)
        equal = _binary("C3SelectId" + str(index), MATH, "EqualEqual_IntInt", (item, "ReturnValue"),
                        (slot, "SquadMemberId"), "int", 7710, 5380 + 160 * index)
        matching.extend((item, equal))
    first = _binary("C3MatchFirstTwo", MATH, "BooleanOR", (matching[1], "ReturnValue"), (matching[3], "ReturnValue"), "bool", 7990, 5460)
    requested = _binary("C3RequestedSlot", MATH, "BooleanOR", (first, "ReturnValue"), (matching[5], "ReturnValue"), "bool", 8290, 5470)
    safe = _guards("C3SelectValid", [row_ok, known, requested, active, expected, same_pawn, available, is_alive, ai], 7980, 3650)
    _link(loop, safe[0], "LoopBody")
    add = _int_array("C3SaveRecipient", "AddUnique", recipients, 10400, 3650, (slot, "SquadMemberId"))
    _link(safe[-1], add)
    mode_filters = _filter_mode_recipient(add, live_pawn, current_controller, slot, filtered, plan, modes)
    count = _int_array("C3ValidatedRecipientCount", "Length", recipients, 7990, 6220)
    all_present = _binary("C3AllRecipientsLive", MATH, "EqualEqual_IntInt", (count, "ReturnValue"),
                          (size, "ReturnValue"), "int", 8260, 6220)
    confirmed = _branch("C3RecipientsConfirmed", 8560, 6000)
    all_present.connect("ReturnValue", confirmed, "Condition")
    _link(loop, confirmed, "Completed")
    return ([squad, display, rows, has_squad, has_display, *live, recipients, clear, clear_filtered, loop, row_ok, slot, live_pawn,
             row_dead, expected, same_pawn, available, known, active, is_dead, is_alive, current_controller, controller_class, ai,
             *matching, first, requested, *safe, add, *mode_filters, count, all_present, confirmed], live[0], recipients)


def _filter_mode_recipient(entry, pawn, controller, slot, filtered, plan, modes):
    fire_branch = _branch("C3FilterFire", 10680, 3650)
    ecm_branch = _branch("C3FilterEcm", 10680, 4200)
    modes[2].connect("ReturnValue", ecm_branch, "Condition")
    _link(entry, fire_branch)
    _link(fire_branch, ecm_branch, "else")

    ai = _cast_actor("C3ReadActiveAi", MW + "MWAIController", 10940, 3650)
    controller.connect("ReturnValue", ai, "Object")
    _link(fire_branch, ai)
    native = _call("C3LiveFireState", MW + "MWCombatControllerInterface", "K2_GetCombatTargetInteraction", 11220, 3850,
                   [Pin("ReturnValue", "byte", output=True, value_class=MW + "ECombatTargetInteraction",
                        subcategory_type="Enum")], pure=True, instance=True)
    ai.connect("AsMWAIController", native, "self")
    requested = _get_json("C3RequestedFireMode", "String", "requestedFireMode", (plan, "ReturnValue"), 10680, 4810)
    desired = [_binary("C3Wants" + label, STRINGS, "EqualEqual_StrStr", (requested, "ReturnValue"), mode,
                       "string", 10960, 4810 + 125 * i)
               for i, (label, mode) in enumerate((("HoldFire", "holdFire"), ("WeaponsFree", "weaponsFree"), ("Toggle", "")))]
    defense = _binary("C3DefendWeaponsFree", MATH, "BooleanAND", (modes[4], "ReturnValue"),
                      (desired[1], "ReturnValue"), "bool", 11240, 5130)
    sets_fire = _binary("C3SelectFireOrDefense", MATH, "BooleanOR", (modes[1], "ReturnValue"),
                        (defense, "ReturnValue"), "bool", 11470, 5130)
    sets_fire.connect("ReturnValue", fire_branch, "Condition")
    states = [_binary("C3Has" + label, MATH, "EqualEqual_ByteByte", (native, "ReturnValue"), value, "byte",
                      11520, 3810 + 120 * i)
              for i, (label, value) in enumerate((("HoldFire", "0"), ("WeaponsFree", "1")))]
    mismatch = [
        _binary("C3Needs" + label, MATH, "BooleanAND", (want, "ReturnValue"), (have, "ReturnValue"), "bool",
                11840, 4770 + 135 * i)
        for i, (label, want, have) in enumerate((("HoldFire", desired[0], states[1]), ("WeaponsFree", desired[1], states[0])))
    ]
    explicit = _binary("C3NeedsExplicitFireMode", MATH, "BooleanOR", (mismatch[0], "ReturnValue"),
                       (mismatch[1], "ReturnValue"), "bool", 12130, 4810)
    known = _binary("C3KnownFireState", MATH, "BooleanOR", (states[0], "ReturnValue"), (states[1], "ReturnValue"),
                    "bool", 11810, 3880)
    toggle = _binary("C3NativeFireToggle", MATH, "BooleanAND", (desired[2], "ReturnValue"),
                     (known, "ReturnValue"), "bool", 12130, 3980)
    change = _binary("C3NeedsFireOrder", MATH, "BooleanOR", (explicit, "ReturnValue"), (toggle, "ReturnValue"),
                     "bool", 12420, 4360)
    select_fire = _branch("C3SelectFirePilot", 12240, 3650)
    change.connect("ReturnValue", select_fire, "Condition")
    _link(ai, select_fire)
    add_fire = _int_array("C3SaveFireRecipient", "AddUnique", filtered, 12500, 3650, (slot, "SquadMemberId"))
    _link(select_fire, add_fire)

    mech = _cast_mech("C3ReadActiveEcmMech", 10940, 4200)
    pawn.connect("PlayerPawn", mech, "Object")
    _link(ecm_branch, mech)
    equipment, has, ecm_nodes = _ecm_probe("C3LiveEcm", mech, 11210, 4200)
    select_ecm = _branch("C3SelectEcmPilot", 12010, 4200)
    has.connect("ReturnValue", select_ecm, "Condition")
    _link(mech, equipment)
    _link(equipment, select_ecm)
    add_ecm = _int_array("C3SaveEcmRecipient", "AddUnique", filtered, 12280, 4200, (slot, "SquadMemberId"))
    _link(select_ecm, add_ecm)
    return [fire_branch, ecm_branch, ai, native, requested, *desired, defense, sets_fire, *states, *mismatch,
            explicit, known, toggle, change, select_fire, add_fire, mech, *ecm_nodes, select_ecm, add_ecm]


def _stock_orders(entry, controller, pawn, recipients, filtered, modes, info, plan, target_memory, ground, waypoints,
                  trace):
    mech = _cast_mech("C3StockIssuerMech", 8900, 6030)
    pawn.connect("ReturnValue", mech, "Object")
    _link(entry, mech, "else")
    context = stock_context("C3StockOrderContext", mech, 9140, 6220)
    attack = _branch("C3RouteAttack", 9100, 6010)
    modes[3].connect("ReturnValue", attack, "Condition")
    _link(mech, attack)
    move = _branch("C3RouteMove", 9120, 5700)
    modes[4].connect("ReturnValue", move, "Condition")
    _link(attack, move, "else")
    follow = _branch("C3RouteFollow", 9160, 6030)
    modes[0].connect("ReturnValue", follow, "Condition")
    _link(move, follow, "else")
    size = _int_array("C3ModeRecipientsCount", "Length", filtered, 9270, 6630)
    some = _binary("C3ModeHasRecipients", MATH, "Greater_IntInt", (size, "ReturnValue"), "0", "int", 9520, 6630)
    has_change = _branch("C3OnlyPostModeChanges", 9460, 6410)
    some.connect("ReturnValue", has_change, "Condition")
    _link(follow, has_change, "else")
    fire = _branch("C3RouteFireOrEcm", 9730, 6390)
    modes[1].connect("ReturnValue", fire, "Condition")
    _link(has_change, fire)
    return [mech, context, attack, move, follow, size, some, has_change, fire,
            *_post_attack(attack, controller, pawn, recipients, info, target_memory),
            *_post_move(move, controller, pawn, recipients, filtered, info, plan, ground, waypoints, trace),
            *_stock_post("FollowOrder", (follow, "then"), controller, context, recipients, 9830, 6000),
            *_stock_post("ToggleHoldFireWeaponsFreeOrder", (fire, "then"), controller, context, filtered, 10000, 6370),
            *_stock_post("ToggleECMMode", (fire, "else"), controller, context, filtered, 10000, 6800)]


def _post_attack(route, controller, pawn, recipients, info, target_memory):
    requested = _get_json("C3AttackOrderContext", "JsonObject", "orderContext", (info, "ReturnValue"), 11100, 6030)
    target_ref = _get_json("C3RequestedTarget", "JsonObject", "targetActor", (requested, "ReturnValue"), 11390, 6030)
    key = _get_json("C3RequestedTargetKey", "String", "id", (target_ref, "ReturnValue"), 11670, 6030)
    found = target_memory("C3FindCapturedTarget", "Find", 11950, 6240, (key, "ReturnValue"), None)
    match = _branch("C3TargetWasCaptured", 12150, 5900)
    found.connect("ReturnValue", match, "Condition")
    _link(route, match)
    target = (found, "Value")
    issuer = (pawn, "ReturnValue")
    first, last, live = living_enemy("C3BeforeAttack", target, issuer, 12400, 5900)
    _link(match, first)
    native = target_memory("C3RecallStockRequest", "Find", 12700, 6420, "$stock", None)
    stock = _obj_eq("C3WasStockTarget", (native, "Value"), target, 13000, 6420)
    camera = _call("C3DispatchCamera", GAMEPLAY, "GetPlayerCameraManager", 12590, 6640,
                   [_world(), Pin("PlayerIndex", "int", default="0"), _object("ReturnValue", CAMERA, output=True)], pure=True)
    camera_valid = _valid("C3DispatchCameraValid", 12820, 6650)
    camera.connect("ReturnValue", camera_valid, "Object")
    viewpoint = _call("C3DispatchViewpoint", CAMERA, "GetCameraLocation", 12820, 6830,
                      [vector("ReturnValue", output=True)], pure=True, instance=True)
    camera.connect("ReturnValue", viewpoint, "self")
    los = line_of_sight("C3StillInSight", controller, viewpoint, target, 13130, 6780)
    can_post = _binary("C3StockOrVisible", MATH, "BooleanOR", (stock, "ReturnValue"),
                       (los, "ReturnValue"), "bool", 13430, 6470)
    permit = _guards("C3FinishTargetCheck", [camera_valid, can_post], 13170, 5900)
    _link(last, permit[0])
    explicit = Node("C3ExplicitAttackContext", "K2Node_MakeStruct", 13520, 6170,
                    [struct_pin("MWSquadCommandOrderContext", CONTEXT, output=True),
                     _object("IssuerPawn", PAWN), _object("TargetActor", ACTOR)],
                    ('StructType=ScriptStruct\'"{}"\''.format(CONTEXT),
                     'ShowPinForProperties(0)=(PropertyName="IssuerPawn",bShowPin=True,bCanToggleVisibility=True)',
                     'ShowPinForProperties(1)=(PropertyName="TargetActor",bShowPin=True,bCanToggleVisibility=True)'))
    pawn.connect("ReturnValue", explicit, "IssuerPawn")
    found.connect("Value", explicit, "TargetActor")
    return [requested, target_ref, key, found, match, *live, native, stock, camera, camera_valid, viewpoint, los, can_post,
            *permit, explicit, *_stock_post("AttackOrder", (permit[-1], "then"), controller, explicit, recipients, 13800, 5900)]


def _post_move(route, controller, pawn, recipients, filtered, info, plan, ground, waypoints, trace):
    x, y = 11100, 5150
    captured = ground.find(x, y + 250)
    waypoint = _get_json("C3MoveWaypoint", "JsonObject", "waypoint", (plan, "ReturnValue"), x, y + 360)
    has_waypoint = _valid("C3MoveUsesWaypoint", x + 240, y + 350)
    waypoint.connect("ReturnValue", has_waypoint, "Object")
    mark = _get_json("C3RequestedWaypointMarker", "JsonObject", "marker", (waypoint, "ReturnValue"), x, y + 485)
    marker_id = _get_json("C3RequestedMarkerId", "String", "id", (mark, "ReturnValue"), x + 255, y + 485)
    label = _get_json("C3RequestedWaypointLabel", "String", "name", (waypoint, "ReturnValue"), x + 520, y + 490)
    ids = _get_json("C3MoveTraceRecipients", "JsonArray", "orderRecipients", (info, "ReturnValue"), x + 260, y + 810)
    context = _get_json("C3MoveOrderContext", "JsonObject", "orderContext", (info, "ReturnValue"), x + 260, y + 620)
    point = _get_json("C3RequestedMovePoint", "JsonObject", "targetLocation", (context, "ReturnValue"), x + 530, y + 620)
    point_exists = _valid("C3MoveHasCoordinates", x + 760, y + 600)
    point.connect("ReturnValue", point_exists, "Object")
    coordinate_check = _guards("C3MoveCoordinates", [point_exists], x, y)[0]
    _link(route, coordinate_check)
    waypoint_route = _branch("C3RouteWaypointMove", x + 260, y)
    has_waypoint.connect("ReturnValue", waypoint_route, "Condition")
    _link(coordinate_check, waypoint_route)
    permit_aim = _guards("C3PointedMove", [captured], x + 530, y)[0]
    _link(waypoint_route, permit_aim, "else")
    axes = [_get_json("C3RequestedMove" + axis, "Float", axis.lower(), (point, "ReturnValue"),
                      x + 820, y + 650 + index * 150) for index, axis in enumerate("XYZ")]
    request = _call("C3RequestedMoveVector", MATH, "MakeVector", x + 1070, y + 620,
                    [*(Pin(axis, "float") for axis in "XYZ"), vector("ReturnValue", output=True)], pure=True)
    for axis, read in zip("XYZ", axes):
        read.connect("ReturnValue", request, axis)
    named_ready, named_point, waypoint_nodes = waypoints.live(
        waypoint_route, (marker_id, "ReturnValue"), (label, "ReturnValue"), x, y - 1800)
    aim_nodes = _post_move_point("Pointed", permit_aim, captured, request, controller, pawn, recipients,
                                 trace, ids, "", x + 1380, y - 160)
    named_nodes = _post_move_point("Waypoint", named_ready, named_point, request, controller, pawn, recipients,
                                   trace, ids, (label, "ReturnValue"), x + 3570, y - 1800, defense_recipients=filtered)
    return [captured, waypoint, has_waypoint, mark, marker_id, label, ids, context, point, point_exists,
            coordinate_check, waypoint_route, permit_aim, *axes, request, *waypoint_nodes, *aim_nodes, *named_nodes]


def _location_context(name, pawn, location, x, y):
    context = Node(name, "K2Node_MakeStruct", x, y,
                    [struct_pin("MWSquadCommandOrderContext", CONTEXT, output=True),
                     _object("IssuerPawn", PAWN), vector("TargetLocation")],
                    ('StructType=ScriptStruct\'"{}"\''.format(CONTEXT),
                     'ShowPinForProperties(0)=(PropertyName="IssuerPawn",bShowPin=True,bCanToggleVisibility=True)',
                     'ShowPinForProperties(1)=(PropertyName="TargetLocation",bShowPin=True,bCanToggleVisibility=True)'))
    pawn.connect("ReturnValue", context, "IssuerPawn")
    location[0].connect(location[1], context, "TargetLocation")
    return context


def _post_move_point(kind, entry, captured, request, controller, pawn, recipients, trace, ids, waypoint,
                     x, y, defense_recipients=None):
    reachable, destination, checks = move_destination("C3" + kind + "Move", captured,
                                                       (request, "ReturnValue"), entry, x, y, waypoint=kind == "Waypoint")
    explicit = _location_context("C3" + kind + "MoveContext", pawn, destination, x + 740, y + 375)
    post = _stock_post("GoToLocationOrder", (reachable, "then"), controller, explicit,
                       recipients, x + 970, y + 160, suffix=kind)
    posted = (post[-1], "then")
    followups = []
    if defense_recipients is not None:
        both = sequence("C3WaypointPostActions", 2, x + 1640, y + 80)
        _link(post[-1], both)
        posted = (both, "then_1")
        followups.append(both)
    followups.extend(trace.schedule(kind, posted, destination, (ids, "ReturnValue"), waypoint,
                                    x + 1950, y + 850))
    if defense_recipients is None:
        return [*checks, explicit, *post, *followups]
    count = _int_array("C3DefenseModeCount", "Length", defense_recipients, x + 970, y + 560)
    some = _binary("C3DefenseNeedsWeaponsFree", MATH, "Greater_IntInt", (count, "ReturnValue"), "0", "int",
                   x + 1200, y + 560)
    arm = _branch("C3ArmWaypointDefense", x + 1500, y + 360)
    some.connect("ReturnValue", arm, "Condition")
    _link(both, arm, "then_0")
    return [*checks, explicit, *post, *followups, count, some, arm,
            *_stock_post("ToggleHoldFireWeaponsFreeOrder", (arm, "then"), controller, explicit,
                         defense_recipients, x + 1770, y + 360, suffix="WaypointDefense")]


def _stock_post(name, source, controller, context, recipients, x, y, suffix=""):
    context_type = MW + "MWSquadCommandOrderContext"
    info_type = MW + "MWSquadCommandOrderInfo"
    order_class = MW + "MWSquadCommandOrder"
    priority_type = MW + "EMWJobPriority"
    fields = ["Instigator", "OrderRecipients", "Priority", "bPersistent", "OrderContext"]
    show = tuple('ShowPinForProperties({})=(PropertyName="{}",bShowPin=True,bCanToggleVisibility=True)'.format(i, name)
                 for i, name in enumerate(fields))
    native = Node("C3" + name + suffix + "Info", "K2Node_MakeStruct", x + 260, y + 100,
                  [Pin("MWSquadCommandOrderInfo", "struct", output=True, value_class=info_type, subcategory_type="ScriptStruct"),
                   _object("Instigator", CONTROLLER), Pin("OrderRecipients", "int", container="Array"),
                   Pin("Priority", "byte", value_class=priority_type, subcategory_type="Enum",
                       default="EMWJobPriority::Medium"),
                   Pin("bPersistent", "bool", default="false"),
                   Pin("OrderContext", "struct", value_class=context_type, subcategory_type="ScriptStruct")],
                  ('StructType=ScriptStruct\'"{}"\''.format(info_type), *show))
    controller.connect("ReturnValue", native, "Instigator")
    recipients.connect(recipients.pins[0].name, native, "OrderRecipients")
    context_out = next(pin.name for pin in context.pins if pin.output and pin.category == "struct")
    context.connect(context_out, native, "OrderContext")
    order = STOCK_ORDER_DIR + name + "." + name + "_C"
    post = _call("C3Post" + name + suffix, PLAYER, "PostSquadOrderClass", x + 620, y,
                 [Pin("Class", "class", value_class=order_class, default_object=order),
                  Pin("SquadCommandOrderInfo", "struct", value_class=info_type, subcategory_type="ScriptStruct", reference=True, const=True)],
                 instance=True)
    _link(source[0], post, source[1])
    native.connect("MWSquadCommandOrderInfo", post, "SquadCommandOrderInfo")
    controller.connect("ReturnValue", post, "self")
    return [native, post]


def dispatch_graph(compiled_mailbox):
    from stage1_escort_blueprint import EscortRuntime
    from stage1_move_trace_blueprint import MoveJobTrace
    from stage1_order_timing_blueprint import OrderTiming
    from stage1_waypoint_hud_blueprint import WaypointHud, WIDGET

    bound = _persistent_map("C3BoundActors", "int", ACTOR, "object", 5350, 2280)
    targets = _persistent_map("C3CapturedTargets", "string", ACTOR, "object", 5350, 7010)
    locations = _persistent_map("C3CapturedLocations", "string", VECTOR, "struct", 5350, 7260)
    aliases = _persistent_map("C3WaypointAliases", "string", None, "string", 5350, 7520)
    widgets = _persistent_map("C3WaypointWidgets", "string", WIDGET, "object", 5350, 7780)
    move_samples = _persistent_map("C3PendingMoveSamples", "string", JSON + "Object", "object", 5350, 8050)

    def target_memory(name, action, x, y, key, actor):
        node = _map(name, action, x, y, key, actor, key_type="string")
        targets.connect("Variable", node, "TargetMap")
        return node

    def location_memory(name, action, x, y, key, value):
        node = _map(name, action, x, y, key, value, key_type="string", value_class=VECTOR, value_category="struct")
        locations.connect("Variable", node, "TargetMap")
        return node

    def alias_memory(name, action, x, y, key, value):
        node = _map(name, action, x, y, key, value, key_type="string", value_class=None, value_category="string")
        aliases.connect("Variable", node, "TargetMap")
        return node

    def widget_memory(name, action, x, y, key, value):
        node = _map(name, action, x, y, key, value, key_type="string", value_class=WIDGET)
        widgets.connect("Variable", node, "TargetMap")
        return node

    def move_memory(name, action, x, y, key, value):
        node = _map(name, action, x, y, key, value, key_type="string", value_class=JSON + "Object")
        move_samples.connect("Variable", node, "TargetMap")
        return node

    ground = GroundCapture(location_memory)
    waypoints = WaypointCapture(target_memory, location_memory, alias_memory)
    hud = WaypointHud(waypoints, widget_memory)
    escort = EscortRuntime()
    graph, nodes = release_nodes(
        bind_push_to_talk(compiled_mailbox),
        lambda controller, pawn: AttackCapture(controller, pawn, target_memory, ground, waypoints))
    arms = _arm_release(nodes, bound)
    poll, consume, plan, session, utterance, response = _response_reader()
    trace = MoveJobTrace(move_memory, (session, "ReturnValue"), (utterance, "ReturnValue"))
    orders = _dispatch_order(consume, plan, bound, target_memory, ground, waypoints, escort, trace)
    orders.extend(escort.attach_replacements(orders))
    from stage1_history_blueprint import attach_post_history
    orders.extend(attach_post_history(nodes, orders, bound, escort.replacement_tails))
    # Gameplay Tick already gates both key edges on a standalone cockpit.
    tick_sequence = _find_node(graph, 'Name="C3_CheckBothEdges"')
    pulse, pulse_nodes = escort.pulse()
    hud_tick, hud_nodes = hud.pulse()
    trace_tick, trace_nodes = trace.pulse()
    outputs = []
    for index, (node, name) in enumerate(((poll, "execute"), pulse, (hud_tick, "execute"),
                                          (trace_tick, "execute")), start=2):
        output = Pin("then_" + str(index), "exec", output=True)
        inp = next(pin for pin in node.pins if pin.name == name)
        output.links.append((node.name, inp))
        inp.links.append((tick_sequence.group(1), output))
        outputs.append(output.serialize())
    at = tick_sequence.end() - len("End Object")
    graph = graph[:at] + "\n".join(outputs) + "\n" + graph[at:]
    abandon = _variable("C3SupersedePending", "Set", PENDING, 2150, 390, default="")
    timing = OrderTiming((session, "ReturnValue"), (utterance, "ReturnValue"), response, orders)
    timing.attach_reply()
    press = timing.attach_release(nodes, arms, abandon)
    graph = _insert_after_marker(graph, "C3-ptt-pressed.txt", press, "then_1")
    appended = [*nodes, bound, targets, locations, aliases, widgets, move_samples, *arms, abandon,
                *response, *orders, *pulse_nodes, *hud_nodes, *hud.end_play(), *trace_nodes, *timing.nodes]
    return graph.rstrip() + "\n" + "\n".join(node.serialize() for node in appended) + "\n"
