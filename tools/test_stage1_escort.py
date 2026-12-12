"""Exercise the generated escort execution paths in memory, without simulating MW5."""

import itertools
import math
import unittest
from unittest.mock import patch

from c3_bridge_graph import generate_bridge_graph
from stage1_blueprint import Node
from stage1_escort_blueprint import ATTACK_JOB, FOLLOW_JOB


class EscortGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes = {}
        serialize = Node.serialize

        def capture(node):
            cls.nodes[node.name] = node
            return serialize(node)

        with patch.object(Node, "serialize", capture):
            generate_bridge_graph()

    def pin(self, name, pin_name):
        return next(p for p in self.nodes[name].pins if p.name == pin_name)

    def source(self, name, pin_name):
        (other, pin), = self.pin(name, pin_name).links
        return other, pin.name

    def path(self, first, **results):
        """Walk the emitted branches for one worker. Specify the failed native checks by name."""
        path = []
        name = "C3Escort" + first
        while name:
            self.assertNotIn(name, path)
            path.append(name)
            node = self.nodes[name]
            if node.kind == "K2Node_MacroInstance":
                break
            out = "then"
            if node.kind == "K2Node_IfThenElse":
                condition, _ = self.source(name, "Condition")
                if not results.get(condition.removeprefix("C3Escort"), True):
                    out = "else"
            links = self.pin(name, out).links
            self.assertLessEqual(len(links), 1)
            name = links[0][0] if links else None
        return path

    def assert_forgotten(self, path):
        self.assertEqual(path[-5:], ["C3EscortForget" + state
                                     for state in ("Protected", "Worker", "Threat", "Pending", "Job")])
        self.assertFalse(any(n.startswith("C3Post") or n == "C3EscortSetGroupLeader" for n in path))

    def test_only_successful_replacements_clear_actual_pilots(self):
        routes = {"Follow": "FollowOrder", "Attack": "AttackOrder", "Pointed": "GoToLocationOrderPointed",
                  "Waypoint": "GoToLocationOrderWaypoint", "HoldPosition": "GoToLocationOrderHoldPosition",
                  "EscortStart": "FollowOrderEscortStart"}
        for tag, order in routes.items():
            loop = "C3EscortPosted" + tag
            self.assertEqual(self.source(loop, "Array"), self.source("C3" + order + "Info", "OrderRecipients"))
            source, _ = self.source(loop, "Exec")
            if source.startswith("C3Timing"):
                source, _ = self.source(source, "execute")
            self.assertEqual(source, "C3Post" + order)
            if tag == "EscortStart":
                self.assertEqual(self.source(loop, "LoopBody")[0], "C3EscortPendingStart")
                continue
            start = "Replace" + tag + "Protected"
            self.assertEqual(self.source(loop, "LoopBody")[0], "C3Escort" + start)
            for node in self.path(start)[:5]:
                self.assertEqual(self.source(node, "Key"), (loop, "Array Element"))
                self.assertIn('MemberName="Map_Remove"', self.nodes[node].properties[0])
        self.assertEqual({n for n in self.nodes if n.startswith("C3EscortPosted")},
                         {"C3EscortPosted" + tag for tag in routes})
        for tag in ("Pointed", "Waypoint"):
            self.assertTrue(self.pin("C3EscortPosted" + tag, "Completed").links)

    def test_prunes_missing_dead_or_replaced_workers(self):
        self.assertEqual(self.source("C3EscortAssignedPilots", "Array"), ("C3EscortAssignedSlots", "Keys"))
        self.assertEqual(self.source("C3EscortAssignedSlots", "TargetMap"), ("C3EscortProtectedByPilot", "Variable"))
        for condition in ("CurrentPilot", "LiveWorkerMatches", "WorkerIsLive", "WorkerStateAlive",
                          "KeepFriendlyValid", "KeepFriendlyFriendly", "CurrentWorkerValid", "BoardValid"):
            with self.subTest(condition=condition):
                self.assert_forgotten(self.path("CurrentAssignment0", **{condition: False}))

    def test_rebind_requires_fresh_matching_native_follow(self):
        self.assertEqual(self.source("C3EscortPreviousJob", "Value"), ("C3EscortBeforeJob", "ReturnValue"))
        self.assertEqual(self.source("C3EscortClaimJob", "Value"), ("C3EscortCurrentJob", "ReturnValue"))
        self.assertEqual(self.source("C3EscortJobMatches", "A"), ("C3EscortCurrentJob", "ReturnValue"))
        self.assertEqual(self.source("C3EscortJobMatches", "B"), ("C3EscortSavedJob", "Value"))
        self.assertEqual(self.source("C3EscortFreshJob", "A"), ("C3EscortJobMatches", "ReturnValue"))
        self.assertEqual(self.pin("C3EscortIsFollowJob", "ParentClass").default_object, FOLLOW_JOB)
        self.assertEqual(self.pin("C3EscortIsAttackJob", "ParentClass").default_object, ATTACK_JOB)
        for check in ("FreshJob", "JobValid"):
            waiting = self.path("AwaitAssignment0", ActiveThreat=False, **{check: False})
            self.assertNotIn("C3EscortClaimJob", waiting)
            self.assertNotIn("C3EscortSetGroupLeader", waiting)
        for check in ("BeforeDeadline", "IsFollowJob", "StockFollowInitialized", "JobMatches"):
            self.assert_forgotten(self.path("AwaitAssignment0", ActiveThreat=False, **{check: False}))
        follow = self.path("AwaitAssignment0", ActiveThreat=False)
        self.assertLess(follow.index("C3EscortClaimJob"), follow.index("C3EscortSetGroupLeader"))
        self.assertEqual(follow[-1], "C3EscortSetTravelActor")
        self.assertNotIn("C3EscortSetGroupLeader", self.path("AwaitAssignment0", ActiveThreat=True))
        for check in ("IsAttackJob", "WorkerAttackFlag", "OwnAttack"):
            self.assert_forgotten(self.path("AwaitAssignment0", ActiveThreat=True, **{check: False}))

    def test_keyboard_replacement_wins_over_every_resume_path(self):
        for end in ("ThreatStillExists", "ThreatStatusAlive", "ActiveThreatInRange",
                    "StillHostile", "StillEnemyToPlayer"):
            result = {"AwaitingJob": False, end: False}
            self.assertIn("C3PostFollowOrderEscortResume", self.path("AwaitAssignment0", **result))
            for check in ("JobValid", "JobMatches", "WorkerAttackFlag", "OwnAttack"):
                with self.subTest(end=end, changed=check):
                    self.assert_forgotten(self.path("AwaitAssignment0", **result, **{check: False}))
        active = self.path("AwaitAssignment0", AwaitingJob=False)
        self.assertNotIn("C3PostFollowOrderEscortResume", active)
        self.assertNotIn("C3EscortThreatCandidates", active)

    def test_shared_scan_and_single_post_after_ranking(self):
        self.assertIn("C3EscortThreatCandidates", self.path("ReuseCandidates0", HasCandidateList=False))
        self.assertNotIn("C3EscortThreatCandidates", self.path("ReuseCandidates0", HasCandidateList=True))
        self.assertEqual(self.source("C3EscortFoundThreat0", "execute"), ("C3EscortScanThreats", "Completed"))
        self.assertIn("C3PostAttackOrderEscortThreat", self.path("FoundThreat0"))
        self.assertNotIn("C3PostAttackOrderEscortThreat", self.path("FoundThreat0", BestThreat=False))
        for expected, conditions in (
            (True, {"AlreadyFocused": False, "Closer": False}),
            (False, {"AlreadyFocused": False, "StillVisible": False}),
            (False, {"FocusedOnFriendly": False}),
            (True, {"AlreadyFocused": False, "ThreatBoardValid": False, "Closer": True}),
            (False, {"Closer": False, "NoFarther": False}),
            (True, {"Closer": False, "NearerWorker": True}),
            (False, {"Closer": False, "NearerWorker": False, "NoFartherWorker": False}),
            (True, {"Closer": False, "NearerWorker": False, "EarlierX": False, "EarlierY": True}),
            (False, {"Closer": False, "NearerWorker": False, "EarlierX": False, "NoLaterX": False}),
        ):
            with self.subTest(conditions=conditions):
                path = self.path("CheckFocus0", **conditions)
                self.assertEqual("C3EscortRememberThreat" in path, expected)
                self.assertNotIn("C3PostAttackOrderEscortThreat", path)

    def test_threat_selection_is_independent_of_enumeration_order(self):
        # Evaluate the emitted distance and axis comparisons for both sides of a formation.
        pairs = {}
        for name, node in self.nodes.items():
            if name.startswith(("C3EscortPrefer", "C3EscortTied")) and node.kind == "K2Node_IfThenElse":
                compare, _ = self.source(name, "Condition")
                pairs[compare] = self.source(compare, "A"), self.source(compare, "B")

        def wins(candidate, best):
            values = {}
            for point, label, distance, worker in ((candidate, "Candidate", "ThreatDistance", "WorkerRange"),
                                                   (best, "Best", "BestDistance", "BestWorkerRange")):
                values["C3Escort" + distance, "ReturnValue"] = math.dist(point, (0, 0, 0))
                values["C3Escort" + worker, "ReturnValue"] = math.dist(point, (0, 25, 0))
                for axis, value in zip("XYZ", point):
                    values["C3Escort" + label + "Axes", axis] = value
            results = {}
            for name, (a, b) in pairs.items():
                strict = 'MemberName="Less_FloatFloat"' in self.nodes[name].properties[0]
                results[name.removeprefix("C3Escort")] = values[a] < values[b] if strict else values[a] <= values[b]
            return "C3EscortRememberThreat" in self.path("CheckFocus0", **results)

        for order in itertools.permutations(((30, 40, 0), (-30, 40, 0), (0, -50, 0), (0, 60, 0))):
            winner = order[0]
            for candidate in order[1:]:
                if wins(candidate, winner):
                    winner = candidate
            self.assertEqual(winner, (-30, 40, 0))


if __name__ == "__main__":
    unittest.main()
