from pathlib import Path
from types import SimpleNamespace

from brkraw.specs.remapper import load_spec, map_parameters

import brkraw.apps.loader.info as info_pkg

SPEC = Path(info_pkg.__file__).with_name("scan.yaml")


def _te(acqp, method):
    spec, transforms = load_spec(SPEC)
    scan = SimpleNamespace(acqp=SimpleNamespace(**acqp), method=SimpleNamespace(**method))
    return map_parameters(scan, {"TE (ms)": spec["TE (ms)"]}, transforms)["TE (ms)"]


def test_te_prefers_acq_echo_time():
    assert _te({"ACQ_echo_time": 15}, {"PVM_EchoTime": 0.315}) == [15]


def test_te_falls_back_to_pvm_echo_time():
    assert _te({}, {"PVM_EchoTime": 0.315}) == [0.315]
