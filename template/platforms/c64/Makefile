# @NAME@ - Commodore 64 (cc65), made with `make new` of development-kit-c64-and-fujinet.
#
#   make           @NAME@.prg: ../../core/*.c together with platform.c
#   make run       the kit's VICE with the program
#   make shot      a run without a window in the kit: build/shot.png + build/shot.txt
#                  (SHOT_MS=8000, KEYS='wait 6000ms; type AB; key RETURN')
#   make disk      @NAME@.d64 for a real C64 (the kit's make disk)
#   make program   prints the program's path (for tools)
#   make clean
#
# The kit is looked for in ../../devkits/ and next to the project folder; or make DEV=/path/to/kit.

KIT     := development-kit-c64-and-fujinet
NAME    := @NAME@
TOP     := $(abspath ../..)
DEV     ?= $(firstword $(wildcard $(TOP)/devkits/$(KIT) $(abspath $(TOP)/../$(KIT))))
ifeq ($(DEV),)
$(error the C64 kit $(KIT) is neither in $(TOP)/devkits/ nor next to $(TOP): make DEV=/path/to/kit)
endif
CL65    := $(DEV)/opt/cc65/bin/cl65
export CC65_HOME := $(DEV)/opt/cc65/share/cc65
SHOT_MS ?= 8000
KEYS    ?=

# the network, when a C file in core/ includes rp_net.h
include ../../core/rp_net.mk
ifneq ($(NETWORK),)
NETINC  := -DRP_NET -I $(DEV)/opt/fujinet-lib
NETLIB  := $(wildcard $(DEV)/opt/fujinet-lib/fujinet-c64-*.lib)
endif
CORE    := $(wildcard ../../core/*.c)
HDRS    := $(wildcard ../../core/*.h) platform.h build/network
PROG    := $(NAME).prg

.PHONY: all run shot disk program clean
all: $(PROG)

$(PROG): $(CORE) platform.c $(HDRS)
	mkdir -p build
	$(CL65) -t c64 -O -Wl -D,__HIMEM__=0xCC00 -I . -I ../../core $(NETINC) -g -m build/$(NAME).map -Ln build/$(NAME).lbl -Wl --dbgfile,build/$(NAME).dbg -o $@ $(CORE) platform.c $(NETLIB)
	# which C line is where, for the Retro Workbench's inspector; the program is the same without it
	@python3 -I $(DEV)/tools/clines.py cc65 build/$(NAME).lines build/$(NAME).dbg || true

run: $(PROG)
	$(MAKE) -C $(DEV) run PROGRAM=$(CURDIR)/$(PROG)

shot: $(PROG)
	$(MAKE) -C $(DEV) shot PROGRAM=$(CURDIR)/$(PROG) SHOT_MS=$(SHOT_MS) KEYS='$(KEYS)'
	mkdir -p build && cp $(DEV)/build/shot.png $(DEV)/build/shot.txt build/

disk: $(PROG)
	$(MAKE) -C $(DEV) disk PROGRAM=$(CURDIR)/$(PROG) IMAGE=$(CURDIR)/$(NAME).d64

program:
	@echo $(CURDIR)/$(PROG)

clean:
	rm -rf build $(PROG) $(NAME).d64 *.o ../../core/*.o
