#!/bin/bash
#
# SPDX-License-Identifier: MPL-2.0
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# copycfd.sh - copy the current file and directory paths to the clipboard.
# Author: acotsae <acotsae@outlook.com>
# Date:   2026-11-22
#
# Bash and zsh compatible. Load it from your shell rc:
#     source /path/to/copycfd.sh
# then run:
#     copycfd                # copy $PWD
#     copycfd FILE...        # copy the absolute path of each existing FILE
#     copycfd -v FILE...     # report missing files on stderr
#     copycfd -e FILE...     # stop at the first missing file (clipboard untouched)
#     copycfd -x FILE...     # also print the copied paths to stdout
#     copycfd -l FILE...     # one clipboard item per path (best effort;
#                            #   this option is not reliable)
#     copycfd -D MS FILE...  # delay between -l writes in milliseconds (default 50)
#     copycfd -0 FILE...     # NUL-terminate every copied path
#     copycfd -L FILE...     # newline-terminate every copied path
#     copycfd -f FILE...     # send a text/uri-list (file:// URIs)
#     command | copycfd -    # copy file names read from stdin (one per line)
#     copycfd -p FILE...     # also copy $PWD
#     copycfd -h             # show this help
#     copycfd -- -e          # copy a file literally named -e
#
# Without -0/-L/-f, multiple paths are newline-separated without a trailing
# newline. -0, -L and -f select the output format; the last one given wins.
# -f writes percent-encoded file:// URIs terminated by CRLF, as defined by
# text/uri-list. Whether the backend exposes the MIME type depends on the
# backend: xclip and wl-copy are given text/uri-list, while xsel and tmux
# only receive the bytes.
#
# -l is inherently unreliable: clipboard managers may coalesce or drop rapid
# writes. -D sets the delay between -l writes in milliseconds (default 50);
# both "-D 50" and "-D50" are accepted. -D has no effect without -l.
#
# The clipboard backend is taken from $COPYCFD_CLIPBOARD_METHOD (xcc, xsc,
# tmux, wlc). If that variable is not set, it is detected once here, in the
# same order as the zshrc snippet: xclip, xsel, tmux, wl-copy.

if [[ -z ${COPYCFD_CLIPBOARD_METHOD:-} ]]; then
    if [[ -n ${DISPLAY:-} ]] && command -v xclip >/dev/null 2>&1; then
        COPYCFD_CLIPBOARD_METHOD=xcc
    elif [[ -n ${DISPLAY:-} ]] && command -v xsel >/dev/null 2>&1; then
        COPYCFD_CLIPBOARD_METHOD=xsc
    elif [[ -n ${TMUX:-} ]] && command -v tmux >/dev/null 2>&1; then
        COPYCFD_CLIPBOARD_METHOD=tmux
    elif [[ -n ${WAYLAND_DISPLAY:-} ]] && command -v wl-copy >/dev/null 2>&1; then
        COPYCFD_CLIPBOARD_METHOD=wlc
    fi
    export COPYCFD_CLIPBOARD_METHOD
fi

_copycfd_set_xcc() {
    if [[ -n ${1:-} ]]; then
        xclip -selection clipboard -t "$1"
    else
        xclip -selection clipboard
    fi
}

_copycfd_set_xsc()  { xsel --clipboard --input; }
_copycfd_set_tmux() { tmux load-buffer -; }

_copycfd_set_wlc() {
    if [[ -n ${1:-} ]]; then
        wl-copy --type "$1"
    else
        wl-copy
    fi
}

_copycfd_set() {
    "_copycfd_set_$1" "${2:-}"
}

_copycfd_check() {
    if [[ -z ${1:-} ]]; then
        printf 'copycfd: no clipboard tool found (need xclip, xsel, wl-copy or tmux)\n' >&2
        return 1
    fi
    if ! command -v "_copycfd_set_$1" >/dev/null 2>&1; then
        printf 'copycfd: unknown clipboard method: %s\n' "$1" >&2
        return 1
    fi
}

# Print one absolute path as a percent-encoded file:// URI.
_copycfd_uri() {
    local LC_ALL=C
    local s=$1
    local i c hex out=
    for ((i = 0; i < ${#s}; i++)); do
        c=${s:$i:1}
        case $c in
            [A-Za-z0-9._~/-]) out+=$c ;;
            *) printf -v hex '%%%02X' "'$c"; out+=$hex ;;
        esac
    done
    printf 'file://%s' "$out"
}

_copycfd_emit_path() {
    if [[ $1 == uri ]]; then
        _copycfd_uri "$2"
    else
        printf '%s' "$2"
    fi
}

# Emit all paths as one clipboard payload.
_copycfd_emit_all() {
    local mode=$1
    shift
    local p first=1
    for p in "$@"; do
        if (( first )); then
            first=0
        elif [[ $mode == text ]]; then
            printf '\n'
        fi
        _copycfd_emit_path "$mode" "$p"
        case $mode in
            nul) printf '\0' ;;
            uri) printf '\r\n' ;;
            line) printf '\n' ;;
        esac
    done
}

# Emit one path as a single clipboard item (for -l).
_copycfd_emit_one() {
    _copycfd_emit_path "$1" "$2"
    case $1 in
        nul) printf '\0' ;;
        uri) printf '\r\n' ;;
        line) printf '\n' ;;
    esac
}

# Emit all copied paths on stdout (for -x).
_copycfd_print_all() {
    local mode=$1
    shift
    local p
    for p in "$@"; do
        _copycfd_emit_path "$mode" "$p"
        case $mode in
            nul) printf '\0' ;;
            uri) printf '\r\n' ;;
            *) printf '\n' ;;
        esac
    done
}

_copycfd_usage() {
    printf '%s\n' \
        'Usage: copycfd [OPTION]... [FILE]...' \
        '' \
        'Copy the current working directory, or the absolute paths of FILEs, to' \
        'the clipboard. Missing FILEs are skipped unless -e is given.' \
        '' \
        'Options:' \
        '  -         read file names from stdin, one per line' \
        '  -p        also copy the current directory' \
        '  -v        report each missing file on stderr' \
        '  -e        stop at the first missing file; clipboard stays untouched' \
        '  -x        also print the copied paths to stdout' \
        '  -l        write each path as a separate clipboard item (best effort;' \
        '            this option is not reliable, history support varies)' \
        '  -D MS     delay between -l writes in milliseconds (default: 50;' \
        '            -D MS and -DMS accepted; range 0-3600000)' \
        '  -0        terminate every path with a NUL byte' \
        '  -L        terminate every path with a newline' \
        '  -f        send text/uri-list (file:// URIs)' \
        '  -h        show this help and exit' \
        '  --        treat all remaining arguments as file names' \
        '' \
        'With no -0/-L/-f, multiple paths are newline-separated without a trailing' \
        'newline. If several of -0, -L and -f are given, the last one wins.' \
        '-D only affects -l. -l is best effort and can silently lose entries.' \
        '' \
        "Clipboard backend: \$COPYCFD_CLIPBOARD_METHOD = xcc, xsc, tmux or wlc" \
        '(detected from xclip, xsel, tmux or wl-copy when unset).'
}

_copycfd_parse_delay() {
    local value=$1
    local max_ms=3600000
    local ms
    case $value in
        ''|*[!0-9]*) return 1 ;;
    esac
    while [[ $value == 0* && $value != 0 ]]; do
        value=${value#0}
    done
    if (( ${#value} > 7 )); then
        return 1
    fi
    ms=$((10#$value))
    if (( ms > max_ms )); then
        return 1
    fi
    printf '%s' "$ms"
}

copycfd() {
    local verbose=0 fail_on_missing=0 print_paths=0 parse_options=1
    local list_items=0 mode=text have_files=0 pwd_added=0
    local delay_ms=50
    local delay_seconds=''
    local first_item=0
    local arg abs rc name mime=
    local method="${COPYCFD_CLIPBOARD_METHOD:-}"
    local -a files
    local -a paths

    files=()
    paths=()

    while (( $# )); do
        arg=$1
        shift

        if (( ! parse_options )); then
            files+=("$arg")
            have_files=1
            continue
        fi
        case $arg in
            -v) verbose=1 ;;
            -e) fail_on_missing=1 ;;
            -x) print_paths=1 ;;
            -l) list_items=1 ;;
            -0) mode=nul ;;
            -L) mode=line ;;
            -f) mode=uri ;;
            -D)
                if (( $# == 0 )); then
                    _copycfd_usage
                    return 1
                fi
                if ! delay_ms=$(_copycfd_parse_delay "$1"); then
                    _copycfd_usage
                    return 1
                fi
                shift
                ;;
            -D?*)
                if ! delay_ms=$(_copycfd_parse_delay "${arg#-D}"); then
                    _copycfd_usage
                    return 1
                fi
                ;;
            -p)
                if (( ! pwd_added )); then
                    files+=("$PWD")
                    pwd_added=1
                fi
                have_files=1
                ;;
            -h) _copycfd_usage; return 0 ;;
            --) parse_options=0 ;;
            -)
                have_files=1
                name=
                while IFS= read -r name || [[ -n $name ]]; do
                    if [[ -n $name ]]; then
                        files+=("$name")
                    fi
                    name=
                done
                ;;
            -?*) _copycfd_usage; return 1 ;;
            *) files+=("$arg"); have_files=1 ;;
        esac
    done

    if (( delay_ms > 0 )); then
        printf -v delay_seconds '%d.%03d' $((delay_ms / 1000)) $((delay_ms % 1000))
    fi

    if (( ! have_files )); then
        paths=("$PWD")
    else
        for arg in "${files[@]}"; do
            if [[ ! -e $arg ]]; then
                if (( verbose )); then
                    printf 'copycfd: %s: No such file or directory\n' "$arg" >&2
                fi
                if (( fail_on_missing )); then
                    return 1
                fi
                continue
            fi
            if [[ $arg == "$PWD" ]]; then
                # Keep the shell's logical $PWD (used by -p).
                paths+=("$PWD")
                continue
            fi
            abs=$(realpath -m -- "$arg") || continue
            paths+=("$abs")
        done
        if (( ${#paths[@]} == 0 )); then
            # All file names were missing; leave the clipboard untouched.
            return 0
        fi
    fi

    _copycfd_check "$method" || return 1

    if [[ $mode == uri ]]; then
        mime=text/uri-list
    fi

    if (( list_items )); then
        rc=0
        first_item=1
        for arg in "${paths[@]}"; do
            if (( ! first_item && delay_ms > 0 )); then
                command sleep "$delay_seconds"
            fi
            first_item=0
            _copycfd_emit_one "$mode" "$arg" | _copycfd_set "$method" "$mime" || rc=1
        done
        (( rc == 0 )) || return 1
    else
        _copycfd_emit_all "$mode" "${paths[@]}" | _copycfd_set "$method" "$mime" || return
    fi

    if (( print_paths )); then
        _copycfd_print_all "$mode" "${paths[@]}"
    fi
}

_copycfd_is_sourced() {
    if [[ -n ${ZSH_VERSION:-} ]]; then
        [[ ${ZSH_EVAL_CONTEXT:-} == *:file* ]]
    else
        [[ ${BASH_SOURCE[0]:-} != "$0" ]]
    fi
}

if ! _copycfd_is_sourced; then
    copycfd "$@"
    exit $?
fi
