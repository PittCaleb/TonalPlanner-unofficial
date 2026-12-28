from tonalweb.plan import plan_blocks

MOVES = {"a": {"name": "Bench Press", "onMachine": True}, "b": {"name": "Alt Curl", "isAlternating": True},
         "t": {"name": "Plank", "onMachine": False}}


def row(movement, block, rnd, order=0, **kw):
    return dict(movementId=movement, blockNumber=block, round=rnd, sortOrder=order, **kw)


def test_blocks_movements_and_sets_in_workout_order():
    sets = [
        row("a", 2, 2, 0, prescribedReps=10),
        row("a", 1, 2, 0, prescribedReps=8, weightPercentage=85, eccentric=True),
        row("a", 1, 1, 0, prescribedReps=6, weightPercentage=60, warmUp=True),
        row("t", 1, 2, 1, prescribedDuration=30),
        row("b", 1, 3, 2, prescribedReps=16, dropSet=True, flex=True),
        {"blockNumber": 1},   # no movement: ignored
    ]
    blocks = plan_blocks(sets, MOVES)
    assert [b["number"] for b in blocks] == [1, 2]
    first = blocks[0]["movements"]
    assert [m["name"] for m in first] == ["Bench Press", "Plank", "Alt Curl"]
    bench = first[0]["sets"]
    assert bench[0] == {"reps": 6, "seconds": None, "pct": 60, "level": None, "mode": "", "warmUp": True, "dropSet": False,
                        "burnout": False, "spotter": False}
    assert bench[1]["mode"] == "E" and bench[1]["pct"] == 85
    assert first[1]["timed"] and first[1]["sets"][0]["seconds"] == 30 and not first[1]["onMachine"]
    curl = first[2]
    assert curl["alternating"] and curl["sets"][0]["reps"] == 8 and curl["sets"][0]["mode"] == "SF"
    assert curl["sets"][0]["dropSet"]
    assert blocks[1]["movements"][0]["sets"][0]["pct"] == 100


def test_unknown_movements_and_empty_input():
    assert plan_blocks([], {}) == []
    assert plan_blocks(None, {}) == []
    blocks = plan_blocks([row("z", 1, 2, prescribedReps=10, chains=True)], {})
    assert blocks[0]["movements"][0]["name"] == "Unknown movement"
    assert blocks[0]["movements"][0]["sets"][0]["mode"] == "C"


def test_aero_sets_carry_their_resistance_level():
    sets = [row("a", 1, 1, prescribedDuration=60, prescribedResistanceLevel=3),
            row("a", 1, 2, prescribedDuration=90, prescribedResistanceLevel=0)]
    made = plan_blocks(sets, MOVES)[0]["movements"][0]["sets"]
    assert [s["level"] for s in made] == [3, None]
