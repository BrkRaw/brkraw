"""Equivalence of the optimized JCAMP parser with the reference copy."""
import random
from pathlib import Path

import pytest

from tests.helpers import prep_module
from tests.test_01_core import jcamp_reference as ref

new = prep_module("core", "jcamp")

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("*.jdx"))


def _typed(obj):
    """Structure with type names, so int 1 and float 1.0 differ."""
    if isinstance(obj, dict):
        return ("dict", [(k, _typed(v)) for k, v in obj.items()])
    if isinstance(obj, (list, tuple)):
        return (type(obj).__name__, [_typed(v) for v in obj])
    return (type(obj).__name__, repr(obj))


def _run(mod, text):
    try:
        return ("ok", _typed(mod.parse_jcamp_from_text(text)))
    except Exception as exc:  # same errors for rejected input
        return ("err", type(exc).__name__, str(exc))


def _assert_same(text):
    assert _run(new, text) == _run(ref, text)


def test_fixtures_present():
    assert FIXTURES


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_fixture_equivalence(path):
    _assert_same(path.read_text(encoding="utf-8", errors="ignore"))


def _synthetic(n):
    rnd = random.Random(7)
    ints = " ".join(str(rnd.randint(-500, 500)) for _ in range(n))
    floats = " ".join(f"{rnd.uniform(-9, 9):.6f}" for _ in range(n))
    exps = " ".join(f"{rnd.uniform(-9, 9):.4e}" for _ in range(n))
    mixed = " ".join(rnd.choice(["1", "2.5", "3e2", "abc", "<a b>"]) for _ in range(n))
    structs = " ".join(
        f"({rnd.randint(0, 9)}, {rnd.random():.3f}, <s {i}>)" for i in range(n // 4)
    )
    return (
        f"##$INTS=( {n} )\n{ints}\n"
        f"##$FLOATS=( {n} )\n{floats}\n"
        f"##$EXPS=( {n} )\n{exps}\n"
        f"##$MIXED=( {n} )\n{mixed}\n"
        f"##$STRUCTS=( {n // 4} )\n{structs}\n"
        f"##$REP=( 20 )\n@10*(1.5) 3 @5*(2)\n"
        f"##$REPS=( 4 )\n@2*(1, 2.0, <x y>)\n"
        f"##$STR=( 64 )\n<some string with spaces>\n"
        f"##$NEST=( 2, 3 )\n((1, 2) (3, 4), (5 6))\n"
        f"##$SCALAR=5\n##$F=1.5\n##$S=Yes\n##END=\n"
    )


@pytest.mark.parametrize("n", [0, 1, 7, 200, 10000])
def test_generated_equivalence(n):
    _assert_same(_synthetic(n))


def test_fuzz_equivalence():
    rnd = random.Random(1234)
    alphabet = [
        "(", ")", ",", "<", ">", "\\", "@", "*", " ", "\t", "1", "2", "3.5",
        "-4", "e", "1e3", "nan", "inf", "abc", "@2*(", "@x*(", "( 3 )", "\n",
    ]
    for _ in range(4000):
        body = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 25)))
        _assert_same(f"##$K=( 3 ){body}\n##$L={body}\n##$M=({body})\n")


@pytest.mark.parametrize("fn", [
    "split_top_level_commas",
    "split_tokens_angle_aware",
    "is_single_outer_paren",
    "parse_nested",
    "parse_segment",
    "parse_leaf_tokens",
])
def test_helper_fuzz(fn):
    rnd = random.Random(99)
    alphabet = list("(),<>\\ \t12.e-@") + ["ab", "1.5", "nan"]
    for _ in range(4000):
        s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 20)))
        assert _typed(getattr(new, fn)(s)) == _typed(getattr(ref, fn)(s)), (fn, s)
