# How to build the hardware: a FujiNet for the real C64

The kit runs FujiNet-PC next to VICE. For a real C64 you need a FujiNet on the serial (IEC) bus. The
simplest one is the board [Meatloaf](https://github.com/idolpx/meatloaf-specialty) uses: a
**LOLIN D32 Pro** wired straight to a 6-pin DIN plug, flashed with FujiNet's IEC firmware instead of
Meatloaf's. The image in [`firmware/fujinet-iec-lolin-d32/`](../firmware/fujinet-iec-lolin-d32/) is
built for exactly this board.

Programs from this kit (fujinet-lib) talk to the FujiNet devices 30 (Fuji), 16 (network) and
29 (clock). They need this firmware on the bus: **Meatloaf's own firmware is not enough.**

## Parts

| Qty | Part | Note |
|---|---|---|
| 1 | **LOLIN D32 Pro** (ESP32-WROVER, 16 MB flash, PSRAM) | must be this board: the image is for an ESP32 with 16 MB flash |
| 1 | 6-pin DIN plug (male), 240° or 180° | the C64's serial port |
| ~1 m | 6-core cable (24 AWG) | 5 wires are used |
| 1 | micro-SD card (optional) | the D32 Pro's slot (CS = GPIO 4) |
| 1 | USB cable + USB power | the IEC bus has no supply pin: the board runs from USB |

Meatloaf now recommends an ESP32-S3 board for *new Meatloaf* builds. That does **not** apply here:
this image is for the classic ESP32 on the D32 Pro. An S3 board needs a different FujiNet build.

## Wiring

Solder the cable between the DIN plug and the board. No level shifters or resistors: the wiring is
the same as a Meatloaf on a LOLIN D32 Pro, so **a board already wired as a Meatloaf is ready**.

| IEC signal | DIN pin | D32 Pro pin |
|---|---|---|
| SRQ   | 1 | GPIO 26 |
| GND   | 2 | GND |
| ATN   | 3 | GPIO 32 |
| CLK   | 4 | GPIO 33 |
| DATA  | 5 | GPIO 25 |
| RESET | 6 | GPIO 34 |

DIN pins are numbered as printed on the plug, not in physical order around the circle: compare
with a pinout of the C64 serial port. Check every wire with a multimeter before plugging it into the C64.

These pins are FujiNet's `PINMAP_IEC_D32PRO` (`include/pinmap/iec-d32pro.h`), identical to Meatloaf's
`lolin-d32-pro.h`.

## Flashing

Connect the board to the PC by USB, then:

```sh
tools/flash-fujinet-iec /dev/ttyUSB0                   # macOS: /dev/cu.usbserial-...
tools/flash-fujinet-iec /dev/ttyUSB0 --backup old.bin  # save what is on the board first
tools/flash-fujinet-iec /dev/ttyUSB0 --erase           # also clear the old firmware's settings
```

The script reads the chip first and stops unless it is an ESP32 with 16 MB flash. Then it asks before
writing anything. It needs `esptool` (`pip install esptool`, or the one PlatformIO brings).

- **Reflashing a Meatloaf?** Use `--backup` (about 4 minutes for 16 MB). Restoring it later is
  `esptool.py --port /dev/ttyUSB0 write_flash 0 old.bin`. Meatloaf's own web flasher
  [flash.meatloaf.cc](https://flash.meatloaf.cc) also puts Meatloaf back.
- **Two boards?** Unplug the one you don't want to flash. The script shows the MAC address of the
  board it found.
- An old esptool (v2.8, as in some distributions) warns that "some reserved header fields have
  non-zero values" - harmless, the board starts normally (seen 2026-12-14).

## First start on the C64

1. C64 off. Plug the DIN cable into the serial port, power the board by USB, switch the C64 on.
2. `LOAD"CONFIG.PRG",8` and `RUN`: FujiNet's CONFIG, the same program as in `make config`. It comes
   from the board's own flash, so it works without an SD card or a network.
3. The first time, set up the WLAN in CONFIG. While it connects, stray characters can show up on the
   screen; it connects anyway. Afterwards the web UI on the board's IP address shows the settings too.
4. Add a TNFS host (your own server's address, or a public one), pick a `.d64` and mount it in
   **slot 1** - that is drive 8 (slot 2 is drive 9, and so on).
5. Start the disk by hand: switch the C64 off and on. The FujiNet runs from USB and keeps the disk
   mounted, so drive 8 is now your disk: `LOAD"*",8,1` and `RUN`. (On the real C64 the **←** key in
   CONFIG did not boot the disk in our test; in the emulator, `make config`, it does.)

**Tested 2026-12-14** on a real C64 with a freshly flashed board: steps 1-5 as written
(`LOAD"*",8,1` after a power cycle), then Quest of the Four's C64 client (`quest.d64` from a TNFS
server in the LAN) logged in to its server over FujiNet and played against three bots.

![Quest of the Four on a real C64C with the flashed board](photos/c64-quest-fujinet-real.jpg)

**Device numbers:** FujiNet IEC uses 4, 8-15, 16, 29 and 30. Don't run it on the same bus as a
Meatloaf or another drive on these numbers: one FujiNet per C64.

**Serial log:** the board logs at 460800 baud on its USB port (any serial terminal, e.g. `python3 -m serial.tools.miniterm /dev/ttyUSB0 460800`).
After a fresh flash it shows `FujiNet v1.6.2-dev ... (IEC)`, `Detected Hardware Version: Lolin D32 Pro`
and the attached devices. Without an SD card it reports `SD mount failed` - harmless. With the board
on USB but not plugged into a C64, the log fills with `iecDrive::reset` lines: the RESET input
(GPIO 34) has no pull-up and floats.

## The image

`firmware/fujinet-iec-lolin-d32/` holds the five flash pieces and their checksums. `BUILD.md` there
says which fujinet-firmware commit they come from and how to rebuild them. The firmware is GPL-3.0:
its source is [FujiNetWIFI/fujinet-firmware](https://github.com/FujiNetWIFI/fujinet-firmware).
