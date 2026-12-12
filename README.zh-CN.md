<!-- SPDX-License-Identifier: MPL-2.0 -->

# cpfd

[English](README.md) | **简体中文**

`cpfd` 将当前文件和目录路径复制到剪贴板。它是一个同时支持 bash 和 zsh
的单文件 shell 插件，也可以作为独立命令使用。当前版本：**2.0**。

> **2.0 变更：** 命令和安装路径由 `copycfd` 改为 `cpfd`，环境变量由
> `COPYCFD_CLIPBOARD_METHOD` 改为 `CPFD_CLIPBOARD_METHOD`。

## 依赖

- bash 或 zsh
- coreutils 提供的 `realpath`
- 剪贴板后端：`xclip`、`xsel`、`wl-copy` 或 `tmux`
- 只有测试套件需要 Python 3.8+

后端按以下顺序自动选择：xclip、xsel、tmux、wl-copy。可以在 source 或执行前
设置 `CPFD_CLIPBOARD_METHOD` 为 `xcc`、`xsc`、`tmux` 或 `wlc` 强制指定。

## 构建与安装

```sh
make check
sudo make install                 # 安装到 /usr/local
make install PREFIX="$HOME/.local"
```

`make install` 会安装：

- `$(PREFIX)/bin/cpfd`（独立命令）
- `$(PREFIX)/share/cpfd/cpfd.sh`（可 source 的插件）

支持 `DESTDIR`，便于打包。

## 两种使用方式

### 作为命令

```sh
cpfd a.txt src/
cpfd -f a.txt
```

### 在 bash 或 zsh 中 source

在 `~/.bashrc` 或 `~/.zshrc` 中加入：

```sh
source "$HOME/.local/share/cpfd/cpfd.sh"
```

用户级安装也可以使用上面的路径；系统级安装则使用：

```sh
source /usr/local/share/cpfd/cpfd.sh
```

source 只会定义 `cpfd` 函数，不会读取参数，也不会操作剪贴板。

也可以直接 source 独立命令文件：

```sh
source "$(command -v cpfd)"
```

## 用法

```sh
cpfd                     # 复制 $PWD
cpfd FILE...             # 复制每个存在文件的绝对路径
cpfd -p FILE...          # 同时复制 $PWD
cpfd -v FILE...          # 在 stderr 报告缺失文件
cpfd -e FILE...          # 遇到第一个缺失文件即失败，不写剪贴板
cpfd -x FILE...          # 同时把复制内容打印到 stdout
cpfd -l FILE...          # 每个路径单独写入一次（best effort；不可靠）
cpfd -D MS FILE...       # 设置 -l 每次写入之间的延迟，单位毫秒（默认 50）
cpfd -0 FILE...          # 每个路径以 NUL 结尾
cpfd -L FILE...          # 每个路径以换行结尾
cpfd -f FILE...          # 输出 text/uri-list（file:// URI）
command | cpfd -         # 从 stdin 逐行读取字面文件名
cpfd -h                  # 显示帮助
cpfd -- -e               # 把 -e 当作文件名
```

默认会跳过不存在的文件。`-e` 会先校验全部文件名再写入，所以失败时剪贴板
完全不变。`-x` 打印的正是实际复制的内容。

`-l` 尽力而为且**不可靠**：剪贴板管理器可能合并或丢弃快速连续的写入，
是否形成独立历史项取决于管理器。`-D` 设置相邻两次 `-l` 写入之间的延迟，
单位为毫秒（默认 50）；同时支持 `-D 50` 和 `-D50`，取值范围为
0-3600000，`0` 表示禁用延迟。`-D` 只在 `-l` 下生效。50 ms 默认值来自
Klipper 上的开发测试，其他剪贴板管理器可能需要另行调整。

`-0`、`-L`、`-f` 选择输出格式；同时给出多个时，最后一个生效。

### text/uri-list

`-f` 为每个路径输出一个 `file://` URI，按 UTF-8 做百分号编码，并以 CRLF
结尾（最后一条也包含）。只有 RFC 3986 的 unreserved 字符和 `/` 保持原样
（`A-Za-z0-9._~-/`）。

支持 MIME 类型的后端会收到 `text/uri-list`：xclip 使用
`-t text/uri-list`，wl-copy 使用 `--type text/uri-list`。xsel 和 tmux
没有 MIME 类型支持，只能接收相同的字节内容；因此接收方是否把它当作 URI
列表处理，取决于后端，正如项目说明中所强调。

## 测试

```sh
make check
```

测试会用空环境启动 bash 和 zsh，并把 fake 的 `xclip`、`xsel`、`tmux`、
`wl-copy`、`sleep` 放到 `PATH` 中，逐项校验传给每个后端的参数和内容。
真实剪贴板不会被触碰。

- `tests/run-tests.py`：source 模式契约测试，覆盖 URI 编码（与 Python
  `urllib.parse.quote` 对比）、延迟参数与 sleep 参数、剪贴板历史模式、
  格式优先级、stdin 输入和回归场景。
- `tests/run-standalone.sh`：独立命令模式测试，并验证带参数 source 时
  不会执行命令。

## 目录结构

```text
copycfd/
├── Makefile
├── README.md
├── README.zh-CN.md
├── cpfd.sh
└── tests/
    ├── run-standalone.sh
    └── run-tests.py
```

## 许可证

cpfd 使用 Mozilla Public License 2.0（MPL-2.0）许可。

完整许可证文本见 [LICENSE](LICENSE)，模板取自
[SPDX License List](https://spdx.org/licenses/MPL-2.0.html)。
