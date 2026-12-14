# FujiNet IEC for the LOLIN D32 Pro: where this image comes from

| | |
|---|---|
| Source | [FujiNetWIFI/fujinet-firmware](https://github.com/FujiNetWIFI/fujinet-firmware), commit `8cc29e8b5` (the same commit as this kit's FujiNet-PC) |
| Version | v1.6.2-dev, built 2026-12-13 |
| Board / env | `fujinet-iec-lolin-d32` (`-D PINMAP_IEC_D32PRO`, board `fujinet-v1`: ESP32, 16 MB flash) |
| Licence | GPL-3.0, like the firmware source |

| File | Offset |
|---|---|
| bootloader.bin | 0x1000 |
| partitions.bin | 0x8000 |
| firmware.bin   | 0x10000 |
| update.bin     | 0xA10000 |
| littlefs.bin   | 0xA70000 (web UI + CONFIG files) |

The offsets are also in `release.json` (from the build). `SHA256SUMS` lists the checksums, and
`tools/flash-fujinet-iec` checks them before writing.

## Rebuilding

```sh
git clone https://github.com/FujiNetWIFI/fujinet-firmware && cd fujinet-firmware
git checkout 8cc29e8b5
./build.sh -s fujinet-iec-lolin-d32   # writes platformio.local.ini
./build.sh -b -z                      # about 10 minutes the first time; needs PlatformIO
```

The pieces end up in `.pio/build/fujinet-iec-lolin-d32/`, and the zip with `release.json` in `firmware/`.
