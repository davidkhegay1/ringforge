"""'Fix it for me': every listed problem is solved and every change is reported."""
from ringforge import autofix, checks
from ringforge.ring import Hole, RingSpec, Stone


def test_fix_solves_several_problems_at_once():
    spec = RingSpec(size="13호", width=2.3, thickness=1.7, metal="silver925", cast_in_place=True,
                    stones=[Stone(7, "emerald", "prong", 6),
                            Stone(1.5, "lab_diamond", "flush", angle=60)],
                    holes=[Hole(0.5, angle=64)])
    fixed, changes, result = autofix.fix(spec)
    assert not any(i.level == "error" for i in result.issues)
    assert fixed.holes[0].angle > 69                       # moved away from the stone
    assert fixed.cast_in_place is False and fixed.metal == "gold14k"
    assert any("Moved hole 1" in c for c in changes)
    assert spec.holes[0].angle == 64                       # the original is not changed


def test_a_good_ring_is_left_alone():
    spec = RingSpec(size="13호", width=2.3, thickness=1.7, metal="gold14k",
                    stones=[Stone(6, "lab_diamond", "prong", 6)])
    fixed, changes, result = autofix.fix(spec)
    assert fixed == spec and changes == [] and checks.summary(result.issues).startswith("✅")
