#!/usr/bin/env python3
"""Zero-Hangul guard for a team repository (design 3.1, layers 2 and 3). Standard library only; runs without the
harness installed, so the same file serves the git hooks and the CI job.

  lang_guard.py pre-commit                      staged lines added and staged paths added or renamed
  lang_guard.py commit-msg <message file>       the message, author and committer names
  lang_guard.py pre-push <remote> <url>         (refs on stdin, as git gives them) the whole tree at the tip of
                                                each pushed ref (paths and content); every new commit in the pushed
                                                range: lines added, paths added, message, author and committer
                                                names; and the pushed branch and tag names
  lang_guard.py ci [--base SHA] [--head SHA] [--ref NAME ...]
                                                the whole tree at head (paths and content), the commit range
                                                base..head (when base is empty or all zeros: the commits of head on
                                                no other remote branch) and the ref names given (default: CI ref
                                                variables)

Only what a change adds counts: a line or path a commit removes is never a finding, so a commit that deletes Hangul
passes every check (the tip tree check then holds the rest of the tree to the same rule).

Binary files: the content of a binary blob is never scanned, in every mode (staged, commit range, tip tree, CI), so a
file is judged the same way everywhere. A blob is binary when it has a NUL byte in its first 8000 bytes (git's own
rule); git attributes and textconv drivers play no part. Its path is still checked. Every other blob is scanned as
UTF-8, invalid bytes replaced (a replacement character is never Hangul), so one stray byte cannot hide a file.

Exit 0 clean, 1 Hangul found, 2 usage or git error. Output names only places (file:line) and code points, never the
text, so the job's own log stays clean. A refusal appends one `guard.denied` line (tool `lang-<hook>`) to the file
named by `git config giljoby.deniedLog`, when set.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

HANGUL_RANGES = ((0x1100, 0x11FF), (0x3130, 0x318F), (0xA960, 0xA97F), (0xAC00, 0xD7AF), (0xD7B0, 0xD7FF))
HANGUL = re.compile("[%s]" % "".join(f"{chr(a)}-{chr(b)}" for a, b in HANGUL_RANGES))
ZERO = "0" * 40
MAX_REPORT = 50
BINARY_PROBE = 8000  # git's own binary probe: a NUL byte in the first 8000 bytes
MAX_EXCLUDES = 2000


def git(*args: str, input_bytes: bytes | None = None) -> bytes:
    proc = subprocess.run(["git", *args], input=input_bytes, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: exit {proc.returncode}: "
                           f"{proc.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return proc.stdout


def text(b: bytes) -> str:
    return b.decode("utf-8", "replace")


def is_binary(data: bytes) -> bool:
    """True for a blob whose content is not scanned: a NUL byte in the first 8000 bytes (git's rule). A blob that is
    not valid UTF-8 is still text: it is scanned with invalid bytes replaced."""
    return b"\0" in data[:BINARY_PROBE]


def binary_paths(raw: bytes) -> set[str]:
    """The paths whose new blob is binary, from `git diff --raw -z --no-abbrev` output (records `:modes shas
    status` NUL path [NUL path for a rename or copy])."""
    out: set[str] = set()
    fields = raw.split(b"\0")
    i = 0
    while i < len(fields):
        head = fields[i].decode("utf-8", "replace")
        if not head.startswith(":"):
            i += 1
            continue
        meta = head[1:].split()
        status = meta[4] if len(meta) > 4 else ""
        n_paths = 2 if status[:1] in ("R", "C") else 1
        path = text(fields[i + n_paths]) if i + n_paths < len(fields) else ""
        i += 1 + n_paths
        if len(meta) < 4 or meta[1] == "160000" or set(meta[3]) <= {"0"}:
            continue  # a submodule or no new blob
        try:
            if is_binary(git("cat-file", "blob", meta[3])):
                out.add(path)
        except RuntimeError:
            continue
    return out


def patch_args(binary: set[str]) -> list[str]:
    """Diff options and pathspecs for a patch of the text files: always `--text` (with `--no-textconv` in the
    command) so that git attributes (`-diff`, `binary`) cannot hide a text file, and the binary paths excluded so
    their bytes are never printed. A very long exclusion list is dropped (the binary paths are then skipped by name
    in the patch), never `--text`."""
    if len(binary) > MAX_EXCLUDES:
        return ["--text"]
    return ["--text", "--", ":(top)", *[f":(top,exclude,literal){b}" for b in sorted(binary)]]


def unquote(path: str) -> str:
    """A diff header path as git wrote it (C-quoted when it holds a quote, a backslash or a control character)."""
    if len(path) < 2 or not (path.startswith('"') and path.endswith('"')):
        return path
    raw = path[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


def hits(where: str, s: str) -> list[str]:
    """`where:line:col U+XXXX` for each Hangul character in s."""
    out = []
    for n, line in enumerate(s.splitlines() or [s], 1):
        for m in HANGUL.finditer(line):
            out.append(f"{where}:{n}:{m.start() + 1} U+{ord(m.group()):04X}")
    return out


def name_hits(what: str, name: str) -> list[str]:
    cps = sorted({f"U+{ord(c):04X}" for c in HANGUL.findall(name)})
    return [f"{what} {''.join(c if ord(c) < 128 and not HANGUL.match(c) else '?' for c in name)}: {', '.join(cps)}"] \
        if cps else []


def ident_name(ident: str) -> str:
    return ident.split(" <", 1)[0]


# ------------------------------------------------------------------ the checks
def check_pre_commit() -> list[str]:
    out = []
    paths = [p for p in text(git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACR")).split("\0") if p]
    for p in paths:
        out += name_hits("staged path", p)
    binary = binary_paths(git("diff", "--cached", "--raw", "-z", "--no-abbrev", "--diff-filter=ACMR"))
    patch = text(git("-c", "core.quotePath=false", "diff", "--cached", "-U0", "--no-color", "--no-ext-diff",
                     "--no-textconv", "--diff-filter=ACMR", *patch_args(binary)))
    return out + added_hits("staged", patch, binary)


def check_commit_msg(path: str) -> list[str]:
    with open(path, encoding="utf-8", errors="replace") as fh:
        msg = "\n".join(line for line in fh.read().splitlines() if not line.startswith("#"))
    out = hits("commit message", msg)
    for var, what in (("GIT_AUTHOR_IDENT", "author name"), ("GIT_COMMITTER_IDENT", "committer name")):
        try:
            out += name_hits(what, ident_name(text(git("var", var)).strip()))
        except RuntimeError:
            pass
    return out


def added_hits(prefix: str, patch: str, binary: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """`prefix file:line:col U+XXXX` for each Hangul character on an added (+) line of a unified diff, except in the
    files named in `binary` (their new blob is binary: never scanned). Removed (-) lines are never findings: deleting
    Hangul must always be possible."""
    out = []
    current, lineno, in_header = "?", 0, True
    for line in patch.splitlines():
        if line.startswith("diff "):
            in_header = True
        elif in_header and line.startswith("+++ "):
            current = unquote(line[4:].removesuffix("\t")).removeprefix("b/")  # git adds a tab after a name with a space
        elif line.startswith("@@"):
            in_header = False
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) - 1 if m else 0
        elif in_header or current in binary:
            continue
        elif line.startswith("+"):
            lineno += 1
            for h in HANGUL.finditer(line[1:]):
                out.append(f"{prefix} {safe(current)}:{lineno}:{h.start() + 1} U+{ord(h.group()):04X}")
        elif line.startswith(" "):
            lineno += 1
    return out


def check_commit(sha: str) -> list[str]:
    out = []
    short = sha[:12]
    meta = text(git("log", "-1", "--format=%an%x00%cn%x00%B", sha)).split("\0")
    out += name_hits(f"commit {short} author name", meta[0])
    out += name_hits(f"commit {short} committer name", meta[1] if len(meta) > 1 else "")
    out += hits(f"commit {short} message", meta[2] if len(meta) > 2 else "")
    for p in [p for p in text(git("diff-tree", "--no-commit-id", "-r", "--root", "-z", "--name-only",
                                  "--diff-filter=ACMR", sha)).split("\0") if p]:
        out += name_hits(f"commit {short} path", p)
    binary = binary_paths(git("diff-tree", "--raw", "-z", "--no-abbrev", "--root", "--no-commit-id", "-r",
                              "--diff-filter=ACMR", sha))
    patch = text(git("-c", "core.quotePath=false", "diff-tree", "-p", "--root", "--no-color", "--no-ext-diff",
                     "--no-textconv", "--no-commit-id", "-r", sha, *patch_args(binary)))
    return out + added_hits(f"commit {short}", patch, binary)


def check_tag_object(sha: str, name: str) -> list[str]:
    try:
        if text(git("cat-file", "-t", sha)).strip() != "tag":
            return []
        return hits(f"tag {safe(name)} message", text(git("cat-file", "tag", sha)))
    except RuntimeError:
        return []


def commits(base: str | None, head: str, remote: str | None = None, own: list[str] | None = None) -> list[str]:
    """The new commits: base..head; without a base, head's commits on no branch of the remote (pre-push) or, in CI,
    on no remote branch other than the pushed ref itself (`own`, its short names)."""
    if base and base != ZERO:
        spec = [f"{base}..{head}"]
    elif remote:
        spec = [head, "--not", f"--remotes={remote}"]
    else:
        spec = [head, "--not", *[f"--exclude=refs/remotes/*/{n}" for n in own or []], "--remotes"]
    return [c for c in text(git("rev-list", *spec)).split() if c]


def check_pre_push(remote: str, lines: list[str]) -> list[str]:
    out = []
    seen_trees: set[str] = set()
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        for ref in {local_ref, remote_ref}:
            out += name_hits("ref name", ref)
        if local_sha == ZERO:
            continue  # a delete pushes no content
        out += check_tag_object(local_sha, remote_ref)
        try:
            tree = text(git("rev-parse", "--verify", "-q", f"{local_sha}^{{tree}}")).strip()
        except RuntimeError:
            tree = ""  # a tag on a blob or tree object: nothing to list
        if tree and tree not in seen_trees:
            seen_trees.add(tree)
            out += check_tree(tree, f"{safe(remote_ref)} tip ")
        for c in commits(remote_sha, local_sha, remote):
            out += check_commit(c)
    return out


def check_tree(head: str, prefix: str = "") -> list[str]:
    out = []
    names = [p for p in text(git("ls-tree", "-r", "-z", "--name-only", head)).split("\0") if p]
    for p in names:
        out += name_hits(f"{prefix}path", p)
        try:
            blob = git("cat-file", "blob", f"{head}:{p}")
        except RuntimeError:
            continue  # a submodule entry has no blob
        if is_binary(blob):
            continue
        out += hits(f"{prefix}{safe(p)}", text(blob))
    return out


def short_ref(ref: str) -> str:
    for p in ("refs/heads/", "refs/tags/", "refs/remotes/origin/"):
        if ref.startswith(p):
            return ref[len(p):]
    return ref


def check_ci(base: str | None, head: str, refs: list[str]) -> list[str]:
    out = check_tree(head)
    for c in commits(base, head, own=[short_ref(r) for r in refs if r]):
        out += check_commit(c)
    for r in refs:
        out += name_hits("ref name", r)
        if r.startswith("refs/tags/") or r in text(git("tag", "--list")).split():
            try:
                sha = text(git("rev-parse", r if r.startswith("refs/") else f"refs/tags/{r}")).strip()
                out += check_tag_object(sha, r)
            except RuntimeError:
                pass
    return out


def safe(path: str) -> str:
    """A path printable without its Hangul (each such character shown as ?)."""
    return HANGUL.sub("?", path)


# ------------------------------------------------------------------ reporting
def record(tool: str, found: list[str]) -> None:
    try:
        log = text(git("config", "--get", "giljoby.deniedLog")).strip()
    except RuntimeError:
        return
    if not log:
        return
    try:
        top = text(git("rev-parse", "--show-toplevel")).strip()
    except RuntimeError:
        top = os.getcwd()
    line = {"type": "guard.denied", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "payload": {"tool": tool, "target": top, "count": len(found), "spans": found[:20],
                        "reason": f"{len(found)} Hangul character(s) refused by the {tool} guard"}}
    try:
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=True) + "\n")
    except OSError:
        pass


def report(tool: str, found: list[str]) -> int:
    if not found:
        return 0
    print(f"{tool}: refused, Hangul is not allowed in this repository ({len(found)} found):", file=sys.stderr)
    for f in found[:MAX_REPORT]:
        print(f"  {f}", file=sys.stderr)
    if len(found) > MAX_REPORT:
        print(f"  ... and {len(found) - MAX_REPORT} more", file=sys.stderr)
    record(tool, found)
    return 1


def ci_refs() -> list[str]:
    out = []
    for var in ("GITHUB_REF", "GITHUB_HEAD_REF", "CI_COMMIT_REF_NAME", "CI_COMMIT_TAG",
                "CI_MERGE_REQUEST_SOURCE_BRANCH_NAME"):
        v = os.environ.get(var)
        if v:
            out.append(v)
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    mode, rest = argv[0], argv[1:]
    try:
        if mode == "pre-commit":
            return report("lang-pre-commit", check_pre_commit())
        if mode == "commit-msg":
            if not rest:
                return 2
            return report("lang-commit-msg", check_commit_msg(rest[0]))
        if mode == "pre-push":
            remote = rest[0] if rest else None
            return report("lang-pre-push", check_pre_push(remote, sys.stdin.read().splitlines()))
        if mode == "ci":
            base, head, refs = None, "HEAD", []
            i = 0
            while i < len(rest):
                if rest[i] == "--base":
                    base = rest[i + 1] or None
                    i += 2
                elif rest[i] == "--head":
                    head = rest[i + 1]
                    i += 2
                elif rest[i] == "--ref":
                    refs.append(rest[i + 1])
                    i += 2
                else:
                    print(f"unknown argument {safe(rest[i])}", file=sys.stderr)
                    return 2
            found = check_ci(base, head, refs or ci_refs())
            code = report("lang-ci", found)
            if not code:
                print("lang-ci: clean (no Hangul in the tree, the commit range or the ref names)")
            return code
    except RuntimeError as exc:
        print(f"lang guard: {safe(str(exc))}", file=sys.stderr)
        return 2
    print(f"unknown mode {safe(mode)}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
