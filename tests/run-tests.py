#!/usr/bin/env python3
"""Isolated contract tests for ../copycfd.sh.

Every clipboard backend is a fake executable in a private temporary directory;
the shells are started with `env -i` and PATH contains only the fake bin
directory (plus a symlink to the real realpath).  No real clipboard tool is
ever reachable.
"""

# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import quote

ROOT = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.normpath(os.path.join(ROOT, "..", "copycfd.sh"))
WORK = tempfile.mkdtemp(prefix="copycfd-unit-")
BIN = os.path.join(WORK, "bin")
BINS = os.path.join(WORK, "bins")
CAPS = os.path.join(WORK, "captures")
REPORT = os.path.join(WORK, "report.txt")
RESULTS = os.path.join(WORK, "results.json")
ENV_BIN = shutil.which("env") or "/usr/bin/env"
REALPATH = shutil.which("realpath") or "/usr/bin/realpath"
SLEEP_FAKE = r"""#!/bin/sh
printf '%s\n' "$*" >> "${CAPTURE:?}/sleeps"
"""
SHELLS = tuple(
    (name, path) for name in ("bash", "zsh") if (path := shutil.which(name))
)

TOOLS = ("xclip", "xsel", "tmux", "wl-copy")
XCLIP_TEXT_ARGV = [b"-selection", b"clipboard"]
XCLIP_URI_ARGV = [b"-selection", b"clipboard", b"-t", b"text/uri-list"]
XSEL_ARGV = [b"--clipboard", b"--input"]
TMUX_ARGV = [b"load-buffer", b"-"]
WL_TEXT_ARGV = []
WL_URI_ARGV = [b"--type", b"text/uri-list"]

FAKE = r"""#!/usr/bin/bash
set -u
cap=${CAPTURE:?}
calls="$cap/calls"
/bin/mkdir -p "$calls" || exit 90
n=0
if [[ -f $cap/count ]]; then
    read -r n < "$cap/count"
fi
n=$((n + 1))
printf '%s\n' "$n" > "$cap/count"
d="$calls/$n"
/bin/mkdir "$d" || exit 91
printf '%s\n' "${0##*/}" > "$d/tool"
printf '%s\n' "$#" > "$d/argc"
: > "$d/argv"
for a in "$@"; do
    printf '%s\0' "$a" >> "$d/argv"
done
/bin/cat > "$d/stdin"
exit 0
"""

# ---------------------------------------------------------------------------
# fixtures and fake backends
# ---------------------------------------------------------------------------

BASIC = os.path.join(WORK, "basic")
A = os.path.join(BASIC, "a.txt")
B = os.path.join(BASIC, "b.txt")
THIRD = os.path.join(BASIC, "third.md")
DIR1 = os.path.join(BASIC, "dir1")
LINK_TO_A = os.path.join(BASIC, "link_to_a")

LOGICAL_LINK = os.path.join(WORK, "logical", "link")
LOGICAL_REAL = os.path.join(WORK, "logical", "real")
LOGICAL_FILE = os.path.join(LOGICAL_LINK, "sub", "file.txt")
LOGICAL_FILE_REAL = os.path.join(LOGICAL_REAL, "sub", "file.txt")

STDIN_DIR = os.path.join(WORK, "stdin")
STDIN_NAMES = [
    "alpha file.txt",
    " leading and trailing ",
    "-q",
    "-h",
    "-",
    "--",
    "-L",
    "beta.txt",
    "中 é.txt",
]
STDIN_INPUT = "\n".join(STDIN_NAMES).encode()  # deliberately no final newline
STDIN_PATHS = [os.path.realpath(os.path.join(STDIN_DIR, n)) for n in STDIN_NAMES if n]

DASH_DIR = os.path.join(WORK, "dash")
DASH_NAMES = ["-v", "-x", "-f", "-0", "-L", "--", "-", "-e", "-p", "-l", "-D"]

URI_DIR = os.path.join(WORK, "uri")
URI_NAMES = [
    "plain",
    "AZaz09._~-",
    "with space",
    "hash#tag",
    "question?mark",
    "percent%sign",
    "amp&ersand",
    "single'quote",
    'double"quote',
    "paren(1)",
    "plus+sign",
    "equal=sign",
    "colon:sign",
    "at@sign",
    "tilde~sign",
    "hyph-en",
    "under_score",
    "dot.name",
    "é-accent",
    "中-文件",
    "bracket[1]",
    "semi;colon",
    "comma,name",
    "dollar$sign",
    "backtick`name",
    "backslash\\name",
]
URI_DIR_NAME = "dir with #?% &'\"()+=:@~é中"
URI_PATHS = [os.path.realpath(os.path.join(URI_DIR, n)) for n in URI_NAMES]
URI_DIR_PATH = os.path.realpath(os.path.join(URI_DIR, URI_DIR_NAME))
HOME_DIR = os.path.join(WORK, "home")
FULL_BIN = os.path.join(BINS, "full")
NONE_BIN = os.path.join(BINS, "none")
XCLIP_BIN = os.path.join(BINS, "xclip-only")
XSEL_BIN = os.path.join(BINS, "xsel-only")
TMUX_BIN = os.path.join(BINS, "tmux-only")
WL_BIN = os.path.join(BINS, "wl-copy-only")


def fb(s: str) -> bytes:
    return os.fsencode(s)


def fs_path(*parts: str) -> str:
    return os.path.realpath(os.path.join(*parts))


def uri(path: str) -> bytes:
    """Independent oracle: file:// + urllib.parse.quote(abs_path, safe='/')."""
    return b"file://" + quote(path, safe="/").encode("utf-8")


def uri_crlf(path: str) -> bytes:
    return uri(path) + b"\r\n"


def mkfile(path: str, data: bytes = b"x") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def write_exec(path: str, data: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)
    os.chmod(path, 0o755)


def safe_rmtree(path: str) -> None:
    if os.path.commonpath([WORK, path]) != WORK:
        raise RuntimeError("refusing to remove outside test root: " + path)
    shutil.rmtree(path, ignore_errors=True)


def setup() -> None:
    for path in (WORK, BINS, CAPS):
        safe_rmtree(path)
    for path in (WORK, BIN, BINS, CAPS, HOME_DIR):
        os.makedirs(path, exist_ok=True)
    for path in (REPORT,):
        if os.path.exists(path):
            os.unlink(path)

    for tool in TOOLS:
        write_exec(os.path.join(BIN, tool), FAKE)

    variants = {
        FULL_BIN: TOOLS,
        NONE_BIN: (),
        XCLIP_BIN: ("xclip",),
        XSEL_BIN: ("xsel",),
        TMUX_BIN: ("tmux",),
        WL_BIN: ("wl-copy",),
    }
    for d, tools in variants.items():
        os.makedirs(d, exist_ok=True)
        os.symlink(REALPATH, os.path.join(d, "realpath"))
        write_exec(os.path.join(d, "sleep"), SLEEP_FAKE)
        for tool in tools:
            shutil.copy2(os.path.join(BIN, tool), os.path.join(d, tool))
            os.chmod(os.path.join(d, tool), 0o755)

    # basic
    mkfile(A, b"A")
    mkfile(B, b"B")
    mkfile(THIRD, b"C")
    os.makedirs(DIR1, exist_ok=True)
    os.symlink("a.txt", LINK_TO_A)
    mkfile(os.path.join(BASIC, "space name.txt"), b"S")

    # logical PWD: link -> real
    mkfile(LOGICAL_FILE_REAL)
    os.symlink("real", LOGICAL_LINK)

    # stdin
    for name in STDIN_NAMES:
        mkfile(os.path.join(STDIN_DIR, name))

    # literal dash names
    for name in DASH_NAMES:
        mkfile(os.path.join(DASH_DIR, name))

    # URI encoding fixtures
    for name in URI_NAMES:
        mkfile(os.path.join(URI_DIR, name))
    os.makedirs(os.path.join(URI_DIR, URI_DIR_NAME), exist_ok=True)


# ---------------------------------------------------------------------------
# execution / capture
# ---------------------------------------------------------------------------


@dataclass
class Call:
    tool: str
    argv: list[bytes]
    stdin: bytes


@dataclass
class Result:
    rc: int
    out: bytes
    err: bytes
    calls: list[Call]
    command: str
    script: str
    sleeps: list[bytes] = field(default_factory=list)
    timed_out: bool = False


@dataclass
class Test:
    cid: str
    body: str
    cwd: str
    check: Callable
    method: Optional[str] = "xcc"
    stdin: bytes = b""
    bin_dir: str = FULL_BIN
    env_extra: dict = field(default_factory=dict)
    display: Optional[str] = ":0"
    set_u: bool = False


TESTS: list[Test] = []


def add(
    cid: str,
    body: str,
    check: Callable,
    *,
    cwd: str = BASIC,
    method: Optional[str] = "xcc",
    stdin: bytes = b"",
    bin_dir: str = FULL_BIN,
    env_extra: Optional[dict] = None,
    display: Optional[str] = ":0",
    set_u: bool = False,
) -> None:
    TESTS.append(
        Test(
            cid=cid,
            body=body,
            cwd=cwd,
            check=check,
            method=method,
            stdin=stdin,
            bin_dir=bin_dir,
            env_extra=env_extra or {},
            display=display,
            set_u=set_u,
        )
    )


def read_sleeps(cap: str) -> list[bytes]:
    path = os.path.join(cap, "sleeps")
    if not os.path.exists(path):
        return []
    with open(path, "rb") as fh:
        return fh.read().splitlines()


def read_calls(cap: str) -> list[Call]:
    calls_dir = os.path.join(cap, "calls")
    if not os.path.isdir(calls_dir):
        return []
    out: list[Call] = []
    for name in sorted(os.listdir(calls_dir), key=lambda s: int(s)):
        d = os.path.join(calls_dir, name)
        with open(os.path.join(d, "tool"), "r", encoding="utf-8") as fh:
            tool = fh.read().strip()
        with open(os.path.join(d, "argc"), "r", encoding="ascii") as fh:
            argc = int(fh.read().strip())
        with open(os.path.join(d, "argv"), "rb") as fh:
            raw = fh.read()
        parts = raw.split(b"\0") if raw else []
        argv = parts[:argc]
        with open(os.path.join(d, "stdin"), "rb") as fh:
            stdin = fh.read()
        out.append(Call(tool=tool, argv=argv, stdin=stdin))
    return out


def shell_script(t: Test) -> str:
    lines = []
    if t.set_u:
        lines.append("set -u")
    lines.append("cd -- " + shlex.quote(t.cwd))
    lines.append("source " + shlex.quote(PLUGIN))
    lines.append(t.body)
    return "\n".join(lines) + "\n"


def run_case(t: Test, shell_name: str, shell_path: str) -> Result:
    cap = os.path.join(CAPS, (t.cid.replace("/", "__") + "-" + shell_name))
    safe_rmtree(cap)
    os.makedirs(cap, exist_ok=True)
    script = shell_script(t)

    pairs = [
        ("HOME", HOME_DIR),
        ("PATH", t.bin_dir),
        ("CAPTURE", cap),
        ("LANG", "C.UTF-8"),
    ]
    if t.display is not None:
        pairs.append(("DISPLAY", t.display))
    if t.method is not None:
        pairs.append(("COPYCFD_CLIPBOARD_METHOD", t.method))
    for k, v in t.env_extra.items():
        pairs.append((k, v))

    flags = ["--noprofile", "--norc"] if shell_name == "bash" else ["-f"]
    cmd = [ENV_BIN, "-i"] + [f"{k}={v}" for k, v in pairs]
    cmd += [shell_path] + flags + ["-c", script]
    shown = " ".join(shlex.quote(x) for x in cmd)
    try:
        proc = subprocess.run(
            cmd,
            input=t.stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        return Result(
            rc=proc.returncode,
            out=proc.stdout,
            err=proc.stderr,
            calls=read_calls(cap),
            command=shown,
            script=script,
            sleeps=read_sleeps(cap),
        )
    except subprocess.TimeoutExpired as exc:
        return Result(
            rc=-999,
            out=exc.stdout or b"",
            err=(exc.stderr or b"") + b"\n[TEST HARNESS: timed out]",
            calls=read_calls(cap),
            command=shown,
            script=script,
            sleeps=read_sleeps(cap),
            timed_out=True,
        )


# ---------------------------------------------------------------------------
# assertions
# ---------------------------------------------------------------------------


def fmt_bytes(value: bytes) -> str:
    if len(value) <= 300:
        return f"{value!r} hex={value.hex()}"
    return (
        f"{value[:300]!r}... ({len(value)} bytes) "
        f"hex[:300]={value[:300].hex()} sha256={hashlib.sha256(value).hexdigest()}"
    )


def fmt_value(value) -> str:
    if isinstance(value, bytes):
        return fmt_bytes(value)
    return repr(value)


class Checks:
    def __init__(self, t: Test, shell_name: str, result: Result):
        self.t = t
        self.shell_name = shell_name
        self.result = result
        self.assertions = 0
        self.failures: list[dict] = []

    def eq(self, label: str, actual, expected) -> None:
        self.assertions += 1
        if actual != expected:
            self.failures.append(
                {
                    "label": label,
                    "expected": fmt_value(expected),
                    "actual": fmt_value(actual),
                }
            )

    def contains(self, label: str, actual: bytes, needle: bytes) -> None:
        self.assertions += 1
        if needle not in actual:
            self.failures.append(
                {
                    "label": label,
                    "expected": f"contains {fmt_bytes(needle)}",
                    "actual": fmt_bytes(actual),
                }
            )

    def sleeps(self, expected: list[bytes]) -> None:
        self.eq("sleep calls", self.result.sleeps, expected)

    def calls(self, expected: list[Call]) -> None:
        actual = self.result.calls
        self.eq("backend call count", len(actual), len(expected))
        for i, exp in enumerate(expected):
            if i >= len(actual):
                break
            got = actual[i]
            self.eq(f"call[{i}].tool", got.tool, exp.tool)
            self.eq(f"call[{i}].argv", got.argv, exp.argv)
            self.eq(f"call[{i}].stdin", got.stdin, exp.stdin)


def expect(c: Checks, rc: int = 0, out: Optional[bytes] = b"", err: Optional[bytes] = None) -> None:
    c.eq("exit code", c.result.rc, rc)
    if out is not None:
        c.eq("stdout", c.result.out, out)
    if err is not None:
        c.eq("stderr", c.result.err, err)


def call(tool: str, argv: list[bytes], stdin: bytes) -> Call:
    return Call(tool, argv, stdin)


def one(c: Checks, tool: str, argv: list[bytes], stdin: bytes) -> None:
    c.calls([call(tool, argv, stdin)])


def xclip_text(c: Checks, stdin: bytes) -> None:
    one(c, "xclip", XCLIP_TEXT_ARGV, stdin)


def xclip_uri(c: Checks, stdin: bytes) -> None:
    one(c, "xclip", XCLIP_URI_ARGV, stdin)


def check_missing(c: Checks, missing: list[str]) -> None:
    err = c.result.err
    nonempty = [line for line in err.splitlines() if line.strip()]
    c.eq("stderr missing-line count", len(nonempty), len(missing))
    for name in missing:
        c.contains("stderr names missing path", err, fb(name))


def joined(paths: list[str], sep: bytes = b"\n", trailing: bool = False) -> bytes:
    payload = sep.join(fb(p) for p in paths)
    return payload + (sep if trailing and paths else b"")


# ---------------------------------------------------------------------------
# basic / regression tests
# ---------------------------------------------------------------------------

add(
    "basic/noargs",
    "copycfd",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(BASIC))),
    cwd=BASIC,
)

add(
    "basic/one-file",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A))),
)

add(
    "basic/multiple-files",
    "copycfd a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([A, B]))),
)

add(
    "basic/dir-and-symlink",
    "copycfd dir1 link_to_a",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([DIR1, A]))),
)

add(
    "basic/relative-normalize",
    "copycfd ./dir1/../a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A))),
)

add(
    "basic/missing-silent",
    "copycfd a.txt ghost-one ghost-two",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A))),
)

add(
    "basic/missing-verbose",
    "copycfd -v ghost-one ghost-two a.txt",
    lambda c: (
        expect(c, 0, b"", None),
        check_missing(c, ["ghost-one", "ghost-two"]),
        xclip_text(c, fb(A)),
    ),
)

add(
    "basic/missing-e-mid",
    "copycfd -e a.txt ghost-one b.txt",
    lambda c: (expect(c, 1, b"", b""), c.calls([])),
)

add(
    "basic/missing-e-first",
    "copycfd -e ghost-one a.txt",
    lambda c: (expect(c, 1, b"", b""), c.calls([])),
)

add(
    "basic/all-missing",
    "copycfd ghost-one ghost-two",
    lambda c: (expect(c, 0, b"", b""), c.calls([])),
)

add(
    "basic/x-one",
    "copycfd -x a.txt",
    lambda c: (expect(c, 0, fb(A) + b"\n", b""), xclip_text(c, fb(A))),
)

add(
    "basic/x-multiple",
    "copycfd -x a.txt b.txt",
    lambda c: (
        expect(c, 0, joined([A, B], trailing=True), b""),
        xclip_text(c, joined([A, B])),
    ),
)

add(
    "basic/x-noargs",
    "copycfd -x",
    lambda c: (expect(c, 0, fb(BASIC) + b"\n", b""), xclip_text(c, fb(BASIC))),
)

add(
    "basic/list-text",
    "copycfd -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
    ),
)

add(
    "basic/list-nul",
    "copycfd -l -0 a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A) + b"\0"),
                call("xclip", XCLIP_TEXT_ARGV, fb(B) + b"\0"),
            ]
        ),
    ),
)

add(
    "basic/list-line",
    "copycfd -l -L a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A) + b"\n"),
                call("xclip", XCLIP_TEXT_ARGV, fb(B) + b"\n"),
            ]
        ),
    ),
)

add(
    "basic/list-delay-attached",
    "copycfd -D50 -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
        c.sleeps([b"0.050"]),
    ),
)

add(
    "basic/list-delay-separate",
    "copycfd -D 50 -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
        c.sleeps([b"0.050"]),
    ),
)

add(
    "basic/list-delay-zero",
    "copycfd -D0 -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
        c.sleeps([]),
    ),
)

add(
    "basic/list-delay-after-file",
    "copycfd a.txt -D50 -l b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
        c.sleeps([b"0.050"]),
    ),
)

add(
    "basic/delay-without-list",
    "copycfd -D50 a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, fb(A)),
        c.sleeps([]),
    ),
)

add(
    "basic/list-delay-200",
    "copycfd -D 200 -l a.txt b.txt third.md",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
                call("xclip", XCLIP_TEXT_ARGV, fb(THIRD)),
            ]
        ),
        c.sleeps([b"0.200", b"0.200"]),
    ),
)

add(
    "basic/list-delay-max",
    "copycfd -D 3600000 -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
                call("xclip", XCLIP_TEXT_ARGV, fb(B)),
            ]
        ),
        c.sleeps([b"3600.000"]),
    ),
)

add(
    "basic/nul",
    "copycfd -0 a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A) + b"\0" + fb(B) + b"\0")),
)

add(
    "basic/line",
    "copycfd -L a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([A, B], trailing=True))),
)

add(
    "basic/format-0-L",
    "copycfd -0 -L a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([A, B], trailing=True))),
)

add(
    "basic/format-L-0",
    "copycfd -L -0 a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A) + b"\0" + fb(B) + b"\0")),
)

add(
    "basic/p-only",
    "copycfd -p",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(LOGICAL_LINK))),
    cwd=LOGICAL_LINK,
)

add(
    "basic/p-position",
    "copycfd a.txt -p b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([A, BASIC, B]))),
)

add(
    "basic/p-repeat",
    "copycfd -p -p a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([BASIC, A]))),
)

add(
    "basic/p-x",
    "copycfd -p -x a.txt",
    lambda c: (
        expect(c, 0, joined([BASIC, A], trailing=True), b""),
        xclip_text(c, joined([BASIC, A])),
    ),
)

add(
    "basic/p-logical",
    "copycfd -p sub/file.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, joined([LOGICAL_LINK, LOGICAL_FILE_REAL])),
    ),
    cwd=LOGICAL_LINK,
)

add(
    "basic/list-p",
    "copycfd -l -p a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(BASIC)),
                call("xclip", XCLIP_TEXT_ARGV, fb(A)),
            ]
        ),
    ),
)


# ---------------------------------------------------------------------------
# stdin tests
# ---------------------------------------------------------------------------


def pipe(data: bytes, cmd: str) -> str:
    return f"printf '%s' {shlex.quote(data.decode('utf-8'))} | {cmd}"


add(
    "stdin/lines",
    pipe(STDIN_INPUT, "copycfd -"),
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, joined(STDIN_PATHS)),
    ),
    cwd=STDIN_DIR,
)

add(
    "stdin/x",
    pipe(STDIN_INPUT, "copycfd -x -"),
    lambda c: (
        expect(c, 0, joined(STDIN_PATHS, trailing=True), b""),
        xclip_text(c, joined(STDIN_PATHS)),
    ),
    cwd=STDIN_DIR,
)

add(
    "stdin/p",
    pipe(STDIN_INPUT, "copycfd -p -"),
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, joined([STDIN_DIR] + STDIN_PATHS)),
    ),
    cwd=STDIN_DIR,
)

add(
    "stdin/empty",
    "copycfd - < /dev/null",
    lambda c: (expect(c, 0, b"", b""), c.calls([])),
    cwd=STDIN_DIR,
)

add(
    "stdin/empty-preserves-clipboard",
    "copycfd beta.txt\ncopycfd - < /dev/null",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, fb(os.path.realpath(os.path.join(STDIN_DIR, "beta.txt")))),
    ),
    cwd=STDIN_DIR,
)

add(
    "stdin/blank-lines",
    pipe(b"\n\n", "copycfd -"),
    lambda c: (expect(c, 0, b"", b""), c.calls([])),
    cwd=STDIN_DIR,
)


# ---------------------------------------------------------------------------
# -- and option parsing
# ---------------------------------------------------------------------------

DASH_EXPECTED = [fs_path(DASH_DIR, n) for n in ["-v", "-x", "-f", "--"]]

add(
    "options/dashdash-literal",
    "copycfd -- -v -x -f --",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined(DASH_EXPECTED))),
    cwd=DASH_DIR,
)

add(
    "options/dashdash-f-plain",
    "copycfd -- -f",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(fs_path(DASH_DIR, "-f")))),
    cwd=DASH_DIR,
)

add(
    "options/dashdash-uri-f",
    "copycfd -f -- -f",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(fs_path(DASH_DIR, "-f"))),
    ),
    cwd=DASH_DIR,
)

add(
    "options/dashdash-D",
    "copycfd -- -D",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_text(c, fb(fs_path(DASH_DIR, "-D"))),
    ),
    cwd=DASH_DIR,
)

add(
    "options/delay-invalid-attached",
    "copycfd -D5x -l a.txt",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on bad attached delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
)

add(
    "options/delay-invalid-separate",
    "copycfd -D nope -l a.txt",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on bad separate delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
)

add(
    "options/delay-missing",
    "copycfd -D",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on missing delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
)

add(
    "options/delay-too-large",
    "copycfd -D 3600001 -l a.txt",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on too-large delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
        c.sleeps([]),
    ),
)

add(
    "options/delay-overflow",
    "copycfd -D 9223372036854775808 -l a.txt",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on overflowing delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
        c.sleeps([]),
    ),
)

add(
    "options/delay-negative",
    "copycfd -D -1 -l a.txt",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage on negative delay", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
)

add(
    "options/help",
    "copycfd -h",
    lambda c: (
        expect(c, 0, None, b""),
        c.contains("help mentions usage", c.result.out, b"Usage: copycfd"),
        c.contains("help mentions -f", c.result.out, b"-f"),
        c.contains("help mentions text/uri-list", c.result.out, b"text/uri-list"),
        c.contains("help mentions -D", c.result.out, b"-D"),
        c.contains("help declares -l unreliable", c.result.out, b"not reliable"),
        c.contains("help mentions delay range", c.result.out, b"3600000"),
        c.calls([]),
    ),
    cwd=BASIC,
)

add(
    "options/unknown-short",
    "copycfd -Q",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage printed on unknown option", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
    cwd=BASIC,
)

add(
    "options/unknown-long",
    "copycfd --bogus",
    lambda c: (
        expect(c, 1, None, b""),
        c.contains("usage printed on unknown long option", c.result.out, b"Usage: copycfd"),
        c.calls([]),
    ),
    cwd=BASIC,
)

add(
    "options/combo-v-e",
    "copycfd -v -e a.txt ghost-one",
    lambda c: (
        expect(c, 1, b"", None),
        c.contains("stderr names missing path", c.result.err, b"ghost-one"),
        c.calls([]),
    ),
)

add(
    "options/combo-v-0",
    "copycfd -v -0 a.txt ghost-one",
    lambda c: (
        expect(c, 0, b"", None),
        check_missing(c, ["ghost-one"]),
        xclip_text(c, fb(A) + b"\0"),
    ),
)

add(
    "options/combo-x-0",
    "copycfd -x -0 a.txt b.txt",
    lambda c: (
        expect(c, 0, fb(A) + b"\0" + fb(B) + b"\0", b""),
        xclip_text(c, fb(A) + b"\0" + fb(B) + b"\0"),
    ),
)

add(
    "options/combo-x-L",
    "copycfd -x -L a.txt b.txt",
    lambda c: (
        expect(c, 0, joined([A, B], trailing=True), b""),
        xclip_text(c, joined([A, B], trailing=True)),
    ),
)

add(
    "options/combo-l-x-L",
    "copycfd -l -x -L a.txt b.txt",
    lambda c: (
        expect(c, 0, joined([A, B], trailing=True), b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(A) + b"\n"),
                call("xclip", XCLIP_TEXT_ARGV, fb(B) + b"\n"),
            ]
        ),
    ),
)

add(
    "options/combo-e-valid",
    "copycfd -e -v a.txt b.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, joined([A, B]))),
)

ALL_STDIN_PATHS = [STDIN_DIR] + STDIN_PATHS
add(
    "options/kitchen-sink-text",
    pipe(STDIN_INPUT, "copycfd -v -e -x -l -0 -p -"),
    lambda c: (
        expect(c, 0, b"".join(fb(p) + b"\0" for p in ALL_STDIN_PATHS), b""),
        c.calls(
            [
                call("xclip", XCLIP_TEXT_ARGV, fb(p) + b"\0")
                for p in ALL_STDIN_PATHS
            ]
        ),
    ),
    cwd=STDIN_DIR,
)


# ---------------------------------------------------------------------------
# no backend / unknown method / auto detection
# ---------------------------------------------------------------------------

NO_TOOL_MSG = b"copycfd: no clipboard tool found (need xclip, xsel, wl-copy or tmux)\n"


def check_no_tool(c: Checks) -> None:
    expect(c, 1, b"", NO_TOOL_MSG)
    c.calls([])
    c.eq("no-tool message printed once", c.result.err.count(b"no clipboard tool found"), 1)


add(
    "backend/no-tool-file",
    "copycfd a.txt",
    check_no_tool,
    method=None,
    bin_dir=NONE_BIN,
)

add(
    "backend/no-tool-noargs",
    "copycfd",
    check_no_tool,
    method=None,
    bin_dir=NONE_BIN,
)

add(
    "backend/no-tool-list",
    "copycfd -l a.txt b.txt",
    check_no_tool,
    method=None,
    bin_dir=NONE_BIN,
)

add(
    "backend/no-tool-only-missing",
    "copycfd ghost-one",
    lambda c: (expect(c, 0, b"", b""), c.calls([])),
    method=None,
    bin_dir=NONE_BIN,
)

add(
    "backend/unknown-method",
    "copycfd a.txt",
    lambda c: (
        expect(c, 1, b"", b"copycfd: unknown clipboard method: bogus\n"),
        c.calls([]),
    ),
    method="bogus",
)

add(
    "backend/detect-xclip",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A))),
    method=None,
    display=":0",
)

add(
    "backend/detect-none-without-display",
    "copycfd a.txt",
    check_no_tool,
    method=None,
    display=None,
)

add(
    "backend/detect-xsel",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "xsel", XSEL_ARGV, fb(A))),
    method=None,
    display=":0",
    bin_dir=XSEL_BIN,
)

add(
    "backend/detect-tmux",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "tmux", TMUX_ARGV, fb(A))),
    method=None,
    display=":0",
    bin_dir=TMUX_BIN,
    env_extra={"TMUX": "/tmp/fake-tmux,1,0"},
)

add(
    "backend/detect-wl-copy",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "wl-copy", WL_TEXT_ARGV, fb(A))),
    method=None,
    display=":0",
    bin_dir=WL_BIN,
    env_extra={"WAYLAND_DISPLAY": "wayland-test"},
)

add(
    "backend/xcc-text",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "xclip", XCLIP_TEXT_ARGV, fb(A))),
    method="xcc",
)

add(
    "backend/xsc-text",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "xsel", XSEL_ARGV, fb(A))),
    method="xsc",
)

add(
    "backend/tmux-text",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "tmux", TMUX_ARGV, fb(A))),
    method="tmux",
)

add(
    "backend/wlc-text",
    "copycfd a.txt",
    lambda c: (expect(c, 0, b"", b""), one(c, "wl-copy", WL_TEXT_ARGV, fb(A))),
    method="wlc",
)


# ---------------------------------------------------------------------------
# URI / text/uri-list tests
# ---------------------------------------------------------------------------


def check_uri_single(c: Checks) -> None:
    expect(c, 0, b"", b"")
    xclip_uri(c, uri_crlf(A))


add("uri/single-file", "copycfd -f a.txt", check_uri_single)

URI_MULTI = [A, B, DIR1]
add(
    "uri/multiple-files",
    "copycfd -f a.txt b.txt dir1",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, b"".join(uri_crlf(p) for p in URI_MULTI)),
    ),
)

add(
    "uri/noargs-physical",
    "copycfd -f",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(BASIC))),
)

add(
    "uri/noargs-logical-pwd",
    "copycfd -f",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(LOGICAL_LINK))),
    cwd=LOGICAL_LINK,
)

add(
    "uri/p-position",
    "copycfd -f -p sub/file.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(LOGICAL_LINK) + uri_crlf(LOGICAL_FILE_REAL)),
    ),
    cwd=LOGICAL_LINK,
)

add(
    "uri/p-after-file",
    "copycfd -f sub/file.txt -p",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(LOGICAL_FILE_REAL) + uri_crlf(LOGICAL_LINK)),
    ),
    cwd=LOGICAL_LINK,
)

add(
    "uri/p-repeat",
    "copycfd -f -p -p sub/file.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(LOGICAL_LINK) + uri_crlf(LOGICAL_FILE_REAL)),
    ),
    cwd=LOGICAL_LINK,
)

add(
    "uri/stdin",
    pipe(STDIN_INPUT, "copycfd -f -"),
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, b"".join(uri_crlf(p) for p in STDIN_PATHS)),
    ),
    cwd=STDIN_DIR,
)

add(
    "uri/missing-v",
    "copycfd -f -v a.txt ghost-one",
    lambda c: (
        expect(c, 0, b"", None),
        check_missing(c, ["ghost-one"]),
        xclip_uri(c, uri_crlf(A)),
    ),
)

add(
    "uri/missing-e",
    "copycfd -f -e a.txt ghost-one",
    lambda c: (expect(c, 1, b"", b""), c.calls([])),
)

add(
    "uri/e-v-valid",
    "copycfd -f -e -v a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(A) + uri_crlf(B)),
    ),
)

add(
    "uri/x",
    "copycfd -f -x a.txt b.txt",
    lambda c: (
        expect(c, 0, uri_crlf(A) + uri_crlf(B), b""),
        xclip_uri(c, uri_crlf(A) + uri_crlf(B)),
    ),
)

add(
    "uri/list",
    "copycfd -f -l a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_URI_ARGV, uri_crlf(A)),
                call("xclip", XCLIP_URI_ARGV, uri_crlf(B)),
            ]
        ),
    ),
)

add(
    "uri/format-f-0",
    "copycfd -f -0 a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A) + b"\0")),
)

add(
    "uri/format-0-f",
    "copycfd -0 -f a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(A))),
)

add(
    "uri/format-f-L",
    "copycfd -f -L a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(A) + b"\n")),
)

add(
    "uri/format-L-f",
    "copycfd -L -f a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(A))),
)

add(
    "uri/wlc-format-f-0",
    "copycfd -f -0 a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        one(c, "wl-copy", WL_TEXT_ARGV, fb(A) + b"\0"),
    ),
    method="wlc",
)

add(
    "uri/wlc-format-0-f",
    "copycfd -0 -f a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        one(c, "wl-copy", WL_URI_ARGV, uri_crlf(A)),
    ),
    method="wlc",
)

add(
    "uri/backend-xcc-mime",
    "copycfd -f a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(A))),
    method="xcc",
)

add(
    "uri/backend-xsc-no-mime",
    "copycfd -f a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        one(c, "xsel", XSEL_ARGV, uri_crlf(A)),
    ),
    method="xsc",
)

add(
    "uri/backend-tmux-no-mime",
    "copycfd -f a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        one(c, "tmux", TMUX_ARGV, uri_crlf(A)),
    ),
    method="tmux",
)

add(
    "uri/backend-wlc-mime",
    "copycfd -f a.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        one(c, "wl-copy", WL_URI_ARGV, uri_crlf(A)),
    ),
    method="wlc",
)

ALL_STDIN_URI = [uri_crlf(p) for p in [STDIN_DIR] + STDIN_PATHS]
add(
    "uri/kitchen-sink",
    pipe(STDIN_INPUT, "copycfd -f -v -e -x -l -p -"),
    lambda c: (
        expect(c, 0, b"".join(ALL_STDIN_URI), b""),
        c.calls(
            [
                call("xclip", XCLIP_URI_ARGV, payload)
                for payload in ALL_STDIN_URI
            ]
        ),
    ),
    cwd=STDIN_DIR,
)

ALL_URI_PATHS = URI_PATHS + [URI_DIR_PATH]
ALL_URI_EXPECTED = b"".join(uri_crlf(p) for p in ALL_URI_PATHS)
ALL_URI_CMD = "copycfd -f -- " + " ".join(shlex.quote(n) for n in URI_NAMES + [URI_DIR_NAME])


def check_encoding_all(c: Checks) -> None:
    expect(c, 0, b"", b"")
    xclip_uri(c, ALL_URI_EXPECTED)


add("uri/encoding-all", ALL_URI_CMD, check_encoding_all, cwd=URI_DIR)

# A couple of isolated oracle checks so a failure points at one byte easily.
for _name in ["with space", "hash#tag", "percent%sign", "single'quote", "é-accent", "中-文件"]:
    _path = fs_path(URI_DIR, _name)
    add(
        "uri/encoding-" + _name.replace(" ", "_").replace("#", "hash").replace("%", "pct").replace("'", "squote"),
        "copycfd -f -- " + shlex.quote(_name),
        (lambda p: lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(p))))(_path),
        cwd=URI_DIR,
    )


# ---------------------------------------------------------------------------
# set -u tests
# ---------------------------------------------------------------------------

add(
    "set-u/f",
    "copycfd -f a.txt",
    lambda c: (expect(c, 0, b"", b""), xclip_uri(c, uri_crlf(A))),
    set_u=True,
)

add(
    "set-u/l-f",
    "copycfd -l -f a.txt b.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        c.calls(
            [
                call("xclip", XCLIP_URI_ARGV, uri_crlf(A)),
                call("xclip", XCLIP_URI_ARGV, uri_crlf(B)),
            ]
        ),
    ),
    set_u=True,
)

add(
    "set-u/p-f",
    "copycfd -p -f sub/file.txt",
    lambda c: (
        expect(c, 0, b"", b""),
        xclip_uri(c, uri_crlf(LOGICAL_LINK) + uri_crlf(LOGICAL_FILE_REAL)),
    ),
    cwd=LOGICAL_LINK,
    set_u=True,
)

add(
    "set-u/stdin-empty",
    "copycfd - < /dev/null",
    lambda c: (expect(c, 0, b"", b""), c.calls([])),
    cwd=STDIN_DIR,
    set_u=True,
)

add(
    "set-u/noargs",
    "copycfd",
    lambda c: (expect(c, 0, b"", b""), xclip_text(c, fb(BASIC))),
    set_u=True,
)


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------


def suite_of(cid: str) -> str:
    return cid.split("/", 1)[0]


def main() -> int:
    if not os.path.isfile(PLUGIN):
        print("missing plugin: " + PLUGIN, file=sys.stderr)
        return 2
    digest_before = hashlib.sha256(open(PLUGIN, "rb").read()).hexdigest()
    setup()

    total_cases = len(TESTS) * len(SHELLS)
    failures: list[tuple[Test, str, Checks]] = []
    assertions = 0
    passed_cases = 0
    suite_stats: dict[str, dict[str, int]] = {}
    results: list[dict] = []

    for idx, t in enumerate(TESTS, 1):
        for shell_name, shell_path in SHELLS:
            res = run_case(t, shell_name, shell_path)
            c = Checks(t, shell_name, res)
            try:
                t.check(c)
            except Exception as exc:  # tests must report, not abort
                c.assertions += 1
                c.failures.append(
                    {
                        "label": "test harness exception",
                        "expected": "check completes",
                        "actual": repr(exc),
                    }
                )
            assertions += c.assertions
            suite = suite_of(t.cid)
            stat = suite_stats.setdefault(suite, {"pass": 0, "fail": 0})
            status = "PASS" if not c.failures else "FAIL"
            if c.failures:
                stat["fail"] += 1
                failures.append((t, shell_name, c))
            else:
                stat["pass"] += 1
                passed_cases += 1
            results.append(
                {
                    "id": t.cid,
                    "shell": shell_name,
                    "status": status,
                    "failures": c.failures,
                }
            )
            print(
                f"[{idx:02d}/{len(TESTS):02d}] {status} {t.cid} [{shell_name}]",
                flush=True,
            )

    digest_after = hashlib.sha256(open(PLUGIN, "rb").read()).hexdigest()
    failed_cases = total_cases - passed_cases

    lines = []
    lines.append("copycfd contract test report")
    lines.append("plugin: " + PLUGIN)
    lines.append("plugin sha256 before: " + digest_before)
    lines.append("plugin sha256 after:  " + digest_after)
    lines.append("plugin unchanged: " + ("YES" if digest_before == digest_after else "NO"))
    lines.append("test script: " + os.path.realpath(__file__))
    lines.append("shells: " + ", ".join(f"{n} ({p})" for n, p in SHELLS))
    for name, path in SHELLS:
        try:
            ver = subprocess.run(
                [path, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            ).stdout.decode("utf-8", "replace").splitlines()[0]
        except Exception as exc:  # pragma: no cover
            ver = repr(exc)
        lines.append(f"  {name}: {ver}")
    lines.append(f"test definitions: {len(TESTS)}; every definition runs under both shells")
    lines.append("isolation: env -i; PATH only fake bin dirs under " + BINS)
    lines.append("real clipboard tools reachable: NO")
    lines.append("")
    lines.append(f"cases: {total_cases} total, {passed_cases} passed, {failed_cases} failed")
    lines.append(f"assertions: {assertions}")
    lines.append("")
    lines.append("per suite:")
    for suite in sorted(suite_stats):
        st = suite_stats[suite]
        lines.append(f"  {suite:10s} pass={st['pass']:3d} fail={st['fail']:3d}")
    lines.append("")

    if failures:
        lines.append("FAILURES")
        lines.append("=" * 78)
        for t, shell_name, c in failures:
            lines.append("")
            lines.append(f"CASE {t.cid} [{shell_name}]")
            lines.append("shell script:")
            for ln in c.result.script.rstrip("\n").splitlines():
                lines.append("  | " + ln)
            lines.append("reproduce (stdin supplied separately):")
            lines.append("  " + c.result.command)
            lines.append(f"rc={c.result.rc} timed_out={c.result.timed_out}")
            lines.append("stdout: " + fmt_bytes(c.result.out))
            lines.append("stderr: " + fmt_bytes(c.result.err))
            lines.append("calls:")
            for i, got in enumerate(c.result.calls):
                lines.append(
                    f"  [{i}] tool={got.tool!r} argv={got.argv!r} stdin={fmt_bytes(got.stdin)}"
                )
            for f in c.failures:
                lines.append(f"  - {f['label']}")
                lines.append(f"    expected: {f['expected']}")
                lines.append(f"    actual:   {f['actual']}")
    else:
        lines.append("ALL CASES PASSED")

    report = "\n".join(lines) + "\n"
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(report)
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "cases_total": total_cases,
                "cases_passed": passed_cases,
                "cases_failed": failed_cases,
                "assertions": assertions,
                "plugin_sha256_before": digest_before,
                "plugin_sha256_after": digest_after,
                "plugin_unchanged": digest_before == digest_after,
                "suite_stats": suite_stats,
                "failures": [
                    {
                        "id": t.cid,
                        "shell": sh,
                        "script": c.result.script,
                        "command": c.result.command,
                        "rc": c.result.rc,
                        "stdout_hex": c.result.out.hex(),
                        "stderr_hex": c.result.err.hex(),
                        "checks": c.failures,
                    }
                    for t, sh, c in failures
                ],
            },
            fh,
            indent=2,
        )

    print("")
    print(f"cases: {total_cases} total, {passed_cases} passed, {failed_cases} failed")
    print(f"assertions: {assertions}")
    print("plugin sha256 unchanged:", "YES" if digest_before == digest_after else "NO")
    print("report:", REPORT)
    if failures:
        print("FAILURES:")
        for t, shell_name, c in failures:
            print(f"  {t.cid} [{shell_name}]")
            for f in c.failures:
                print(f"    - {f['label']}: expected {f['expected']} actual {f['actual']}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
