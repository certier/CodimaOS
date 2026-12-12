# CodimaOS architecture

CodimaOS is a tethered Linux system for the Apple TV 2 (`AppleTV2,1`,
board `k66ap`). This document describes what the built image contains and
why the pieces are arranged the way they are.

## Boot chain

```
 stock bootrom (SecureROM, iBoot-574.4)
        |  DFU mode, USB 05ac:1227
        v
 SHAtter  (S5L8930 segment overflow, pwned DFU)
        |
        v
 openiBoot aTV2G (uploaded over DFU, runs from RAM)
        |  USB console 0525:1280 (OiBC protocol)
        v
 zImage + appended k66 DTB + embedded initramfs
        |  openiBoot "kernel" + "boot"
        v
 CodimaOS userland: /sbin/init -> codima-ui on /dev/fb0
```

The A4 bootrom cannot run fully untethered code without a permanent exploit,
so every power cycle needs the USB chain again. openiBoot itself is not
installed to NAND by CodimaOS.

## What is in a bundle

| File | Purpose |
|---|---|
| `codima-zimage-dtb` | kernel with DTB appended (what the installer sends) |
| `zImage` | ARM zImage built from `archeYR/linux` `apple-n90` |
| `s5l8930-apple-k66.dtb` | Apple TV 2 device tree |
| `rootfs.cpio.gz` | Buildroot initramfs (also embedded in the kernel) |
| `openiboot_appletv2g_0.3.bin` | prebuilt openiBoot payload |
| `openiboot_appletv2g_0.3_display.bin` | experimental openiBoot with ATV2 RGBOUT init |
| `manifest.json` | hashes, version, board metadata |

The kernel is configured with `CONFIG_ARM_APPENDED_DTB=y`, so the DTB is
found by the decompressor directly after the zImage. `BR2_TARGET_ROOTFS_INITRAMFS`
embeds the Buildroot cpio, which avoids depending on openiBoot's ATAG
ramdisk address.

## Memory map (as seen by Linux)

| Range | Use |
|---|---|
| `0x00000000` - `0x10000000` | 256 MiB DRAM |
| `0x0f700000` - `0x0fb84000` | simple-framebuffer, 1280x720x32 |
| `0x0ffe0000` - `0x10000000` | pstore/ramoops |
| `0x48000000` | openiBoot's initrd slot (high alias, unused by default) |

The framebuffer address follows the n90/k48 device trees in the same kernel
tree and is **not yet confirmed on ATV2 hardware**. If HDMI stays black but
the kernel runs, this is the first value to check.

## Kernel

- Source: `https://github.com/archeYR/linux`, branch `apple-n90`
  (Apple A4 / S5L8930 support).
- Config: `arch/arm/configs/s5l8930_defconfig` plus
  `external/board/codima/atv2/linux.fragment`.
- Patch: `0001-arm-dts-samsung-add-Apple-TV-2-k66-DT.patch` adds
  `s5l8930-apple-k66.dts` and its Makefile entry.
- The DTB declares `apple,k66` compatible with `samsung,s5l8930`; the
  mach-s5l8930 match table is prefix/SoC based, so no new machine ID is
  required.

`CONFIG_ARM_ATAG_DTB_COMPAT` is already enabled by the defconfig. openiBoot
passes ATAGs (memory, cmdline, initrd), which the zImage folds into the
appended DTB. The installer sends openiBoot an explicit quoted command line
(`console=tty0 ... consoleblank=0`) so it does not fall back to its generic
`console=tty root=/dev/ram0 init=/init rw` string.

## Display bring-up

The upstream openiBoot aTV2G port deliberately returns early from
`displaypipe_init()` for the ATV2 720p panel, so it never programs the
RGBOUT/display pipe. The stock installer therefore relies on the framebuffer
that iBoot left running before DFU, which is why the DTB uses
`0xf700000`.

If that framebuffer is not preserved on a particular unit, the bundle also
contains `openiboot_appletv2g_0.3_display.bin`. It is built by
`scripts/build-openiboot-display.sh` from the same upstream source with:

- the ATV2 early return removed, enabling the existing RGBOUT path;
- the openiBoot framebuffer pinned to `CLCD_FRAMEBUFFER` (physical
  `0xf700000`) instead of the heap;
- a bounded RGBOUT reset wait so a missing clock cannot hang the boot.

This bootloader is experimental and is only sent over USB when
`install --display-bootloader` is used. It is never flashed to NAND.

## Userland

- Buildroot 2024.02 external tree (`external/`), musl, BusyBox.
- `/etc/inittab` starts `codima-ui` as the foreground UI.
- `/etc/init.d/S40usbnet` brings up the built-in `g_ether` gadget as
  `usb0` (192.168.42.2/24) and starts BusyBox `telnetd` for a rescue
  shell over the USB cable.
- `codima-ui` is a dependency-free C framebuffer shell. It draws into an
  in-RAM canvas and blits to `/dev/fb0`, and reads `struct input_event`
  from every `/dev/input/event*` device.
- The embedded 8x8 font is public domain.

## Installer

`installer/codima_install` is Python 3 + PyUSB:

- `dfu.py` - DFU control transfers, image upload (`0x21/1`, `0x21/8`).
- `shatter.py` - byte-identical SHAtter payload, re-enumeration sequence.
- `oibc.py` - openiBoot console: `sendfile <addr> <len>`, 512-byte writes,
  `kernel`, `initrd`, `boot`.
- `cli.py` - stages: `pwn`, `push`, `boot`, plus a combined `install`.

Each stage is exposed separately so an Android setup can hand a fresh USB
file descriptor to each step (see `docs/INSTALL_PHONE.md`).

## Non-goals (for 0.1)

- NAND installation or dual boot.
- Persistent storage, networking, audio, DRM playback.
- Untethered boot.
