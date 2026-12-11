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
appended DTB. Our DT bootargs (`console=tty0 ...`) are extended with
openiBoot's default `console=tty root=/dev/ram0 init=/init rw`.

## Userland

- Buildroot 2024.02 external tree (`external/`), musl, BusyBox.
- `/etc/inittab` starts `codima-ui` on tty1.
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
