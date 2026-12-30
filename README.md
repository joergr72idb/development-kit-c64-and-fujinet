# Development Kit for the C64 and FujiNet

> **Made with AI:** most of this project was built together with Claude, Anthropic's AI assistant:
> much of the code, the documentation and the texts. The idea, the testing and the decisions about
> what goes in are mine. If you'd rather not spend your time on AI-assisted work, that's completely
> fine - thanks for stopping by!

A self-contained toolchain for macOS and Linux for writing C64 programs that use the FujiNet, and testing them
in VICE with an emulated FujiNet on the serial bus. Everything is built into `opt/` inside this
folder; nothing is installed system-wide except a few Homebrew or apt packages.

**Vibe coded:** this kit - the setup scripts, Makefiles, tools, samples and docs - was generated with
[Claude Code](https://claude.com/claude-code), Anthropic's AI coding assistant, from prompts; every commit
carries a `Co-Authored-By: Claude` line. The tools it builds are other people's work (see below).

| Tool | Version | What it is |
|---|---|---|
| [cc65](https://github.com/cc65/cc65) | V2.19 (git `eebf54af5`) | C compiler (`cl65`) and the **ca65** assembler |
| [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) | 5.1.1 | C library for the FujiNet (network, clock, FujiNet device) |
| [VICE (FujiNet fork)](https://github.com/dillera/vice-fn) | trunk, 2026-11-01 | C64 emulator with real-device support for units 8–30, plus `petcat` and `c1541` |
| NetIEC bridge | same | `libopencbm.dylib` (Linux: `.so`): sends the emulated serial bus over TCP to FujiNet-PC |
| [FujiNet-PC](https://github.com/FujiNetWIFI/fujinet-firmware) | master `8cc29e8b5` | FujiNet firmware for the Commodore bus (incl. the Meatloaf drive code) as a Mac/Linux program |

```
cl65 / petcat ──► build/*.prg ──► VICE x64sc ── bridge (libopencbm) ── TCP 1541 (NetIEC) ──► FujiNet-PC
                                                                    devices 16 network · 29 clock · 30 FujiNet
                                                                    drives 8-15 (Meatloaf) · web UI 127.0.0.1:8001
```

## Setup

```sh
tools/setup-macos.sh           # macOS: Homebrew packages + builds everything missing into opt/
tools/setup-linux.sh           # Linux (Debian/Ubuntu): checks the apt packages, then the same
tools/setup-linux.sh vice      # rebuild single parts: cc65 fujinet-lib fujinet-pc vice
```

Linux needs these packages first (`setup-linux.sh` lists the missing ones and stops):
`sudo apt install build-essential git autoconf automake cmake pkg-config libsdl2-dev libsdl2-image-dev libmbedtls-dev python3-venv libssl-dev libcurl4-openssl-dev unzip curl xa65 dos2unix bison flex texinfo`

Versions are pinned at the top of both setup scripts (keep them in step). Build logs go to `build/logs/`.

## Windows (WSL2)

On Windows the kit runs inside **WSL2** (a real Linux within Windows) with the Linux setup above.
Tested in December 2026 (Windows 11 Insider): the setup ran through. Not tested yet: `make run` with
the emulator's window and sound - reports are welcome (GitHub issues).

1. In PowerShell as administrator: `wsl --install -d Ubuntu-26.04` (the kit is tested on Ubuntu
   26.04; older releases lack some packages), restart, create the Linux user.
2. In the Ubuntu window: clone the kit into the Linux home (`~/`), **not** under `/mnt/c/...` -
   that is slow and its file permissions break the build. Then follow the Linux steps above.
3. Emulator windows and sound come through WSLg (Windows 11, or Windows 10 with a current WSL:
   `wsl --update`). `make shot` needs no window.
4. Network: emulator, FujiNet-PC and internet work as on Linux. Connections *into* WSL from other
   machines on the LAN (e.g. a real computer to a server running in WSL) need mirrored networking -
   `%UserProfile%\.wslconfig`:
   ```
   [wsl2]
   networkingMode=mirrored
   ```
   then `wsl --shutdown`, and allow the port in the Windows firewall.

`tools/setup-linux.sh` recognizes WSL and prints these hints (it stops when the kit is under `/mnt/`).

## Use

```sh
make                           # samples: build/hello-c.prg, hello-asm.prg, hello-bas.prg, demo.prg + build/samples.d64
make run                       # FujiNet-PC + VICE with the C sample
make run PRG=build/hello-bas.prg
make run UNITS="8 16 29 30"    # also drive 8 from FujiNet-PC (Meatloaf drive) instead of VICE's own
make config                    # VICE with FujiNet as drive 8, for FujiNet's CONFIG: LOAD"CONFIG.PRG",8
make stop                      # stops this kit's VICE (run, mcp) and FujiNet-PC
make shot                      # headless run, no window: build/shot.png + build/shot.txt + build/shot.wav
make shot PRG=my.prg FRAMES=900 KEYS='wait 350; type hello; key RETURN; joy up+fire 20'
make mcp                       # FujiNet-PC + VICE for an AI agent (see "Debugging with an AI agent")
make shot PROGRAM=/path/to/my.prg   # PROGRAM= = PRG=, the name all kits share
```

`PROGRAM=file` names the program for `run`, `shot` and `mcp` the same way in every kit (the Atari, C64 and CPC kits so far), for scripts and tools that drive several kits; here it is the same as `PRG=` (if both are given, `PRG=` wins). Use an absolute path when the
program is not in the kit folder (`make -C` changes into the kit first).

`make check` tells whether the kit is ready: every tool, ROM and system program the targets need,
as `ok`, `MISSING` (with the command that fixes it) or `optional`. It fails (make exits non-zero) when
something required is missing, so scripts and tools can test a kit before they use it.

`make versions` lists what the kit has really built on this computer, one `name: version` line
per part: the kit's own commit, every source checkout in `src/` with its tag or commit
(`(patched)` where the kit applies a patch), versions in download names, tools from the system's
packages. The setup builds pinned versions only; paste this list into a bug report.

Tags (`v1.0`, `v1.1`, ...) mark tested sets: the kit with exactly the tool versions its setup
pins, checked with `make check` and a shot. `git checkout v1.0` gives the kit as it was tested;
the tag's message lists the versions (`git show v1.0`). `main` may be newer and not tested yet.

`SHOT_MS=ms` sets how long `make shot` runs, in milliseconds, the same way in every kit (for scripts
and tools that drive several kits). Here it becomes frames from the start: 50 per second. Each kit keeps its own
starting point, and `KEYS` keep their own syntax and units.

`make shot` is for checking a program without watching it (scripts, AI assistants): VICE runs
without a window for `FRAMES` frames (default 600 = 12 s PAL, counted by the emulated C64: loading is at most 5 s of it, however busy the computer is), gets the keys and
joystick moves in `KEYS` through its binary monitor (127.0.0.1:`MON_PORT`, default 6520), and at
the end `build/shot.png` (the screen) and `build/shot.txt` (the text screen as plain text) are
written. The sound of the whole run goes to `build/shot.wav` (VICE's `wav` sound device; e.g.
`ffmpeg -i build/shot.wav -lavfi showspectrumpic=s=1200x500 spec.png` shows the notes without
listening). While a program talks to the FujiNet, the emulation waits for the bus, so the WAV
can be a few seconds shorter than the run. FujiNet-PC is started as for `make run`; `make shot` cleans up
after itself: a FujiNet-PC it started is stopped at the end (also when the run fails), one that was
running before keeps running.

`KEYS` (`tools/c64shot.py`): commands separated by `;` - `wait N` (frames; `wait Nms`: milliseconds),
`type TEXT` (through the keyboard buffer, as BASIC and cc65's `cgetc` read it; upper case letters come
out shifted; `\n` is RETURN), `key NAME` (RETURN ENTER DEL HOME CLR UP DOWN LEFT RIGHT F1-F8 RUNSTOP
SPACE, ESC = RUN/STOP, or a character, also through the buffer),
`press NAME [N]` (held in the keyboard matrix, for programs that scan it themselves; also RESTORE;
several keys at once with `+`, e.g. `press RUNSTOP+RESTORE` or `press LSHIFT+X`),
`joy DIR [N]` / `joy1 DIR [N]` (port 2 / port 1: up, down, left, right, upleft, ..., with `+fire`, or
`fire`); `N` in frames or as `Nms`. As on a real C64, joystick 1 also shows up as key presses.
`wait`, `type`, `key` and `joy` are the key script core: they mean the same in every kit
(`wait 500ms` is half a second everywhere).

**FujiNet CONFIG on the C64:** pick a host with the cursor keys + RETURN, a file with RETURN, then
the drive slot (1–8 or cursor keys) and RETURN (read only) or W (read/write). The C64 **←** key
(Mac: **§** or **ß**; German PC keyboard on Linux: **ß**) leaves CONFIG and boots the mounted disk.

Samples in `samples/`:
- `hello.c` – C with fujinet-lib: asks the FujiNet for its version, hostname and IP address.
- `hello.s` – ca65 assembler: prints a line through the KERNAL.
- `hello.bas` – C64 BASIC, tokenized with `petcat`.
- `demo.c` + `demo.s` – a small demoscene-style screen: a big logo whose letters are holes in black
  quadrant characters, with a rainbow behind them, raster bars, a smooth scroller ($D016, reverse
  characters with a rainbow behind them as well), a 3-voice SID tune (melody with pulse width
  modulation, chord arpeggio, drums and bass on one voice) and the current temperature in Celle,
  fetched through FujiNet (N:HTTPS + JSON). Two raster interrupts per frame set the background
  colour line by line; C does the network part and the texts, assembler everything that moves. It is
  the C64 version of the Atari kit's demo, with the same tune. `make run PRG=build/demo.prg`.

  ![The demo in VICE: rainbow logo with the temperature, raster bars, info panel, scroller](docs/demo.png)

  An AI assistant (Claude Code) generated the demo from this prompt, after it had made the Atari
  kit's demo; no code was written by hand. The assistant checked it in the kit's headless loop
  (`make shot`: screenshots, a zoomed crop, a spectrogram of `build/shot.wav`) and fixed what it found
  there: the URL had been converted to ASCII by hand, but the FujiNet converts PETSCII device specs
  itself; the border colour lagged one line behind (so the border now stays black); one panel line
  was hard to read. The WAV recording in `make shot` was added for this demo.

  > hello. i like to build such a demo program for the c64 like we did for the atari toolchain... Is
  > that possible?

Without a running emulator, `opt/vice-bridge/netiecctl` talks to FujiNet-PC directly:
`netiecctl status 8`, `netiecctl dir 8`, `netiecctl fuji e8` (adapter config).

## Debugging with an AI agent (MCP)

`tools/c64_mcp.py` is an [MCP](https://modelcontextprotocol.io) server (stdio, Python standard
library only) that lets an AI agent such as Claude Code drive the emulated C64 and debug a program
in it. `make mcp` starts FujiNet-PC and VICE (like `make run`) through `tools/c64_ctl.py`, which
holds VICE's binary and text monitors (127.0.0.1, `MCP_PORT` 6530 and 6531; VICE takes one client
each) and offers them on a control socket (`build/mcp/ctl.sock`, owner-only). No VICE patch: its
binary monitor already has keys, joysticks, the display and checkpoints.

```sh
make mcp                              # the C sample in a window
make mcp PRG=build/hello-bas.prg      # another program
make mcp MCP_HIDDEN=1                 # no window, no sound
```

The kit's `.mcp.json` registers the server as `c64` for Claude Code started in this folder (it
asks once whether to use it). `make mcp` has to be running before the agent uses the tools.

| Tools | |
|---|---|
| `screen_text`, `screenshot`, `type_text`, `press_key`, `joystick`, `run_frames`, `quit` | the C64 as a user sees it. `screen_text` reads the text screen where the VIC-II takes it ($D018/$DD00, upper or lower case set); `type_text` goes through the keyboard buffer (BASIC, cc65's `cgetc`), `press_key` through the keyboard matrix (programs that scan the keyboard, RUNSTOP+RESTORE); both joystick ports with fire |
| `registers`, `read_memory`, `write_memory`, `disassemble`, `history` | addresses as `$0801`, `0x0801`, `#2049` or a label (`main` = cc65's `_main`); memory through the CPU's view or a bank (`ram`, `rom`, `io`); `history` = VICE's CPU history with registers |
| `chips` | what is in the VIC-II, the sprites, the SID, the processor port and the CIAs, with its meaning. The SID can only be written on a C64; the emulator knows the values |
| `set_register` | another value in PC, A, X, Y, SP or a flag (N V D I Z C) while the C64 stands still |
| `freeze`, `restore` | the whole C64 into a file and back (VICE's own snapshot), running or stopped, also in a VICE started later; not in it: what is on the disks, and the FujiNet's connections |
| `breakpoint`, `wait_for_stop`, `continue`, `pause`, `step` | execution (`addr`), memory reads/writes and ranges (`watch`: `write:$D020-$D021`), with conditions in VICE's syntax (`A == $0d`); `step` into / over (a JSR as one) / out (to the RTS) |
| `start_program`, `load_labels` | load and run the program again (VICE's autostart), with its labels, stopped at `main` |
| `monitor` | any other command of VICE's monitor (`io d000`, `io dc00`, `sidefx`, `hunt`, ...) |

Labels: ld65's label file, `cl65 ... -Ln NAME.lbl` (the kit's samples: `build/NAME.lbl`; VICE
shows the names with a leading dot, `JSR ._printf`).

A session (tested 2026-12-09 on Debian 13, with and without a window):

| Tool call | Answer |
|---|---|
| `screen_text` with the C sample | `fujinet v1.6-...`, the host name, `ip: 127.0.0.1`, `press a key.` |
| `start_program` | autostart again, stopped at `_main` ($08B0) after 2.3 s, 464 labels |
| `step` over ×3, `disassemble` | `JSR .pushax` as one step; `._main:`, `JSR ._printf` |
| `breakpoint` addr=`$FFD2` condition=`A == $0d`, `continue`, `step` out | stopped in CHROUT at the first RETURN, then back in cc65's library |
| `type_text` a BASIC loop `print peek(56320);peek(56321)`, `joystick` port 2 up+fire, port 1 left | 110 (127 - 1 - 16) and 251 (255 - 4) while held, 127/255 after |
| `breakpoint` addr=`$FE43`, `press_key` restore / runstop+restore | stopped in the KERNAL's NMI handler / its warm start at $FE66 |

When the agent's connection ends, all checkpoints are deleted and a stopped C64 runs on.

## The same demo on four machines

The kits for the Atari XL, the C64, the CPC and the Apple II each have this demo as a sample: the same
tune and the temperature in Celle, fetched live over the network - each made with its own machine's means.

| [Atari XL + FujiNet](https://github.com/joergr72idb/development-kit-atari-xl-and-fujinet) | [C64 + FujiNet](https://github.com/joergr72idb/development-kit-c64-and-fujinet) |
|:---:|:---:|
| ![The demo on the Atari XL](docs/demos/atari.png) | ![The demo on the C64](docs/demos/c64.png) |
| display list interrupts, fine scrolling with HSCROL, POKEY | letters as holes in characters with a rainbow behind them, $D016, SID |
| **[CPC + M4](https://github.com/joergr72idb/development-kit-cpc-and-m4)** | **[Apple II + FujiNet](https://github.com/joergr72idb/development-kit-apple2-and-fujinet)** |
| ![The demo on the CPC](docs/demos/cpc.png) | ![The demo on the Apple II](docs/demos/apple2.png) |
| Gate Array colours on every scan line, counted to the microsecond, AY | lo-res drawn again every frame into the hidden page, Mockingboard |

## Notes

- **ASCII vs. PETSCII:** FujiNet sends ASCII; on the C64 the two cases are swapped and ASCII
  lowercase shows as graphics characters. Convert text from the FujiNet before printing
  (see `ascii2pet()` in `samples/hello.c`).
- **Meatloaf on FujiNet-PC** has the drive code, but not Meatloaf's HTTP, TNFS and `ML:` file
  systems (they need the ESP32's software). `OPEN 1,8,3,"http://..."` as used by the Meatloaf
  clients of [Retro Tron Battle](https://github.com/joergr72idb/retro-tron-battle) /
  [Retro Game Battle](https://github.com/joergr72idb/retro-game-battle) did **not** work here; network access goes
  through the FujiNet devices (fujinet-lib) instead.
- Only the standard IEC protocol: no JiffyDOS or other fast loaders on the FujiNet units.
- fujinet-lib programs built before 5.1.1 misread every reply from current firmware.
- **Ports:** web UI `127.0.0.1:8001`, NetIEC TCP 1541 (`WEB_PORT` / `NETIEC_PORT` in the Makefile).
  The Atari kit uses 8000 and UDP 9997, so both kits run side by side. `make run` checks the ports
  first (`tools/check-ports`) and stops with the reason when another program (e.g. another
  FujiNet-PC) has them, or when another VICE is already connected to this FujiNet-PC; then use
  other ports: `make run NETIEC_PORT=1542 WEB_PORT=8003`. `make shot` leaves FujiNet-PC running; to
  switch ports after that, `make stop` first (the check tells you).
- The web UI has no login; it listens on 127.0.0.1 only, so it isn't reachable from the network.
- **Keyboard:** `keymaps/c64-mac-de.vkm` = VICE's German map plus the C64 ← key on §, ß and `.
- VICE's settings and log stay in `build/` (`-config build/vicerc`, `-logfile`), never in the home folder.
- **Real hardware:** the Meatloaf board (LOLIN D32 Pro) can also run FujiNet's `fujinet-iec-lolin-d32`
  firmware – same pins (ATN 32, CLK 33, DATA 25, SRQ 26, RESET 34). The kit has a ready image in
  `firmware/fujinet-iec-lolin-d32/` and `tools/flash-fujinet-iec`; parts, wiring and flashing are in
  [docs/hardware.md](docs/hardware.md).

## A new project: `make new`

```sh
make new DIR=../my-game              # NAME=mygame for the program (default: the folder's name)
cd ../my-game/platforms/c64 && make run
```

writes a small C project that builds, runs and shoots at once:

- `my-game/core/` - the program (`main.c`: says hello, counts keys until RETURN) and
  `retro_platform.h`, the calls it may use: `rp_init`, `rp_clear`, `rp_print`, `rp_text`
  (text at a fixed place), `rp_clock` (a clock, `RP_HZ` counts a second), `rp_key`, `rp_wait_key`,
  `rp_stick` and `rp_fire` (joystick: control port 2), `rp_exit`,
  and for games `rp_colour` (six colours), `rp_shape` (own characters) and `rp_tone` (sound).
  Here: sound: the SID.
  The rules for portable C on all the kits' compilers are in that file.
- `my-game/platforms/c64/` - this machine's layer (`platform.c`, `platform.h`) and a `Makefile` with
  `make`, `make run`, `make shot`, `make disk`, `make clean` and `make program` (prints the program's path).

**The network** is there when a C file in `core/` says `#include "rp_net.h"`: `rp_net_get(host, path, answer, size)` fetches a
text from a web server; `rp_net_open`, `rp_net_send`, `rp_net_read` and `rp_net_close` are one TCP connection for a protocol
of your own. The same calls work on all nine machines; the rules are in `core/rp_net.h`. Without that line the
program stays as small as before. Here it uses fujinet-lib and FujiNet-PC, both from this kit.
Plain HTTP only. The network code is GPL-3, so a program that you pass on with it has to be GPL-3 too.

`core/` is the same in every kit with `make new`. Run `make new DIR=../my-game` in another kit (e.g.
`development-kit-cpc-and-m4`) and `platforms/cpc/` joins the project around the same core; files
already in `core/` are kept (only a `retro_platform.h` from an older kit that you did not change is
brought up to date, because the new machine needs its new calls). The project's Makefiles find the kit in `my-game/devkits/` or next to
the project folder; from anywhere else: `make DEV=/path/to/this/kit`.

The C64 layer switches to the upper/lower case character set (cc65 stores literals in PETSCII), and
scrolls by hand: cc65's console wraps to the top line instead.

`make` also writes ld65's label file, `platforms/c64/build/NAME.lbl`: every function and global
variable of the program with its address, static ones too. The Retro Workbench's inspector reads it
(code view, watch list); for an agent on `make mcp`: `load_labels` with that file.

`build/NAME.lines` (since 2026-12-29) says which C line every address of the program belongs to: the Retro Workbench's
inspector shows the line and takes `main.c:24` as a breakpoint. `tools/clines.py` writes it at every build, from ld65's debug file;
the program itself is the same without it.

## Disk images: `make disk`

```sh
make disk PROGRAM=/path/to/game.prg                # -> /path/to/game.d64     # IMAGE=path: somewhere else
```

One file on a new `.d64`, named after the program (c1541, at most 16 characters): `LOAD"GAME",8,1` on a real drive, an SD2IEC or a FujiNet. A `.d64` as `PROGRAM` is copied. Tested: VICE autostarts `build/hello-c.d64` and runs it.
The Retro Workbench runs it after every good build when the project file says `"disk": true`.

## The kit for tools: `retrokit.json`

`retrokit.json` describes this kit for scripts and tools that drive several kits the same way
(format version 0.1): the machine and its screen, the languages and network library, the setup
script and its parts, the program formats and how a program is given (`PROGRAM=`), the commands
(`make check`, `make`, `make run`, `make shot`, `make mcp`, `make stop`), what a shot writes and how
long it runs (`SHOT_MS=`), the key script commands (with the core `wait Nms`, `type`, `key`, `joy`
that every kit understands), the MCP server and the ports. In a command, `{file}`, `{ms}` and
`{keys}` stand for the values a tool fills in. Every kit of the family has one in its top folder.

## The other kits

The same kind of kit - toolchain, emulator, headless `make shot` and an MCP server for AI agents - for other machines:

| Kit | Built on |
|---|---|
| [Atari 8-bit (XL/XE) and FujiNet](https://github.com/joergr72idb/development-kit-atari-xl-and-fujinet) | cc65, fujinet-lib, FastBasic, atari800 |
| [Amstrad CPC and the M4 board](https://github.com/joergr72idb/development-kit-cpc-and-m4) | SDCC, RASM, CPCSyntaxError with M4 |
| [Apple II and FujiNet](https://github.com/joergr72idb/development-kit-apple2-and-fujinet) | cc65, fujinet-lib, FujiNet Go Apple II |
| [Atari ST and STinG](https://github.com/joergr72idb/development-kit-atari-st-and-sting) | GCC (m68k-atari-mintelf), Hatari, EmuTOS |
| [IBM PC/AT and FujiNet](https://github.com/joergr72idb/development-kit-pc-and-fujinet) | Open Watcom, fujinet-lib, 86Box |
| [Sinclair QL (FujiNet planned)](https://github.com/joergr72idb/development-kit-ql-and-fujinet) | C68, GNU as, sQLux |
| [ZX Spectrum and the Spectranet](https://github.com/joergr72idb/development-kit-zx-spectrum-and-spectranet) | z88dk, Fuse |

## Built on the work of others

This kit is only glue: setup scripts that download and build other people's software at fixed
versions, plus Makefiles and settings that wire it together. Everything that does the real work
comes from these projects - used unmodified. **A warm thank you to all their maintainers and
contributors!**

- [cc65](https://github.com/cc65/cc65) - the C compiler and ca65 assembler
- [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) - the C library for the FujiNet
- [vice-fn](https://github.com/dillera/vice-fn) by Andy Diller - the FujiNet fork of VICE with the NetIEC
  bridge that connects the emulated serial bus to FujiNet-PC
- [VICE](https://vice-emu.sourceforge.io/) ([sources](https://github.com/VICE-Team/svn-mirror)) - the emulator
  that fork is built on, with `c1541` and `petcat`
- [FujiNet firmware](https://github.com/FujiNetWIFI/fujinet-firmware) - built here as FujiNet-PC for the
  Commodore bus, including the drive code from [Meatloaf](https://github.com/idolpx/meatloaf)
- the [FujiNet project](https://fujinet.online) as a whole - the hardware this kit is about

**Underneath:** [Homebrew](https://github.com/Homebrew/brew) or Debian/Ubuntu packages, [SDL](https://github.com/libsdl-org/SDL) and
[SDL_image](https://github.com/libsdl-org/SDL_image), [Mbed TLS](https://github.com/Mbed-TLS/mbedtls),
[CMake](https://github.com/Kitware/CMake), [pkgconf](https://github.com/pkgconf/pkgconf),
[xa](https://www.floodgap.com/retrotech/xa/), [GNU Bison](https://www.gnu.org/software/bison/),
[dos2unix](https://waterlan.home.xs4all.nl/dos2unix.html), [GNU Autoconf](https://www.gnu.org/software/autoconf/)
and [Automake](https://www.gnu.org/software/automake/).

## Build your own reference library

The manuals of the time - programmer's references, technical guides, ROM listings, the
datasheets of the chips - are the best source for registers, addresses, timings and ROM or
operating system calls: better than memory, and much better than an AI's guess. This repository
cannot ship them, because most are still under copyright. **Everyone has to build their own
library.** Many C64 books and manuals are scanned on the Internet Archive
([archive.org](https://archive.org)); check the rights for each one before you download it.

Keep the PDFs next to the repositories, outside git, for example `../reference/<machine>/`, with a
text version of each (OCR, e.g. `ocrmypdf` and `pdftotext`) so that `grep` finds a register in
seconds. This repository's `CLAUDE.md` tells an AI agent to search that folder before it states a
hardware fact, and to name book and page; without the folder it says so instead of guessing.

## Licence

The kit's own files (scripts, samples, Makefile, tools): MIT, see [LICENSE](LICENSE). Each part it
builds keeps its own licence. fujinet-lib is GPL-3.0: keep that in mind when you give away a program linked with it.
