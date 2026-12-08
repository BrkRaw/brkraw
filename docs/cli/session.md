# session

Manage BrkRaw environment defaults for CLI workflows.

`brkraw session` does not modify your shell directly. Instead it prints shell
commands, so you can apply them using `eval ...`.

This is useful when you run multiple commands repeatedly against the same
dataset or with the same conversion defaults.

Tip:

- `brkraw init --shell-rc ~/.zshrc` (or `~/.bashrc`) can install helper
  functions `brkraw-set` and `brkraw-unset` for convenience.

`brkraw session` also accepts `--root`, but session defaults are stored only in
environment variables (not in the config root).

---

## Applying Session Defaults in Your Shell

`brkraw session set` and `brkraw session unset` print shell code (export/unset).
To apply it to your current shell, wrap it with `eval`:

```bash
eval "$(brkraw session set --path /path/to/study --scan-id 3 --reco-id 1)"
```

This pattern works in both `bash` and `zsh`.

---

## Shell Helpers (brkraw-set / brkraw-unset)

On Linux (and other systems using `bash`), you can install small helper
functions into your shell rc file so you don't have to type `eval "$( ... )"`
each time:

```bash
brkraw init --shell-rc ~/.bashrc
```

Then start a new shell (or reload your rc file):

```bash
source ~/.bashrc
```

Examples:

```bash
brkraw-set -p /path/to/study -s 3 -r 1
brkraw convert
```

Unset everything:

```bash
brkraw-unset
```

Unset only the dataset path:

```bash
brkraw-unset -p
```

---

## session set

Emit `export ...` statements for BrkRaw defaults.

Examples:

Set a default dataset path:

```bash
eval "$(brkraw session set --path /path/to/study)"
```

Set default scan/reco IDs:

```bash
eval "$(brkraw session set --scan-id 3 --reco-id 1)"
```

Set a default parameter key for `brkraw params`:

```bash
eval "$(brkraw session set --param-key PVM_RepetitionTime)"
```

Set default parameter file(s) for `brkraw params`:

```bash
eval "$(brkraw session set --param-file visu_pars)"
```

Set default convert options (repeatable):

```bash
eval "$(brkraw session set --convert-option SIDECAR=true --convert-option SPACE=subject_ras)"
```

Convert option keys map to `BRKRAW_CONVERT_<OPTION>` environment variables.

Supported keys include:

- OUTPUT, PREFIX, SCAN_ID, RECO_ID, SIDECAR
- COMPRESS, SPACE, FLATTEN_FG
- OVERRIDE_SUBJECT_TYPE, OVERRIDE_SUBJECT_POSE
- XYZ_UNITS, T_UNITS
- HEADER
- HOOK_ARGS_YAML (`BRKRAW_CONVERT_HOOK_ARGS_YAML`; `BRKRAW_HOOK_ARGS_YAML` is read too)

Notes:

- `--convert-option` expects `KEY=VALUE`.
- `CONTEXT_MAP` was removed in 0.6.0 and is refused with an error: put the
  context map next to the dataset with the same name, or pass `-M FILE` to
  `brkraw convert`.
- Keys are normalized to uppercase and `-` becomes `_`.
- When setting `--path`, the path is validated and BrkRaw checks it can load as a dataset.

---

## session unset

Emit `unset ...` commands to remove defaults.

Unset everything:

```bash
eval "$(brkraw session unset)"
```

Unset selected categories:

```bash
eval "$(brkraw session unset --path --scan-id --reco-id)"
```

Unset specific convert variables:

```bash
eval "$(brkraw session unset --convert-option OUTPUT --convert-option SPACE)"
```

Unset all convert variables:

```bash
eval "$(brkraw session unset --convert-option)"
```

Notes:

- `unset` flags are toggles (e.g., `--reco-id` unsets the default reco ID).

---

## session env

Show current BrkRaw environment defaults (from environment variables).

```bash
brkraw session env
```

If nothing is set:

```text
(none)
```

---

## Note on BRKRAW_SCAN_ID

`BRKRAW_SCAN_ID` is stored as a comma-separated string. Every command reads it
with the same rule as its own `-s`:

- Commands that take several scans (`brkraw info`, `brkraw convert`) use every
  scan ID in it.
- `brkraw params` searches one scan: `BRKRAW_SCAN_ID` must hold one scan ID,
  several are an error (give one with `-s`).

!!! note "Changed in 0.6.0rc1"
    Before, `brkraw convert` used only the first scan ID of `BRKRAW_SCAN_ID`.

---

## Interface With ParaVision (pvcmd Auto-Detection)

When running on a ParaVision console, BrkRaw can pick the dataset that is open
in ParaVision by querying `pvcmd`.

Typical scenario:

- After completing a scan, you select a protocol/scan in the ParaVision
  *Experiments* view.
- You open the ParaVision-provided terminal and run a command such as
  `brkraw info` without a path.

### When BrkRaw asks ParaVision

BrkRaw queries `pvcmd` after the command line is parsed, and only when all of
these hold:

- The command has a `path` argument and it is empty: either `None`, or an empty
  list for an `nargs='*'` argument (for example `brkraw viewer` with no path).
- `BRKRAW_PATH` is not set.
- The command is not `convert --batch`.

Commands that were given a path, `-h`, and `--version` never trigger a query.

### What happens next

- One open dataset: it is used and announced on stderr
  (`Using the study open in ParaVision: <path> (scan <id>, reco <id>)`).
- Several open datasets: in a terminal (stdin and stderr are both terminals),
  BrkRaw lists them and asks you to choose a number. Pressing Enter skips the
  choice, and an invalid answer is asked again, up to 3 tries in total.
- Several open datasets without a terminal (script, pipe, scheduled job):
  BrkRaw prints one warning and picks nothing; pass a path explicitly.

When a dataset is chosen, BrkRaw sets `BRKRAW_PATH` and, if not already set,
`BRKRAW_SCAN_ID` and `BRKRAW_RECO_ID`, so you can run:

```bash
brkraw info
brkraw convert --reco-id 1
```

A missing `pvcmd`, a stopped ParaVision (`ParxServer` not running), or no open
dataset never stops the command; it proceeds as if no query had been made.
