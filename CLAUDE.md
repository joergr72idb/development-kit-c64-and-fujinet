# CLAUDE.md - Development kit for the C64 and FujiNet

Toolchain only - real programs live in their own project folders and point `DEV` here.

- Everything is built by `tools/setup-macos.sh` / `tools/setup-linux.sh` (keep their pinned versions in step) into
  `opt/` (sources `src/`, logs `build/logs/`); never install tools system-wide or into the home folder. FujiNet-PC's Python venv is `build/venv-fujinet`.
- FujiNet-PC is built with `-p IEC` from a pinned master commit: the PC IEC target (NetIEC, PR #2299) is in no
  release yet. Needs mbedTLS 3 (macOS: via `MBEDTLS_ROOT_DIR`, like the Atari kit;
  Linux: the system `libmbedtls-dev`).
- VICE is dillera/vice-fn (not stock VICE): only it can hand units 12-30 to the bridge. Always start it with
  `DYLD_LIBRARY_PATH=opt/vice-bridge` (Linux: `LD_LIBRARY_PATH`), `-config build/vicerc` and `-logfile build/logs/vice-run.log` (vice.log is the build log)
  (otherwise it writes to ~/.config/vice and ~/.local/state/vice).
- fujinet-lib must be >= 5.1.1 for the C64 (reads the per-transaction status byte of current firmware).
- Strings from FujiNet are ASCII - convert to PETSCII before printing (`ascii2pet()` in samples/hello.c).
- Meatloaf's HTTP/TNFS/ML: file systems are not in FujiNet-PC: `OPEN ...,8,...,"http://..."` can't be emulated.
- Check a program headless: `make shot [PRG=] [FRAMES=] [KEYS=]`, then read `build/shot.txt` / `build/shot.png`
  (tools/c64shot.py: x64sc with SDL dummy video, the wav sound device and `-binarymonitor` on MON_PORT 6520; keyboard feed 0x72,
  keymatrix 0x74, joystick 0xa3 - VICE holds them N frames itself; display 0x84 + palette 0x91; text screen found via
  $D018/$DD00). Timing (2026-12-29): c64shot.py Clock = at most 5 s for loading (VICE: warp, no sound) + the length of the WAV recorded since; before, wall clock: on a busy computer the shot came while the C64 still loaded. Tested 2026-11-15: hello-c, text, F1, cursor,
  matrix key, both joysticks + fire. RESTORE (2026-11-16): NMI arrives (test program with its own $0318 vector
  counted 3 of 3), `press RUNSTOP+RESTORE` gives the warm start - in a `+` combination the keys go down 2 frames
  apart (RUN/STOP first: the KERNAL sees it only at its next keyboard scan) and come up together.
  cc65 programs switch to the lower case charset - the text dump follows $D018.
  Own character sets (2026-12-17, tools/c64text.py, shared by shot.txt and MCP screen_text): the VIC sees the ROM
  set only at $1000/$1800 in banks 0 and 2 (Programmer's Reference Guide p.127); any other base is RAM - its 256
  glyphs are matched against chargen-901225-01.bin (both sets, inverse too): letters copied from the ROM read as
  text, the rest is graphics (`#` in shot.txt, `▒` in MCP). Tested: Quest's C64 client (set at $C800) status lines
  in full, hello-c (ROM lower case) unchanged. tools/*.py run with `python3 -I`: c64text is imported via
  sys.path from the script's own folder.
  Sound: `-sounddev wav` writes build/shot.wav (`-sounddev dummy` + `-soundrecdev wav` gives an empty WAV;
  `-sounddev sdl` with SDL's dummy audio hangs VICE before the monitor answers - both tried 2026-11-17).
- Device specs and JSON queries go to the FujiNet in PETSCII as cc65 stores them: the IEC bus converts them to
  ASCII itself (`nativeTextToUnicode` in NDevice::fujidev_open). Converting them by hand swaps the cases.
- samples/demo.s: raster colour writes come right after polling `$D012` (cycle 6-13); `$D020` writes that late
  make a ragged left border, so only `$D021` changes per line. Bad lines (line = 3 mod 8) stop the CPU from cycle 12:
  their entry is written at the end of the line before (cycle 58-62 / 0-2), the counting done before that write
  (measured with the MCP server 2026-12-09: every write at 6-13 or early, no notch at the bars' left edge).
- By hand: start x64sc with `-remotemonitor`, then
  `printf 'm 0400 07e7\n' | nc -w 2 127.0.0.1 6510 > build/logs/screen.txt; tools/screen.py build/logs/screen.txt`.
  `grep -a 'Fuji cmd' build/logs/fujinet.log` lists commands that reached FujiNet-PC (`-a`: the log can contain NULs).
- Keys from outside: the monitor's `keybuf` drops control characters (cursor keys etc.) - write them
  into the key buffer instead: `> 0277 91` + `> 00c6 01` (91 = CRSR up, 11 down, 9d left, 1d right).
  FujiNet-PC logs `NetworkProtocolTCP::write(n)` for every network write of a C64 program.
- Never truncate `build/logs/fujinet.log` while FujiNet-PC runs (leaves NUL bytes) - `make stop` first, then `rm`.
- Keyboard: VICE runs with `keymaps/c64-mac-de.vkm` (German Mac). The C64 "<-" key ($5F) is FujiNet CONFIG's
  ESC (leave CONFIG = boot) - VICE's own maps put it on ` (dead key on German Macs), so it was unreachable.
  VICE keymap files have CRLF line endings: search them with `LC_ALL=C` and strip `\r`.
- Ports: web UI 127.0.0.1:8001, NetIEC TCP 1541 (Makefile `WEB_PORT`/`NETIEC_PORT`; `make fujinet` writes the
  [BOIP] port into fnconfig.ini, the bridge gets `NETIEC_PORT`). The Atari kit uses 8000 + UDP 9997 - both kits
  run at the same time (tested).
- `make fujinet` runs `tools/check-ports` first (refuses when another program listens on WEB_PORT or
  NETIEC_PORT - FujiNet-PC is the TCP server, VICE's bridge the client); `make run`/`config` also refuse when
  something is already connected to NETIEC_PORT (a second VICE). Like the Atari kit's check (2026-11-15).
  It also refuses when this kit's own FujiNet-PC already runs on other ports (`make fujinet` keeps a running one: VICE then found nobody on the new port, "no fujinet found",
  2026-12-10) - `make stop` first.
  Tested: `make run NETIEC_PORT=1542 WEB_PORT=8003` works; afterwards fnconfig.ini keeps that port until the
  next `make fujinet`.
- Start/stop FujiNet-PC only via `make fujinet` / `make stop`: they match this kit's instance by its full path.
  `make stop` waits (up to 5 s) until FujiNet-PC has ended. `make shot` cleans up after itself (2026-12-17): it
  notes whether FujiNet-PC ran before, starts it via `$(MAKE) fujinet` inside the recipe and calls `make stop`
  at the end unless it was running before - also when VICE fails (tested: own, kept, failing).
- macOS SIP strips `DYLD_*` when a program starts via `/usr/bin/python3` (or `/usr/bin/env`, `/bin/sh`): `make shot`
  hands the bridge path to tools/c64shot.py as `BRIDGE_LIBPATH`/`BRIDGE_DIR`, which sets it for VICE. Symptom of a
  missing bridge: "Real Device: Real device access is not available!" in build/shot.vice.log, "no fujinet found".
- **MCP (2026-12-09):** tools/c64_mcp.py (stdio, stdlib only, `.mcp.json` name `c64`) talks to tools/c64_ctl.py
  (`make mcp`), which starts x64sc with `-binarymonitor` on MCP_PORT (6530) and `-remotemonitor` on MCP_PORT+1 and
  holds both connections (VICE takes one client each). Its extra options go at the END of x64sc's command line:
  in front of `-config ...` VICE hung before writing its log (futex, nothing listening) - 2026-12-09.
- Binary monitor: any command stops the C64 (event 0x62), EXIT 0xaa resumes (0x63); c64_ctl stops, runs a request,
  resumes - milliseconds. Checkpoint hits send 0x11 (event) + 0x62. Checkpoint set answers 0x11, not 0x12.
  Stepping from a checkpoint's address does not stop there again (unlike atari800).
- The text monitor prints a register line + prompt `(C:$xxxx) ` on every stop: c64_ctl stops through the binary
  side, drains it, then sends the command. Used for `d` (labels), `chis`, `ll`, `io`.
- A resuming command (autostart, EXIT, step) sent to a RUNNING C64 first gives a "stopped" event of its own
  (VICE stops to process it), then "resumed": c64_ctl's resume stops the C64 itself first and counts only
  later stops (else start_program "stopped" in the KERNAL's RAM test, 2026-12-09 while debugging the demo).
- VICE's autostart turns warp on and at its end back to what it found - during make mcp's own autostart that
  was warp, so start_program stayed at 230 fps: it sends `warp off` (2026-12-09).
- A new MCP session loads the labels of make mcp's program (NAME.lbl next to it) on first use.
  After `make mcp` again (a new VICE, maybe another program) it forgets labels and breakpoints
  when it reconnects to c64_ctl - before that, start_program kept the old program's labels
  (2026-12-10). c64_ctl serves one client: a second MCP server waits until the first lets go.
- Input tools resume a stopped C64 BEFORE sending the input: resuming after it lost a stop the input caused
  at once (RESTORE -> NMI breakpoint at $FE43) - 2026-12-09.
- ld65's `-Ln` file is VICE's label format; c64_mcp writes build/mcp/labels.lbl without `__` (linker) and `@`
  (cc65's local @L1 in every function) names. `start_program` = autostart 0xdd (reset, LOAD, RUN) + a checkpoint
  at main: 2-3 s, FujiNet-PC needs no restart (unlike the Atari kit).
- VICE's autostart puts the PRG on a disk image: `-autostartprgdiskimage build/autostart-C64SC.d64` in VICE_ARGS
  (without it: `~/.cache/vice/autostart-C64SC.d64`, from 2026-11-16 to 2026-12-09).
- tools/c64_ctl.py starts VICE in its own session: it must end VICE itself. Ctrl-C, SIGTERM and SIGHUP (terminal
  closed, an IDE stopping the task) all go through its `finally` (2026-12-17; before, SIGTERM/SIGHUP left VICE running).
- `chips`, `set_register` (2026-12-30): tools/c64_chips.py describes the bytes of bank "io" (peeks, no side effects; the SID gives the last value written). The raster
  interrupt's line, the CIAs' masks and the timers' start values come from the text of `io d000/dc00/dd00`. A value in two registers has `address` and `last`: the
  workbench watches both. While it runs, VICE stops at line 0, so RASTER is always 0 then. VICE is unchanged: nothing to build. Test: the workbench's
  `RWB_INSPECT=chips_c64 tools/itest.sh`.
- `freeze`, `restore` (2026-12-30): the binary monitor's dump/undump (0x41/0x42) with a short name in build/mcp, then moved; `whole_state` walks the
  snapshot's modules first, because VICE stops in the middle of a bad file. A pause within milliseconds of a restore stands at the frozen instruction, and the
  first step then does nothing; after that all is normal. A stop at a watch says `watch`: "... by the instruction at $xxxx" (last entry of `chis`): VICE
  stops behind it. Test: the workbench's `RWB_INSPECT=investigate_c64` and `freeze_c64 tools/itest.sh`.
- A `step` over/out that a breakpoint cuts short stays pending in VICE and stops a later continue: `t_continue` then does one plain step first
  (`self.unfinished`, 2026-12-29).
- `retrokit.json` (2026-12-17) describes the kit for tools that drive several kits (format 0.1, see README):
  keep it in step when targets, variables, ports, outputs, key commands or the MCP server change.
- `make new` (2026-12-22): `template/core/` is a copy of the Retro Workbench's `template/core/` (its `tools/sync-template.sh` writes it, its unit test checks it): change it there, not here. `template/platforms/*/` is this kit's own. Its Makefile links with `-g -Ln build/NAME.lbl` (2026-12-28): the workbench's inspector takes its names from there; the program itself is byte-identical with and without.
- `make new` layer, colours/own characters/sound (2026-12-28, from the example game Solder Bugs): `rp_colour`,
  `rp_shape`, `rp_tone`. Test: the workbench's `platform/test/show.c` (and `layer.c`) as core/main.c. Screen $CC00, characters $E800 (RAM under
  the KERNAL, VIC bank 3), linked with `__HIMEM__=0xCC00`; so c64shot.py reads both from the monitor's bank "ram".
  Letters from rp_key are PETSCII ('A' = 193), as cc65 writes them.

- `make new` network (2026-12-29): `core/rp_net.h/.c/.mk`; `rp_net.mk` sets NETWORK when a core file includes rp_net.h and rewrites `build/network` when that changes. Test: the workbench's `platform/test/net.c` as core/main.c with `net_server.py`.

## Reference library (local, never in git)

- Before stating registers, addresses, timings or ROM/BIOS/OS calls, search the private reference
  library first: `cd ../reference && _tools/find.sh PATTERN c64` (C64 books; fujinet for the FujiNet manuals). Name the source with book
  and PDF page (e.g. "Programmierlexikon für den Atari ST p.90"). The text is OCR: check hex values
  and tables on the PDF page itself. If the library is missing (another computer) or has nothing,
  say so instead of guessing.
