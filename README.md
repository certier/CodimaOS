# CodimaOS

CodimaOS is a small, self-contained Linux-based operating system for the
**Apple TV (2nd generation, 2010)** — model `AppleTV2,1`, board `k66ap`,
Apple A4 (`S5L8930`), 256 MB RAM, 720p HDMI output.

It boots through [openiBoot](https://github.com/iDroid-Project/openiBoot),
the open-source bootloader for A4 devices, and runs a Buildroot userland with
a framebuffer UI that is designed for the Apple TV remote (white and
aluminium Apple Remote).

> **Status: bring-up.** The GitHub Actions pipeline builds a real ARMv7
> Linux kernel (Apple A4 tree, `apple-n90` base plus our `k66` device tree),
> an initramfs rootfs and a phone-side installer. On-hardware validation on
> an ATV2 is the remaining step; see [docs/STATUS.md](docs/STATUS.md).

## What is in the box

| Component | Source |
|---|---|
| Boot chain | openiBoot `aTV2G` + `SHAtter` (A4 bootrom) |
| Kernel | `archeYR/linux` branch `apple-n90` + Codima `k66ap` DTS |
| Userland | Buildroot (musl, BusyBox) + `codima-ui` |
| Installer | Python + PyUSB, runs on Android/Termux over OTG |
| CI | GitHub Actions builds everything from source on every push |

## Quick start (phone via USB OTG)

You need an Apple TV 2, its power cable, a micro-USB **data** cable, a USB
OTG adapter, and an Android phone with Termux.

```sh
# on the phone (Termux)
pkg install python libusb clang
pip install pyusb

git clone https://github.com/certier/CodimaOS
cd CodimaOS/installer
python -m codima_install.cli doctor
```

Then follow [docs/INSTALL_PHONE.md](docs/INSTALL_PHONE.md). In short:

1. Download the latest `CodimaOS-atv2-*.tar.gz` from the Actions artifacts.
2. Put the Apple TV in DFU mode (hold **Menu + Play/Pause** on the remote
   for 7 seconds while the power cable is connected).
3. Run `python -m codima_install.cli install --bundle CodimaOS-atv2-*.tar.gz`.
4. The installer pwns DFU with SHAtter, uploads openiBoot, pushes the
   kernel (appended k66 DTB + embedded initramfs) with OiBC and boots
   CodimaOS.

The boot is **tethered** today: the USB cable must be attached and the
installer re-run after every power cycle, because the A4 has no permanent
bootrom jailbreak. Installing to the internal NAND is intentionally not
supported yet (openiBoot's A4 NAND path is dangerous).

## Remote

The UI listens on every `/dev/input/event*` device:

| Remote button | Action |
|---|---|
| Up / Down | move selection |
| Play/Pause or centre | select |
| Menu | back |
| Left / Right | back / select |
| Volume + / − | move selection |

Both the white Apple Remote (A1294) and the aluminium Apple Remote are
covered, as well as USB keyboards. See [docs/REMOTE.md](docs/REMOTE.md).

## Build locally

```sh
make            # clones Buildroot 2024.02, builds kernel + rootfs
make bundle     # dist/CodimaOS-atv2-*.tar.gz
```

Requires a Linux host with the usual Buildroot dependencies (`build-essential`,
`bc`, `bison`, `flex`, `rsync`, `cpio`, `unzip`, `libssl-dev`). The first
build downloads a kernel and a toolchain and takes a while.

## Repository layout

```
external/       Buildroot external tree (defconfig, board, packages)
installer/      phone/PC installer (PyUSB: DFU, SHAtter, OiBC)
bootloader/     openiBoot payload for aTV2G + notices
docs/           architecture, install and status notes
scripts/        bundle and fetch helpers
```

## Credits

CodimaOS stands on the work of the iDroid project (openiBoot), axi0mX
(ipwndfu/SHAtter), the Linux Apple A4 port authors, Buildroot, BusyBox and
the Linux kernel community. See [NOTICE](NOTICE).

## License

GPL-3.0-or-later for CodimaOS code and installer. The Linux kernel is
GPL-2.0-only; openiBoot is GPL-3.0-or-later. See [LICENSE](LICENSE).
