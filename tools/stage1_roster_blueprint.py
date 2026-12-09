"""Generate a release-time roster probe using the stock Lance Status data."""

import re

from stage1_blueprint import Node, Pin, SYSTEM, _bool, _branch, _call, _world, _writer
from stage1_mailbox_blueprint import _NODE, _PIN, _concat, _find_node


MW = "/Script/MechWarrior."
JSON = "/Script/LowEntryJson.LowEntryJson"
JSON_LIBRARY = JSON + "Library"
PLAYER = MW + "MWPlayerController"
SQUAD = MW + "MWSquad"
DISPLAY = MW + "MWSquadDisplayInfo"
MEMBER = MW + "MWSquadMemberDisplayInfo"
MACROS = "/Engine/EditorBlueprintResources/StandardMacros.StandardMacros"


def _object(name, cls, **kwargs):
    return Pin(name, "object", value_class=cls, **kwargs)


def _property(name, owner, field, out, x, y):
    reference = 'VariableReference=(MemberParent=Class\'"{}"\',MemberName="{}")'.format(owner, field)
    return Node(name, "K2Node_VariableGet", x, y, [_object("self", owner), out],
                (reference, "bIsPureGet=True"))


def _foreach(name, cls, x, y, category="object"):
    macro = ('MacroGraphReference=(MacroGraph=EdGraph\'"{}:ForEachLoop"\','
             'GraphBlueprint=Blueprint\'"{}"\',GraphGuid=99DBFD5540A796041F72A5A9DA655026)').format(
                 MACROS, MACROS)
    element_class = ',PinSubCategoryObject=Class\'"{}"\''.format(cls) if cls else ""
    resolved = ('ResolvedWildcardType=(PinCategory="{}"{},ContainerType=Array,bIsConst=True)').format(category, element_class)
    return Node(name, "K2Node_MacroInstance", x, y,
                [Pin("Exec", "exec"), Pin("Array", category, value_class=cls, container="Array", const=True),
                 Pin("LoopBody", "exec", output=True), Pin("Array Element", category, value_class=cls, output=True),
                 Pin("Array Index", "int", output=True), Pin("Completed", "exec", output=True)],
                (macro, resolved))


def _array(name, cls, count, x, y):
    return Node(name, "K2Node_MakeArray", x, y,
                [_object("Array", cls, output=True, container="Array")] +
                [_object("[{}]".format(index), cls) for index in range(count)],
                ("NumInputs=" + str(count),))


def _json_entry(name, value_type, pin, x, y):
    return _call("C3Entry" + name, JSON_LIBRARY, "ObjectEntry_Pure_CreateFrom" + value_type, x, y,
                 [Pin("Key", "string", default=name), pin,
                  _object("ReturnValue", JSON + "ObjectEntry", output=True)], pure=True)


def _pin(graph, node, name, output=False):
    for pin in _PIN.finditer(node.group(0)):
        if pin.group(2) == name and ('Direction="EGPD_Output"' in pin.group(0)) == output:
            return node.start() + pin.start(), node.start() + pin.end(), pin.group(1), pin.group(0)
    raise ValueError("Missing graph pin: " + name)


def _insert_after_marker(graph, marker_name, node, exit_name):
    marker = _find_node(graph, 'DefaultValue="{}"'.format(marker_name))
    left, right, marker_guid, marker_pin = _pin(graph, marker, "then", output=True)
    link = re.search(r"LinkedTo=\((\w+) ([A-F0-9]{32}),\)", marker_pin)
    if link is None:
        raise ValueError("Expected one connection from the input marker: " + marker_name)
    following = next(node for node in _NODE.finditer(graph) if node.group(1) == link.group(1))
    next_left, next_right, next_guid, next_pin = _pin(graph, following, "execute")
    if next_guid != link.group(2):
        raise ValueError("The input marker must connect to an execution input: " + marker_name)
    enter = next(pin for pin in node.pins if pin.name == "execute")
    exit_pin = next(pin for pin in node.pins if pin.name == exit_name)
    enter.links.append((marker.group(1), Pin("then", "exec", guid=marker_guid, output=True)))
    exit_pin.links.append((following.group(1), Pin("execute", "exec", guid=next_guid)))
    marker_rewritten = marker_pin.replace(link.group(1) + " " + next_guid, node.name + " " + enter.guid)
    next_rewritten = next_pin.replace(marker.group(1) + " " + marker_guid, node.name + " " + exit_pin.guid)
    if next_rewritten == next_pin:
        raise ValueError("The input execution links are not reciprocal: " + marker_name)
    edits = [(left, right, marker_rewritten), (next_left, next_right, next_rewritten)]
    for start, end, value in sorted(edits, reverse=True):
        graph = graph[:start] + value + graph[end:]
    return graph


def _insert_after_release(graph, sequence):
    return _insert_after_marker(graph, "C3-ptt-released.txt", sequence, "then_1")


def stock_roster_nodes():
    """Get the live display rows only when both the squad and display actor exist."""
    controller = _call("C3RosterController", MW + "MWBlueprintUtils", "GetLocalController", 4800, 1130,
                       [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
    squad = _property("C3RosterSquad", PLAYER, "Squad", _object("Squad", SQUAD, output=True), 5000, 1130)
    has_squad = _call("C3RosterHasSquad", SYSTEM, "IsValid", 5100, 970,
                     [_object("Object", "/Script/CoreUObject.Object"), _bool()], pure=True)
    squad_guard = _branch("C3RosterSquadGuard", 5300, 840)
    display = _call("C3RosterDisplay", SQUAD, "GetSquadDisplayInfo", 5300, 1130,
                    [_object("ReturnValue", DISPLAY, output=True)], pure=True, instance=True)
    rows = _call("C3RosterRows", DISPLAY, "GetAllMemberDisplayInfo", 5700, 1130,
                 [_object("ReturnValue", MEMBER, container="Array", output=True)], pure=True, instance=True)
    available = _call("C3RosterAvailable", SYSTEM, "IsValid", 5600, 970,
                      [_object("Object", "/Script/CoreUObject.Object"), _bool()], pure=True)
    guard = _branch("C3RosterGuard", 5900, 840)
    controller.connect("ReturnValue", squad, "self")
    squad.connect("Squad", has_squad, "Object")
    has_squad.connect("ReturnValue", squad_guard, "Condition")
    squad_guard.connect("then", guard, "execute")
    squad.connect("Squad", display, "self")
    display.connect("ReturnValue", available, "Object")
    available.connect("ReturnValue", guard, "Condition")
    display.connect("ReturnValue", rows, "self")
    return squad_guard, guard, controller, rows, [squad_guard, controller, squad, has_squad,
                                                  display, rows, available, guard]


def roster_probe_nodes():
    """Return a native roster writer. Keep the existing release cancellation while testing it."""
    _, guard, _, rows, roster = stock_roster_nodes()
    loop = _foreach("C3RosterLoop", MEMBER, 6440, 840)
    identifier = _property("C3RosterId", MEMBER, "SquadMemberId", Pin("SquadMemberId", "int", output=True), 6800, 1050)
    pilot = _property("C3RosterPilot", MEMBER, "PilotName", Pin("PilotName", "text", output=True), 6800, 1200)
    pilot_text = _call("C3RosterPilotText", "/Script/Engine.KismetTextLibrary", "Conv_TextToString", 7090, 1200,
                       [Pin("InText", "text"), Pin("ReturnValue", "string", output=True)], pure=True)
    dead = _property("C3RosterDead", MEMBER, "SquadMemberDead", Pin("SquadMemberDead", "bool", output=True), 6800, 1350)
    entries = [
        (_json_entry("squadMemberId", "Integer", Pin("Value", "int"), 7390, 1050), identifier, "SquadMemberId"),
        (_json_entry("pilotName", "String", Pin("Value", "string"), 7390, 1200), pilot_text, "ReturnValue"),
        (_json_entry("dead", "Boolean", Pin("Value", "bool"), 7390, 1350), dead, "SquadMemberDead"),
    ]
    empty = _array("C3RosterEmpty", JSON + "Object", 0, 5900, 1020)
    create = _call("C3RosterCreate", JSON_LIBRARY, "Array_CreateFromJsonObjectArray", 6160, 840,
                   [_object("Value", JSON + "Object", container="Array", reference=True, const=True),
                    _object("ReturnValue", JSON + "Array", output=True)])
    entry_array = _array("C3RosterMemberFields", JSON + "ObjectEntry", len(entries), 7680, 1120)
    row = _call("C3RosterMemberObject", JSON_LIBRARY, "Object_Pure_CreateFromObjectEntryArray", 7960, 1080,
                [_object("Array", JSON + "ObjectEntry", container="Array", reference=True, const=True),
                 _object("ReturnValue", JSON + "Object", output=True)], pure=True)
    add = _call("C3RosterAdd", JSON_LIBRARY, "Array_AddJsonObject", 8280, 840,
                [_object("JsonArray", JSON + "Array"), _object("Value", JSON + "Object")])
    encode = _call("C3RosterEncode", JSON_LIBRARY, "Array_Pure_ToJsonString", 7040, 1600,
                   [_object("JsonArray", JSON + "Array"), Pin("PrettyPrint", "bool", default="true", auto_default="true"),
                    Pin("ReturnValue", "string", output=True)], pure=True)
    saved = _call("C3RosterSaved", SYSTEM, "GetProjectSavedDirectory", 7040, 1740,
                  [Pin("ReturnValue", "string", output=True)], pure=True)
    folder = _concat("C3RosterFolder", 7340, 1740, b="C3Voice/")
    writer = _writer("C3RosterWrite", 7740, 1500, "release-roster.json", "")
    guard.connect("then", create, "execute")
    empty.connect("Array", create, "Value")
    create.connect("then", loop, "Exec")
    rows.connect("ReturnValue", loop, "Array")
    for item in (identifier, pilot, dead):
        loop.connect("Array Element", item, "self")
    pilot.connect("PilotName", pilot_text, "InText")
    for index, (entry, value, key) in enumerate(entries):
        value.connect(key, entry, "Value")
        entry.connect("ReturnValue", entry_array, "[{}]".format(index))
    entry_array.connect("Array", row, "Array")
    row.connect("ReturnValue", add, "Value")
    loop.connect("LoopBody", add, "execute")
    create.connect("ReturnValue", add, "JsonArray")
    create.connect("ReturnValue", encode, "JsonArray")
    loop.connect("Completed", writer, "execute")
    encode.connect("ReturnValue", writer, "SaveText")
    saved.connect("ReturnValue", folder, "A")
    folder.connect("ReturnValue", writer, "SaveDirectory")
    return [*roster, loop, identifier, pilot, pilot_text, dead,
            empty, create, *(entry for entry, _, _ in entries), entry_array, row, add, encode, saved, folder, writer]


def roster_graph(compiled_mailbox):
    """Run the stock roster probe before the existing release cancel."""
    graph = compiled_mailbox.replace("\r\n", "\n")
    if 'DefaultValue="release-roster.json"' in graph:
        raise ValueError("The graph already has a roster probe.")
    nodes = roster_probe_nodes()
    sequence = Node("C3RosterSequence", "K2Node_ExecutionSequence", 2140, 760,
                    [Pin("execute", "exec"), Pin("then_0", "exec", output=True), Pin("then_1", "exec", output=True)])
    sequence.connect("then_0", nodes[0], "execute")
    graph = _insert_after_release(graph, sequence)
    return graph.rstrip() + "\n" + "\n".join(node.serialize() for node in [sequence, *nodes]) + "\n"
