"""Generate the C3 Event Graph from source without an exported graph or clipboard."""

from stage1_blueprint import Node, Pin, _directory, _writer, input_graph
from stage1_dispatch_blueprint import dispatch_graph
from stage1_mailbox_blueprint import mailbox_graph
from stage1_voice_launch_blueprint import voice_launch_graph


BEGIN_PTT = "C3BeginPushToTalk"
RELEASE_PTT = "C3ReleasePushToTalk"


def _actor_event(name, event, y, pins=()):
    return Node(name, "K2Node_Event", 0, y, [Pin("then", "exec", output=True), *pins],
                ('EventReference=(MemberParent=Class\'"/Script/Engine.Actor"\',MemberName="{}")'.format(event),
                 "bOverrideFunction=True"))


def _ptt_event(edge, marker, y):
    # Both the cockpit edge and the callable event use the same bridge handler.
    name = BEGIN_PTT if edge == "Pressed" else RELEASE_PTT
    event = Node("C3Event" + edge, "K2Node_CustomEvent", 1100, y, [Pin("then", "exec", output=True)],
                 ('CustomFunctionName="{}"'.format(name),))
    event.connect("then", marker, "execute")
    return event


def generate_bridge_graph():
    start = _actor_event("C3BeginPlay", "ReceiveBeginPlay", 0)
    tick = _actor_event("C3Tick", "ReceiveTick", 432, [Pin("DeltaSeconds", "float", output=True)])
    directory = _directory(260, 160)
    directory.name = "C3StartupSavedDirectory"
    writer = _writer("C3_StartupMarker", 560, 0, "C3-bridge-started.txt", "MechWarrior C3 bridge initialized")
    start.connect("then", writer, "execute")
    directory.connect("ReturnValue", writer, "SaveDirectory")
    baseline = "\n".join(node.serialize() for node in (start, tick, directory, writer))
    return voice_launch_graph(dispatch_graph(mailbox_graph(input_graph(baseline, ptt_event=_ptt_event))))
