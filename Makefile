# SPDX-License-Identifier: MPL-2.0
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# copycfd - copy the current file and directory paths to the clipboard.

VERSION     ?= 1.0

PREFIX      ?= /usr/local
BINDIR      ?= $(PREFIX)/bin
DATADIR     ?= $(PREFIX)/share
PLUGINDIR   ?= $(DATADIR)/copycfd

DESTDIR     ?=
INSTALL     ?= install
PYTHON      ?= python3

plugin       := copycfd.sh
python_tests := tests/run-tests.py
shell_tests  := tests/run-standalone.sh

.PHONY: all check test install uninstall clean help

all: $(plugin)

check: $(plugin) $(python_tests) $(shell_tests)
	$(PYTHON) $(python_tests)
	$(shell_tests)

test: check

install: $(plugin)
	$(INSTALL) -d $(DESTDIR)$(BINDIR) $(DESTDIR)$(PLUGINDIR)
	$(INSTALL) -m 755 $(plugin) $(DESTDIR)$(BINDIR)/copycfd
	$(INSTALL) -m 644 $(plugin) $(DESTDIR)$(PLUGINDIR)/$(plugin)

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/copycfd
	rm -f $(DESTDIR)$(PLUGINDIR)/$(plugin)
	-rmdir $(DESTDIR)$(PLUGINDIR) 2>/dev/null

clean:
	rm -rf tests/__pycache__

help:
	@printf '%s\n' \
	    'copycfd $(VERSION) - copy the current file and directory paths to the clipboard' \
	    '' \
	    'Usage:' \
	    '  make [TARGET] [VARIABLE=VALUE ...]' \
	    '' \
	    'Targets:' \
	    '  all            Default target. No compilation is required; the plugin is a' \
	    '                 single bash/zsh source file. Kept for the usual workflow.' \
	    '' \
	    '  check          Run the complete test suite:' \
	    '                   tests/run-tests.py       sourced-mode contract tests' \
	    '                   tests/run-standalone.sh  standalone-mode tests' \
	    '                 Tests use isolated fake clipboard backends; the real' \
	    '                 clipboard is never touched. Requires Python 3.8+, bash, and' \
	    '                 zsh for the zsh half of the suite.' \
	    '' \
	    '  test           Alias for check.' \
	    '' \
	    '  install        Install the standalone command and the sourceable plugin:' \
	    '                   $$(BINDIR)/copycfd' \
	    '                   $$(PLUGINDIR)/copycfd.sh' \
	    '' \
	    '  uninstall      Remove the two installed files. PLUGINDIR is removed only' \
	    '                 if empty; shared directories such as $$(PREFIX)/bin are' \
	    '                 left alone.' \
	    '' \
	    '  clean          Remove stale Python cache (tests/__pycache__).' \
	    '' \
	    '  help           Show this help.' \
	    '' \
	    'Install variables (override on the make command line):' \
	    '  VERSION        project version                     default: 1.0' \
	    '  PREFIX         installation prefix                 default: /usr/local' \
	    '  BINDIR         standalone command directory        default: $$(PREFIX)/bin' \
	    '  DATADIR        shared data directory               default: $$(PREFIX)/share' \
	    '  PLUGINDIR      sourceable plugin directory         default: $$(DATADIR)/copycfd' \
	    '  DESTDIR        staging root for packaging          default: empty' \
	    '  INSTALL        install(1) command                  default: install' \
	    '  PYTHON         Python 3 interpreter for tests      default: python3' \
	    '' \
	    'With the current settings:' \
	    '  command:  $(BINDIR)/copycfd' \
	    '  plugin:   $(PLUGINDIR)/copycfd.sh' \
	    '' \
	    'Examples:' \
	    '  make check' \
	    '  make check PYTHON=/usr/bin/python3' \
	    '  make install PREFIX="$$HOME/.local"' \
	    '  make install DESTDIR=/tmp/copycfd-pkg PREFIX=/usr' \
	    '  make uninstall PREFIX="$$HOME/.local"' \
	    '' \
	    'After installation:' \
	    '  copycfd a.txt src/                  # standalone command' \
	    '  copycfd -f a.txt                    # text/uri-list (file:// URIs)' \
	    '  source ~/.local/share/copycfd/copycfd.sh' \
	    '  copycfd -h                          # full command help' \
	    '' \
	    'License: MPL-2.0 (see LICENSE).'
