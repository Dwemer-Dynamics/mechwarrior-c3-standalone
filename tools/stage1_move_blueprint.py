"""Capture and validate the stock ground destination for a pointed move."""

from stage1_attack_blueprint import _json_setter, vector
from stage1_blueprint import MATH, Pin, _bool, _branch, _call, _world
from stage1_release_blueprint import _json_object, _not
from stage1_roster_blueprint import _object


NAVIGATION = "/Script/NavigationSystem.NavigationSystemV1"


def _axes(label, source, x, y, names):
    node = _call(label, MATH, "BreakVector", x, y,
                 [vector("InVec"), *(Pin(axis, "float", output=True) for axis in names)], pure=True)
    source[0].connect(source[1], node, "InVec")
    return node


def _distance(label, a, b, x, y):
    node = _call(label, MATH, "Vector_Distance", x, y,
                 [vector("V1"), vector("V2"), Pin("ReturnValue", "float", output=True)], pure=True)
    a[0].connect(a[1], node, "V1")
    b[0].connect(b[1], node, "V2")
    return node


def _compare(label, kind, measure, max_or_min, x, y):
    node = _call(label, MATH, kind, x, y,
                 [Pin("A", "float"), Pin("B", "float", default=max_or_min), _bool()], pure=True)
    measure[0].connect(measure[1], node, "A")
    check = _branch(label + "Gate", x, y - 210)
    node.connect("ReturnValue", check, "Condition")
    return node, check


def _project(label, point, extent, x, y):
    reach = _call(label, NAVIGATION, "K2_ProjectPointToNavigation", x, y, [
        _world(), vector("Point"), vector("ProjectedLocation", output=True),
        _object("NavData", "/Script/NavigationSystem.NavigationData"),
        Pin("FilterClass", "class", value_class="/Script/NavigationSystem.NavigationQueryFilter"),
        vector("QueryExtent", default=extent), _bool(),
    ], pure=True)
    point[0].connect(point[1], reach, "Point")
    return reach


class GroundCapture:
    def __init__(self, memory):
        self.memory = memory
        self.reset = memory("C3ClearGroundSnapshot", "Clear", 7100, 7010, None, None)

    @staticmethod
    def hit_fields():
        return [Pin("bInitialOverlap", "bool", output=True), vector("ImpactPoint", output=True),
                vector("ImpactNormal", output=True)]

    def capture(self, pawn_cast, hit, stock, reticle):
        x, y = 9400, 10020
        point = (stock, "TargetLocation")
        overlap = _not("C3NoInitialOverlap", x, y + 200)
        impact = _branch("C3GroundBlockingHit", x, y)
        hit.connect("bInitialOverlap", overlap, "A")
        overlap.connect("ReturnValue", impact, "Condition")
        pawn_cast.connect("CastFailed", impact, "execute")
        axes = _axes("C3GroundNormal", (hit, "ImpactNormal"), x + 210, y + 220, "Z")
        slope, ground = _compare("C3GroundSlope", "GreaterEqual_FloatFloat", (axes, "Z"), "0.65", x + 450, y + 210)
        impact.connect("then", ground, "execute")
        distance = _distance("C3TraceToStockPoint", point, (hit, "ImpactPoint"), x + 700, y + 230)
        matches, agree = _compare("C3StockPointAgrees", "LessEqual_FloatFloat", (distance, "ReturnValue"),
                                  "250.0", x + 960, y + 210)
        ground.connect("then", agree, "execute")
        not_zero = _call("C3NonzeroStockPoint", MATH, "NotEqual_VectorVector", x + 1230, y + 220,
                         [vector("A"), vector("B", default="0, 0, 0"), _bool()], pure=True)
        stock.connect("TargetLocation", not_zero, "A")
        usable = _branch("C3UsableStockPoint", x + 1260, y)
        not_zero.connect("ReturnValue", usable, "Condition")
        agree.connect("then", usable, "execute")
        # With a genuine floor hit, keep the stock point first. If it disagrees with the
        # trace or is unset, accept only a nearby navmesh projection of that exact floor.
        impact_point = (hit, "ImpactPoint")
        project = _project("C3ProjectExactReticleGround", impact_point, "150, 150, 175", x + 1500, y + 960)
        has_projection = _branch("C3ReticleGroundProjectionFound", x + 1720, y + 740)
        project.connect("ReturnValue", has_projection, "Condition")
        agree.connect("else", has_projection, "execute")
        usable.connect("else", has_projection, "execute")
        projected = (project, "ProjectedLocation")
        drift = _distance("C3ReticleGroundProjectionDrift", impact_point, projected, x + 1950, y + 980)
        near, on_surface = _compare("C3ReticleGroundProjectionClose", "LessEqual_FloatFloat",
                                    (drift, "ReturnValue"), "175.0", x + 2200, y + 950)
        has_projection.connect("then", on_surface, "execute")
        return [overlap, impact, axes, slope, ground, distance, matches, agree, not_zero, usable,
                project, has_projection, drift, near, on_surface,
                *self._remember("Stock", point, usable, reticle, x + 1490, y),
                *self._remember("Trace", projected, on_surface, reticle, x + 2410, y + 740)]

    def _remember(self, kind, point, entry, reticle, x, y):
        remember = self.memory("C3Remember" + kind + "PointedMove", "Add", x, y, "$aim", point)
        entry.connect("then", remember, "execute")
        fields = _axes("C3Captured" + kind + "GroundXYZ", point, x, y + 320, "XYZ")
        payload, nodes = _json_object("C3" + kind + "Ground", [(axis.lower(), "Float", (fields, axis)) for axis in "XYZ"],
                                      x + 240, y + 250)
        setter = _json_setter("C3Include" + kind + "GroundPoint", "groundHit", reticle, payload, x + 720, y)
        remember.connect("then", setter, "execute")
        return [remember, fields, *nodes, setter]

    def find(self, x, y):
        return self.memory("C3RecallPointedMove", "Find", x, y, "$aim", None)


def move_destination(prefix, captured, requested, entry, x, y, *, waypoint=False):
    point = (captured, "Value")
    distance = _distance(prefix + "EchoedPointDistance", point, requested, x, y + 440)
    equal, check = _compare(prefix + "EchoedPointMatches", "LessEqual_FloatFloat", (distance, "ReturnValue"),
                            "0.01", x + 230, y + 370)
    entry.connect("then", check, "execute")
    # An objective can be anchored far above its landing point. Keep the XY
    # search narrow and pass the waypoint's actual navmesh point to the AI.
    extent = "2000, 2000, 40000" if waypoint else "150, 150, 175"
    reach = _project(prefix + "ProjectPoint", point, extent, x + 240, y + 550)
    reachable = _branch(prefix + "Reachable", x + 480, y + 160)
    reach.connect("ReturnValue", reachable, "Condition")
    check.connect("then", reachable, "execute")
    destination = (reach, "ProjectedLocation")
    nodes = [distance, equal, check, reach, reachable]
    if waypoint:
        return reachable, destination, nodes
    drift = _distance(prefix + "NavOffset", point, destination, x + 750, y + 580)
    close, nearby = _compare(prefix + "NavClose", "LessEqual_FloatFloat",
                             (drift, "ReturnValue"), "175.0", x + 980, y + 370)
    reachable.connect("then", nearby, "execute")
    return nearby, destination, [*nodes, drift, close, nearby]
