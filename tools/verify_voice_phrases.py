"""Replay spoken wording against the offline helper's production intent entry point."""

import argparse
import copy
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
ALL = [17, 42, 63]
FOLLOW = "followOrder"
MOVE = "goToLocationOrder"
ATTACK = "attackOrder"
FIRE = "toggleHoldFireWeaponsFreeOrder"
ESCORT = "escortOrder"
STOP = "holdPositionOrder"
ECM = "toggleECMMode"
CLOSE = "closeLanceSelector"
SLOTS = [2, 3, 4]
STOCK_WAYPOINTS = ("Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot")
NUMBERED_WAYPOINTS = (*STOCK_WAYPOINTS, "Golf", "Hotel")


def cases():
    for phrase, ids in (("Attack that, Alpha Two", [2]), ("Attack that!", [2, 3, 4])):
        yield phrase, "radio_aim", ATTACK, ids, "atlas-east", None
    for phrase, ids in (("Go weapons hot, Alpha for", [4]), ("Attack, Alfa tree", [3]),
                        ("Fire at your discretion", [2, 3, 4])):
        yield phrase, "radio_slots", FIRE, ids, None, "weaponsFree"
    for phrase in ("Don't shoot", "Do not open fire.", "Alpha Two, don’t fire!", "Check your fire, Alpha Two"):
        yield phrase, "radio_slots", FIRE, [2] if "Alpha" in phrase else [2, 3, 4], None, "holdFire"
    for phrase in ("Maintain your position", "Stay where you are", "Halt", "Hold your ground"):
        yield phrase, "baseline", "holdPositionOrder", ALL, None, None
    for phrase in ("Everybody, form back up", "The whole lance, trail my mech", "Rally back to me"):
        yield phrase, "baseline", FOLLOW, ALL, None, None
    for phrase in ("Follow me, Alpha Three", "Can you trail my mech, Alpha Three?",
                   "Alpha tree, uh, follow me", "Alfa tree, could you regroup?"):
        yield phrase, "radio_slots", FOLLOW, [3], None, None
    yield "Guard, Alpha Two", "radio_selected_friendly", None, None, None, None
    for phrase, ids in (("Alpha Two, protect", [2]), ("Escort", [2, 3, 4])):
        yield phrase, "radio_selected_friendly", ESCORT, ids, "selected-ally", None
    for phrase, waypoint in (("Roll to nav Charley", "charlie"), ("Swing to waypoint Alfa", "alpha"),
                             ("Head toward Fox Trot", "foxtrot"), ("Go to waypoint Charlie please", "charlie"),
                             ("Go to waypoint Charlie, Alpha Two", "charlie")):
        yield phrase, "radio_slots", MOVE, [2] if "Two" in phrase else [2,3,4], None, waypoint
    yield "Defend waypoint Charley please", "radio_slots", MOVE, [2,3,4], None, "charlie"
    yield "Go to waypoint Charley", "literal_charley", MOVE, [2,3,4], None, "literal-charley"
    yield "Go to waypoint Charley", "inactive_charley", None, None, None, None
    yield "Viper, guard Charley", "charlie_collision", None, None, None, None
    yield "Alpha Two, prioritize that hostile Hunch Back", "radio_aim", ATTACK, [2], "hunchback", None
    yield "Go ahead and fire into the hostile building in my sights", "aim_building", ATTACK, ALL, "turret", None
    yield "Alpha Three, change your ECM mode", "radio_slots", "toggleECMMode", [3], None, None
    for phrase in ("Javlyn 2, form on me", "Javlin two, follow me", "Javelin-two, follow me"):
        yield phrase, "baseline", FOLLOW, [42], None, None
    yield "Everyone, hit that adless", "baseline", ATTACK, ALL, "atlas-east", None
    yield "Attack that Adless", "literal_adless", ATTACK, ALL, "adless", None
    yield "Attack that Atlas", "only_adless", None, None, None, None
    yield "Attack that Adless", "unavailable_literal_adless", None, None, None, None
    for phrase in ("Javlyn to, form on me", "Javlin too form on me", "Viper, escort Javlyn to"):
        yield phrase, "number_conflict", None, None, None, None
    yield "Javlyn two, form on me", "number_conflict", FOLLOW, [42], None, None
    yield "Attack Cross Hair", "chassis_collision", ATTACK, ALL, "cross-spaced", None
    yield "Attack Crosshair", "chassis_collision", ATTACK, ALL, "cross-joined", None
    yield "Attack Cross-Hair", "chassis_collision", None, None, None, None
    for phrase in ("O Neil, follow me", "Follow me, O’Neil", "Oneil, follow me",
                   "Muller, follow me", "Keler, follow me"):
        slot = 2 if "neil" in phrase.lower() else 3 if "muller" in phrase.lower() else 4
        yield phrase, "name_variants", FOLLOW, [slot], None, None
    yield "Alpha Two, escort Muller", "name_variants", ESCORT, [2], "javelin-mech", None
    yield "O Neil, follow me", "name_collision", None, None, None, None
    yield "Alpha Four, escort O Neil", "lost_name_collision", None, None, None, None
    for phrase, scene in (
        ("Don't hold fire", "radio_slots"), ("Do not shoot that Atlas", "radio_slots"),
        ("I said, don't fire", "radio_slots"), ("Don't shoot?", "radio_slots"),
        ("Don't shoot then follow me", "radio_slots"), ("Alpha One, don't shoot", "radio_slots"),
        ("Don't follow me, Alpha Three", "radio_slots"), ("Hold fire, stranger", "radio_slots"),
        ("Viper, follow me, Rook", "baseline"), ("Follow me, AI Pilot", "radio_slots"),
        ("Oh fire!", "baseline"), ("Piper, following", "baseline"),
        ("Go to waypoint Charley or Bravo", "radio_slots"), ("Guard", "baseline"),
        ("Alpha won, follow me", "radio_slots"), ("Alpha five, hold fire", "radio_slots"),
        ("Miller, follow me", "name_variants"), ("Go ahead and prioritize that friendly Hunchback", "baseline"),
        ("Javlyn 3, follow me", "baseline"), ("Javlyn, follow me", "baseline"),
        ("Go ahead and fire into the building then follow me", "aim_building"),
        ("Everyone, hit that adless", "adless_unseen")
    ):
        yield phrase, scene, None, None, None, None
    for phrase in ("Form on me, guys.", "Okay, form on me.", "Form on me. Form on me.",
                   "Form. On me.", "Form on me form on me.", "Regroup"):
        yield phrase, "tester_callsigns", FOLLOW, [2, 3, 4], None, None
    for spoken, slot in (("Bush", 2), ("Wolf", 3), ("McMahon", 4)):
        yield f"Okay, {spoken}, follow me, guys.", "tester_callsigns", FOLLOW, [slot], None, None
    yield "McMahon, protect Wolf", "tester_callsigns", ESCORT, [4], "javelin-mech", None
    yield "Alpha Two, stop", "tester_callsigns", "holdPositionOrder", [2], None, None
    yield "Hold position", "tester_callsigns", "holdPositionOrder", [2, 3, 4], None, None
    yield "Stop shooting", "tester_callsigns", FIRE, [2, 3, 4], None, "holdFire"
    yield "Bush, follow me", "tester_callsign_exact", FOLLOW, [3], None, None
    for phrase, scene in (
        ("Bush, follow me", "tester_callsign_ambiguous"), ("McMann, follow me", "tester_callsigns"),
        ("Okay, don't stop", "baseline"), ("Form on me. Hold fire.", "baseline"),
        ("Attack. My target.", "baseline"),
    ):
        yield phrase, scene, None, None, None, None

    yield "Alpha Two, follow me", "radio_slots", FOLLOW, [2], None, None
    yield "Alpha 3 follow me", "radio_slots", FOLLOW, [3], None, None
    yield "Alfa-four. Come on back to me", "radio_slots", FOLLOW, [4], None, None
    yield "Alpha to, follow me", "radio_slots", FOLLOW, [2], None, None
    yield "Alpha Three would you please follow along behind my mech?", "radio_slots", FOLLOW, [3], None, None
    yield "Alpha Two, go to Alpha", "radio_slots", MOVE, [2], None, "alpha"
    yield "Go to Alpha", "radio_slots", MOVE, [2, 3, 4], None, "alpha"
    yield "Alpha Four, escort Alpha Two", "radio_slots", ESCORT, [4], "viper-mech", None
    yield "Alpha Four, follow me", "radio_lost_slot", FOLLOW, [4], None, None
    yield "Alpha Four, follow me", "radio_missing_slot", FOLLOW, [4], None, None
    yield "Alpha Two, follow me", "radio_name_collision", FOLLOW, [2], None, None
    for phrase, scene in (
        ("Alpha One, follow me", "radio_slots"), ("Alpha Three, follow me", "radio_lost_slot"),
        ("Alpha Three, follow me", "radio_missing_slot"), ("Alpha Two, follow me", "radio_duplicate_slot"),
    ):
        yield phrase, scene, None, None, None, None
    for address, recipients in (
        ("", ALL), ("Everyone ", ALL), ("All units, ", ALL),
        ("Viper. ", [17]), ("Javelin Two - ", [42]), ("Rook, ", [63]),
    ):
        for order in (
            "come to me", "come back to me", "come on back to me", "regroup with me", "rally to me",
            "back to me, now", "come-to-me", "please return to formation", "head back to me", "get back here",
            "fall back to me", "stack up behind me", "could you come over to me?",
        ):
            yield address + order, "baseline", FOLLOW, recipients, None, None
    for order in (
        "Go to the target location", "Head to that location", "All units go to location",
        "park on the reticle", "move to location", "please shift to the ground I'm looking at",
        "get over to that marked position", "head for this location", "push up to my reticle",
    ):
        yield order, "ground", MOVE, ALL, None, None
    for order in ("nav Bravo", "waypoint Charlie", "push to nav Charlie", "nav Bravo now"):
        marker = "bravo" if "Bravo" in order else "charlie"
        yield order, "baseline", MOVE, ALL, None, marker
    for marker in STOCK_WAYPOINTS:
        yield f"go to {marker}", "stock_waypoints", MOVE, ALL, None, marker.lower()
        yield f"head checkpoint {marker}", "stock_waypoints", MOVE, ALL, None, marker.lower()
    yield "Viper, head to checkpoint Bravo", "baseline", MOVE, [17], None, "bravo"
    yield "Javelin Two, go to Charlie", "baseline", MOVE, [42], None, "charlie"
    yield "Go ahead and proceed to Nav Charlie.", "stock_waypoints", MOVE, ALL, None, "charlie"
    yield "Alpha Three, go ahead and proceed to Nav Charlie", "radio_slots", MOVE, [3], None, "charlie"
    yield "Everyone, could you go to Foxtrot now?", "stock_waypoints", MOVE, ALL, None, "foxtrot"
    for marker in NUMBERED_WAYPOINTS:
        yield f"Go to the {marker} waypoint.", "numbered_waypoints", MOVE, ALL, None, marker.lower()
        yield f"Viper, head directly to {marker} checkpoint", "numbered_waypoints", MOVE, [17], None, marker.lower()
    yield "Everyone, defend the Hotel waypoint", "numbered_waypoints", MOVE, ALL, None, "hotel"
    yield "Go to the X ray waypoint", "many_waypoints", MOVE, ALL, None, "x-ray"
    yield "Viper, go to waypoint 70", "many_waypoints", MOVE, [17], None, "70"
    yield "Defend waypoint 70", "many_waypoints", MOVE, ALL, None, "70"
    for lead in ("Proceed to nav", "Proceed to waypoint"):
        for spoken, marker in (("X Ray", "x-ray"), ("7", "7"), ("seven", "7"),
                               ("twenty-seven", "27"), ("two seven", "27"), ("number seventy", "70"),
                               ("one hundred and twenty-seven", "127"), ("Rally Point North", "rally-north")):
            yield f"{lead} {spoken}.", "freeform_waypoints", MOVE, ALL, None, marker
        yield f"Alpha Three, {lead} Charlie", "radio_slots", MOVE, [3], None, "charlie"
        yield f"{lead} Seven", "literal_number_name", MOVE, ALL, None, "named-seven"
        yield f"{lead} thirty", "inactive_numeric_waypoint", None, None, None, None
        yield f"{lead} twenty seven", "ambiguous_numeric_waypoint", None, None, None, None
        yield f"{lead} arbitrary unlisted marker", "freeform_waypoints", None, None, None, None
    for waypoint in STOCK_WAYPOINTS:
        for phrase in (f"go defend {waypoint}", f"defend waypoint {waypoint}", f"guard navpoint {waypoint}",
                       f"all units, hold checkpoint {waypoint}", f"cover the {waypoint} waypoint",
                       f"please protect the check point {waypoint}"):
            yield phrase, "stock_waypoints", MOVE, ALL, None, waypoint.lower()
    yield "Viper, kindly defend Bravo, over", "baseline", MOVE, [17], None, "bravo"
    for phrase in ("Viper, escort Rook", "Viper escort Rook", "Viper, go escort Rook",
                   "Viper, guard Rook", "Viper, protect Rook", "Viper, screen Rook",
                   "Viper, shepherd Rook", "Viper, watch Rook's back", "Viper, watch Rook's six",
                   "Viper, keep Rook safe", "Viper. provide cover for Rook",
                   "Viper, could you escort Rook?", "Viper, escort Rook, over", "Viper escort Rook over"):
        yield phrase, "baseline", ESCORT, [17], "rook-mech", None
    for phrase in ("Rook, escort that unit", "Rook, escort my target", "Rook, escort my selected target",
                   "Rook, cover that friendly", "Rook, escort the selected friendly unit",
                   "Rook, protect that friendly contact", "Rook, kindly run escort for my friendly target"):
        yield phrase, "selected_friendly", ESCORT, [63], "selected-ally", None
    for phrase in ("Alpha Two, guard that target", "Alpha Two, protect my target", "Alpha Two, guard the selected target"):
        yield phrase, "radio_selected_friendly", ESCORT, [2], "selected-ally", None
    yield "Alpha Two, guard that target", "radio_slots", None, None, None, None
    yield "Everyone guard that target", "radio_selected_friendly", ESCORT, [2, 3, 4], "selected-ally", None
    yield "Protect my target", "radio_selected_self", ESCORT, [3, 4], "viper-mech", None
    yield "Escort Rook", "baseline", ESCORT, [17, 42], "rook-mech", None
    yield "Alpha Two, protect my target", "radio_selected_self", None, None, None, None
    for order in (
        "Go hit that target", "Go and hit that target", "Go shoot that",
        "please light up that", "kill this one", "blast the one under the sight",
        "Attack that target", "Attack the target", "hit the target in my cross hairs",
    ):
        yield order, "split_aim", ATTACK, ALL, "atlas-east", None
    for order in (
        "Attack my target now!", "Go and attack my target right now", "attack, my target.",
        "Please attack my target", "dump the locked target", "engage what I've got locked",
        "put rounds into my target", "All units attack my target", "Attack that target", "Go hit that target",
        "Attack the target",
    ):
        yield order, "unknown_visibility", ATTACK, ALL, "hunchback", None
    for order in ("attack that Atlas", "drop that Atlas", "please smash the Atlas", "whack the Atlas please"):
        yield order, "baseline", ATTACK, ALL, "atlas-east", None
    for order in ("SEAS FIRE!", "seize fire", "keep the guns quiet", "put your guns on hold"):
        yield order, "baseline", FIRE, ALL, None, "holdFire"
    for order in ("attack", "you're weapons free", "all units, permission to fire granted", "All fire!"):
        yield order, "baseline", FIRE, ALL, None, "weaponsFree"
    yield "Viper, all fire", "baseline", FIRE, [17], None, "weaponsFree"
    yield "flip fire status", "baseline", FIRE, ALL, None, None
    yield "Viper, swap your ecm mode", "baseline", "toggleECMMode", [17], None, None
    yield "everyone, dismiss the command wheel", "baseline", "closeLanceSelector", [], None, None
    for verb in ("cover", "guard", "protect", "defend"):
        yield f"Viper, {verb} Charlie", "charlie_collision", None, None, None, None
        yield f"Viper, {verb} Charlie", "charlie_pilot_only", ESCORT, [17], "rook-mech", None
        yield f"Viper, {verb} Charlie", "baseline", MOVE, [17], None, "charlie"
    yield "Viper, cover Charlie", "charlie_lost_pilot", None, None, None, None
    yield "Viper, escort Charlie", "charlie_collision", ESCORT, [17], "rook-mech", None
    yield "Viper, defend waypoint Charlie", "charlie_collision", MOVE, [17], None, "charlie"
    yield "Charlie, defend waypoint Charlie", "charlie_collision", MOVE, [63], None, "charlie"
    yield "Everyone, escort Charlie", "charlie_collision", ESCORT, [17, 42], "rook-mech", None
    yield "Viper, defend waypoint Charlie", "charlie_pilot_only", None, None, None, None
    yield "Viper, escort Charlie", "baseline", None, None, None, None

    yield "Alpha Three, tuck in behind the lead mech", "radio_slots", FOLLOW, [3], None, None
    yield "Could you all tail me for a bit?", "baseline", FOLLOW, ALL, None, None
    yield "Viper, move up to the spot I'm indicating", "ground", MOVE, [17], None, None
    yield "Take that spot I'm pointing at", "ground", MOVE, ALL, None, None
    yield "Take that spot I'm pointing at", "baseline", None, None, None, None
    for phrase in ("Could you all move to nav Charlie", "Go ahead, proceed to waypoint Charlie",
                   "Make your way over to checkpoint Charlie", "Lock down waypoint Charlie"):
        yield phrase, "baseline", MOVE, ALL, None, "charlie"
    yield "Go ahead, proceed to waypoint Charlie then open fire", "baseline", None, None, None, None
    yield "Advance straight to the Rally Point North waypoint", "freeform_waypoints", MOVE, ALL, None, "rally-north"
    yield "Lock down waypoint two seven", "freeform_waypoints", MOVE, ALL, None, "27"
    yield "Defend the Rally Point North waypoint", "freeform_waypoints", MOVE, ALL, None, "rally-north"
    yield "Alpha Two, take up defense at waypoint Charlie", "radio_slots", MOVE, [2], None, "charlie"
    yield "Bodyguard the highlighted pilot", "selected_friendly", ESCORT, ALL, "selected-ally", None
    yield "Bodyguard the highlighted pilot", "baseline", None, None, None, None
    yield "Viper, stay with Rook and keep him safe", "baseline", ESCORT, [17], "rook-mech", None
    yield "Focus my target", "split_aim", ATTACK, ALL, "hunchback", None
    yield "Focus my target", "no_target", None, None, None, None
    yield "Go after my target please", "split_aim", ATTACK, ALL, "hunchback", None
    yield "Go after my target please", "no_target", None, None, None, None
    yield "Everyone, target the mech I'm locked on to", "split_aim", ATTACK, ALL, "hunchback", None
    yield "Open up on the target", "split_aim", ATTACK, ALL, "atlas-east", None
    yield "Open up on the target", "unknown_visibility", ATTACK, ALL, "hunchback", None
    yield "Open up on the target", "friendly_reticle", None, None, None, None
    yield "Fire on the thing I'm aiming at", "split_aim", ATTACK, ALL, "atlas-east", None
    yield "Hit whatever my reticle is over", "unknown_visibility", None, None, None, None
    yield "Clear that target", "split_aim", None, None, None, None
    yield "Switch fire to the mech under the reticle", "split_aim", ATTACK, ALL, "atlas-east", None
    yield "Take out the nearest hostile mech to my reticle", "mech_projection", ATTACK, ALL, "atlas-east", None
    yield "Viper, shoot the tank right there", "aim_vehicle", ATTACK, [17], "tank", None
    yield "Destroy the hostile vehicle in my sights", "aim_vehicle", ATTACK, ALL, "tank", None
    yield "Destroy the hostile vehicle in my sights", "split_aim", None, None, None, None
    yield "Fire at the building I'm pointing to", "aim_building", ATTACK, ALL, "turret", None
    yield "Knock that structure down", "aim_building", ATTACK, ALL, "turret", None
    yield "Knock that structure down", "aim_vehicle", None, None, None, None
    yield "Everyone hit the Jenner I I C", "jenner_variants", ATTACK, ALL, "jenner-iic", None
    yield "Get that Jenner out of the fight", "jenner_variants", ATTACK, ALL, "jenner-base", None
    yield "I need you to take down the Atlas", "baseline", ATTACK, ALL, "atlas-east", None
    yield "Alpha Two, keep every weapon on hold", "radio_slots", FIRE, [2], None, "holdFire"
    yield "Hold your shots", "baseline", FIRE, ALL, None, "holdFire"
    yield "All units, open fire", "baseline", FIRE, ALL, None, "weaponsFree"
    yield "Alpha Two, guns hot", "radio_slots", FIRE, [2], None, "weaponsFree"
    yield "Everyone toggle fire", "baseline", FIRE, ALL, None, None
    yield "Alpha Three, change to the opposite fire setting", "radio_slots", FIRE, [3], None, None
    yield "Alpha Three, next ECM setting", "radio_slots", "toggleECMMode", [3], None, None
    yield "Cycle up to the next ECM setting", "baseline", "toggleECMMode", ALL, None, None
    for phrase in ("Close out the pilot order list", "Dismiss the orders picker"):
        yield phrase, "baseline", "closeLanceSelector", [], None, None
        yield "Viper, " + phrase, "baseline", None, None, None, None
    for order, scene in (
        ("attack that", "unknown_visibility"), ("attack that target", "friendly_reticle"),
        ("attack the target", "no_target"), ("attack that target", "friendly_lock"),
        ("Attack my target now", "no_target"), ("Attack my target", "friendly_lock"),
        ("Go to the target location", "baseline"), ("nav Foxtrot", "baseline"),
        ("do not attack my target now", "baseline"), ("are they on my target?", "baseline"),
        ("he said attack my target", "baseline"), ("attack my target if it is hostile", "baseline"),
        ("attack my target and form on me", "baseline"), ("zeke, go hit that target", "split_aim"),
        ("don't go to foxtrot", "baseline"), ("is nav alpha clear", "baseline"),
        ("follow me to nav alpha", "baseline"), ("atlas form on me", "baseline"),
        ("nobody come to me", "baseline"), ("attack that cat", "baseline"),
        ("quote go there unquote", "ground"), ("go or attack my target", "baseline"),
        ("follow me. attack that target.", "split_aim"), ("Viper close the order wheel", "baseline"),
        ("are we weapons free?", "baseline"), ("turn off ECM", "baseline"),
        ("hold fire until I say weapons free", "baseline"),
        ("do not say all fire", "baseline"), ("all fire?", "baseline"),
        ("go to Alpha", "ground"), ("Go to the Alpha waypoint.", "ground"),
        ("head checkpoint Alpha", "inactive_waypoint"),
        ("go to Alpha", "ambiguous_waypoint"), ("go to Unknown", "ground"),
        ("guard that target", "split_aim"), ("defend that target", "split_aim"),
        ("protect my target", "baseline"),
        ("Viper, escort Viper", "baseline"), ("Alright, well.", "baseline"),
        ("Go ahead and proceed to Nav Charlie then attack", "stock_waypoints"),
        ("Viper, escort Rookie", "baseline"), ("Viper, escort that", "baseline"),
        ("Viper, escort Rook", "ambiguous_friendly"), ("Viper, escort waypoint Alpha", "stock_waypoints"),
        ("Should Viper escort Rook?", "baseline"), ("Rook's under fire", "baseline"),
        ("Viper, escort Rook and defend Alpha", "stock_waypoints"), ("Viper, don't guard Rook", "baseline"),
        ("If Rook gets hit, Viper escort him", "baseline"), ("go defend Alpha when we arrive", "stock_waypoints"),
        ("Defend waypoint Golf", "stock_waypoints"), ("go defend Alpha", "inactive_waypoint"),
        ("defend waypoint Alpha", "ambiguous_waypoint"), ("check point Alpha", "stock_waypoints"),
        ("Viper, escort Rook then attack my target", "baseline"), ("please form on me over", "baseline"),
        ("don't come on back to me", "baseline"),
    ):
        yield order, scene, None, None, None, None

    yield from release_cases()


def release_cases():
    """Repeat the 0.1.6 review and transfer cases on production release snapshots."""
    orders = {
        "follow me": (FOLLOW, None, None), "come on back to me": (FOLLOW, None, None),
        "hold position": (STOP, None, None), "hold fire": (FIRE, None, "holdFire"),
        "don't fire": (FIRE, None, "holdFire"), "weapons free": (FIRE, None, "weaponsFree"),
        "attack": (FIRE, None, "weaponsFree"), "attack that": (ATTACK, "atlas-east", None),
        "attack my target": (ATTACK, "hunchback", None), "attack that atlas": (ATTACK, "atlas-east", None),
        "go to this location": (MOVE, None, None), "proceed to nav Charlie": (MOVE, None, "charlie"),
        "defend Charlie": (MOVE, None, "charlie"), "defend waypoint Charlie": (MOVE, None, "charlie"),
        "guard my target": (ESCORT, "ally", None), "protect": (ESCORT, "ally", None),
        "toggle ECM": (ECM, None, None),
    }
    for body, (action, target, detail) in orders.items():
        scene = "release_ground" if body == "go to this location" else "release"
        forms = [f"Alpha Two, {body}", f"Alpha Two {body}", f"Alpha Two. {body}", f"Alpha2, {body}",
                 f"Alpha Two, {body} please", f"Alpha Two, {body} now"]
        if body != "protect":
            forms.append(f"{body}, Alpha Two")
        if body != "don't fire":
            forms.extend([f"Alpha Two, could you {body}?", f"Alpha Two, {body}. Alpha Two, {body}."])
        if body in ("follow me", "hold fire", "hold position", "weapons free", "proceed to nav Charlie",
                    "go to this location"):
            forms.append(f"{body} Alpha Two")
        for phrase in forms:
            yield phrase, scene, action, [2], target, detail

    for verb in ("defend", "guard", "protect", "cover"):
        for ending in ("", " please", ", please", " now", " over", ", over"):
            phrase = f"{verb} Charlie{ending}"
            yield phrase, "release", MOVE, SLOTS, None, "charlie"
            yield phrase, "release_collision", None, None, None, None

    for phrase in ("Close orders", "Close lance order", "Close lance orders", "Cancel orders",
                   "Cancel lance orders", "Close lands orders"):
        yield phrase, "release", CLOSE, [], None, None
    for phrase in ("Attack", "Attack that", "Attack my target"):
        action, target, detail = orders[phrase.lower()]
        yield phrase, "release", action, SLOTS, target, detail
    yield "Form. On me.", "release", FOLLOW, SLOTS, None, None
    yield "Go to Alpha", "release", MOVE, SLOTS, None, "alpha"
    yield "Defend Bravo over", "release", MOVE, SLOTS, None, "bravo"
    for phrase in ("Alpha Two, escort Alpha Four", "Alpha Two, escort Alpha4"):
        yield phrase, "release", ESCORT, [2], "rook-mech", None
    for phrase in ("Alpha Two, please protect my target", "Alpha Two, guard"):
        yield phrase, "release", ESCORT, [2], "ally", None
    for slot, name in enumerate(("Bush", "Wolf", "McMahon"), 2):
        yield f"{name}, follow me", "release_tester", FOLLOW, [slot], None, None
    yield "Alpha Two, hold fire", "release_ai", FIRE, [2], None, "holdFire"
    yield "Escort Charlie", "release_collision", ESCORT, [2, 3], "rook-mech", None
    yield "Defend waypoint Charlie", "release_collision", MOVE, SLOTS, None, "charlie"
    yield "Proceed to nav 7", "number_shadow", MOVE, SLOTS, None, "seven-numeric"
    for phrase in ("Alpha Two, follow me", "Alpha2, follow me"):
        yield phrase, "slot_clash", FOLLOW, [2], None, None
    yield "Attack that mech", "near_mech", ATTACK, SLOTS, "hunchback", None
    for scene, phrases in {
        "release_ai": ("AI Pilot, follow me",), "release_lost": ("Cover Charlie",),
        "release_inactive": ("Go to Charlie",), "number_shadow": ("Proceed to nav Seven",),
        "slot_clash": ("Alpha1, hold position", "Alpha One, hold position"),
        "missing_two": ("Alpha Two, hold fire", "Alpha2, hold fire", "Rook, guard Alpha2"),
        "same_id": ("Alpha Two, follow me", "Viper, follow me", "Javelin Two, follow me"),
        "edge_mech": ("Attack the mech under my reticle", "Attack that mech", "Attack that"),
        "release_unlocked": ("Attack my target",), "release_no_selection": ("Protect my target",),
        "release": ("Don't hold fire", "Do not shoot that Atlas", "Alpha One, don't shoot",
                    "Don't follow me, Alpha Three", "Hold fire, stranger", "Hold fire and follow me",
                    "Attack then hold position", "Attack my target or follow me", "If I move, follow me",
                    "I said follow me", "Go to waypoint Charlie or Bravo", "Alpha five, follow me",
                    "Alpha One follow me", "Alpha1, follow me", "Viper, follow me, Rook", "Are we weapons free?",
                    "Follow me, except Viper", "Hold fire until I say weapons free", "Go to nav Unknown",
                    "Never attack that", "Guard, Alpha Two", "Alpha Two, escort Alpha Two", "Form on me. Hold fire.",
                    "Attack. My target."),
    }.items():
        for phrase in phrases:
            yield phrase, scene, None, None, None, None

    for phrase in ("Alpha Two, follow me", "AI, follow me", "AI Pilot, follow me", "Attack that",
                   "Alpha 4, protect my target"):
        yield phrase, "sparse", None, None, None, None
    for address, slots in (("", [3, 4]), ("Alpha Three, ", [3]), ("Alpha Four, ", [4])):
        yield address + "Follow me", "sparse", FOLLOW, slots, None, None
    for phrase in ("Alpha 3, defend Kilo", "Alpha Three defend Kilo please"):
        yield phrase, "sparse", MOVE, [3], None, "kilo"
    yield "Go to Echo", "sparse", MOVE, [3, 4], None, "echo"
    yield "Go to this location", "sparse", MOVE, [3, 4], None, None
    yield "Alpha Three, attack my target", "sparse", ATTACK, [3], "dasher", None
    for phrase in ("Attack that mech", "Attack Dasher", "Attack a Dasher", "Attack that Dasher FMT-A",
                   "Attack that Dasher FMT A"):
        yield phrase, "sparse", ATTACK, [3, 4], "dasher", None
    yield "Attack that Koshi", "sparse", ATTACK, [3, 4], "koshi", None
    yield "Alpha Three, protect Alpha Four", "sparse", ESCORT, [3], "rook-mech", None
    yield "Alpha 4 protect Alpha 3", "sparse", ESCORT, [4], "javelin-mech", None

    for body in ("guard selected target", "guard the selected target", "escort my selected unit",
                 "escort the selected unit", "escort the unit I selected", "protect the friendly I have selected",
                 "protect that ally"):
        yield "Alpha Two, " + body, "release", ESCORT, [2], "ally", None
    for body in ("check fire", "dont shoot", "please do not fire"):
        yield "Alpha Two, " + body, "release", FIRE, [2], None, "holdFire"
    yield "Alpha Two, hold still", "release", STOP, [2], None, None
    for lead in ("I want you to", "I need you to", "please,", "please"):
        yield f"Alpha Two, {lead} follow me", "release", FOLLOW, [2], None, None
    for body in ("defend waypoint Charlie over", "defend waypoint Charlie, over", "nav Charlie", "nav point Charlie"):
        yield "Alpha Two, " + body, "release", MOVE, [2], None, "charlie"
    yield "Alpha Two, attack, my target", "release", ATTACK, [2], "hunchback", None
    for phrase in ("Stop! Stop!", "Stop. Stop.", "Follow me, follow me", "Follow me! Follow me!"):
        yield phrase, "release", STOP if phrase.startswith("Stop") else FOLLOW, SLOTS, None, None
    yield "Attack the nearest Atlas", "release", ATTACK, SLOTS, "atlas-east", None
    yield "Go to point Charlie", "release", MOVE, SLOTS, None, "charlie"
    for phrase in ("Go to where I am looking", "Go to where I am pointing", "Go right there", "Move right here",
                   "Move to my crosshair"):
        yield phrase, "release_ground", MOVE, SLOTS, None, None

    for slot in (3, 4):
        for prefix in ("Alpha", "Alfa"):
            word = f"{prefix}{slot}"
            for first in ("Alpha1", "Alfa1"):
                yield f"{first}, guard {word}", "release_ai", None, None, None, None
            for body in ("come on back to me", "protect my target", "attack my target", "attack that"):
                action, target, detail = orders["guard my target" if body == "protect my target" else body]
                yield f"{word}, {body}", "release_ai", action, [slot], target, detail
            yield f"{word}, proceed to waypoint Bravo", "release_ai", MOVE, [slot], None, "bravo"
            for phrase in (f"{word}. Cease fire!", f"{word}, please do not shoot.", f"Don't shoot, {word}"):
                yield phrase, "release_ai", FIRE, [slot], None, "holdFire"
            for body in ("hold fire then attack", "don't attack", "do not fire at the Atlas", "don't shoot?"):
                yield f"{word}, {body}", "release_ai", None, None, None, None
            for scene, body in (("missing_two", "guard Alpha2"), ("release_collision", "guard Charlie please"),
                                ("release_inactive", "protect Charlie now"), ("release_no_selection", "guard my target"),
                                ("release_unlocked", "attack my target")):
                yield f"{word}, {body}", scene, None, None, None, None
            for body in ("go to Charlie", "defend waypoint Charlie"):
                yield f"{word}, {body}", "release_collision", MOVE, [slot], None, "charlie"
            yield f"{word}, defend Bravo now", "release_collision", MOVE, [slot], None, "bravo"
            yield f"Hold position {word}", "release_ai", STOP, [slot], None, None
            yield f"Guard, {word}", "release_ai", None, None, None, None

    # Boundary cases beyond the original review matrix.
    for scene, phrases in {
        "release": ("Please attack Alpha Two", "Could you attack Alpha Three?", "Alpha Two, do not attack",
                    "Alpha2, please don't fire, Alpha3", "Alpha2, follow me! Alpha3, follow me!",
                    "Alpha2, follow me. Alpha2, hold fire.", "Alpha2, cancel lance orders",
                    "Rook, go to waypoint Charlie Alpha2", "Hold fire, Alpha2, Alpha3",
                    "Alpha Two, don't open fire at that mech", "Attack another Atlas"),
        "vanished": ("Protect Charlie", "Guard Charley now", "Cover Charlie, over", "Escort Charlie"),
        "same_pawn": ("Viper, follow me", "Alpha2, hold fire", "Rook, escort Viper"),
        "stale_literal": ("Defend waypoint Charlie now", "Go to waypoint Charlie Alpha2"),
        "near_mech": ("Attack the mech under my reticle", "Shoot the mech in my sights"),
        "blocked_mech": ("Attack that mech", "Attack the mech under my reticle"),
        "vehicle_hit": ("Attack that mech",), "no_projection": ("Attack that mech",),
        "far_mech": ("Attack that mech",), "wide_far": ("Attack that mech",),
        "no_prior": ("Attack the next Jenner", "Attack another Jenner"),
    }.items():
        for phrase in phrases:
            yield phrase, scene, None, None, None, None
    yield "Alpha Two attack, my target", "release", ATTACK, [2], "hunchback", None
    yield "Attack that Alpha2", "release", ATTACK, [2], "atlas-east", None
    yield "Attack the mech under my reticle", "release", ATTACK, SLOTS, "atlas-east", None
    yield "Attack that mech", "wide_near", ATTACK, SLOTS, "hunchback", None
    yield "Defend waypoint Charlie", "vanished", MOVE, [2, 3], None, "charlie"
    yield "Defend waypoint Charlie now", "live_literal", MOVE, SLOTS, None, "charlie-now"
    yield "Go to waypoint Charlie Alpha2", "live_literal", MOVE, SLOTS, None, "charlie-slot"
    yield "Guard Charlie now", "named_tail", ESCORT, [2, 3], "rook-mech", None
    yield "Attack that Jenner", "no_prior", ATTACK, SLOTS, "jr-1", None
    yield "Attack that Jenner", "posted_first", ATTACK, SLOTS, "jr-2", None
    yield "Attack the nearest Jenner", "posted_first", ATTACK, SLOTS, "jr-1", None
    yield "Attack the closest Jenner IIC", "posted_first", ATTACK, SLOTS, "jr-3", None
    yield "Attack another Jenner", "posted_second", ATTACK, SLOTS, "jr-3", None
    yield "Attack the next Jenner", "posted_third", ATTACK, SLOTS, "jr-1", None
    yield "Attack another Atlas", "locked_atlas", ATTACK, SLOTS, "atlas-west", None
    yield "Attack an Atlas", "locked_atlas", ATTACK, SLOTS, "atlas-east", None
    yield "Attack the next Atlas", "posted_atlas", ATTACK, SLOTS, "atlas-east", None


def release_scenes(scenes, baseline):
    base = copy.deepcopy(baseline)
    base["lance"] = base["lance"][1:]
    for slot, member in enumerate(base["lance"], 2):
        member["squadMemberId"] = slot
    base["selectedFriendly"] = {"id": "ally", "generation": 1}
    base["reticle"]["hitActor"] = base["contacts"][1]["actor"]
    for contact in base["contacts"][:2]:
        contact["kind"] = "Mech"
    base["waypoints"].append({
        "name": "Alpha", "marker": {"id": "alpha", "generation": 1},
        "location": {"x": 1234, "y": 281, "z": 10}, "active": True,
    })
    scenes["release"] = base

    def variant(name, **changes):
        scene = copy.deepcopy(base)
        scene.update(changes)
        scenes[name] = scene
        return scene

    variant("release_ground", reticle={"groundHit": base["waypoints"][0]["location"]})
    variant("release_unlocked", nativeAttackTarget=None, playerLock=None)
    variant("release_no_selection", selectedFriendly=None)
    for scene, names in (("release_ai", ["AI Pilot"] * 3), ("release_tester", ["Busch", "Wolff", "Mcmahan"]),
                         ("slot_clash", ["Viper", "Alpha Two", "Alpha One"])):
        for member, name in zip(variant(scene)["lance"], names):
            member["callsign"] = name
    missing = variant("missing_two")["lance"]
    del missing[0]
    missing[0]["callsign"] = "Alpha Two"
    variant("same_id")["lance"][1]["squadMemberId"] = 2
    variant("release_collision")["lance"][2]["callsign"] = "Charlie"
    variant("release_lost")["lance"][2].update(callsign="Charlie", operational=False)
    variant("release_inactive")["waypoints"][2]["active"] = False
    labels = variant("number_shadow")["waypoints"]
    labels[1]["name"] = "Seven"
    labels[2]["name"] = "7"
    labels[2]["marker"]["id"] = "seven-numeric"
    for name, x, y, hit in (("near_mech", 972, 540, {}), ("edge_mech", 8, 8, {"hitActor": base["lance"][0]["pawn"]})):
        scene = variant(name, reticle=hit, viewport={"x": 1920, "y": 1080})
        scene["contacts"] = scene["contacts"][:1]
        scene["contacts"][0]["projection"] = {"x": x, "y": y, "projected": True}

    sparse = variant("sparse", selectedFriendly=None, playerLock=None, viewport={"x": 2048, "y": 1280},
                     reticle={"groundHit": base["waypoints"][0]["location"]})
    del sparse["lance"][0]
    for member in sparse["lance"]:
        member.update(callsign="AI", fireMode="WeaponsFree")
    sparse["contacts"] = sparse["contacts"][:2]
    for contact, chassis, unit, x, y in zip(sparse["contacts"], ("Dasher", "Koshi"), ("FMT-A", "MLX-B"),
                                           (973, 1944), (618, 549)):
        contact.update(chassis=chassis, displayName=f"{chassis} {unit}", projection={"x": x, "y": y, "projected": True})
        contact["actor"]["id"] = chassis.lower()
    sparse["nativeAttackTarget"] = sparse["contacts"][0]["actor"]
    del sparse["waypoints"][1]
    for marker, label in zip(sparse["waypoints"], ("Echo", "Delta", "Kilo")):
        marker["name"] = label
        marker["marker"]["id"] = label.lower()

    variant("vanished", lance=base["lance"][:2], reservedCallsigns=["Charlie"])
    variant("same_pawn")["lance"][1].update(pawn=base["lance"][0]["pawn"], operational=False)
    variant("named_tail")["lance"][2]["callsign"] = "Charlie Now"
    for name, active in (("stale_literal", False), ("live_literal", True)):
        markers = variant(name)["waypoints"]
        for label, identity in (("Charlie Now", "charlie-now"), ("Charlie Alpha2", "charlie-slot")):
            markers.append({**markers[2], "name": label, "marker": {"id": identity, "generation": 1}, "active": active})
    for name in ("blocked_mech", "vehicle_hit", "no_projection", "far_mech", "wide_near", "wide_far"):
        scenes[name] = copy.deepcopy(scenes["near_mech"])
    scenes["blocked_mech"]["reticle"] = {"hitActor": base["lance"][0]["pawn"]}
    tank = {**base["contacts"][0], "actor": {"id": "tank", "generation": 1}, "kind": "Vehicle", "chassis": ""}
    scenes["vehicle_hit"]["contacts"].append(tank)
    scenes["vehicle_hit"]["reticle"] = {"hitActor": tank["actor"]}
    del scenes["no_projection"]["contacts"][0]["projection"]
    scenes["far_mech"]["contacts"][0]["projection"]["x"] = 1069
    for name, dx in (("wide_near", 144), ("wide_far", 145)):
        scenes[name]["viewport"].update(x=3440, y=1440)
        scenes[name]["contacts"][0]["projection"].update(x=1720+dx, y=720)
    for name, posted in (("no_prior", None), ("posted_first", 0), ("posted_second", 1), ("posted_third", 2)):
        scene = variant(name, nativeAttackTarget=None, playerLock=None, reticle={})
        for i, contact in enumerate(scene["contacts"]):
            contact.update(actor={"id": f"jr-{i+1}", "generation": 1}, kind="Mech", distanceCm=5000+3000*i,
                           chassis="Jenner IIC" if i == 2 else "Jenner", visibility="Visible")
        if posted is not None:
            for member in scene["lance"]:
                member["lastPostedTarget"] = scene["contacts"][posted]["actor"]
    for name in ("locked_atlas", "posted_atlas"):
        scene = variant(name, nativeAttackTarget=base["contacts"][1]["actor"], playerLock=None, reticle={})
        scene["contacts"][1]["distanceCm"] = 7500
        scene["contacts"][2].update(distanceCm=8000, visibility="Visible")
        if name == "posted_atlas":
            for member in scene["lance"]:
                member["lastPostedTarget"] = scene["contacts"][2]["actor"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("helper", type=Path, help="built C3.Speech executable")
    args = parser.parse_args()
    baseline = json.loads((ROOT / "harness/scenarios.json").read_text(encoding="utf-8"))["baseline"]
    scenes = {name: copy.deepcopy(baseline) for name in (
        "baseline", "ground", "split_aim", "unknown_visibility", "no_target", "friendly_lock", "friendly_reticle",
        "stock_waypoints", "numbered_waypoints", "many_waypoints", "inactive_waypoint", "ambiguous_waypoint",
        "selected_friendly", "ambiguous_friendly",
    )}
    scenes["ground"]["reticle"] = {"groundHit": {"x": 4500, "y": -1300, "z": 210}}
    scenes["split_aim"]["reticle"]["hitActor"] = baseline["contacts"][1]["actor"]
    scenes["unknown_visibility"]["reticle"] = {}
    scenes["unknown_visibility"]["contacts"][0]["visibility"] = "Unknown"
    scenes["no_target"]["nativeAttackTarget"] = None
    scenes["no_target"]["reticle"] = {}
    scenes["friendly_lock"]["contacts"][0]["attitude"] = "Friendly"
    scenes["friendly_lock"]["reticle"] = {}
    scenes["friendly_reticle"]["reticle"]["hitActor"] = {"id": "rook-mech", "generation": 1}
    scenes["numbered_waypoints"]["waypoints"] = [
        {"marker": {"id": marker.lower(), "generation": 1}, "name": marker, "active": True,
         "location": {"x": 1000 + index * 750, "y": 1400, "z": 150}}
        for index, marker in enumerate(NUMBERED_WAYPOINTS)
    ]
    scenes["stock_waypoints"]["waypoints"] = scenes["numbered_waypoints"]["waypoints"][:len(STOCK_WAYPOINTS)]
    radio = copy.deepcopy(scenes["stock_waypoints"])
    radio["lance"] = [{**member, "squadMemberId": slot, "callsign": "AI Pilot"}
                      for slot, member in enumerate(radio["lance"][1:], start=2)]
    scenes["radio_slots"] = radio
    scenes["radio_aim"] = {**radio, "reticle": scenes["split_aim"]["reticle"]}
    scenes["name_variants"] = copy.deepcopy(radio)
    for member, name in zip(scenes["name_variants"]["lance"], ("O'Neil", "Müller", "Keller")):
        member["callsign"] = name
    scenes["name_collision"] = copy.deepcopy(scenes["name_variants"])
    scenes["name_collision"]["lance"][1]["callsign"] = "O-Neil"
    scenes["lost_name_collision"] = copy.deepcopy(scenes["name_collision"])
    scenes["lost_name_collision"]["lance"][1]["operational"] = False
    scenes["literal_charley"] = copy.deepcopy(radio)
    scenes["literal_charley"]["waypoints"].append(
        {**radio["waypoints"][2], "name": "Charley", "marker": {"id": "literal-charley", "generation": 1}})
    scenes["inactive_charley"] = copy.deepcopy(scenes["literal_charley"])
    scenes["inactive_charley"]["waypoints"][-1]["active"] = False
    scenes["tester_callsigns"] = copy.deepcopy(radio)
    for member, name in zip(scenes["tester_callsigns"]["lance"], ("Busch", "Wolff", "Mcmahan")):
        member["callsign"] = name
    scenes["tester_callsign_exact"] = copy.deepcopy(scenes["tester_callsigns"])
    scenes["tester_callsign_exact"]["lance"][1]["callsign"] = "Bush"
    scenes["tester_callsign_ambiguous"] = copy.deepcopy(scenes["tester_callsigns"])
    scenes["tester_callsign_ambiguous"]["lance"][1]["callsign"] = "Busch"
    scenes["radio_selected_friendly"] = {**radio, "selectedFriendly": {"id": "selected-ally", "generation": 1}}
    scenes["radio_selected_self"] = {**radio, "selectedFriendly": radio["lance"][0]["pawn"]}
    for name in ("radio_lost_slot", "radio_missing_slot", "radio_name_collision", "radio_duplicate_slot"):
        scenes[name] = copy.deepcopy(radio)
    scenes["radio_lost_slot"]["lance"][1]["operational"] = False
    del scenes["radio_missing_slot"]["lance"][1]
    scenes["radio_name_collision"]["lance"][1]["callsign"] = "Alpha Two"
    scenes["radio_duplicate_slot"]["lance"][1]["squadMemberId"] = 2
    scenes["many_waypoints"]["waypoints"] = [
        {"marker": {"id": name, "generation": 1}, "name": name, "active": True,
         "location": {"x": 1400, "y": 1000 + 500 * index, "z": 150}}
        for index, name in enumerate(["x-ray"] + [str(i) for i in range(2, 71)])
    ]
    freeform = copy.deepcopy(scenes["many_waypoints"])
    for name, identity in (("Rally Point North", "rally-north"), ("127", "127")):
        freeform["waypoints"].append({"marker": {"id": identity, "generation": 1}, "name": name,
                                     "location": {"x": 1800, "y": 2100, "z": 150}, "active": True})
    scenes["freeform_waypoints"] = freeform
    scenes["literal_number_name"] = copy.deepcopy(freeform)
    scenes["literal_number_name"]["waypoints"].append(
        {"marker": {"id": "named-seven", "generation": 1}, "name": "Seven", "active": True,
         "location": {"x": 2100, "y": 2400, "z": 150}})
    scenes["inactive_numeric_waypoint"] = copy.deepcopy(freeform)
    next(marker for marker in scenes["inactive_numeric_waypoint"]["waypoints"] if marker["name"] == "30")["active"] = False
    scenes["ambiguous_numeric_waypoint"] = copy.deepcopy(freeform)
    scenes["ambiguous_numeric_waypoint"]["waypoints"].append(
        {"marker": {"id": "second-27", "generation": 1}, "name": "27", "active": True,
         "location": {"x": 2400, "y": 2700, "z": 150}})
    alpha = scenes["stock_waypoints"]["waypoints"][0]
    scenes["inactive_waypoint"]["waypoints"].append({**alpha, "active": False})
    scenes["inactive_waypoint"]["reticle"] = scenes["ground"]["reticle"]
    scenes["ambiguous_waypoint"]["waypoints"].extend((alpha, {
        **alpha, "marker": {"id": "other-alpha", "generation": 1},
    }))
    scenes["selected_friendly"]["selectedFriendly"] = {"id": "selected-ally", "generation": 1}
    scenes["ambiguous_friendly"]["lance"][2]["callsign"] = "Rook"
    for name in ("charlie_collision", "charlie_pilot_only", "charlie_lost_pilot"):
        scenes[name] = copy.deepcopy(baseline)
        scenes[name]["lance"][3]["callsign"] = "Charlie"
    scenes["charlie_pilot_only"]["waypoints"][-1]["active"] = False
    scenes["charlie_lost_pilot"]["lance"][3]["operational"] = False

    def hostile(identity, kind, **fields):
        return {"actor": {"id": identity, "generation": 1}, "kind": kind,
                "attitude": "Hostile", "visibility": "Visible", "alive": True, "chassis": "", **fields}

    for name, identity, kind in (("aim_vehicle", "tank", "Vehicle"), ("aim_building", "turret", "Building")):
        scenes[name] = copy.deepcopy(baseline)
        aimed = hostile(identity, kind)
        scenes[name]["contacts"].append(aimed)
        scenes[name]["reticle"]["hitActor"] = aimed["actor"]
    scenes["literal_adless"] = copy.deepcopy(baseline)
    scenes["literal_adless"]["contacts"].append(hostile("adless", "Mech", displayName="Adless"))
    scenes["only_adless"] = {**baseline, "contacts": [hostile("adless", "Mech", displayName="Adless")]}
    scenes["unavailable_literal_adless"] = copy.deepcopy(scenes["literal_adless"])
    scenes["unavailable_literal_adless"]["contacts"][-1]["visibility"] = "Occluded"
    scenes["number_conflict"] = copy.deepcopy(baseline)
    scenes["number_conflict"]["lance"][3]["callsign"] = "Javelin"
    scenes["adless_unseen"] = {**baseline, "contacts": []}
    scenes["chassis_collision"] = {**baseline, "contacts": [
        hostile("cross-spaced", "Mech", displayName="Cross Hair"),
        hostile("cross-joined", "Mech", displayName="Crosshair")]}
    scenes["mech_projection"] = copy.deepcopy(baseline)
    scenes["mech_projection"].update(reticle={}, viewport={"x": 1920, "y": 1080})
    for contact, x, distance in zip(scenes["mech_projection"]["contacts"], (1500, 972, 760), (4000, 15000, 10000)):
        contact.update(distanceCm=distance, projection={"x": x, "y": 540, "projected": True})
    scenes["jenner_variants"] = copy.deepcopy(baseline)
    scenes["jenner_variants"]["contacts"].extend(
        hostile(identity, "Mech", displayName=label, distanceCm=distance)
        for identity, label, distance in (("jenner-base", "Jenner", 6000), ("jenner-iic", "Jenner IIC", 9000))
    )
    release_scenes(scenes, baseline)
    encoded = {name: json.dumps(scene) for name, scene in scenes.items()}
    failures = 0
    count = 0
    for phrase, scene, order, recipients, target, detail in cases():
        result = subprocess.run(
            [str(args.helper.resolve()), "--intent-plan", phrase],
            input=encoded[scene], text=True, capture_output=True, check=True,
        )
        resolution = json.loads(result.stdout)["resolution"]
        plan = resolution["plan"]
        actual = (None, None, None, None)
        if plan:
            info = plan["orderInfo"]
            actual = (
                plan["orderClass"], info["orderRecipients"],
                (info["orderContext"]["targetActor"] or {}).get("id"),
                (plan["waypoint"] or {}).get("marker", {}).get("id") or plan["requestedFireMode"],
            )
        expected = (order, recipients, target, detail)
        wrong_location = False
        if plan and order == MOVE:
            expected_location = next(
                (point["location"] for point in scenes[scene]["waypoints"] if point["marker"]["id"] == detail),
                scenes[scene]["reticle"].get("groundHit"),
            )
            wrong_location = info["orderContext"]["targetLocation"] != expected_location
        defense_words = ("defend", "guard", "hold checkpoint", "cover ", "protect ", "lock down", "take up defense")
        expects_free = order == MOVE and detail and any(word in phrase.casefold() for word in defense_words)
        wrong_fire = order == MOVE and bool(plan) and plan["requestedFireMode"] != ("weaponsFree" if expects_free else None)
        expects_ambiguity = order is None and scene in ("charlie_collision", "charlie_lost_pilot")
        wrong_reason = expects_ambiguity and resolution["reason"] != "ambiguousTarget"
        if actual != expected or wrong_location or wrong_fire or wrong_reason:
            failures += 1
            print(f"FAIL {phrase!r} in {scene}: expected {expected}, got {actual} ({resolution['reason']})")
        count += 1
    print(f"{count - failures}/{count} voice cases passed")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
