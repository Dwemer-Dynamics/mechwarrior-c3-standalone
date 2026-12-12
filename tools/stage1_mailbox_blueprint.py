"""Connect the stock cockpit input graph to C3's local speech mailbox."""

import re

from stage1_blueprint import Node, Pin, PUSH_TO_TALK_KEY, SYSTEM, _bool, _branch, _call, _writer


GUID = "/Script/Engine.KismetGuidLibrary"
GUID_STRUCT = "/Script/CoreUObject.Guid"
STRINGS = "/Script/Engine.KismetStringLibrary"
SESSION = "C3Session"
UTTERANCE = "C3Utterance"
_NODE = re.compile(r'^Begin Object Class=/Script/BlueprintGraph\.\w+ Name="([^"]+)"\n.*?^End Object$',
                   re.MULTILINE | re.DOTALL)
_PIN = re.compile(r'^   CustomProperties Pin \(PinId=([A-F0-9]{32}),PinName="([^"]+)",.*$', re.MULTILINE)


def _find_node(graph, search):
    matches = [node for node in _NODE.finditer(graph) if search in node.group(0)]
    if len(matches) != 1:
        raise ValueError("The Event Graph must contain one " + search)
    return matches[0]


def bind_push_to_talk(graph):
    """Set both input pins, including in clipboard graphs saved by earlier previews."""
    graph = graph.replace("\r\n", "\n")
    for action in ("Pressed", "Released"):
        node = _find_node(graph, f'Name="C3_Key{action}"')
        pins = [p for p in _PIN.finditer(node.group(0)) if p.group(2) == "Key"]
        if len(pins) != 1:
            raise ValueError("Expected one cockpit key input for " + action)
        pin = pins[0]
        line, count = re.subn(r'\bDefaultValue="(?:RightAlt|LeftAlt)"',
                              f'DefaultValue="{PUSH_TO_TALK_KEY}"', pin.group(0))
        if count != 1:
            raise ValueError("Unrecognized cockpit key input for " + action)
        start = node.start() + pin.start()
        graph = graph[:start] + line + graph[node.start() + pin.end():]
    return graph


def _attach(graph, search, new_node, output="then"):
    existing = _find_node(graph, search)
    pin = next((pin for pin in _PIN.finditer(existing.group(0))
                if pin.group(2) == output and 'Direction="EGPD_Output"' in pin.group(0)), None)
    if pin is None or "LinkedTo=" in pin.group(0):
        raise ValueError("The node must have one disconnected execution output: " + search)
    execute = next(item for item in new_node.pins if item.name == "execute")
    execute.links.append((existing.group(1), Pin(output, "exec", output=True, guid=pin.group(1))))
    link = "LinkedTo=({} {},),".format(new_node.name, execute.guid)
    line = pin.group(0).replace("PersistentGuid=", link + "PersistentGuid=", 1)
    start, end = existing.start() + pin.start(), existing.start() + pin.end()
    return graph[:start] + line + graph[end:]


def _variable(name, kind, value, x, y, default=None):
    reference = 'VariableReference=(MemberName="{}",bSelfContext=True)'.format(value)
    if kind == "Get":
        pins = [Pin(value, "string", output=True)]
        properties = (reference, "bIsPureGet=True")
    else:
        pins = [Pin("execute", "exec"), Pin("then", "exec", output=True), Pin(value, "string", default=default)]
        properties = (reference,)
    return Node(name, "K2Node_Variable" + kind, x, y, pins, properties)


def _guid_pin(name, output=False):
    return Pin(name, "struct", output=output, value_class=GUID_STRUCT, subcategory_type="ScriptStruct")


def _fresh_token(name, y, target_variable):
    guid = _call(name + "NewGuid", GUID, "NewGuid", 2250, y + 140,
                 [_guid_pin("ReturnValue", output=True)], pure=True)
    to_string = _call(name + "GuidText", GUID, "Conv_GuidToString", 2470, y + 140,
                      [_guid_pin("InGuid"), Pin("ReturnValue", "string", output=True)], pure=True)
    store = _variable(name + "SetGuid", "Set", target_variable, 2700, y)
    guid.connect("ReturnValue", to_string, "InGuid")
    to_string.connect("ReturnValue", store, target_variable)
    return guid, to_string, store


def _concat(name, x, y, a=None, b=None):
    return _call(name, STRINGS, "Concat_StrStr", x, y,
                 [Pin("A", "string", default=a), Pin("B", "string", default=b),
                  Pin("ReturnValue", "string", output=True)], pure=True)


def _request(name, phase, y, entry):
    get_session = _variable(name + "Session", "Get", SESSION, 2690, y + 160)
    get_utterance = _variable(name + "Utterance", "Get", UTTERANCE, 2690, y + 300)
    partial = _concat(name + "Header", 2900, y + 160, a='{"version":2,"session":"')
    next_field = _concat(name + "UtteranceField", 3150, y + 160, b='","utterance":"')
    attach_token = _concat(name + "AddUtterance", 3400, y + 160)
    finish = _concat(name + "AddPhase", 3650, y + 160, b='","phase":"' + phase + '"}')
    directory = _call(name + "SavedRoot", SYSTEM, "GetProjectSavedDirectory", 3190, y + 310,
                      [Pin("ReturnValue", "string", output=True)], pure=True)
    mailbox = _concat(name + "Mailbox", 3480, y + 310, b="C3Voice/")
    writer = _writer(name + "WriteRequest", 3900, y, "request.json", "")
    get_session.connect(SESSION, partial, "B")
    partial.connect("ReturnValue", next_field, "A")
    next_field.connect("ReturnValue", attach_token, "A")
    get_utterance.connect(UTTERANCE, attach_token, "B")
    attach_token.connect("ReturnValue", finish, "A")
    finish.connect("ReturnValue", writer, "SaveText")
    directory.connect("ReturnValue", mailbox, "A")
    mailbox.connect("ReturnValue", writer, "SaveDirectory")
    entry.connect("then", writer, "execute")
    return [get_session, get_utterance, partial, next_field, attach_token, finish, directory, mailbox, writer]


def mailbox_graph(compiled_input):
    """Add real version 2 begin and cancel requests to the verified cockpit input graph."""
    graph = compiled_input.replace("\r\n", "\n")
    if 'MemberName="ReceiveTick"' not in graph or '"C3Voice/"' in graph:
        raise ValueError("Copy the compiled C3 input probe before adding the speech mailbox.")
    startup = _fresh_token("C3Mission", -500, SESSION)
    press = _fresh_token("C3Press", 400, UTTERANCE)
    release = _branch("C3HasActiveRequest", 2630, 920)
    pending = _variable("C3ReleaseToken", "Get", UTTERANCE, 2230, 1100)
    nonempty = _call("C3TokenExists", STRINGS, "NotEqual_StrStr", 2450, 1080,
                     [Pin("A", "string"), Pin("B", "string", default=""), _bool()], pure=True)
    pending.connect(UTTERANCE, nonempty, "A")
    nonempty.connect("ReturnValue", release, "Condition")
    graph = _attach(graph, 'DefaultValue="C3-bridge-started.txt"', startup[-1])
    graph = _attach(graph, 'DefaultValue="C3-ptt-pressed.txt"', press[-1])
    graph = _attach(graph, 'DefaultValue="C3-ptt-released.txt"', release)
    start_request = _request("C3Begin", "begin", 400, press[-1])
    # Until the release-time snapshot is available, end this press without authorizing an order.
    cancel_request = _request("C3Cancel", "cancel", 920, release)
    clear = _variable("C3ClearUtterance", "Set", UTTERANCE, 4250, 920, default="")
    cancel_request[-1].connect("then", clear, "execute")
    # Loss of the cockpit can swallow the release edge. Cancel the active press
    # and forget any pending reply before allowing a new cockpit to consume it.
    lose = _branch("C3LostCockpit", 2140, 1560)
    graph = _attach(graph, 'Name="C3_CockpitBranch"', lose, "else")
    nonempty.connect("ReturnValue", lose, "Condition")
    abort = _request("C3Lost", "cancel", 1560, lose)
    abort[-1].connect("then", clear, "execute")
    wait = _variable("C3UnseatedPending", "Get", "C3Pending", 2140, 1830)
    check = _call("C3UnseatedHasReply", STRINGS, "NotEqual_StrStr", 2430, 1840,
                  [Pin("A", "string"), Pin("B", "string", default=""), _bool()], pure=True)
    wait.connect("C3Pending", check, "A")
    gate = _branch("C3CancelUnseated", 2710, 1820)
    check.connect("ReturnValue", gate, "Condition")
    lose.connect("else", gate, "execute")
    forget = _variable("C3AbandonUnseated", "Set", "C3Pending", 3040, 1820, default="")
    gate.connect("then", forget, "execute")
    nodes = [*startup, *press, pending, nonempty, release, *start_request, *cancel_request, clear,
             lose, *abort, wait, check, gate, forget]
    return graph.rstrip() + "\n" + "\n".join(node.serialize() for node in nodes) + "\n"
