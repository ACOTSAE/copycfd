<!-- SPDX-License-Identifier: MPL-2.0 -->

# copycfd

**English** | [简体中文](README.zh-CN.md)

`copycfd` copies the current file and directory paths to the clipboard. It is
a single shell plugin for bash and zsh, and also works as a standalone
command. Current release: **1.0**.

## Requirements

- bash or zsh
- `realpath` from coreutils
- a clipboard backend: `xclip`, `xsel`, `wl-copy`, or `tmux`
- Python 3.8+ for the test suite only

The backend is selected automatically in this order: xclip, xsel, tmux,
wl-copy. Set `COPYCFD_CLIPBOARD_METHOD` to `xcc`, `xsc`, `tmux`, or `wlc`
before sourcing/executing to force one.

## Build and install

```sh
make check
sudo make install                 # installs under /usr/local
make install PREFIX="$HOME/.local"
```

`make install` installs:

- `$(PREFIX)/bin/copycfd` (standalone command)
- `$(PREFIX)/share/copycfd/copycfd.sh` (sourceable plugin)

`DESTDIR` is honoured for packaging.

## Two ways to use it

### As a command

```sh
copycfd a.txt src/
copycfd -f a.txt
```

### Sourced from bash or zsh

Add this to `~/.bashrc` or `~/.zshrc`:

```sh
source "$HOME/.local/share/copycfd/copycfd.sh"
```

for a user install, or:

```sh
source /usr/local/share/copycfd/copycfd.sh
```

for a system install. Sourcing defines the `copycfd` function; it does not
read arguments or touch the clipboard.

You can also source the standalone file directly:

```sh
source "$(command -v copycfd)"
```

## Usage

```sh
copycfd                     # copy $PWD
copycfd FILE...             # copy the absolute path of each existing FILE
copycfd -p FILE...          # also copy $PWD
copycfd -v FILE...          # report missing files on stderr
copycfd -e FILE...          # fail on the first missing file; clipboard untouched
copycfd -x FILE...          # also print the copied content on stdout
copycfd -l FILE...          # one clipboard item per path (best effort; unreliable)
copycfd -D MS FILE...       # delay between -l writes in milliseconds (default 50)
copycfd -0 FILE...          # NUL-terminate every copied path
copycfd -L FILE...          # newline-terminate every copied path
copycfd -f FILE...          # write a text/uri-list (file:// URIs)
command | copycfd -         # read literal file names from stdin, one per line
copycfd -h                  # show help
copycfd -- -e               # treat -e as a file name
```

Missing files are skipped by default. `-e` validates all names before writing
anything, so a failure leaves the clipboard untouched. `-x` prints exactly the
representation being copied.

`-l` is best effort and **unreliable**: clipboard managers may coalesce or
drop rapid writes, and history support varies by manager. `-D` sets the delay
between `-l` writes in milliseconds (default: 50); both `-D 50` and `-D50`
are accepted. Values must be in the range 0-3600000; a value of 0 disables
the delay. It has no effect without `-l`. The 50 ms default was chosen because
Klipper recorded every item with that pacing during development testing;
other managers may need tuning.

`-0`, `-L`, and `-f` select the output format; if more than one is given, the
last one wins.

### text/uri-list

`-f` writes one `file://` URI per path, percent-encoded as UTF-8 and
terminated with CRLF (including the last URI). The only bytes left
unencoded are the RFC 3986 unreserved characters plus `/`
(`A-Za-z0-9._~-/`).

The MIME type is passed to backends that support it: xclip receives
`-t text/uri-list` and wl-copy receives `--type text/uri-list`. xsel and tmux
have no MIME-type support and receive the same bytes only; whether the
receiving application treats them as a URI list therefore depends on the
backend, as noted in the project requirements.

## Tests

```sh
make check
```

The suite starts bash and zsh with an empty environment, puts fake
`xclip`/`xsel`/`tmux`/`wl-copy` commands on `PATH`, and verifies the exact
contents and arguments passed to each backend. The real clipboard is never
touched.

- `tests/run-tests.py` — sourced-mode contract tests, including URI encoding
  against Python's `urllib.parse.quote` oracle, clipboard-history mode,
  format precedence, stdin input, and regression coverage.
- `tests/run-standalone.sh` — direct-execution tests and checks that sourcing
  with arguments does not run the command.

## Layout

```text
copycfd/
├── Makefile
├── README.md
├── README.zh-CN.md
├── copycfd.sh
└── tests/
    ├── run-standalone.sh
    └── run-tests.py
```

## License

copycfd is licensed under the Mozilla Public License 2.0 (MPL-2.0).

The full license text is in [LICENSE](LICENSE). The template was obtained
from the [SPDX License List](https://spdx.org/licenses/MPL-2.0.html).
