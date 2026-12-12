"""Native post history stays in the mission, independent of speech restarts and diagnostic logs."""

from stage1_attack_blueprint import _json_setter, sequence
from stage1_dispatch_blueprint import ACTOR, _guards, _link, _map, _obj_eq, _persistent_map
from stage1_release_blueprint import _identity, _valid


def attach_post_history(release, orders, bound, tails):
    owners = _persistent_map("C3AttackOwners", "int", ACTOR, "object", 5800, 8300)
    targets = _persistent_map("C3PostedTargets", "int", ACTOR, "object", 5800, 8500)
    nodes = [owners, targets]

    def entry(store, name, operation, slot, x, y, value=None):
        node = _map("C3History" + name, operation, x, y, slot, value)
        store.connect("Variable", node, "TargetMap")
        nodes.append(node)
        return node

    confirmed = next(n for n in orders if n.name == "C3FindCapturedTarget")
    for tag, slot, tail in tails:
        x, y = tail.x + 260, tail.y
        if tag == "Attack":
            owner = entry(bound, tag + "Worker", "Find", slot, x, y + 215)
            save = entry(owners, tag + "Bind", "Add", slot, x, y, (owner, "Value"))
            target = entry(targets, tag + "Remember", "Add", slot, x + 270, y, (confirmed, "Value"))
        else:
            save = entry(owners, tag + "Release", "Remove", slot, x, y)
            target = entry(targets, tag + "Forget", "Remove", slot, x + 270, y)
        _link(tail, save)
        _link(save, target)

    # Only echo a target to the pawn that actually received it, never a replacement in its slot.
    row = {n.name: n for n in release}
    slot = (row["C3BoundId"], "SquadMemberId")
    owner = entry(owners, "Owner", "Find", slot, 10600, 1550)
    target = entry(targets, "Target", "Find", slot, 10600, 1740)
    same = _obj_eq("C3HistorySamePilot", (owner, "Value"), (row["C3BindMech"], "AsMWMech"), 10860, 1550)
    valid = _valid("C3HistoryValidTarget", 10860, 1740)
    target.connect("Value", valid, "Object")
    checks = _guards("C3HistoryCheck", [owner, same, target, valid], 11120, 1420)
    ref, fields = _identity("C3LastPostedTarget", (target, "Value"), 11900, 1780)
    write = _json_setter("C3HistoryAddTarget", "lastPostedTarget", row["C3BindingObject"], ref, 12240, 1420)
    _link(checks[-1], write)
    seq = sequence("C3HistoryBeforeBinding", 2, 10700, 840)
    _link(seq, checks[0], "then_0")
    # The release node stores the pawn right before appending the binding.
    remember = next(n for n in row["C3AddBinding"].pins if n.name == "execute").links[0]
    if remember[0] != "C3RememberMemberPawn":
        raise ValueError("Release binding order changed")
    pin = next(p for p in row["C3AddBinding"].pins if p.name == "execute")
    remember[1].links.remove(("C3AddBinding", pin))
    pin.links.remove(remember)
    inp = next(p for p in seq.pins if p.name == "execute")
    remember[1].links.append((seq.name, inp))
    inp.links.append(remember)
    _link(seq, row["C3AddBinding"], "then_1")
    return [*nodes, same, valid, *checks, *fields, write, seq]
