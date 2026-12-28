# Development kit for the C64 + FujiNet: cc65 (C + ca65 assembler), fujinet-lib, VICE (FujiNet fork
# with the NetIEC bridge, incl. petcat and c1541) and FujiNet-PC built for IEC (incl. Meatloaf drives).
# All tools live in opt/ (built by tools/setup-macos.sh or tools/setup-linux.sh).
#
#   make              build the samples into build/ (PRGs + build/samples.d64)
#   SHOT_MS=ms        how long make shot runs, in milliseconds (the unit every kit understands)
#   make check        is the kit ready? tools, ROMs, system programs: ok / MISSING + the fix
#   make run          FujiNet-PC + VICE with build/hello-c.prg (other program: make run PRG=path)
#   PROGRAM=path      the same as PRG=path, for run, shot and mcp - the name every kit understands
#   make config       FujiNet-PC + VICE with FujiNet as drive 8, for CONFIG.PRG
#   make disk         PRG as a disk image: IMAGE=path (default: beside the program, .d64), one file named
#                     after the program (LOAD"NAME",8); a .d64 as PROGRAM is copied
#   make new DIR=../my-game   a new C project from template/: my-game/core/ (the program, shared by the
#                     kits) + my-game/platforms/c64/ (this machine's layer + Makefile); NAME=name for the
#                     program (default: the folder's name). Another kit's make new adds its machine.
#   make stop         stop this kit's VICE (make run, make mcp) and FujiNet-PC
#   make ports        can make shot start? fails when another program holds its ports (FujiNet-PC's
#                     web and NetIEC ports, a second VICE on this kit's FujiNet-PC, the VICE monitor)
#   make shot         headless run (no window) of PRG for FRAMES frames (default 600 = 12 s PAL), keys and
#                     joystick from KEYS (tools/c64shot.py), screen -> build/shot.png, text screen -> build/shot.txt
#                     sound -> build/shot.wav
#                     e.g. make shot KEYS='wait 300; type hello; key RETURN; joy up+fire 20'
#   make mcp          FujiNet-PC + VICE for an AI agent (tools/c64_mcp.py, the kit's .mcp.json): monitors on
#                     MCP_PORT and MCP_PORT+1 (6530/6531), held by tools/c64_ctl.py; MCP_HIDDEN=1: no window
#   make run NETIEC_PORT=1542 WEB_PORT=8003   other ports, e.g. next to another FujiNet-PC for IEC
#
# Before starting, tools/check-ports refuses to run when the ports are in use: another program on
# WEB_PORT or NETIEC_PORT (e.g. another FujiNet-PC - our VICE would talk to it), and for run/config
# another VICE already connected to NETIEC_PORT (two C64s on one FujiNet-PC).
#
# FujiNet devices on the emulated bus: 16 network, 29 clock, 30 FujiNet. More with
#   make run UNITS="8 16 29 30"   (drive 8 from FujiNet-PC instead of VICE's own drive)

DEV       := $(CURDIR)
CL65      := $(DEV)/opt/cc65/bin/cl65
FNLIB     := $(DEV)/opt/fujinet-lib
FNLIBA    := $(wildcard $(FNLIB)/fujinet-c64-*.lib)
VICE      := $(DEV)/opt/vice/bin
BRIDGE    := $(DEV)/opt/vice-bridge
FUJINET   := $(DEV)/opt/fujinet-pc
# GNU sed (Linux) and BSD sed (macOS) differ in -i
SED_I     := $(if $(filter Darwin,$(shell uname -s)),sed -i '',sed -i)
# where VICE finds the bridge (libopencbm): DYLD_ on macOS, LD_ on Linux
LIBPATH   := $(if $(filter Darwin,$(shell uname -s)),DYLD_LIBRARY_PATH,LD_LIBRARY_PATH)
export CC65_HOME := $(DEV)/opt/cc65/share/cc65

CFLAGS    := -t c64 -O -I $(FNLIB) -g
PRG       ?= build/hello-c.prg
# PROGRAM=file: the program for run/shot/mcp under the name all kits share (PRG= still works and wins)
PROGRAM   ?=
ifneq ($(PROGRAM),)
ifeq ($(origin PRG),file)
PRG       := $(PROGRAM)
endif
endif
UNITS     ?= 16 29 30

# units 8-11 replace VICE's own drives (no drive, OpenCBM backend), 12-30 become real devices
VICE_UNITS := $(foreach u,$(UNITS),$(if $(filter 8 9 10 11,$(u)),\
                -drive$(u)type 0 +drive$(u)truedrive -devicebackend$(u) 2 -trapdevice$(u),\
                -realdevice$(u)))

.PHONY: all run config fujinet stop ports clean shot mcp check disk new versions

all: build/hello-c.prg build/hello-asm.prg build/hello-bas.prg build/demo.prg build/samples.d64

build/hello-c.prg: samples/hello.c | build
	$(CL65) $(CFLAGS) -m build/hello-c.map -Ln build/hello-c.lbl -o $@ $< $(FNLIBA)

build/demo.prg: samples/demo.c samples/demo.s | build
	$(CL65) $(CFLAGS) -m build/demo.map -Ln build/demo.lbl -o $@ samples/demo.c samples/demo.s $(FNLIBA)

build/hello-asm.prg: samples/hello.s | build
	$(CL65) -t c64 -C c64-asm.cfg -u __EXEHDR__ -Ln build/hello-asm.lbl -o $@ $<

build/hello-bas.prg: samples/hello.bas | build
	$(VICE)/petcat -w2 -o $@ -- $<

build/samples.d64: build/hello-c.prg build/hello-asm.prg build/hello-bas.prg build/demo.prg
	rm -f $@
	$(VICE)/c1541 -silent -format "samples,01" d64 $@ \
	  -write build/hello-c.prg hello-c -write build/hello-asm.prg hello-asm -write build/hello-bas.prg hello-bas \
	  -write build/demo.prg demo

build:
	mkdir -p build/logs

# Ports - chosen so the Atari and the C64 kit can run side by side on one machine:
#   Atari kit: web UI 127.0.0.1:8000, NetSIO UDP 9997 | C64 kit: web UI 127.0.0.1:8001, NetIEC TCP 1541
WEB_PORT  ?= 8001
NETIEC_PORT ?= 1541

# FujiNet-PC: NetIEC (TCP) on NETIEC_PORT, web UI http://127.0.0.1:$(WEB_PORT) (local only), SD card = opt/fujinet-pc/SD
# The [BOIP] port in fnconfig.ini is set from NETIEC_PORT on every start.
fujinet: | build
	@tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET)
	@$(SED_I) '/^\[BOIP\]/,/^\[/ s/^port=[0-9]*/port=$(NETIEC_PORT)/' $(FUJINET)/fnconfig.ini
	@pgrep -f "$(FUJINET)/[f]ujinet" >/dev/null || \
	  ( nohup $(DEV)/tools/run-fujinet -u http://127.0.0.1:$(WEB_PORT) >> $(DEV)/build/logs/fujinet.log 2>&1 & sleep 2 )

# -config/-logfile: VICE's settings and log live in build/, never in ~/.config or ~/.local
# keymap: German Mac keyboard, C64 "<-" on the § key (FujiNet CONFIG needs it to boot)
# autostartprgdiskimage: autostart puts the PRG on a disk image - in build/, not ~/.cache/vice
VICE_ARGS := -config $(DEV)/build/vicerc -logfile $(DEV)/build/logs/vice-run.log \
             -keymap 0 -symkeymap $(DEV)/keymaps/c64-mac-de.vkm \
             -autostartprgdiskimage $(DEV)/build/autostart-C64SC.d64

run: $(PRG) fujinet
	@tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET) vice
	$(LIBPATH)=$(BRIDGE) NETIEC_PORT=$(NETIEC_PORT) $(VICE)/x64sc $(VICE_ARGS) $(VICE_UNITS) -autostart $(PRG)

# VICE with FujiNet as drive 8 and no program: for FujiNet's CONFIG (LOAD"CONFIG.PRG",8)
config: fujinet
	@tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET) vice
	$(LIBPATH)=$(BRIDGE) NETIEC_PORT=$(NETIEC_PORT) $(VICE)/x64sc $(VICE_ARGS) \
	  $(foreach u,8 16 29 30,$(if $(filter 8,$(u)),-drive8type 0 +drive8truedrive -devicebackend8 2 -trapdevice8,-realdevice$(u)))

# headless: VICE with SDL's dummy video and sound, driven through its binary monitor on MON_PORT
# (127.0.0.1) by tools/c64shot.py: keys/joystick at the script's frames, then screen + text screen.
FRAMES    ?= 600
# SHOT_MS=ms: how long make shot runs, in milliseconds - the unit all kits share; here
# 50 frames per second, counted from the start (wall clock) (FRAMES= still works and wins)
SHOT_MS ?=
ifneq ($(SHOT_MS),)
ifneq ($(shell printf '%s' '$(SHOT_MS)' | grep -x '[0-9][0-9]*'),$(SHOT_MS))
$(error SHOT_MS=$(SHOT_MS): a number of milliseconds, e.g. SHOT_MS=5000)
endif
ifeq ($(origin FRAMES),file)
FRAMES := $(shell echo $$(( ($(SHOT_MS) * 50 + 500) / 1000 )))
endif
endif
KEYS      ?=
MON_PORT  ?= 6520
# It cleans up after itself: a FujiNet-PC it started is stopped at the end (one that was running
# before keeps running), also when the run fails.
shot: $(PRG) | build
	rm -f build/shot.png build/shot.txt build/shot.wav
	@was=$$(pgrep -f "$(FUJINET)/[f]ujinet" >/dev/null && echo 1); \
	$(MAKE) -s fujinet WEB_PORT=$(WEB_PORT) NETIEC_PORT=$(NETIEC_PORT) || exit 1; \
	tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET) vice || { [ -n "$$was" ] || $(MAKE) -s stop; exit 1; }; \
	echo "c64shot.py $(MON_PORT) $(FRAMES) ... -autostart $(PRG)"; \
	BRIDGE_LIBPATH=$(LIBPATH) BRIDGE_DIR=$(BRIDGE) NETIEC_PORT=$(NETIEC_PORT) python3 -I tools/c64shot.py $(MON_PORT) $(FRAMES) '$(KEYS)' \
	  $(DEV)/build/shot -- $(VICE)/x64sc $(subst vice-run.log,vice-shot.log,$(VICE_ARGS)) $(VICE_UNITS) -autostart $(PRG); rc=$$?; \
	[ -n "$$was" ] || $(MAKE) -s stop; exit $$rc
# (macOS drops DYLD_* on the way through /usr/bin/python3 (SIP): c64shot.py sets it for VICE itself)

# for an AI agent: tools/c64_ctl.py runs VICE with its binary and text monitors on MCP_PORT/MCP_PORT+1
# (127.0.0.1) and offers them to tools/c64_mcp.py on build/mcp/ctl.sock (owner-only)
MCP_PORT   ?= 6530
MCP_HIDDEN ?=
mcp: $(PRG) fujinet
	@tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET) vice
	BRIDGE_LIBPATH=$(LIBPATH) BRIDGE_DIR=$(BRIDGE) NETIEC_PORT=$(NETIEC_PORT) MCP_PRG=$(abspath $(PRG)) \
	python3 -I tools/c64_ctl.py --port $(MCP_PORT) $(if $(MCP_HIDDEN),--hidden) -- \
	  $(VICE)/x64sc $(subst vice-run.log,vice-mcp.log,$(VICE_ARGS)) $(VICE_UNITS) -autostart $(PRG)

# only this kit's instance (matched by its path), never other projects' FujiNet-PC
# ([f]ujinet: the regex still matches the process, but not the recipe shell, whose command line holds the pattern)
# make ports: what make shot checks before VICE starts (tools/check-ports, with this kit's own
# FujiNet-PC allowed and a VICE already connected to it refused), and the binary monitor port
ports:
	@rc=0; tools/check-ports $(WEB_PORT) $(NETIEC_PORT) $(FUJINET) vice || rc=1; \
	python3 -I tools/portcheck.py 'tcp:$(MON_PORT):VICE binary monitor of make shot' || rc=1; exit $$rc

stop:
	@pkill -f "^$(VICE)/[x]64sc " && echo "stopped this kit's VICE" || true
	@pkill -f "$(DEV)/tools/[r]un-fujinet" || true
	@pkill -f "$(FUJINET)/[f]ujinet" || true
	@n=0; while pgrep -f "$(FUJINET)/[f]ujinet" >/dev/null && [ $$n -lt 50 ]; do sleep 0.1; n=$$((n+1)); done

# make check: is the kit ready? Every tool, ROM and system program the targets need: ok, MISSING
# (with the command that fixes it) or optional; it fails (make exits non-zero) when something required is missing
# make versions: what this kit has built on this computer, one "name: version" line per part
# (git checkouts in src/, versions in download names, tools from apt/brew) - for bug reports
versions:
	@tools/versions.sh 'fujinet-lib=head -5 opt/fujinet-lib/Changelog.md'

check:
	@ok=1; \
	need() { if [ -n "$$1" ] && [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'MISSING   %s - %s\n' "$$2" "$$3"; ok=0; fi; }; \
	cmd()  { if command -v "$$1" >/dev/null 2>&1; then printf 'ok        %s\n' "$$1"; else printf 'MISSING   %s - %s\n' "$$1" "$$2"; ok=0; fi; }; \
	may()  { if [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'optional  %s - %s\n' "$$2" "$$3"; fi; }; \
	need '$(CL65)' 'cc65' 'tools/setup-linux.sh cc65 (macOS: tools/setup-macos.sh cc65)'; \
	need '$(firstword $(FNLIBA))' 'fujinet-lib' 'tools/setup-linux.sh fujinet-lib (macOS: tools/setup-macos.sh fujinet-lib)'; \
	need '$(VICE)/x64sc' 'VICE x64sc' 'tools/setup-linux.sh vice (macOS: tools/setup-macos.sh vice)'; \
	need '$(VICE)/c1541' 'VICE c1541' 'tools/setup-linux.sh vice (macOS: tools/setup-macos.sh vice)'; \
	need '$(VICE)/petcat' 'VICE petcat' 'tools/setup-linux.sh vice (macOS: tools/setup-macos.sh vice)'; \
	need '$(BRIDGE)/netiecctl' 'VICE NetIEC bridge' 'tools/setup-linux.sh vice (macOS: tools/setup-macos.sh vice)'; \
	need '$(FUJINET)/fujinet' 'FujiNet-PC' 'tools/setup-linux.sh fujinet-pc (macOS: tools/setup-macos.sh fujinet-pc)'; \
	cmd 'python3' 'sudo apt install python3 (macOS: brew install python3)'; \
	if [ $$ok = 1 ]; then echo "the kit is ready"; else echo "the kit is NOT ready: see MISSING above"; exit 1; fi

clean:
	rm -f build/*.prg build/*.d64 build/*.map build/*.lbl build/*.o build/shot.*

# make new: core/ only where a file is missing (a second kit keeps the project's own program);
# DIR and NAME only from the command line (WSL sets NAME in the environment: the computer's
# name; the QL kit has a DIR of its own)
NEW_MACHINE := c64
NEW_NAME     = $(shell printf %s '$(if $(filter command line,$(origin NAME)),$(NAME),$(notdir $(abspath $(DIR))))' | tr A-Z a-z | tr -cd a-z0-9)
new:
	@[ '$(origin DIR)' = 'command line' ] || { echo 'usage: make new DIR=../my-game [NAME=mygame]'; exit 2; }
	@[ ! -e '$(DIR)/platforms/$(NEW_MACHINE)' ] || { echo '$(DIR)/platforms/$(NEW_MACHINE) exists already'; exit 1; }
	@n='$(NEW_NAME)'; n=$${n:-hello}; t='$(DIR)/platforms/$(NEW_MACHINE)'; \
	mkdir -p '$(DIR)/core' "$$t" || exit 1; \
	sh template/update-core.sh '$(DIR)/core' || exit 1; \
	for f in template/core/*; do \
	    if cmp -s "$$f" '$(DIR)/core/'$${f##*/}; then :; \
	    elif [ -e '$(DIR)/core/'$${f##*/} ]; then echo "$(DIR)/core/$${f##*/} is there already: kept"; \
	    else cp "$$f" '$(DIR)/core/' || exit 1; fi; done; \
	for f in template/platforms/$(NEW_MACHINE)/* template/platforms/$(NEW_MACHINE)/.gitignore; do \
	    sed "s/@NAME@/$$n/g" "$$f" > "$$t/$${f##*/}" || exit 1; done; \
	echo "$$t: $$n for the $(NEW_MACHINE) - next: cd $$t && make run"; \
	case '$(abspath $(DIR))' in '$(abspath ..)'/*) ;; *) \
	    echo "(the project is not next to this kit: build there with make DEV=$(CURDIR))";; esac

# make disk: the program on a .d64 of its own, for a real drive, an SD2IEC or a FujiNet/Meatloaf.
# The name on the disk: the file name without extension, at most 16 characters (c1541 turns it into
# PETSCII: LOAD"HELLO-C",8 for build/hello-c.prg).
IMAGE     ?= $(basename $(PRG)).d64
DISKNAME  := $(shell n='$(basename $(notdir $(PRG)))'; printf '%.16s' "$$n" | tr A-Z a-z)
disk:
	@[ -f '$(PRG)' ] || { echo "make disk: $(PRG) does not exist (PROGRAM=file)"; exit 2; }
	@mkdir -p '$(dir $(IMAGE))'
	@if [ '$(suffix $(PRG))' = .d64 ]; then [ '$(abspath $(PRG))' = '$(abspath $(IMAGE))' ] || cp '$(PRG)' '$(IMAGE)'; else \
	  rm -f '$(IMAGE)' && $(VICE)/c1541 -silent -format '$(DISKNAME),01' d64 '$(IMAGE)' -write '$(PRG)' '$(DISKNAME)' >/dev/null; fi
	@echo "disk image: $(IMAGE)"
