# Installing CodimaOS from an Android phone

CodimaOS boots over USB. The phone acts as the host: it pwns the Apple TV
with SHAtter, uploads openiBoot, then pushes the kernel and boots it.

## 1. Prepare the phone

Install **Termux** and **Termux:API** (F-Droid builds are recommended), then:

```sh
pkg update
pkg install python libusb termux-api clang
pip install pyusb
```

The Termux `libusb` package includes the `TERMUX_USB_FD` integration
(merged upstream in late 2024). Update Termux packages if
`termux-usb -l` works but the installer cannot open the device.

## 2. Get a bundle

Download `CodimaOS-atv2-0.1.0.tar.gz` from the GitHub Actions run (or a
release) to the phone, for example:

```sh
cd ~
curl -L -o codima.tar.gz <artifact-url>
```

Artifacts on GitHub require a token; the `gh` CLI can fetch them:

```sh
pkg install gh
gh run download --repo certier/CodimaOS --name CodimaOS-atv2
```

## 3. Put the Apple TV in DFU mode

1. Unplug the Apple TV power cable.
2. Hold **Menu + Play/Pause** on the Apple Remote.
3. Reconnect power while holding both buttons.
4. Keep holding for ~7 seconds; the front LED flashes rapidly.
5. Release. `termux-usb -l` should now list a device.

Check the serial if you like:

```sh
termux-usb -l
```

## 4. Run the installer

The repo ships `installer/termux-install.sh`, which runs the three USB
stages and asks Android for permission at each step:

```sh
cd ~/CodimaOS/installer
bash termux-install.sh ~/codima.tar.gz
```

If the TV stays black after a normal install, retry with the experimental
RGBOUT bootloader (see `docs/ARCHITECTURE.md`, "Display bring-up"):

```sh
termux-usb -r -E -e "python -m codima_install.cli install --bundle ~/codima.tar.gz --display-bootloader" 1452 4647
```

The normal install remains the default; the experimental loader is sent only
for that run.

Grant the USB permission dialog each time it appears (three times: pwn,
push, boot).

### Manual stages

If the script cannot find the device, run the stages by hand. Termux
accepts decimal vendor/product IDs:

```sh
cd ~/CodimaOS/installer

# DFU: 0x05ac:0x1227 = 1452 4647
termux-usb -r -E -e "python -m codima_install.cli pwn" 1452 4647
termux-usb -r -E -e "python -m codima_install.cli push --bundle ~/codima.tar.gz" 1452 4647

# openiBoot console: 0x0525:0x1280 = 1317 4736
termux-usb -r -E -e "python -m codima_install.cli boot --bundle ~/codima.tar.gz" 1317 4736
```

You can also pass a device path from `termux-usb -l` instead of the IDs.
Grant the Android permission dialog whenever it appears.

## 5. What you should see

- `pwn`: serial contains `PWND:[SHAtter]`.
- `push`: openiBoot uploads, then the console interface appears as
  `0525:1280`.
- `boot`: the installer pushes ~4-8 MiB, prints `booting CodimaOS`, and the
  TV should switch to a dark 720p screen with the CodimaOS menu.

The Apple TV stays tethered: keep USB connected. After a power cycle,
repeat `pwn`, `push`, and `boot`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No Apple TV in DFU mode` | Check cable is data-capable; redo DFU; try another OTG adapter |
| Permission denied | Use `termux-usb -r -E -e ...`; grant the dialog; update Termux packages |
| `SHAtter did not take` | Re-enter DFU, try a different USB port/cable, retry |
| openiBoot never appears | Re-run `push`; check the device is an `AppleTV2,1` (serial `CPID:8930`) |
| TV stays black | Retry with `--display-bootloader`; if it still fails, the kernel/DTB or framebuffer address needs adjusting |
| Remote does nothing | The ATV2 internal IR path is not wired up yet; see `docs/REMOTE.md` |
| TV black but USB device appears | Rescue shell: on the host set `192.168.42.1/24` on the new USB interface, then `telnet 192.168.42.2`; log in as `root` / `codima` and run `dmesg` |

## USB rescue console

The kernel's built-in `g_ether` gadget exposes a USB Ethernet interface on
the Apple TV side (`usb0`, `192.168.42.2/24`). The initramfs starts
BusyBox `telnetd` on it, so a machine whose HDMI output is missing can still
be inspected:

```sh
sudo ip addr add 192.168.42.1/24 dev usb0
telnet 192.168.42.2
```

Log in as `root` (password `codima`) and run `dmesg`, `cat /proc/fb`, or
`fbset`. This interface exists only on the USB cable and is not reachable
from a normal network.

## Safety

CodimaOS never writes to NAND. A failed run should be recoverable by
power-cycling into DFU mode. Do not run this on any other Apple TV model.
