"""Name active mission indicators and bind their native destinations at release."""

from stage1_attack_blueprint import ACTOR, _path, sequence, vector
from stage1_blueprint import GAMEPLAY, MATH, OBJECT, Node, Pin, _bool, _branch, _call, _world
from stage1_mailbox_blueprint import STRINGS, _concat
from stage1_move_blueprint import _axes, _compare, _distance
from stage1_release_blueprint import _cast_actor, _identity, _is_nonempty, _json_object, _not, _select_text, _valid
from stage1_roster_blueprint import JSON, JSON_LIBRARY, MACROS, MW, _array, _foreach, _object, _property


OBJECTIVE = MW + "MWObjective"
INDICATOR = MW + "MWObjectiveIndicator"
STATE = MW + "EMWObjectiveState"
IN_PROGRESS = "0"
LABELS = ("Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet", "Kilo",
          "Lima", "Mike", "November", "Oscar", "Papa", "Quebec", "Romeo", "Sierra", "Tango", "Uniform", "Victor",
          "Whiskey", "X-ray", "Yankee", "Zulu")
MARKER_WIDGET = MW + "MWMarkerWidget"
STOCK_NAV_WIDGETS = "/Game/DLC8/LevelGenerators/GuerrillaWarfare/ObjectiveMarkers/"
STOCK_MARKERS = "/Game/Objects/Targets/Markers/"
NUMBERED_NAV_WIDGETS = ("NavPoint1Marker", "NavPoint2Marker2", "NavPoint3Marker", "NavPoint4Marker4",
                        "NavPoint5Marker", "NavPoint6Marker", "NavPoint7Marker", "NavPoint8Marker")
PREFERRED_LABELS = {
    **{f"{STOCK_NAV_WIDGETS}Nav{letter}ObjectiveMarker.Nav{letter}ObjectiveMarker_C": label
       for letter, label in zip("ABCDEF", LABELS)},
    **{f"{STOCK_MARKERS}{stem}.{stem}_C": label for stem, label in zip(NUMBERED_NAV_WIDGETS, LABELS)},
}


def _active_objective(name, objective, x, y):
    state = _property(name + "State", OBJECTIVE, "State",
                      Pin("State", "byte", value_class=STATE, subcategory_type="Enum", output=True), x, y + 200)
    objective[0].connect(objective[1], state, "self")
    check = _call(name + "InProgress", MATH, "EqualEqual_ByteByte", x + 240, y + 200,
                  [Pin("A", "byte"), Pin("B", "byte", default=IN_PROGRESS), _bool()], pure=True)
    state.connect("State", check, "A")
    active = _branch(name + "IsActive", x + 230, y)
    check.connect("ReturnValue", active, "Condition")
    return active, [state, check, active]


def _markers(name, objective, x, y):
    array = _call(name, OBJECTIVE, "GetObjectiveIndicators", x, y,
                  [_object("ReturnValue", INDICATOR, container="Array", output=True)], pure=True, instance=True)
    objective[0].connect(objective[1], array, "self")
    return array


def _associated(name, marker, x, y):
    actor = _call(name, INDICATOR, "GetAssociatedActor", x, y, [_object("ReturnValue", ACTOR, output=True)],
                  pure=True, instance=True)
    marker[0].connect(marker[1], actor, "self")
    return actor


def _location(name, actor, x, y):
    node = _call(name, ACTOR, "K2_GetActorLocation", x, y, [vector("ReturnValue", output=True)],
                 pure=True, instance=True)
    actor[0].connect(actor[1], node, "self")
    return node


def _widget(name, marker, x, y):
    widget = _call(name + "Widget", INDICATOR, "GetObjectiveMarkerWidget", x, y,
                   [Pin("ReturnValue", "class", value_class=MARKER_WIDGET, output=True)], pure=True, instance=True)
    marker[0].connect(marker[1], widget, "self")
    return widget


def _preferred_label(name, widget, x, y):
    nodes = []
    valid_name = None
    for index, (widget_class, callsign) in enumerate(reversed(tuple(PREFERRED_LABELS.items()))):
        component = widget_class.rsplit("/", 1)[-1].split(".", 1)[0]
        matches = _call(name + component + "WidgetMatch", MATH, "EqualEqual_ClassClass", x + 300, y + 135 * index,
                        [Pin("A", "class", value_class=OBJECT),
                         Pin("B", "class", value_class=OBJECT, default_object=widget_class), _bool()], pure=True)
        widget.connect("ReturnValue", matches, "A")
        selected = _select_text(name + component + "Select", x + 1000, y + 135 * index,
                                a=callsign, b="" if valid_name is None else None)
        matches.connect("ReturnValue", selected, "bPickA")
        if valid_name is not None:
            valid_name.connect("ReturnValue", selected, "B")
        valid_name = selected
        nodes.extend((matches, selected))
    return valid_name, nodes


def _marker_widget_gate(name, entry, widget, x, y):
    has_class = _call(name + "HasHudClass", MATH, "ClassIsChildOf", x, y + 220,
                      [Pin("TestClass", "class", value_class=OBJECT),
                       Pin("ParentClass", "class", value_class=OBJECT, default_object=MARKER_WIDGET), _bool()],
                      pure=True)
    widget.connect("ReturnValue", has_class, "TestClass")
    gate = _branch(name + "HasHudMarker", x, y)
    has_class.connect("ReturnValue", gate, "Condition")
    entry.connect("then", gate, "execute")
    return gate, has_class


def _labels(name, x, y):
    return Node(name, "K2Node_MakeArray", x, y, [
        Pin("Array", "string", output=True, container="Array"),
        *(Pin(f"[{index}]", "string", default=value) for index, value in enumerate(LABELS)),
    ], ("NumInputs=" + str(len(LABELS)),))


def _foreach_label(name, x, y):
    macro = ('MacroGraphReference=(MacroGraph=EdGraph\'"{}:ForEachLoop"\','
             'GraphBlueprint=Blueprint\'"{}"\',GraphGuid=99DBFD5540A796041F72A5A9DA655026)').format(MACROS, MACROS)
    return Node(name, "K2Node_MacroInstance", x, y, [
        Pin("Exec", "exec"), Pin("Array", "string", container="Array", const=True),
        Pin("LoopBody", "exec", output=True), Pin("Array Element", "string", output=True),
        Pin("Array Index", "int", output=True), Pin("Completed", "exec", output=True),
    ], (macro, 'ResolvedWildcardType=(PinCategory="string",ContainerType=Array,bIsConst=True)'))


def _key(name, marker_id, kind, x, y):
    key = _concat(name, x, y, a="$waypoint:" + kind + ":")
    marker_id[0].connect(marker_id[1], key, "B")
    return key


class WaypointCapture:
    def __init__(self, target_memory, location_memory, alias_memory):
        self.actors = target_memory
        self.points = location_memory
        self.aliases = alias_memory

    def _allocate(self, entry, marker, preferred, x, y):
        """Keep a label reserved for this indicator for the lifetime of the mission."""
        path = _path("C3LabelIndicatorId", marker, x, y + 230)
        marker_id = (path, "ReturnValue")
        label = self.aliases("C3FindWaypointLabel", "Find", x + 240, y + 230, marker_id, None)
        chain = sequence("C3NameWaypointBeforeCapture", 2, x, y)
        entry.connect("then", chain, "execute")
        is_new = _not("C3WaypointNeedsLabel", x + 490, y + 230)
        label.connect("ReturnValue", is_new, "A")
        new = _branch("C3AllocateWaypointLabel", x + 220, y)
        is_new.connect("ReturnValue", new, "Condition")
        chain.connect("then_0", new, "execute")

        def reserve(prefix, source, key, value, left, top):
            remember = self.aliases(prefix + "Name", "Add", left, top, marker_id, value)
            occupy = self.aliases(prefix + "Slot", "Add", left + 220, top, key, value)
            source.connect("then", remember, "execute")
            remember.connect("then", occupy, "execute")
            return [remember, occupy]

        def available(prefix, candidate, left, top):
            slot = _concat(prefix + "SlotKey", left, top, a="$slot:")
            candidate[0].connect(candidate[1], slot, "B")
            found = self.aliases(prefix + "Occupied", "Find", left + 225, top,
                                 (slot, "ReturnValue"), None)
            free = _not(prefix + "Free", left + 445, top)
            found.connect("ReturnValue", free, "A")
            return slot, free, [slot, found, free]

        wanted = (preferred, "ReturnValue")
        preferred_slot, preferred_free, preferred_nodes = available("C3PreferredLabel", wanted, x + 600, y + 210)
        has_preferred = _is_nonempty("C3HasStockWaypointName", x + 820, y + 440)
        preferred.connect("ReturnValue", has_preferred, "A")
        can_prefer = _call("C3CanKeepStockWaypointName", MATH, "BooleanAND", x + 1050, y + 420,
                           [Pin("A", "bool"), Pin("B", "bool"), _bool()], pure=True)
        preferred_free.connect("ReturnValue", can_prefer, "A")
        has_preferred.connect("ReturnValue", can_prefer, "B")
        use_preferred = _branch("C3UseStockWaypointName", x + 495, y)
        new.connect("then", use_preferred, "execute")
        can_prefer.connect("ReturnValue", use_preferred, "Condition")
        reserved = reserve("C3KeepStockWaypoint", use_preferred, (preferred_slot, "ReturnValue"), wanted, x + 800, y)

        labels = _labels("C3WaypointNames", x + 780, y + 690)
        loop = _foreach_label("C3FindFreeWaypointName", x + 1060, y + 690)
        labels.connect("Array", loop, "Array")
        use_preferred.connect("else", loop, "Exec")
        candidate = (loop, "Array Element")
        slot, free, free_nodes = available("C3CandidateLabel", candidate, x + 1310, y + 1100)
        can_use = _call("C3WaypointSlotUnclaimed", MATH, "BooleanAND", x + 1950, y + 950,
                        [Pin("A", "bool"), Pin("B", "bool"), _bool()], pure=True)
        is_new.connect("ReturnValue", can_use, "A")
        free.connect("ReturnValue", can_use, "B")
        use_candidate = _branch("C3UseAvailableWaypointName", x + 1350, y + 690)
        loop.connect("LoopBody", use_candidate, "execute")
        can_use.connect("ReturnValue", use_candidate, "Condition")
        assigned = reserve("C3ReserveWaypoint", use_candidate, (slot, "ReturnValue"), candidate, x + 1590, y + 690)

        # After the phonetic alphabet is used, keep naming later destinations by number.
        use_number = _branch("C3UseNumberedWaypointName", x + 1350, y + 1400)
        loop.connect("Completed", use_number, "execute")
        is_new.connect("ReturnValue", use_number, "Condition")
        count = self.aliases("C3CountWaypointAliases", "Length", x + 1340, y + 1660, None, None)
        pair_count = _call("C3CountNamedWaypointPairs", MATH, "Divide_IntInt", x + 1580, y + 1720,
                           [Pin("A", "int"), Pin("B", "int", default="2"), Pin("ReturnValue", "int", output=True)],
                           pure=True)
        count.connect("ReturnValue", pair_count, "A")
        number = _call("C3NextWaypointNumber", MATH, "Add_IntInt", x + 1800, y + 1720,
                       [Pin("A", "int"), Pin("B", "int", default="1"), Pin("ReturnValue", "int", output=True)],
                       pure=True)
        pair_count.connect("ReturnValue", number, "A")
        number_text = _call("C3NumberedWaypointLabel", STRINGS, "Conv_IntToString", x + 2010, y + 1720,
                            [Pin("InInt", "int"), Pin("ReturnValue", "string", output=True)], pure=True)
        number.connect("ReturnValue", number_text, "InInt")
        number_key = _concat("C3NumericWaypointKey", x + 2240, y + 1720, a="$slot:")
        number_text.connect("ReturnValue", number_key, "B")
        numbered = reserve("C3ReserveNumberedWaypoint", use_number, (number_key, "ReturnValue"),
                           (number_text, "ReturnValue"), x + 1610, y + 1400)

        ready = _branch("C3WaypointAliasAssigned", x + 2550, y)
        chain.connect("then_1", ready, "execute")
        label.connect("ReturnValue", ready, "Condition")
        return ready, (label, "Value"), [path, label, chain, is_new, new, *preferred_nodes, has_preferred,
                                       can_prefer, use_preferred, *reserved, labels, loop, *free_nodes, can_use,
                                       use_candidate, *assigned, use_number, count, pair_count, number,
                                       number_text, number_key, *numbered, ready]

    def _visit(self, prefix, entry, x, y):
        sources = _call(prefix + "WorldObjectives", GAMEPLAY, "GetAllActorsOfClass", x, y,
                        [_world(), Pin("ActorClass", "class", value_class=ACTOR, default_object=OBJECTIVE),
                         _object("OutActors", ACTOR, container="Array", output=True)])
        entry.connect("then", sources, "execute")
        objectives = _foreach(prefix + "ObserveObjectives", ACTOR, x + 260, y)
        sources.connect("then", objectives, "Exec")
        sources.connect("OutActors", objectives, "Array")
        cast = _cast_actor(prefix + "NativeObjective", OBJECTIVE, x + 540, y)
        objectives.connect("LoopBody", cast, "execute")
        objectives.connect("Array Element", cast, "Object")
        objective = (cast, "AsMWObjective")
        active, checks = _active_objective(prefix + "CurrentObjective", objective, x + 800, y)
        cast.connect("then", active, "execute")
        indicators = _markers(prefix + "NativeIndicators", objective, x + 1060, y + 260)
        loop = _foreach(prefix + "ObserveIndicators", INDICATOR, x + 1350, y)
        active.connect("then", loop, "Exec")
        indicators.connect("ReturnValue", loop, "Array")
        marker = (loop, "Array Element")
        found = _valid(prefix + "IndicatorValid", x + 1570, y + 240)
        marker[0].connect(marker[1], found, "Object")
        ready = _branch(prefix + "IndicatorReady", x + 1580, y)
        found.connect("ReturnValue", ready, "Condition")
        loop.connect("LoopBody", ready, "execute")
        actor = _associated(prefix + "MarkerDestinationActor", marker, x + 1820, y + 610)
        has_actor = _valid(prefix + "WaypointActorValid", x + 2070, y + 610)
        actor.connect("ReturnValue", has_actor, "Object")
        actor_gate = _branch(prefix + "WaypointActorReady", x + 1870, y)
        ready.connect("then", actor_gate, "execute")
        has_actor.connect("ReturnValue", actor_gate, "Condition")
        widget = _widget(prefix + "Nav", marker, x + 1800, y + 940)
        has_widget, widget_gate = _marker_widget_gate(prefix + "Waypoint", actor_gate, widget, x + 2170, y)
        return has_widget, objective, marker, (actor, "ReturnValue"), widget, [
            sources, objectives, cast, *checks, indicators, loop, found, ready, actor, has_actor, actor_gate,
            widget, has_widget, widget_gate]

    def capture(self):
        x, y = 6900, 11600
        empty = _array("C3EmptyWaypoints", JSON + "Object", 0, x, y + 160)
        payload = _call("C3WaypointList", JSON_LIBRARY, "Array_CreateFromJsonObjectArray", x + 220, y,
                        [_object("Value", JSON + "Object", container="Array", const=True, reference=True),
                         _object("ReturnValue", JSON + "Array", output=True)])
        empty.connect("Array", payload, "Value")
        entry, objective, marker, actor, _, nodes = self._visit("C3Capture", payload, x + 480, y)
        path = _path("C3CapturedWaypointPath", marker, x + 3000, y + 240)
        alias = self.aliases("C3CapturedWaypointAlias", "Find", x + 3240, y + 240, (path, "ReturnValue"), None)
        named = _branch("C3CapturedWaypointNamed", x + 3000, y)
        entry.connect("then", named, "execute")
        alias.connect("ReturnValue", named, "Condition")
        row = self._remember(named, objective, marker, actor, (alias, "Value"), payload, x + 3500, y)
        return payload, [empty, payload, *nodes, path, alias, named, *row]

    def _remember(self, entry, objective, marker, actor, label, payload, x, y):
        path = _path("C3IndicatorId", marker, x, y + 160)
        ref, ids = _identity("C3IndicatorRef", marker, x, y + 340)
        location = _location("C3MarkerRawPoint", actor, x + 250, y + 1020)
        axes = _axes("C3WaypointLocationAxes", (location, "ReturnValue"), x + 510, y + 1020, "XYZ")
        point, fields = _json_object("C3WaypointPosition", [(axis.lower(), "Float", (axes, axis)) for axis in "XYZ"],
                                     x + 760, y + 1020)
        row, row_fields = _json_object("C3WaypointRow", [
            ("marker", "JsonObject", (ref, "ReturnValue")), ("name", "String", label),
            ("location", "JsonObject", (point, "ReturnValue")), ("active", "Boolean", "true"),
        ], x + 910, y + 500)
        remember = []
        prior = entry
        for index, (kind, value) in enumerate((("marker", marker), ("actor", actor), ("objective", objective))):
            key = _key("C3Waypoint" + kind.title() + "Key", (path, "ReturnValue"), kind, x + 250 * index, y + 165)
            node = self.actors("C3RememberWaypoint" + kind.title(), "Add", x + 250 * index, y,
                               (key, "ReturnValue"), value)
            prior.connect("then", node, "execute")
            prior = node
            remember.extend((key, node))
        save_point = self.points("C3RememberWaypointPoint", "Add", x + 790, y, (path, "ReturnValue"), (location, "ReturnValue"))
        prior.connect("then", save_point, "execute")
        add = _call("C3AppendWaypoint", JSON_LIBRARY, "Array_AddJsonObject", x + 1060, y,
                    [_object("JsonArray", JSON + "Array"), _object("Value", JSON + "Object")])
        save_point.connect("then", add, "execute")
        payload.connect("ReturnValue", add, "JsonArray")
        row.connect("ReturnValue", add, "Value")
        return [path, *ids, location, axes, *fields, *row_fields, *remember, save_point, add]

    def recall(self, marker_id, x, y):
        keys = [_key("C3RecallWaypoint" + kind.title() + "Key", marker_id, kind, x + 230 * i, y + 270)
                for i, kind in enumerate(("marker", "actor", "objective"))]
        bindings = [self.actors("C3RecallWaypoint" + kind, "Find", x + 230 * i, y + 430,
                                (key, "ReturnValue"), None)
                    for i, (kind, key) in enumerate(zip(("Marker", "Actor", "Objective"), keys))]
        point = self.points("C3RecallWaypointPoint", "Find", x + 700, y + 430, marker_id, None)
        return (*bindings, point, [*keys, *bindings, point])

    def live(self, entry, marker_id, named, x, y):
        indicator_ref, actor_ref, objective_ref, point, nodes = self.recall(marker_id, x, y)
        guards = []
        prior = entry
        for i, (name, binding) in enumerate(zip(("Indicator", "Actor", "Objective", "Point"),
                                                 (indicator_ref, actor_ref, objective_ref, point))):
            check = _branch("C3BoundWaypoint" + name, x + 200 * i, y)
            binding.connect("ReturnValue", check, "Condition")
            prior.connect("then", check, "execute")
            prior = check
            guards.append(check)
        objective = _cast_actor("C3RecheckWaypointObjective", OBJECTIVE, x + 840, y)
        objective_ref.connect("Value", objective, "Object")
        prior.connect("then", objective, "execute")
        active, checks = _active_objective("C3LiveWaypointObjective", (objective, "AsMWObjective"), x + 1110, y)
        objective.connect("then", active, "execute")
        cast = _cast_actor("C3RecheckWaypointIndicator", INDICATOR, x + 1540, y)
        marker = (cast, "AsMWObjectiveIndicator")
        indicator_ref.connect("Value", cast, "Object")
        active.connect("then", cast, "execute")
        indicators = _markers("C3LiveWaypointIndicators", (objective, "AsMWObjective"), x + 1190, y + 470)
        contains = _call("C3ObjectiveStillListsMarker", "/Script/Engine.KismetArrayLibrary", "Array_Contains",
                         x + 1540, y + 410,
                         [_object("TargetArray", INDICATOR, container="Array", reference=True, const=True),
                          _object("ItemToFind", INDICATOR, reference=True, const=True), _bool()], pure=True)
        contains.kind = "K2Node_CallArrayFunction"
        indicators.connect("ReturnValue", contains, "TargetArray")
        cast.connect(marker[1], contains, "ItemToFind")
        still_listed = _branch("C3WaypointStillListed", x + 1800, y)
        contains.connect("ReturnValue", still_listed, "Condition")
        cast.connect("then", still_listed, "execute")
        guards.append(still_listed)
        actor = _associated("C3WaypointLiveDestinationActor", marker, x + 1770, y + 580)
        actor_valid = _valid("C3WaypointDestinationStillValid", x + 2040, y + 530)
        actor.connect("ReturnValue", actor_valid, "Object")
        same = _call("C3WaypointAssociationUnchanged", MATH, "EqualEqual_ObjectObject", x + 2300, y + 550,
                     [_object("A", OBJECT), _object("B", OBJECT), _bool()], pure=True)
        actor.connect("ReturnValue", same, "A")
        actor_ref.connect("Value", same, "B")
        widget = _widget("C3LiveNav", marker, x + 2040, y + 1030)
        has_widget, widget_gate = _marker_widget_gate("C3LiveWaypoint", still_listed, widget, x + 2040, y + 940)
        label = self.aliases("C3LiveWaypointLabel", "Find", x + 2700, y + 1020, marker_id, None)
        same_label = _call("C3WaypointLabelUnchanged", STRINGS, "EqualEqual_StrStr", x + 3350, y + 1030,
                           [Pin("A", "string"), Pin("B", "string"), _bool()], pure=True)
        label.connect("Value", same_label, "A")
        named[0].connect(named[1], same_label, "B")
        still_listed = has_widget
        for i, (name, test) in enumerate((("ValidActor", actor_valid), ("SameActor", same),
                                          ("Named", label), ("SameLabel", same_label))):
            check = _branch("C3Waypoint" + name, x + 2050 + i * 220, y)
            test.connect("ReturnValue", check, "Condition")
            still_listed.connect("then", check, "execute")
            still_listed = check
            guards.append(check)
        location = _location("C3WaypointCurrentPosition", (actor, "ReturnValue"), x + 2650, y + 410)
        distance = _distance("C3WaypointPositionChange", (location, "ReturnValue"), (point, "Value"), x + 2930, y + 430)
        same_point, unchanged = _compare("C3WaypointPointUnchanged", "LessEqual_FloatFloat",
                                         (distance, "ReturnValue"), "200.0", x + 3200, y + 210)
        still_listed.connect("then", unchanged, "execute")
        return unchanged, point, [*nodes, *guards, objective, *checks, cast, indicators, contains,
                                  actor, actor_valid, same, widget, has_widget, widget_gate, label,
                                  same_label, location, distance, same_point, unchanged]
