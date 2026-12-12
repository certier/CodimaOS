# CodimaOS status

CodimaOS is bring-up software. This page is deliberately blunt about what
is known to work and what is not.

## Verified by CI

- The Buildroot external tree parses and configures
  (`codima_atv2_defconfig`).
- The Apple A4 kernel (`archeYR/linux`, `apple-n90`) builds for ARMv7 with
  the Codima k66 device tree patch.
- The k66 DTB compiles.
- A musl/BusyBox initramfs with `codima-ui` builds and is embedded into the
  zImage.
- A checksummed `CodimaOS-atv2-*.tar.gz` bundle with a prebuilt openiBoot
  payload is produced.
- The installer imports, compiles, and its CLI works (`--help`,
  `--version`, `doctor`).

## Not yet verified on hardware

- Booting the kernel through openiBoot on a real AppleTV2,1.
- HDMI output: the simple-framebuffer address `0xf700000`, stride
  `1280*4`, and 720p mode. These come from the n90/k48 DTs in the same
  kernel tree and may be wrong for TV output.
- The experimental RGBOUT openiBoot (`--display-bootloader`). It builds,
  but has not run on an Apple TV.
- The white and aluminium Apple Remotes: the UI consumes evdev events,
  but no ATV2 IR driver exists yet (see `docs/REMOTE.md`).
- USB gadget networking and the rescue telnet shell on `usb0`.
- USB host mode, audio, video decode, persistent storage.

## Known risks

- **Tethered only.** Every power loss requires the USB pwn/upload/boot
  sequence again.
- **SHAtter compatibility.** The exploit is tied to S5L8930 SecureROM
  `iBoot-574.4`. A different DFU serial means the installer refuses to run.
- **No NAND support.** Nothing in the installer writes to the device. This
  is intentional.
- **Memory pressure.** 256 MiB is shared by the kernel, initramfs and
  framebuffer. The current image fits, but future features must stay small.

## Next milestones

1. Confirm the framebuffer address/mode on hardware; try the
   `--display-bootloader` fallback if the iBoot framebuffer is not preserved.
2. Add an ATV2 MCU/UART IR input driver so both remotes work natively.
3. Add a serial/early-console path (UART) for debugging without HDMI.
4. Add USB host support for keyboards/storage if the A4 OTG controller
   allows it.
5. Only after that: storage, networking, media.
