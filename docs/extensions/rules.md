# Rule Syntax Reference

Rules select which specs and converter hooks apply to a scan. They are evaluated
against Bruker ParaVision parameter values and **only select behavior** (they do
not modify metadata).

---

## Evaluation

- Rule files are loaded from the config root, in **filename order**
- Within a file, entries are evaluated **top → bottom**
- Rules are grouped by category: `info_spec`, `metadata_spec`, `converter_hook`
- Entries are sorted by `priority` (default `0`, stable), then walked in order
- If multiple `replace` entries match a category, the **last matching entry
  wins**; `mode: overlay` entries add to the base instead (see
  [Rule priority](#rule-priority))

---

## File shape (YAML)

A rules file is a YAML mapping. Any of these top-level keys may appear:

- `info_spec`: selects which info spec powers `brkraw info`
- `metadata_spec`: selects which metadata spec drives sidecars
- `converter_hook`: selects which conversion hook runs

Each key maps to a list of rule entries:

```yaml
metadata_spec:
  - name: "epi-metadata"
    when:
      Method:
        sources:
          - file: method
            key: Method
    if:
      regex: ["$Method", "^EPI"]
    use: "bids_bold_metadata"
```

Interpretation:

- When the ParaVision parameter `method:Method` is mapped to the variable
  `$Method`, if `$Method` matches `^EPI`, select the metadata spec
  `bids_bold_metadata`.

---

## Rule entry fields

Minimal schema:

```yaml
- name: "<id>"
  description: "<optional text>"
  when: { <var>: <binding>, ... }   # optional
  if: <condition>                   # required if `when` exists
  use: "<spec-or-hook>"             # required
  version: "<optional version>"     # optional (specs only)
  priority: 0                       # optional integer, default 0
  mode: replace                     # optional: replace (default) | overlay
  sidecar: only                     # optional, metadata_spec overlay only
```

- `name` (required): identifier for logging/debugging
- `description` (optional): human-readable note
- `use` (required): target to select
    - for `info_spec` / `metadata_spec`: spec name (recommended) or a spec path
      under the config root
    - for `converter_hook`: a hook name registered under `brkraw.converter_hook`
- `version` (optional, specs only): pin a spec version; if omitted, the latest
  version is selected
- `priority` (optional): integer sort key, see [Rule priority](#rule-priority)
- `mode` (optional): `replace` (default) or `overlay` (spec categories only)
- `sidecar` (optional): `only`, valid on a `metadata_spec` overlay
- `when` (optional): variable bindings (see next section)
- `if` (required when `when` exists): match condition (operators below)

---

## Variables (`when`)

`when` binds variables from ParaVision parameter files using the same “remapper”
binding shape as specs (i.e., `sources` and optional `transform`). The name
`when` is intended to read as “when these variables (bindings) are available,
evaluate the condition”.

```yaml
when:
  Method:
    sources:
      - file: method
        key: Method
```

Interpretation:

- When the parameter key `Method` is read from the `method` file, bind its value
  to `$Method` for use in `if`.

- Each key under `when` defines a variable name.
- Variables are referenced in conditions as `$<name>` (e.g., `$Method`).
- If you use `transform`, it is resolved from the spec selected by `use` via
  `__meta__.transforms_source` (see [Spec syntax reference](specs.md)).

For the full binding syntax, reuse the spec “Sources/Transforms” rules in
[Spec syntax reference](specs.md).

---

## Conditions (`if`)

`if` is a single operator mapping. Operands can be literals or variables like
`"$Method"`.

### Boolean

```yaml
if: { always: true }
```

Interpretation:

- If evaluated, always match (no variable needed).

### Equality / ordering

```yaml
if: { eq: ["$Method", "EPI"] }
if: { ne: ["$Method", "RARE"] }
if: { gt: ["$SomeNumber", 0] }
if: { ge: ["$SomeNumber", 0] }
if: { lt: ["$SomeNumber", 10] }
if: { le: ["$SomeNumber", 10] }
```

Interpretation:

- If `$Method` equals `EPI`, match.
- If `$Method` is not `RARE`, match.
- If `$SomeNumber` is greater/greater-or-equal/less/less-or-equal than the given
  value, match.

### Membership

```yaml
if: { in: ["$Method", ["EPI", "BOLD", "FMRI"]] }
```

Interpretation:

- If `$Method` is one of `EPI`, `BOLD`, `FMRI`, match.

### Strings

```yaml
if: { regex: ["$Method", "^EPI"] }
if: { startswith: ["$Method", "EPI"] }
if: { contains: ["$Method", "EPI"] }
```

Interpretation:

- If `$Method` matches a regex / starts with / contains the given string, match.

### Composition

```yaml
if:
  any:
    - eq: ["$Method", "EPI"]
    - regex: ["$Method", "^RARE"]

if:
  all:
    - eq: ["$A", 1]
    - ne: ["$B", 2]

if:
  not:
    eq: ["$Method", "EPI"]
```

Interpretation:

- `any`: match if any sub-condition matches (OR).
- `all`: match only if every sub-condition matches (AND).
- `not`: match if the nested condition does not match.

---

## Defaults / fallback

An entry without `when`/`if` always matches:

```yaml
info_spec:
  - name: "default-info"
    use: "default"
```

Interpretation:

- If no explicit `when`/`if` is provided, the entry always matches and selects
  `default` for `info_spec` (unless later rules override it).

Recommendation: put a default entry **first**, and more specific overrides
after it (because the last matching entry wins). The bundled default rule
(`00_default.yaml`) uses `priority: -100`, so it sorts before any rule that
leaves `priority` at `0`.

---

## Rule priority

Any rule entry (`info_spec`, `metadata_spec`, `converter_hook`) may set an
integer `priority` (default `0`).

- Loaded entries are sorted by `priority`, ascending, with a stable sort.
- Ties keep the original order: file path order, then order inside the file.
- The last matching entry wins, so the highest priority wins.
- Without any `priority`, selection is unchanged.

```yaml
metadata_spec:
  - name: "bids-metadata"
    use: "bids_metadata"
    priority: 10
```

## Overlay mode

`info_spec` and `metadata_spec` entries may set `mode: replace` (default) or
`mode: overlay`. `mode: overlay` on a `converter_hook` entry is a validation
error, and unknown `mode` values are errors.

Sorted entries are walked in order:

- A matching `replace` entry sets the base spec and drops any overlays
  collected before it.
- A matching `overlay` entry is appended to the overlay list.

The spec used for a scan is the base spec followed by each overlay in order,
merged field by field: an overlay field replaces the same-name field below it,
other fields stay. Each spec resolves its own `include` and transforms first,
and each field keeps the transforms of the spec it came from. If no base
matched, the overlays alone form the spec (the first overlay is the base).
The sidecar's spec info names the base and the overlays.

Example: a hook package ships a base metadata spec, and another package adds
BIDS fields on top of it.

```yaml
metadata_spec:
  - name: "dti-metadata"
    use: "dti_metadata"
  - name: "bids-overlay"
    use: "bids_fields"
    mode: overlay
    priority: 10
```

The `bids-overlay` fields replace same-name fields of `dti-metadata`; all other
`dti-metadata` fields remain. A later `replace` entry (at equal or higher
priority) would drop the overlay.

### `sidecar: only`

A `metadata_spec` entry with `mode: overlay` may also set `sidecar: only`.
It means the overlay owns the sidecar: when at least one selected overlay of a
scan carries `sidecar: only`, the sidecar metadata is built from the
`sidecar: only` overlays alone (merged in order, field by field, each field
with the transforms of its own spec). The base spec and the other overlays add
no fields to the sidecar. A BIDS package uses this so a new BIDS schema version
is handled in that package alone.

- `sidecar` is valid only on a `metadata_spec` entry with `mode: overlay`, and
  the only value is `only`. Any other category, a `replace` entry or another
  value is a validation error (same as an unknown `mode`).
- Without the field, behaviour is unchanged.
- It applies to the sidecar written by `brkraw convert -c` (also with `-M`) and
  to `get_metadata(..., for_sidecar=True)`. A plain `get_metadata` call still
  returns the full merged spec (base plus every overlay), so converter hooks
  see no change. A hook that calls `scan.get_metadata(spec=<its own spec
  file>)` is unaffected, because an explicit spec path uses no rules.
- The sidecar's spec info names the base, the overlays and which overlays own
  the sidecar.

```yaml
metadata_spec:
  - name: "mrs-metadata"
    use: "mrs_metadata"
  - name: "bids-sidecar"
    use: "bids_fields"
    mode: overlay
    sidecar: only
    priority: 10
```

With a base spec of fields A and B and an overlay of fields B' and C, the
sidecar holds {B', C}, while the default `get_metadata` returns {A, B', C}.

---

## Category constraints (specs)

Rules selecting specs must match the spec’s `__meta__.category`:

- `info_spec` rules → specs with `__meta__.category: info_spec`
- `metadata_spec` rules → specs with `__meta__.category: metadata_spec`

---

## Related

- [Extensibility model](extensibility.md)
- [Spec syntax reference](specs.md)
- [Context map syntax](context-map.md)
- [Addon management](../api/addon.md)
- [Converter hooks](../api/hook.md)
