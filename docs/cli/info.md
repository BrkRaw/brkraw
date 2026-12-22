# info

Print a formatted summary of a ParaVision dataset.

This command is intended to answer questions such as:

- What scans are present in this study?
- How are scans and recos organized?
- What metadata is available at the study and scan levels?

---

## Basic usage

```bash
brkraw info /path/to/study
```

If no path is provided, the command uses `BRKRAW_PATH` (set with
`brkraw session`); on a scanner console it uses the study open in ParaVision
(asking which one in a terminal when several are open).

---

## Scope control

```bash
brkraw info /path/to/study --scope study
brkraw info /path/to/study --scope scan
brkraw info /path/to/study --scope full
```

Available scopes:

- `study`: study-level summary only
- `scan`: scan-level summary only
- `full` (default): study and scan

---

## Scan filtering

```bash
brkraw info /path/to/study --scope scan -s 3 4
```

Multiple scan IDs may be provided.

---

## Reco visibility

```bash
brkraw info /path/to/study --show-reco
```

Include reco entries under each scan. Each reco lists its frame axes, for
example `Frame axes: echo(2), cycle(3)`; these are the names used by
`--axis` in `brkraw convert`.

The echo time (TE) shown for a scan is read from `ACQ_echo_time`.

---

## Raw-data-only scans

A scan folder that holds `method`, `acqp` and raw data (`fid` or `rawdata.job*`) but no
image reconstruction (no `2dseq` or `visu_pars`) is a raw-data-only scan, for example a
SORDINO acquisition stored before reconstruction. `brkraw info` lists such a scan with the
other scans and adds the line `Raw data only: yes (no 2dseq/visu_pars; no reconstruction)`
to its entry. It has no `Reco(s)` block, since there is no reco to describe.

Converting such a scan needs a reconstruction hook. See [convert](convert.md#raw-data-only-scans).

## Config Root Override

Some formatting defaults (for example output width) are read from the config root.
Override it with:

```bash
brkraw info /path/to/study --root /path/to/config
```

---

## Environment defaults

The following environment variables are respected:

- `BRKRAW_PATH`: default dataset path
- `BRKRAW_SCAN_ID`: default scan IDs (comma-separated)
