# CodimaOS installer

Pushes CodimaOS to an Apple TV 2 (`AppleTV2,1`, A4) over USB.

## Requirements

- Python 3.9+
- PyUSB and libusb (`pip install pyusb`, `pkg install libusb` in Termux)
- A USB **data** cable and, on a phone, a USB OTG adapter
- An Apple TV 2 in DFU mode

## Commands

```sh
python -m codima_install.cli doctor
python -m codima_install.cli dfu
python -m codima_install.cli install --bundle CodimaOS-atv2-0.1.0.tar.gz
python -m codima_install.cli unpack --bundle CodimaOS-atv2-0.1.0.tar.gz --dest ./bundle
```

`install` performs the whole chain:

1. verifies the bundle checksums;
2. runs SHAtter if the device is not already pwned;
3. uploads openiBoot aTV2G to the pwned DFU device;
4. waits for the openiBoot USB console (`0525:1280`);
5. pushes the kernel (with appended k66 DTB and embedded initramfs) with OiBC;
6. runs `kernel` and `boot`.

No NAND writes are performed.

## DFU mode

Connect the power cable, then hold **Menu + Play/Pause** on the Apple Remote
for about 7 seconds. The device enumerates as `05ac:1227`. The serial string
must contain `CPID:8930` and `SRTG:[iBoot-574.4]`.

## USB permissions

- **Linux:** add a udev rule for `05ac:1227` and `0525:1280`, or run as root.
- **Termux:** `pkg install termux-api libusb`; use `termux-usb -r /dev/bus/usb/...`
  to grant access, then run the installer inside Termux (not a remote shell).
- **Inside PRoot/AndCode:** `/dev/bus/usb` is often not visible. Run the
  installer from the Android side (Termux) if `doctor` cannot see the bus.

## Layout

```
codima_install/
  cli.py       argparse commands
  dfu.py       DFU control transfers and openiBoot upload
  shatter.py   SHAtter exploit (S5L8930)
  oibc.py      openiBoot USB console protocol
  data/        SHAtter shellcode (GPL-3.0, from ipwndfu)
```
