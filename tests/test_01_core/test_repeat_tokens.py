import numpy as np
from tests.helpers import prep_module

p = prep_module("core", "parameters")
Parameters = p.Parameters


def _params(body: str) -> Parameters:
    return Parameters(("##TITLE=t\n" + body + "##END=\n").encode())


def test_mixed_token_first_middle_last():
    prm = _params("##$P=( 8 )\n@2*(0) 1000 2000 @4*(0)\n")
    assert list(prm.P) == [0, 0, 1000, 2000, 0, 0, 0, 0]
    assert not prm._exceptions
    prm = _params("##$P=( 4 )\n@2*(7) 1 2\n##$Q=( 4 )\n1 2 @2*(9)\n")
    assert list(prm.P) == [7, 7, 1, 2]
    assert list(prm.Q) == [1, 2, 9, 9]


def test_whole_value_and_2d():
    prm = _params("##$W=( 4 )\n@4*(3)\n##$Q=( 2, 4 )\n1 2 @6*(5)\n")
    assert list(prm.W) == [3, 3, 3, 3]
    assert isinstance(prm.W, np.ndarray)
    assert prm.Q.tolist() == [[1, 2, 5, 5], [5, 5, 5, 5]]
    assert not prm._exceptions


def test_string_and_struct_repeat():
    prm = _params("##$R=( 3 )\n<a b> @2*(<shape x>)\n##$S=( 2 )\n@2*((1, 2))\n")
    assert list(prm.R) == ["<a b>", "<shape x>", "<shape x>"]
    assert [list(x) for x in prm.S] == [[1, 2], [1, 2]]
    assert not prm._exceptions


def test_bad_count_recorded():
    prm = _params("##$B=( 2 )\n@x*(1) 2\n")
    assert any("'B'" in e for e in prm._exceptions)


def test_mismatched_count_recorded():
    prm = _params("##$M=( 5 )\n1 @2*(0)\n")
    assert any("'M'" in e for e in prm._exceptions)
