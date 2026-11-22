#!/usr/bin/env bash
#
# SPDX-License-Identifier: MPL-2.0
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Standalone-mode tests for copycfd.sh.
#
# The clipboard backends are fakes in a private temporary directory, so the
# real clipboard is never touched.

set -u

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
plugin=$(CDPATH= cd -- "$test_dir/.." && pwd)/copycfd.sh
bash_path=$(command -v bash || true)
zsh_path=$(command -v zsh || true)

tmp=$(mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT

work=$tmp/work
cap=$tmp/cap
bin=$tmp/bin
bin_no_clip=$tmp/bin-no-clip
outf=$tmp/stdout
errf=$tmp/stderr
mkdir -p "$work" "$cap" "$bin" "$bin_no_clip"

printf 'A' > "$work/a.txt"
printf 'B' > "$work/b.txt"
printf 'S' > "$work/sp ace.txt"
printf 'C' > "$work/c.txt"
printf 'Q' > "$work/-q"

work=$(CDPATH= cd -- "$work" && pwd -P)
a=$work/a.txt
b=$work/b.txt
sp="$work/sp ace.txt"

cat > "$bin/xclip" <<'EOF'
#!/bin/sh
n=0
[ -f "$CAPTURE/n" ] && IFS= read -r n < "$CAPTURE/n"
n=$((n + 1))
printf '%s\n' "$n" > "$CAPTURE/n"
printf '%s' "$*" > "$CAPTURE/args.$n"
/usr/bin/cat > "$CAPTURE/item.$n"
EOF
chmod +x "$bin/xclip"
ln -s /usr/bin/realpath "$bin/realpath"
ln -s /usr/bin/realpath "$bin_no_clip/realpath"
cat > "$bin/sleep" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "${CAPTURE:?}/sleeps"
EOF
chmod +x "$bin/sleep"
cp "$bin/sleep" "$bin_no_clip/sleep"

printf '0.050\n'     > "$tmp/sleep-050"
printf '0.200\n0.200\n' > "$tmp/sleep-200x2"
printf '3600.000\n'  > "$tmp/sleep-max"
: > "$tmp/sleep-none"

pass=0
fail=0
rc=0

ok()  { pass=$((pass + 1)); printf 'PASS  %s\n' "$1"; }
bad() { fail=$((fail + 1)); printf 'FAIL  %s\n' "$1"; }

expect_rc() {
    if [ "$rc" = "$2" ]; then ok "$1"; else bad "$1 (rc $rc, want $2)"; fi
}

expect_calls() {
    local n=0
    [ -f "$cap/n" ] && n=$(cat "$cap/n")
    if [ "$n" = "$2" ]; then ok "$1"; else bad "$1 (calls $n, want $2)"; fi
}

expect_item() {
    printf '%s' "$3" > "$tmp/expected"
    if cmp -s "$tmp/expected" "$cap/item.$2"; then
        ok "$1"
    else
        bad "$1 (expected $(printf '%s' "$3" | od -An -c | head -1))"
    fi
}

expect_item_file() {
    if cmp -s "$3" "$cap/item.$2"; then ok "$1"; else bad "$1"; fi
}

expect_out() {
    if cmp -s "$2" "$outf"; then ok "$1"; else bad "$1"; fi
}

expect_err_has() {
    if grep -qF -- "$2" "$errf"; then ok "$1"; else bad "$1"; fi
}

expect_sleeps() { # label expected_file
    local got=$cap/sleeps
    if [ ! -f "$got" ]; then
        got=$tmp/sleep-none
    fi
    if cmp -s "$2" "$got"; then ok "$1"; else bad "$1"; fi
}

reset_cap() { rm -f "$cap"/*; }

run_direct() { # bin_dir stdin_file args...
    local path=$1 infile=$2
    shift 2
    reset_cap
    (cd "$work" && env -i HOME="$HOME" PATH="$path" CAPTURE="$cap" DISPLAY=:0 \
        "$plugin" "$@" <"$infile" >"$outf" 2>"$errf")
    rc=$?
}

run_source() { # shell_path args...
    local shell_path=$1
    shift
    reset_cap
    (cd "$work" && env -i HOME="$HOME" PATH="$bin" CAPTURE="$cap" DISPLAY=:0 \
        "$shell_path" -c 'source "$1"; shift; copycfd "$@"' _ "$plugin" "$@" \
        </dev/null >"$outf" 2>"$errf")
    rc=$?
}

run_source_with_args_check() { # shell_path
    local shell_path=$1
    shift
    reset_cap
    (cd "$work" && env -i HOME="$HOME" PATH="$bin" CAPTURE="$cap" DISPLAY=:0 \
        "$shell_path" -c 'source "$1" a.txt; command -v copycfd >/dev/null' _ "$plugin" \
        </dev/null >"$outf" 2>"$errf")
    rc=$?
}

# --- standalone execution -------------------------------------------------

run_direct "$bin" /dev/null
expect_rc "direct: no args rc" 0
expect_calls "direct: no args one call" 1
expect_item "direct: no args payload" 1 "$work"

run_direct "$bin" /dev/null a.txt b.txt
expect_rc "direct: files rc" 0
expect_calls "direct: files one call" 1
expect_item "direct: files payload" 1 "$a"$'\n'"$b"

run_direct "$bin" /dev/null -f a.txt
expect_rc "direct: -f rc" 0
expect_item "direct: -f payload" 1 "file://$a"$'\r\n'
if [ "$(cat "$cap/args.1")" = "-selection clipboard -t text/uri-list" ]; then
    ok "direct: -f MIME argv"
else
    bad "direct: -f MIME argv (<$(cat "$cap/args.1")>)"
fi

run_direct "$bin" /dev/null -f "sp ace.txt"
expect_item "direct: -f percent-encoding" 1 "file://${sp// /%20}"$'\r\n'

run_direct "$bin" /dev/null -h
expect_rc "direct: -h rc" 0
expect_calls "direct: -h no call" 0
if grep -qF 'Usage: copycfd' "$outf"; then ok "direct: -h usage"; else bad "direct: -h usage"; fi

run_direct "$bin" /dev/null -e a.txt missing
expect_rc "direct: -e rc" 1
expect_calls "direct: -e no call" 0

run_direct "$bin" /dev/null -- -q
expect_rc "direct: -- -q rc" 0
expect_item "direct: -- -q payload" 1 "$work/-q"

run_direct "$bin" /dev/null -l a.txt b.txt
expect_calls "direct: -l two calls" 2
expect_item "direct: -l item 1" 1 "$a"
expect_item "direct: -l item 2" 2 "$b"

run_direct "$bin" /dev/null -D50 -l a.txt b.txt
expect_rc "direct: -D50 -l rc" 0
expect_calls "direct: -D50 -l calls" 2
expect_item "direct: -D50 -l item 1" 1 "$a"
expect_item "direct: -D50 -l item 2" 2 "$b"
expect_sleeps "direct: -D50 -l sleeps" "$tmp/sleep-050"

run_direct "$bin" /dev/null -D 50 -l a.txt b.txt
expect_rc "direct: -D 50 -l rc" 0
expect_calls "direct: -D 50 -l calls" 2
expect_item "direct: -D 50 -l item 1" 1 "$a"
expect_item "direct: -D 50 -l item 2" 2 "$b"
expect_sleeps "direct: -D 50 -l sleeps" "$tmp/sleep-050"

run_direct "$bin" /dev/null -D0 -l a.txt b.txt
expect_rc "direct: -D0 -l rc" 0
expect_calls "direct: -D0 -l calls" 2
expect_sleeps "direct: -D0 -l sleeps" "$tmp/sleep-none"

run_direct "$bin" /dev/null -D 200 -l a.txt b.txt c.txt
expect_rc "direct: -D 200 three rc" 0
expect_calls "direct: -D 200 three calls" 3
expect_sleeps "direct: -D 200 three sleeps" "$tmp/sleep-200x2"

run_direct "$bin" /dev/null -D 3600000 -l a.txt b.txt
expect_rc "direct: -D max rc" 0
expect_sleeps "direct: -D max sleeps" "$tmp/sleep-max"

run_direct "$bin" /dev/null -D nope -l a.txt
expect_rc "direct: bad -D rc" 1
expect_calls "direct: bad -D no call" 0
expect_sleeps "direct: bad -D no sleep" "$tmp/sleep-none"
if grep -qF 'Usage: copycfd' "$outf"; then ok "direct: bad -D usage"; else bad "direct: bad -D usage"; fi

run_direct "$bin" /dev/null -D 3600001 -l a.txt
expect_rc "direct: too-large -D rc" 1
expect_calls "direct: too-large -D no call" 0

run_direct "$bin" /dev/null -p a.txt
expect_item "direct: -p payload" 1 "$work"$'\n'"$a"

run_direct "$bin" /dev/null -x a.txt
expect_rc "direct: -x rc" 0
expect_item "direct: -x payload" 1 "$a"
printf '%s\n' "$a" > "$tmp/expected"
expect_out "direct: -x stdout" "$tmp/expected"

run_direct "$bin" /dev/null -q
expect_rc "direct: unknown option rc" 1
expect_calls "direct: unknown option no call" 0
if grep -qF 'Usage: copycfd' "$outf"; then ok "direct: unknown usage"; else bad "direct: unknown usage"; fi

printf 'a.txt\nb.txt\n' > "$tmp/stdin-files"
run_direct "$bin" "$tmp/stdin-files" -
expect_rc "direct: stdin rc" 0
expect_item "direct: stdin payload" 1 "$a"$'\n'"$b"

run_direct "$bin" /dev/null -0 a.txt
printf '%s\0' "$a" > "$tmp/expected0"
expect_item_file "direct: -0 payload" 1 "$tmp/expected0"

run_direct "$bin_no_clip" /dev/null a.txt
expect_rc "direct: no backend rc" 1
expect_calls "direct: no backend no call" 0
expect_err_has "direct: no backend message" "no clipboard tool found"

# --- sourcing must only define the function -------------------------------

if [ -n "$bash_path" ]; then
    run_source_with_args_check "$bash_path"
    expect_rc "source bash with args: rc" 0
    expect_calls "source bash with args: no call" 0

    run_source "$bash_path" a.txt
    expect_rc "source bash call: rc" 0
    expect_item "source bash call: payload" 1 "$a"
else
    printf 'SKIP  bash not found\n'
fi

if [ -n "$zsh_path" ]; then
    run_source_with_args_check "$zsh_path"
    expect_rc "source zsh with args: rc" 0
    expect_calls "source zsh with args: no call" 0

    run_source "$zsh_path" a.txt
    expect_rc "source zsh call: rc" 0
    expect_item "source zsh call: payload" 1 "$a"
else
    printf 'SKIP  zsh not found\n'
fi

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
