"""Measure the native Blueprint order path in the game's own real-time clock."""

from stage1_attack_blueprint import sequence
from stage1_blueprint import MATH, SYSTEM, Pin, _branch, _call, _writer
from stage1_dispatch_blueprint import DEADLINE, PENDING, _binary, _get_json, _link, _real_time, _state
from stage1_mailbox_blueprint import SESSION, UTTERANCE, _concat, _variable
from stage1_release_blueprint import _is_nonempty, _json_object
from stage1_roster_blueprint import JSON, JSON_LIBRARY, _foreach, _object


REPLY_WINDOW_SECONDS = "6.0"


def _after(source, pin_name, writer):
    """Preserve all existing successors while recording an event on this execution path."""
    pin = next(p for p in source.pins if p.name == pin_name)
    prior = pin.links[:]
    for node_name, connected in prior:
        connected.links.remove((source.name, pin))
        pin.links.remove((node_name, connected))
    _link(source, writer, pin_name)
    tail = next(p for p in writer.pins if p.name == "then")
    for node_name, connected in prior:
        tail.links.append((node_name, connected))
        connected.links.append((writer.name, tail))


class OrderTiming:
    def __init__(self, session, utterance, response, orders):
        self.session = session
        self.utterance = utterance
        self.orders = {node.name: node for node in orders}
        self.response = {node.name: node for node in response}
        self.reason = _get_json("C3TimingResolverReason", "String", "reason",
                                (self.response["C3Resolution"], "ReturnValue"), 4900, 8200)
        self.nodes = [self.reason]

    def _record(self, tag, phase, session, utterance, order="", route="", reason="", ids=None, recipient=None):
        prefix = "C3Timing" + tag
        x, y = 16800, 4000 + len(self.nodes) * 48
        now = _real_time(prefix + "Now", x, y + 150)
        window = _state(prefix + "Deadline", DEADLINE, x, y + 315)
        released = _binary(prefix + "Released", MATH, "Subtract_FloatFloat", (window, DEADLINE),
                           REPLY_WINDOW_SECONDS, "float", x + 230, y + 315)
        fields = [
            ("phase", "String", phase), ("session", "String", session), ("utterance", "String", utterance),
            ("gameSeconds", "Float", (now, "ReturnValue")), ("releasedAt", "Float", (released, "ReturnValue")),
            ("order", "String", order), ("route", "String", route), ("reason", "String", reason),
        ]
        if ids is not None:
            fields.append(("requestedRecipients", "JsonArray", ids))
        if recipient is not None:
            fields.append(("recipient", "Integer", recipient))
        row, parts = _json_object(prefix, fields, x + 490, y + 165)
        encode = _call(prefix + "Encode", JSON_LIBRARY, "Object_Pure_ToJsonString", x + 1100, y,
                       [_object("JsonObject", JSON + "Object"), Pin("PrettyPrint", "bool", default="false", auto_default="true"),
                        Pin("ReturnValue", "string", output=True)], pure=True)
        line = _concat(prefix + "Line", x + 1330, y, b="\n")
        saved = _call(prefix + "Saved", SYSTEM, "GetProjectSavedDirectory", x + 1100, y + 180,
                      [Pin("ReturnValue", "string", output=True)], pure=True)
        folder = _concat(prefix + "Folder", x + 1330, y + 180, b="C3Voice/")
        writer = _writer(prefix + "Write", x + 1550, y, "order-timing.jsonl", "")
        next(pin for pin in writer.pins if pin.name == "AllowAppend").default = "true"
        row.connect("ReturnValue", encode, "JsonObject")
        encode.connect("ReturnValue", line, "A")
        saved.connect("ReturnValue", folder, "A")
        line.connect("ReturnValue", writer, "SaveText")
        folder.connect("ReturnValue", writer, "SaveDirectory")
        self.nodes.extend([now, window, released, *parts, encode, line, saved, folder, writer])
        return writer

    def attach_release(self, release, arm, abandon):
        nodes = {node.name: node for node in release + arm}
        session = (nodes["C3SnapshotCommitSession"], SESSION)
        utterance = (nodes["C3SnapshotCommitUtterance"], UTTERANCE)
        committed = self._record("Commit", "committed", session, utterance)
        _after(nodes["C3ArmPending"], "then", committed)
        pending_session = _variable("C3TimingCurrentSession", "Get", SESSION, 1860, 4380)
        pending = (self.response["C3PollingToken"], PENDING)
        expired = self._record("Timeout", "timedOut", (pending_session, SESSION), pending)
        _after(self.response["C3ExpiryGate"], "else", expired)
        superseded = self._record("Replaced", "superseded", (pending_session, SESSION), pending)
        has_pending = _is_nonempty("C3TimingSupersededToken", 2160, 560)
        pending[0].connect(pending[1], has_pending, "A")
        replace = _branch("C3TimingSupersedesPending", 2180, 390)
        has_pending.connect("ReturnValue", replace, "Condition")
        _link(replace, superseded)
        _link(superseded, abandon)
        _link(replace, abandon, "else")
        press = sequence("C3TimingPressSequence", 2, 2110, 390)
        _link(press, replace, "then_0")
        self.nodes.extend([pending_session, has_pending, replace, press])
        return press

    def attach_reply(self):
        kind = (self.orders["C3OrderKind"], "ReturnValue")
        reason = (self.reason, "ReturnValue")
        read = self._record("Matched", "replyMatched", self.session, self.utterance, order=kind, reason=reason)
        _after(self.response["C3MatchResponse2"], "then", read)

        routes = {
            "C3PostAttackOrder": "attack", "C3PostFollowOrder": "follow",
            "C3PostGoToLocationOrderPointed": "pointedMove", "C3PostGoToLocationOrderWaypoint": "waypointMove",
            "C3PostToggleHoldFireWeaponsFreeOrder": "firePermission", "C3PostToggleECMMode": "ecm",
            "C3PostToggleHoldFireWeaponsFreeOrderWaypointDefense": "waypointDefenseFirePermission",
            "C3PostFollowOrderEscortStart": "escortStart", "C3CloseStockSelector": "closeSelector",
        }
        ids = (self.orders["C3ResponseRecipients"], "ReturnValue")
        for name, route in routes.items():
            phase = "hudApplied" if route == "closeSelector" else "nativePosted"
            if route in ("firePermission", "ecm", "waypointDefenseFirePermission"):
                post = self.orders[name]
                loop = _foreach("C3PostedModes" + name[6:], None, post.x + 350, post.y, category="int")
                self.orders["C3ModeRecipients"].connect("Variable", loop, "Array")
                actual = self._record(name[2:], phase, self.session, self.utterance, order=kind, route=route,
                                      ids=ids, recipient=(loop, "Array Element"))
                if next(p for p in post.pins if p.name == "then").links:
                    raise ValueError("Expected a terminal mode post: " + name)
                post.connect("then", loop, "Exec")
                _link(loop, actual, "LoopBody")
                self.nodes.append(loop)
                continue
            writer = self._record(name[2:], phase, self.session, self.utterance, order=kind, route=route, ids=ids)
            _after(self.orders[name], "then", writer)

        hold_recipient = (self.orders["C3HoldPositionRecipients"], "Array Element")
        posted = self._record("HoldPositionPosted", "nativePosted", self.session, self.utterance,
                              order=kind, route="holdPosition", recipient=hold_recipient)
        _after(self.orders["C3PostGoToLocationOrderHoldPosition"], "then", posted)
        for index, reason in enumerate(("recipientChangedOrUnavailable", "holdPositionUnreachable")):
            rejected = self._record("HoldPositionRejected" + str(index), "gameRejected", self.session, self.utterance,
                                    order=kind, route="holdPosition", reason=reason, recipient=hold_recipient)
            _link(self.orders["C3HoldPositionAvailable" + str(index)], rejected, "else")

        # These are terminal guards. Other branches retain their existing execution paths.
        rejects = {
            "C3RecipientsConfirmed": "recipientChangedOrUnavailable",
            "C3TargetWasCaptured": "targetNotInReleaseSnapshot",
            "C3BeforeAttackCheck0": "targetLost",
            "C3BeforeAttackCheck1": "targetDestroyed",
            "C3BeforeAttackCheck2": "targetNoLongerHostile",
            "C3FinishTargetCheck0": "cameraUnavailable",
            "C3FinishTargetCheck1": "targetNoLongerVisible",
            "C3MoveCoordinates0": "missingMoveCoordinates",
            "C3PointedMove0": "pointNotInReleaseSnapshot",
            "C3PointedMoveEchoedPointMatchesGate": "pointedLocationMismatch",
            "C3PointedMoveReachable": "pointedLocationUnreachable",
            "C3PointedMoveNavCloseGate": "pointedLocationTooFarFromGround",
            "C3BoundWaypointIndicator": "waypointIndicatorMissing",
            "C3BoundWaypointActor": "waypointActorMissing",
            "C3BoundWaypointObjective": "waypointObjectiveMissing",
            "C3BoundWaypointPoint": "waypointLocationMissing",
            "C3RecheckWaypointObjective": "waypointObjectiveUnavailable",
            "C3RecheckWaypointIndicator": "waypointIndicatorUnavailable",
            "C3LiveWaypointObjectiveIsActive": "waypointInactive",
            "C3WaypointStillListed": "waypointRemoved",
            "C3LiveWaypointHasHudMarker": "waypointHudUnavailable",
            "C3WaypointValidActor": "waypointActorUnavailable",
            "C3WaypointSameActor": "waypointActorChanged",
            "C3WaypointNamed": "waypointLabelMissing",
            "C3WaypointSameLabel": "waypointLabelChanged",
            "C3WaypointMoveEchoedPointMatchesGate": "waypointLocationMismatch",
            "C3WaypointPointUnchangedGate": "waypointMoved",
            "C3WaypointMoveReachable": "waypointUnreachable",
            "C3OnlyPostModeChanges": "noEligibleModeChange",
            "C3EscortHasWorker0": "escortTargetUnavailable",
            "C3OpenSelector": "selectorAlreadyClosed",
        }
        for name, why in rejects.items():
            node = self.orders[name]
            terminal = "CastFailed" if name.startswith("C3RecheckWaypoint") else "else"
            if next(pin for pin in node.pins if pin.name == terminal).links:
                raise ValueError("Timing rejection must be terminal: " + name)
            writer = self._record(name[2:], "gameRejected", self.session, self.utterance, order=kind, reason=why, ids=ids)
            _link(node, writer, terminal)
