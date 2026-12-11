# Remote support

CodimaOS is designed around the two Apple Remotes that shipped with the
Apple TV 2:

- white plastic Apple Remote (A1294), 6 buttons
- aluminium Apple Remote, 7 buttons

Both emit the same Apple IR protocol and both are handled by the same
key map.

## Key map in codima-ui

| Button | evdev key | Action |
|---|---|---|
| Up | `KEY_UP`, `KEY_VOLUMEUP` | move selection up |
| Down | `KEY_DOWN`, `KEY_VOLUMEDOWN` | move selection down |
| Play/Pause / centre | `KEY_PLAYPAUSE`, `KEY_SELECT`, `KEY_OK`, `KEY_ENTER` | select |
| Menu | `KEY_MENU` | back |
| Left | `KEY_LEFT` | back |
| Right | `KEY_RIGHT` | select |
| Power | `KEY_POWER` | restart confirmation |

`codima-ui` opens every `/dev/input/event*` node and does not care which
driver produced the events. That makes it possible to test with a USB
keyboard or by injecting events with `evtest`/`uinput` while the ATV2 IR
path is being brought up.

## Drivers in the kernel

The kernel fragment enables:

```
CONFIG_INPUT_EVDEV=y
CONFIG_HID=y
CONFIG_HID_GENERIC=y
CONFIG_HID_APPLEIR=y
```

`hid-appleir` is the standard Linux driver for Apple's **USB** IR
receivers (Macs, some docks). The Apple TV 2's receiver is not on the
exposed USB port, and the s5l8930 USB controller in this kernel tree is
configured as a peripheral (`dr_mode = "peripheral"`), so this driver alone
will not see the internal receiver.

## Apple TV 2 internal IR path (research notes)

openiBoot's `plat-a4/mcu.c` talks to the ATV2's onboard MCU over UART4:

- 250000 baud, 8N1
- framing: `0x53 0x74 <type> 0x01 <len hi> <len lo> <payload> <crc16>`
- the receive filter passes packet type `0x9F` through; other types
  (`<= 5`) are dropped
- `mcu_init()` sends a break, queries type `0x02`, and expects `0x80`

Type `0x9F` is the best candidate for remote/IR events, but its payload
encoding is undocumented in openiBoot. A Linux driver would need to:

1. add/confirm an s5l8930 UART4 node in the k66 DTS;
2. request the UART, set 250000 baud, and parse the MCU framing;
3. translate `0x9F` payloads into `input_event`s and expose the same key
   codes as above.

Until that driver exists, CodimaOS 0.1 boots without working on-device IR.
The installer and UI do not pretend otherwise; the status is tracked in
`docs/STATUS.md`.

## Testing

On a booted CodimaOS system (serial console):

```sh
cat /proc/bus/input/devices
```

A working remote driver should show a device with `Handlers=kbd event*`.
Then run the UI and press buttons; `codima-ui` reacts to any evdev source.
