# Convert (Python API)

Convert Bruker ParaVision scans into NIfTI objects, with optional hook arguments.

---

## Equivalent CLI commands

- `brkraw convert` (and `brkraw convert --batch` for a folder of studies)

In the CLI, output naming, selection, and sidecars are handled for you.
In the Python API, conversion returns in-memory objects and you decide how to
name and write outputs.

---

## Entry point

```python
from brkraw.api import BrukerLoader

loader = BrukerLoader("/path/to/study")
```

To disable hook application entirely for this loader:

```python
loader = BrukerLoader("/path/to/study", disable_hook=True)
```

---

## Convert a scan

```python
nii = loader.convert(3, reco_id=1)
```

Return shape:

- `None` when required metadata is unavailable or conversion fails.
- A single `nibabel.Nifti1Image` when there is one slice pack.
- A tuple of `nibabel.Nifti1Image` when there are multiple slice packs.

Writing to disk is explicit:

```python
if nii is None:
    raise RuntimeError("Conversion returned no output.")

if isinstance(nii, tuple):
    for i, img in enumerate(nii, start=1):
        img.to_filename(f"scan3_part{i}.nii.gz")
else:
    nii.to_filename("scan3.nii.gz")
```

Notes:

- `reco_id` is optional. If omitted, BrkRaw uses the first available reconstruction for that scan.
- The Python API does not implement a “convert all scans” mode; batch behavior is explicit in your loop.

---

## Multi-dimensional data options

### flatten_fg

Flatten frame-group dimensions to 4D when data is 5D or higher:

```python
nii = loader.convert(3, reco_id=1, flatten_fg=True)
```

### axis / frames

Keep only some frames of one frame axis (numpy rules: an int removes the
axis, a list keeps it in that order, a `"start:stop[:step]"` text is a slice):

```python
nii = loader.convert(3, reco_id=1, axis="cycle", frames="5:")   # drop 5 dummy volumes
data = loader.get_dataobj(8, 1, axis="echo", frames=[1, 0])     # array, echoes swapped
```

The axis names are the ones `brkraw info` shows under "Frame axes" (see
[Context maps](../extensions/context-map.md#frame-axis-names)). The axis can
be left out when the data has one frame axis.

!!! note "Changed in 0.6.0"
    `cycle_index` / `cycle_count` still work but raise a
    `DeprecationWarning` and are removed in 0.7.0: use
    `axis="cycle", frames="START:STOP"`. They cannot be combined with
    `axis` / `frames`.

### Intensity scaling

`convert()` applies the ParaVision slope and offset. When the values differ
per slice pack or per frame, they are applied to the data (floating point,
header slope 1); otherwise one value goes into the header and the data stays
integer. `get_dataobj()` always returns the stored values without scaling.
Details: [convert](../cli/convert.md#intensity-scaling).

---

## Batch patterns

Convert all scans in one dataset:

```python
for scan_id in loader.avail:
    nii = loader.convert(scan_id, reco_id=1)
    if nii is None:
        continue
    if isinstance(nii, tuple):
        for i, img in enumerate(nii, start=1):
            img.to_filename(f"scan{scan_id}_part{i}.nii.gz")
    else:
        nii.to_filename(f"scan{scan_id}.nii.gz")
```

Convert multiple datasets:

```python
from pathlib import Path
from brkraw.api import BrukerLoader

root = Path("/path/to/studies")
for dataset in root.iterdir():
    if not dataset.is_dir():
        continue
    try:
        loader = BrukerLoader(dataset)
    except ValueError:
        continue
    for scan_id in loader.avail:
        _ = loader.convert(scan_id, reco_id=1)
```

---

## Affines, units, and headers

### space

```python
nii = loader.convert(3, reco_id=1, space="subject_ras")
```

Valid values:

- `"raw"`
- `"scanner"`
- `"subject_ras"`

### override_subject_type / override_subject_pose

```python
nii = loader.convert(
    3,
    reco_id=1,
    override_subject_type="Quadruped",
    override_subject_pose="Head_Supine",
)
```

Both are optional and valid only with `space="subject_ras"`; without them the
recorded values are used. A dataset that records no subject type
(ParaVision 5.1) is read as `DEFAULT_SUBJECT_TYPE`, which is `"Quadruped"`
(brkraw 0.6.1 and 0.6.2b1 assumed `"Biped"`), and this is logged once per
dataset:

```python
from brkraw.api import DEFAULT_SUBJECT_TYPE  # "Quadruped"
```

Pass `override_subject_type="Biped"` to get the earlier result.

### xyz_units / t_units

```python
nii = loader.convert(3, reco_id=1, xyz_units="mm", t_units="sec")
```

### override_header (from YAML)

`loader.convert()` expects `override_header` as an in-memory mapping. To load
from a YAML file:

```python
from brkraw.api import nifti_resolver

override_header = nifti_resolver.load_header_overrides("header.yaml")
nii = loader.convert(3, reco_id=1, override_header=override_header)
```

### Affine post-transforms (advanced)

You can post-transform affines using flip/rotate options when calling `get_affine()`.
These kwargs are also accepted by `convert()` (they are applied during affine resolution).

```python
aff = loader.get_affine(3, reco_id=1, flip_x=True)
aff = loader.get_affine(3, reco_id=1, rad_z=0.1)
```

---

## Hooks

Pass hook arguments by hook name:

```python
nii = loader.convert(
    3,
    reco_id=1,
    hook_args_by_name={
        "<hook-name>": {
            "key": "value",
        }
    },
)
```

Notes:

- Hook installation/registration is typically done via the CLI (`brkraw hook install ...`).
- Hook arguments are applied only when a converter hook is resolved for the scan (based on installed hooks and rules).
- For hook-aware execution, call the **loader** methods (`loader.convert`, `loader.get_dataobj`, `loader.get_affine`).
  Accessing scan objects is primarily for building and testing new hooks.

---

## Output naming and sidecars

In the CLI, output naming and sidecar writing are integrated into conversion.
In the Python API:

- output paths are built separately (see [layout](layout.md))
- sidecar metadata is generated separately (see [info](info.md) and [layout](layout.md))

Example: generate a sidecar payload (you write JSON yourself):

```python
from pathlib import Path
import json

from brkraw.specs.remapper import drop_none

meta = loader.get_metadata(3, reco_id=1, for_sidecar=True)
payload = drop_none(meta or {})
Path("scan3.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
```

`for_sidecar=True` builds the metadata from the overlays marked
`sidecar: only` alone when any is selected (for example a BIDS package);
otherwise it returns the full merged spec. `brkraw convert -c` also drops
`None` values before it writes the JSON, which `drop_none` does here. Values
that are not JSON-native (NumPy types and similar) need conversion first; the
CLI does that too.
