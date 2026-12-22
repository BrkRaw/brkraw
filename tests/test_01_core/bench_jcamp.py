"""Benchmark: reference vs current JCAMP parser (prints, never asserts).

Run: python -m tests.test_01_core.bench_jcamp
"""
import random
import time

from tests.test_01_core import jcamp_reference as ref
from brkraw.core import jcamp as new


def _make(n):
    rnd = random.Random(0)
    return (
        f"##$INTS=( {n} )\n" + " ".join(str(rnd.randint(0, 999)) for _ in range(n)) + "\n"
        f"##$FLOATS=( {n} )\n" + " ".join(f"{rnd.random():.6f}" for _ in range(n)) + "\n"
        f"##$STRUCTS=( {n // 4} )\n"
        + " ".join(f"({i}, {rnd.random():.3f}, <s>)" for i in range(n // 4)) + "\n##END=\n"
    )


def main():
    text = _make(10000)
    for name, mod in (("reference", ref), ("new", new)):
        t0 = time.perf_counter()
        for _ in range(5):
            mod.parse_jcamp_from_text(text)
        print(f"{name}: {(time.perf_counter() - t0) / 5:.4f} s per parse (10k-element arrays)")


if __name__ == "__main__":
    main()
