"""Generate the native release-time snapshot and local speech commit."""

from stage1_blueprint import GAMEPLAY, MATH, OBJECT, PAWN, SYSTEM, Node, Pin, _bool, _branch, _call, _world, _writer
from stage1_mailbox_blueprint import SESSION, STRINGS, UTTERANCE, _concat, _variable
from stage1_roster_blueprint import (
    JSON, JSON_LIBRARY, MEMBER, MW, _array, _foreach, _insert_after_release, _object, _property, stock_roster_nodes,
)


MECH = MW + "MWMech"
ECM_COMPONENT = MW + "MWECMComponent"
PERSONA = MW + "Persona"
PERSONA_COMPONENT = MW + "MWPersonaComponent"
TEXT = "/Script/Engine.KismetTextLibrary"


def _cast_actor(name, target, x, y):
    output = "As" + target.rsplit(".", 1)[-1]
    return Node(name, "K2Node_DynamicCast", x, y,
                [Pin("execute", "exec"), Pin("then", "exec", output=True), Pin("CastFailed", "exec", output=True),
                 _object("Object", OBJECT), _object(output, target, output=True),
                 Pin("bSuccess", "bool", output=True, hidden=True)],
                ('TargetType=Class\'"{}"\''.format(target),))


def _cast_mech(name="C3BindMech", x=7040, y=840):
    return _cast_actor(name, MECH, x, y)


def _valid(name, x, y):
    return _call(name, SYSTEM, "IsValid", x, y, [_object("Object", OBJECT), _bool()], pure=True)


def _not(name, x, y):
    return _call(name, MATH, "Not_PreBool", x, y, [Pin("A", "bool"), _bool()], pure=True)


def _is_nonempty(name, x, y):
    return _call(name, STRINGS, "NotEqual_StrStr", x, y, [Pin("A", "string"), Pin("B", "string"), _bool()], pure=True)


def _select_text(name, x, y, a=None, b=None):
    return _call(name, MATH, "SelectString", x, y,
                 [Pin("A", "string", default=a), Pin("B", "string", default=b), Pin("bPickA", "bool"),
                  Pin("ReturnValue", "string", output=True)], pure=True)


def _text_to_string(name, x, y):
    return _call(name, TEXT, "Conv_TextToString", x, y,
                 [Pin("InText", "text"), Pin("ReturnValue", "string", output=True)], pure=True)


def _trim(name, x, y):
    left = _call(name + "Leading", STRINGS, "Trim", x, y,
                 [Pin("SourceString", "string"), Pin("ReturnValue", "string", output=True)], pure=True)
    right = _call(name + "Trailing", STRINGS, "TrimTrailing", x + 220, y,
                  [Pin("SourceString", "string"), Pin("ReturnValue", "string", output=True)], pure=True)
    left.connect("ReturnValue", right, "SourceString")
    return left, right


def _persona_callsign():
    component = _property("C3PilotPersona", MECH, "PersonaComponent",
                          _object("PersonaComponent", PERSONA_COMPONENT, output=True), 7180, 1180)
    data = _call("C3PilotPersonaData", PERSONA_COMPONENT, "GetPersonaData", 7480, 1180,
                 [Pin("ReturnValue", "struct", value_class=PERSONA, subcategory_type="ScriptStruct", output=True)],
                 pure=True, instance=True)
    break_data = Node("C3PilotPersonaCallsign", "K2Node_BreakStruct", 7770, 1180,
                      [Pin("Persona", "struct", value_class=PERSONA, subcategory_type="ScriptStruct"),
                       Pin("Callsign", "text", output=True)],
                      ('StructType=ScriptStruct\'"{}"\''.format(PERSONA),
                       'ShowPinForProperties(0)=(PropertyName="Callsign",PropertyFriendlyName="Callsign",bShowPin=True,bCanToggleVisibility=True)'))
    as_string = _text_to_string("C3PersonaText", 8050, 1180)
    trim_left, trim_right = _trim("C3TrimCallsign", 8330, 1180)
    component.connect("PersonaComponent", data, "self")
    data.connect("ReturnValue", break_data, "Persona")
    break_data.connect("Callsign", as_string, "InText")
    as_string.connect("ReturnValue", trim_left, "SourceString")
    return component, trim_right, [component, data, break_data, as_string, trim_left, trim_right]


def _ecm_probe(prefix, mech, x, y):
    component = _property(prefix + "Component", MECH, "ECMComponent",
                          _object("ECMComponent", ECM_COMPONENT, output=True), x, y + 155)
    valid = _valid(prefix + "ComponentValid", x + 255, y + 155)
    has = _call(prefix + "HasEquipment", ECM_COMPONENT, "HasECM", x + 520, y + 155,
                [_bool()], pure=True, instance=True)
    guard = _branch(prefix + "Guard", x + 285, y)
    mech.connect("AsMWMech", component, "self")
    component.connect("ECMComponent", valid, "Object")
    component.connect("ECMComponent", has, "self")
    valid.connect("ReturnValue", guard, "Condition")
    return guard, has, [component, valid, has, guard]


def _json_field(prefix, key, data_type, value, x, y):
    category = {"String": "string", "Integer": "int", "Boolean": "bool", "Float": "float"}
    literal = value if isinstance(value, str) else None
    if data_type.startswith("Json"):
        pin = _object("Value", JSON + data_type[len("Json"):])
    else:
        default = {"Integer": "0", "Boolean": "false", "Float": "0.0"}.get(data_type)
        pin = Pin("Value", category[data_type], default=literal, auto_default=default)
    entry = _call(prefix + key, JSON_LIBRARY, "ObjectEntry_Pure_CreateFrom" + data_type, x, y,
                  [Pin("Key", "string", default=key), pin, _object("ReturnValue", JSON + "ObjectEntry", output=True)], pure=True)
    if isinstance(value, tuple):
        value[0].connect(value[1], entry, "Value")
    return entry


def _json_object(prefix, fields, x, y, pure=True):
    entries = [_json_field(prefix, key, data_type, value, x, y + 140 * index)
               for index, (key, data_type, value) in enumerate(fields)]
    array = _array(prefix + "Fields", JSON + "ObjectEntry", len(entries), x + 280, y)
    for index, entry in enumerate(entries):
        entry.connect("ReturnValue", array, "[{}]".format(index))
    create = "Object_Pure_CreateFromObjectEntryArray" if pure else "Object_CreateFromObjectEntryArray"
    obj = _call(prefix + "Object", JSON_LIBRARY, create, x + 520, y,
                [_object("Array", JSON + "ObjectEntry", container="Array", reference=True, const=True),
                 _object("ReturnValue", JSON + "Object", output=True)], pure=pure)
    array.connect("Array", obj, "Array")
    return obj, [*entries, array, obj]


def _identity(prefix, actor, x, y):
    path = _call(prefix + "Path", SYSTEM, "GetPathName", x - 250, y,
                 [_object("Object", OBJECT), Pin("ReturnValue", "string", output=True)], pure=True)
    actor[0].connect(actor[1], path, "Object")
    ref, nodes = _json_object(prefix, [("id", "String", (path, "ReturnValue")),
                                     ("generation", "Integer", "1")], x, y)
    return ref, [path, *nodes]


def _captured_lance(guard, rows):
    source = _array("C3BindingsEmpty", JSON + "Object", 0, 5920, 1010)
    lance = _call("C3BindingsCreate", JSON_LIBRARY, "Array_CreateFromJsonObjectArray", 6170, 840,
                  [_object("Value", JSON + "Object", container="Array", reference=True, const=True),
                   _object("ReturnValue", JSON + "Array", output=True)])
    loop = _foreach("C3BindingsLoop", MEMBER, 6450, 840)
    pawn = _property("C3BoundPawn", MEMBER, "PlayerPawn", _object("PlayerPawn", PAWN, output=True), 6700, 1100)
    row_valid = _valid("C3SquadMemberValid", 6650, 970)
    row_guard = _branch("C3SquadMemberGuard", 6740, 840)
    mech = _cast_mech()
    is_player = _call("C3PlayerPawn", PAWN, "IsPlayerControlled", 7260, 980, [_bool()], pure=True, instance=True)
    ai_guard = _branch("C3AIGuard", 7670, 840)
    component, callsign, persona = _persona_callsign()
    component_valid = _valid("C3ComponentExists", 7470, 1050)
    component_guard = _branch("C3PersonaGuard", 8040, 840)
    display_name = _property("C3FallbackPilot", MEMBER, "PilotName", Pin("PilotName", "text", output=True), 7500, 1450)
    display_text = _text_to_string("C3FallbackText", 7880, 1450)
    nonempty = _is_nonempty("C3HasCallsign", 8760, 1180)
    has_name = _branch("C3HasPersonaCallsign", 9060, 1220)
    identifier = _property("C3BoundId", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True), 8760, 1470)
    dead = _property("C3BoundDead", MEMBER, "SquadMemberDead", Pin("SquadMemberDead", "bool", output=True), 8760, 1620)
    operational = _not("C3BoundAlive", 9060, 1620)
    holding = _property("C3BoundHoldFire", MEMBER, "HoldFire", Pin("HoldFire", "bool", output=True), 8760, 1760)
    fire_mode = _select_text("C3BoundFireMode", 9060, 1760, a="holdFire", b="weaponsFree")
    ref, ref_nodes = _identity("C3LancePawn", (mech, "AsMWMech"), 8790, 1900)
    binding, binding_nodes = _json_object("C3Binding", [
        ("squadMemberId", "Integer", (identifier, "SquadMemberId")),
        ("callsign", "String", (display_text, "ReturnValue")),
        ("pawn", "JsonObject", (ref, "ReturnValue")),
        ("isAi", "Boolean", "true"),
        ("operational", "Boolean", (operational, "ReturnValue")),
        ("fireMode", "String", (fire_mode, "ReturnValue")),
        ("hasEcm", "Boolean", "false"),
    ], 9620, 1110, pure=False)
    checks = Node("C3BindingEquipment", "K2Node_ExecutionSequence", 10520, 840,
                  [Pin("execute", "exec"), *(Pin("then_" + str(i), "exec", output=True) for i in range(3))])
    set_name = _call("C3UsePersonaCallsign", JSON_LIBRARY, "Object_SetString", 11200, 720,
                     [_object("JsonObject", JSON + "Object"), Pin("Key", "string", default="callsign"),
                      Pin("Value", "string")])
    ecm_guard, has_ecm, ecm_nodes = _ecm_probe("C3BindingECM", mech, 10690, 1060)
    set_ecm = _call("C3WriteEcmAvailability", JSON_LIBRARY, "Object_SetBoolean", 11400, 1030,
                    [_object("JsonObject", JSON + "Object"), Pin("Key", "string", default="hasEcm"),
                     Pin("Value", "bool")])
    add = _call("C3AddBinding", JSON_LIBRARY, "Array_AddJsonObject", 11600, 840,
                [_object("JsonArray", JSON + "Array"), _object("Value", JSON + "Object")])
    guard.connect("then", lance, "execute")
    source.connect("Array", lance, "Value")
    lance.connect("then", loop, "Exec")
    rows.connect("ReturnValue", loop, "Array")
    loop.connect("Array Element", row_valid, "Object")
    row_valid.connect("ReturnValue", row_guard, "Condition")
    loop.connect("LoopBody", row_guard, "execute")
    row_guard.connect("then", mech, "execute")
    loop.connect("Array Element", pawn, "self")
    pawn.connect("PlayerPawn", mech, "Object")
    mech.connect("AsMWMech", is_player, "self")
    is_player.connect("ReturnValue", ai_guard, "Condition")
    mech.connect("then", ai_guard, "execute")
    mech.connect("AsMWMech", component, "self")
    component.connect("PersonaComponent", component_valid, "Object")
    component_valid.connect("ReturnValue", component_guard, "Condition")
    ai_guard.connect("else", binding, "execute")
    for item in (display_name, identifier, dead, holding):
        loop.connect("Array Element", item, "self")
    display_name.connect("PilotName", display_text, "InText")
    callsign.connect("ReturnValue", nonempty, "A")
    nonempty.connect("ReturnValue", has_name, "Condition")
    component_guard.connect("then", has_name, "execute")
    has_name.connect("then", set_name, "execute")
    binding.connect("ReturnValue", set_name, "JsonObject")
    callsign.connect("ReturnValue", set_name, "Value")
    dead.connect("SquadMemberDead", operational, "A")
    holding.connect("HoldFire", fire_mode, "bPickA")
    binding.connect("ReturnValue", add, "Value")
    lance.connect("ReturnValue", add, "JsonArray")
    binding.connect("then", checks, "execute")
    checks.connect("then_0", component_guard, "execute")
    checks.connect("then_1", ecm_guard, "execute")
    ecm_guard.connect("then", set_ecm, "execute")
    binding.connect("ReturnValue", set_ecm, "JsonObject")
    has_ecm.connect("ReturnValue", set_ecm, "Value")
    checks.connect("then_2", add, "execute")
    return loop, lance, [source, lance, loop, row_valid, row_guard, pawn, mech, is_player, ai_guard,
                         *persona, component_valid, component_guard, display_name, display_text, nonempty, has_name, set_name,
                         identifier, dead, operational, holding, fire_mode, *ref_nodes, *binding_nodes,
                         checks, *ecm_nodes, set_ecm, add]


def _commit(loop, lance, controller, capture_scene=None):
    player = _call("C3IssuingPawn", GAMEPLAY, "GetPlayerPawn", 6720, 2670,
                   [_world(), Pin("PlayerIndex", "int", default="0", auto_default="0"),
                    _object("ReturnValue", PAWN, output=True)], pure=True)
    instigator, instigator_nodes = _identity("C3Instigator", (controller, "ReturnValue"), 7190, 2390)
    issuer, issuer_nodes = _identity("C3Issuer", (player, "ReturnValue"), 7190, 2670)
    dead = _call("C3IssuerDead", MW + "MWBlueprintUtils", "IsDead", 7000, 2940,
                 [_object("Actor", "/Script/Engine.Actor"), _bool()], pure=True)
    alive = _not("C3IssuerAlive", 7270, 2940)
    empty = _array("C3EmptySnapshotArray", JSON + "Object", 0, 7150, 3120)
    empty_array = _call("C3SnapshotEmpty", JSON_LIBRARY, "Array_Pure_CreateFromJsonObjectArray", 7410, 3110,
                        [_object("Value", JSON + "Object", container="Array", reference=True, const=True),
                         _object("ReturnValue", JSON + "Array", output=True)], pure=True)
    scene = capture_scene(controller, player) if capture_scene else None
    if scene:
        reticle, contacts, reticle_nodes = scene.reticle, scene.contacts, []
    else:
        reticle, reticle_nodes = _json_object("C3Reticle", [], 7180, 3280)
        contacts = empty_array
    snapshot, snapshot_nodes = _json_object("C3Release", [
        ("instigator", "JsonObject", (instigator, "ReturnValue")),
        ("issuerPawn", "JsonObject", (issuer, "ReturnValue")),
        ("issuerOperational", "Boolean", (alive, "ReturnValue")),
        ("reticle", "JsonObject", (reticle, "ReturnValue")),
        ("contacts", "JsonArray", (contacts, "ReturnValue")),
        ("lance", "JsonArray", (lance, "ReturnValue")),
        ("navigation", "JsonArray", (empty_array, "ReturnValue")),
        ("waypoints", "JsonArray", ((scene.waypoints if scene else empty_array), "ReturnValue")),
    ], 8040, 2400, pure=scene is None)
    session = _variable("C3SnapshotCommitSession", "Get", SESSION, 8750, 2390)
    utterance = _variable("C3SnapshotCommitUtterance", "Get", UTTERANCE, 8750, 2540)
    envelope, envelope_nodes = _json_object("C3Commit", [
        ("version", "Integer", "2"),
        ("session", "String", (session, SESSION)),
        ("utterance", "String", (utterance, UTTERANCE)),
        ("phase", "String", "commit"),
        ("snapshot", "JsonObject", (snapshot, "ReturnValue")),
    ], 9050, 2370)
    encode = _call("C3CommitEncode", JSON_LIBRARY, "Object_Pure_ToJsonString", 10030, 2370,
                   [_object("JsonObject", JSON + "Object"),
                    Pin("PrettyPrint", "bool", default="false", auto_default="true"),
                    Pin("ReturnValue", "string", output=True)], pure=True)
    saved = _call("C3CommitSaved", SYSTEM, "GetProjectSavedDirectory", 9660, 2780,
                  [Pin("ReturnValue", "string", output=True)], pure=True)
    folder = _concat("C3CommitFolder", 10020, 2780, b="C3Voice/")
    writer = _writer("C3WriteCommit", 10400, 2240, "request.json", "")
    completed = _branch("C3CommitStored", 10730, 2240)
    clear = _variable("C3CommitClose", "Set", UTTERANCE, 10970, 2240, default="")
    player.connect("ReturnValue", dead, "Actor")
    dead.connect("ReturnValue", alive, "A")
    empty.connect("Array", empty_array, "Value")
    envelope.connect("ReturnValue", encode, "JsonObject")
    encode.connect("ReturnValue", writer, "SaveText")
    saved.connect("ReturnValue", folder, "A")
    folder.connect("ReturnValue", writer, "SaveDirectory")
    if scene:
        scene_nodes = scene.connect_commit(loop, snapshot, writer)
    else:
        loop.connect("Completed", writer, "execute")
        scene_nodes = []
    writer.connect("then", completed, "execute")
    writer.connect("ReturnValue", completed, "Condition")
    completed.connect("then", clear, "execute")
    return [player, *instigator_nodes, *issuer_nodes, dead, alive, empty, empty_array,
            *reticle_nodes, *scene_nodes, *snapshot_nodes,
            session, utterance, *envelope_nodes, encode, saved, folder, writer, completed, clear]


def release_nodes(compiled_mailbox, capture_scene=None):
    graph = compiled_mailbox.replace("\r\n", "\n")
    if 'DefaultValue="release-roster.json"' in graph or 'DefaultValue="commit"' in graph:
        raise ValueError("Start from the compiled begin/cancel mailbox graph.")
    start, ready, controller, rows, roster = stock_roster_nodes()
    loop, lance, bindings = _captured_lance(ready, rows)
    commit = _commit(loop, lance, controller, capture_scene)
    sequence = Node("C3ReleaseSequence", "K2Node_ExecutionSequence", 2140, 760,
                    [Pin("execute", "exec"), Pin("then_0", "exec", output=True), Pin("then_1", "exec", output=True)])
    token = _variable("C3OpenReleaseToken", "Get", UTTERANCE, 4430, 1160)
    has_token = _is_nonempty("C3OpenRelease", 4640, 1090)
    has_press = _branch("C3ReleaseForPress", 4850, 840)
    token.connect(UTTERANCE, has_token, "A")
    has_token.connect("ReturnValue", has_press, "Condition")
    sequence.connect("then_0", has_press, "execute")
    has_press.connect("then", start, "execute")
    graph = _insert_after_release(graph, sequence)
    return graph, [sequence, token, has_token, has_press, *roster, *bindings, *commit]


def release_graph(compiled_mailbox):
    """Replace the roster probe with native bindings and a version 2 commit."""
    graph, nodes = release_nodes(compiled_mailbox)
    return graph.rstrip() + "\n" + "\n".join(node.serialize() for node in nodes) + "\n"
