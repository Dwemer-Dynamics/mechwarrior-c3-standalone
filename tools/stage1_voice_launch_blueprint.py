"""Start the bundled voice session host from the MW5 bridge."""

from stage1_blueprint import Node, Pin, SYSTEM, VICTORY, _bool, _branch, _call, _world
from stage1_mailbox_blueprint import _attach, _concat


PATHS = "/Script/Engine.BlueprintPathsLibrary"
VOICE_HOST = "Mods/MechWarriorC3/Speech/C3.Lifecycle.exe"


def voice_launch_graph(graph):
    y = -940
    standalone = _call("C3VoiceStandalone", SYSTEM, "IsStandalone", 3000, y + 200,
                       [_world(), _bool()], pure=True)
    local = _branch("C3VoiceLocalGame", 3240, y)
    standalone.connect("ReturnValue", local, "Condition")
    graph = _attach(graph, 'Name="C3MissionSetGuid"', local)

    project = _call("C3VoiceProjectDir", SYSTEM, "GetProjectDirectory", 3260, y + 350,
                    [Pin("ReturnValue", "string", output=True)], pure=True)
    relative = _concat("C3VoiceHostPath", 3500, y + 350, b=VOICE_HOST)
    absolute = _call("C3VoiceAbsolutePath", PATHS, "ConvertRelativePathToFull", 3750, y + 350,
                     [Pin("InPath", "string"), Pin("InBasePath", "string", default=""),
                      Pin("ReturnValue", "string", output=True)], pure=True)
    exists = _call("C3VoiceHostExists", PATHS, "FileExists", 4030, y + 180,
                   [Pin("InPath", "string"), _bool()], pure=True)
    present = _branch("C3VoiceHostPresent", 4270, y)
    local.connect("then", present, "execute")
    project.connect("ReturnValue", relative, "A")
    relative.connect("ReturnValue", absolute, "InPath")
    absolute.connect("ReturnValue", exists, "InPath")
    exists.connect("ReturnValue", present, "Condition")

    mode = Node("C3VoiceSessionArgs", "K2Node_MakeArray", 4280, y + 330,
                [Pin("Array", "string", output=True, container="Array"),
                 Pin("[0]", "string", default="game-session")], ("NumInputs=1",))
    launch = _call("C3VoiceLaunchHost", VICTORY, "VictoryCreateProc", 4540, y,
                   [Pin("FullPathOfProgramToRun", "string"),
                    Pin("CommandlineArgs", "string", container="Array"),
                    Pin("Detach", "bool", default="true", auto_default="false"),
                    Pin("Hidden", "bool", default="true", auto_default="false"),
                    Pin("Priority", "int", default="0", auto_default="0"),
                    Pin("OptionalWorkingDirectory", "string", default=""),
                    Pin("ProcessId", "int", output=True)])
    present.connect("then", launch, "execute")
    absolute.connect("ReturnValue", launch, "FullPathOfProgramToRun")
    mode.connect("Array", launch, "CommandlineArgs")
    nodes = (standalone, local, project, relative, absolute, exists, present, mode, launch)
    return graph + "\n".join(node.serialize() for node in nodes) + "\n"
