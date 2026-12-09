"""Display the voice name beside the native mission indicator's destination."""

from stage1_attack_blueprint import _path, struct_pin, vector
from stage1_blueprint import GAMEPLAY, MATH, OBJECT, SYSTEM, Node, Pin, _bool, _branch, _call, _world
from stage1_release_blueprint import _valid
from stage1_roster_blueprint import MW, PLAYER, _foreach, _object, _property
from stage1_waypoint_blueprint import _location, _preferred_label

WIDGET = "/Script/UMG.UserWidget"
WIDGET_BASE = "/Script/UMG.Widget"
EMPTY_HUD = "/Game/Objects/Targets/EmptyMarkerWidget.EmptyMarkerWidget_C"
CANVAS = "/Script/UMG.CanvasPanel"
SLOT = "/Script/UMG.CanvasPanelSlot"
TEXT = "/Script/UMG.TextBlock"
VISIBILITY = "/Script/UMG.ESlateVisibility"
VECTOR2 = "/Script/CoreUObject.Vector2D"


def _visibility(prefix, widget, mode, x, y):
    node = _call(prefix + "Visibility", WIDGET_BASE, "SetVisibility", x, y,
                 [Pin("InVisibility", "byte", value_class=VISIBILITY, subcategory_type="Enum", default=mode)],
                 instance=True)
    widget[0].connect(widget[1], node, "self")
    return node


class WaypointHud:
    def __init__(self, waypoints, memory):
        self.waypoints = waypoints
        self.memory = memory

    def _widgets(self, prefix, x, y):
        values = self.memory(prefix + "ExistingWidgets", "Values", x, y, None, None)
        loop = _foreach(prefix + "EachWidget", WIDGET, x + 250, y)
        values.connect("then", loop, "Exec")
        values.connect("Values", loop, "Array")
        return values, loop, (loop, "Array Element")

    def pulse(self):
        x, y = 3500, 17000
        delay = _call("C3WaypointHudRefresh", SYSTEM, "Delay", x, y, [
            _world(), Pin("Duration", "float", default="0.12", auto_default="0.2"),
        ])
        values, loop, widget = self._widgets("C3HideWaypoint", x + 255, y)
        delay.connect("then", values, "execute")
        hide = _visibility("C3HideWaypoint", widget, "Collapsed", x + 745, y)
        loop.connect("LoopBody", hide, "execute")
        # Visit the native world registry even when no voice utterance is pending.
        continuation = _branch("C3RefreshWaypoints", x + 740, y + 220)
        loop.connect("Completed", continuation, "execute")
        gate, _, marker, actor, marker_widget, scan = self.waypoints._visit("C3Hud", continuation, x + 1000, y + 220)
        preferred, labels = _preferred_label("C3HudNav", marker_widget, x + 3100, y + 1280)
        named, alias, assigned = self.waypoints._allocate(gate, marker, preferred, x + 4200, y + 220)
        rendered = self._render(named, marker, actor, alias, x + 7000, y + 220)
        return delay, [delay, values, loop, hide, continuation, *scan, *labels, *assigned, *rendered]

    def end_play(self):
        x, y = 3500, 16700
        event = Node("C3RemoveWaypointsOnEndPlay", "K2Node_Event", x, y, [
            Pin("then", "exec", output=True),
            Pin("EndPlayReason", "byte", value_class="/Script/Engine.EEndPlayReason",
                subcategory_type="Enum", output=True),
        ], ('EventReference=(MemberParent=Class\'"/Script/Engine.Actor"\',MemberName="ReceiveEndPlay")',
            "bOverrideFunction=True"))
        values, loop, widget = self._widgets("C3RemoveWaypoint", x + 255, y)
        event.connect("then", values, "execute")
        remove = _call("C3RemoveWaypointWidget", WIDGET_BASE, "RemoveFromParent", x + 745, y, [], instance=True)
        widget[0].connect(widget[1], remove, "self")
        loop.connect("LoopBody", remove, "execute")
        return [event, values, loop, remove]

    def _render(self, entry, marker, actor, alias, x, y):
        path = _path("C3WaypointWidgetIdentity", marker, x, y + 260)
        key = (path, "ReturnValue")
        controller = _call("C3WaypointHudPlayer", MW + "MWBlueprintUtils", "GetLocalController", x, y + 455,
                           [_world(), _object("ReturnValue", PLAYER, output=True)], pure=True)
        position = _location("C3WaypointHudLocation", actor, x + 235, y + 430)
        lifted = _call("C3WaypointHudOffset", MATH, "Add_VectorVector", x + 495, y + 435, [
            vector("A"), vector("B", default="0, 0, 500"), vector("ReturnValue", output=True),
        ], pure=True)
        position.connect("ReturnValue", lifted, "A")
        screen = _call("C3ProjectWaypointHud", GAMEPLAY, "ProjectWorldToScreen", x + 750, y + 390, [
            _object("Player", "/Script/Engine.PlayerController"), vector("WorldPosition"),
            struct_pin("ScreenPosition", VECTOR2, output=True),
            Pin("bPlayerViewportRelative", "bool", default="false"), _bool(),
        ], pure=True)
        controller.connect("ReturnValue", screen, "Player")
        lifted.connect("ReturnValue", screen, "WorldPosition")
        visible = _branch("C3WaypointProjects", x + 260, y)
        entry.connect("then", visible, "execute")
        screen.connect("ReturnValue", visible, "Condition")
        found = self.memory("C3CachedWaypointWidget", "Find", x + 260, y + 220, key, None)
        valid = _valid("C3WaypointWidgetValid", x + 530, y + 205)
        found.connect("Value", valid, "Object")
        cached = _branch("C3ReuseWaypointWidget", x + 520, y)
        valid.connect("ReturnValue", cached, "Condition")
        visible.connect("then", cached, "execute")
        read = self.memory("C3CurrentWaypointWidget", "Find", x + 2310, y + 340, key, None)
        place = _call("C3PlaceWaypointLabel", WIDGET, "SetPositionInViewport", x + 2470, y, [
            struct_pin("Position", VECTOR2), Pin("bRemoveDPIScale", "bool", default="true"),
        ], instance=True)
        read.connect("Value", place, "self")
        screen.connect("ScreenPosition", place, "Position")
        cached.connect("then", place, "execute")
        create_nodes = self._create(cached, place, controller, key, alias, x + 770, y + 920)
        show = _visibility("C3ShowWaypoint", (read, "Value"), "HitTestInvisible", x + 2720, y)
        place.connect("then", show, "execute")
        return [path, controller, position, lifted, screen, visible, found, valid, cached, read, place, *create_nodes, show]

    def _create(self, entry, place, controller, key, alias, x, y):
        create = Node("C3CreateWaypointWidget", "K2Node_CreateWidget", x, y, [
            Pin("execute", "exec"), Pin("then", "exec", output=True),
            Pin("Class", "class", value_class=WIDGET, default_object=EMPTY_HUD),
            _object("OwningPlayer", "/Script/Engine.PlayerController"),
            _object("ReturnValue", EMPTY_HUD, output=True),
        ], module="UMGEditor")
        entry.connect("else", create, "execute")
        controller.connect("ReturnValue", create, "OwningPlayer")
        canvas = _property("C3WaypointLabelCanvas", EMPTY_HUD, "EmptyPanel",
                           _object("EmptyPanel", CANVAS, output=True), x + 260, y + 360)
        create.connect("ReturnValue", canvas, "self")
        valid = _valid("C3ValidWaypointCanvas", x + 520, y + 360)
        canvas.connect("EmptyPanel", valid, "Object")
        has_canvas = _branch("C3HasWaypointCanvas", x + 260, y)
        create.connect("then", has_canvas, "execute")
        valid.connect("ReturnValue", has_canvas, "Condition")
        text = Node("C3MakeWaypointText", "K2Node_GenericCreateObject", x + 520, y, [
            Pin("execute", "exec"), Pin("then", "exec", output=True),
            Pin("Class", "class", value_class=OBJECT, default_object=TEXT),
            _object("Outer", OBJECT), _object("ReturnValue", TEXT, output=True),
        ])
        has_canvas.connect("then", text, "execute")
        create.connect("ReturnValue", text, "Outer")
        text_value = _call("C3WaypointAliasToText", "/Script/Engine.KismetTextLibrary", "Conv_StringToText",
                           x + 780, y + 370, [Pin("InString", "string"), Pin("ReturnValue", "text", output=True)],
                           pure=True)
        alias[0].connect(alias[1], text_value, "InString")
        write = _call("C3WriteWaypointLabel", TEXT, "SetText", x + 780, y + 10, [Pin("InText", "text")], instance=True)
        text.connect("then", write, "execute")
        text.connect("ReturnValue", write, "self")
        text_value.connect("ReturnValue", write, "InText")
        add = _call("C3MountWaypointLabel", CANVAS, "AddChildToCanvas", x + 1030, y, [
            _object("Content", WIDGET_BASE), _object("ReturnValue", SLOT, output=True),
        ], instance=True)
        write.connect("then", add, "execute")
        canvas.connect("EmptyPanel", add, "self")
        text.connect("ReturnValue", add, "Content")
        size = _call("C3SizeWaypointLabel", SLOT, "SetAutoSize", x + 1280, y,
                     [Pin("InbAutoSize", "bool", default="true")], instance=True)
        add.connect("then", size, "execute")
        add.connect("ReturnValue", size, "self")
        inset = _call("C3InsetWaypointLabel", SLOT, "SetPosition", x + 1500, y + 170,
                      [Pin("InPosition", "struct", value_class=VECTOR2, subcategory_type="ScriptStruct",
                           default="(X=24.0,Y=0.0)")], instance=True)
        size.connect("then", inset, "execute")
        add.connect("ReturnValue", inset, "self")
        desired = _call("C3WaypointLabelViewportSize", WIDGET, "SetDesiredSizeInViewport", x + 1550, y,
                        [Pin("Size", "struct", value_class=VECTOR2, subcategory_type="ScriptStruct",
                             default="(X=220.0,Y=30.0)")], instance=True)
        inset.connect("then", desired, "execute")
        create.connect("ReturnValue", desired, "self")
        mount = _call("C3MountWaypointViewport", WIDGET, "AddToViewport", x + 1800, y,
                      [Pin("ZOrder", "int", default="2")], instance=True)
        desired.connect("then", mount, "execute")
        create.connect("ReturnValue", mount, "self")
        store = self.memory("C3StoreWaypointWidget", "Add", x + 2060, y, key, (create, "ReturnValue"))
        mount.connect("then", store, "execute")
        store.connect("then", place, "execute")
        return [create, canvas, valid, has_canvas, text, text_value, write, add, size, inset, desired, mount, store]
