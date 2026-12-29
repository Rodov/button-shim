https://shop.pimoroni.com/products/button-shim

Five tactile push buttons and one super-bright RGB LED indicator, ideal for adding extra input and visual notifications to your Raspberry Pi alongside most other HATs and pHATs!

## This fork

Pimoroni no longer makes the Button SHIM, but you can build the board yourself.

**Board: [kainsamara/button-shim](https://github.com/kainsamara/button-shim)** - schematic, Gerber files and parts list.

This library works with it. The I2C address depends on the chip on your board:

| Chip | Address | Library |
| --- | --- | --- |
| PCA9554, TCA9554 | `0x27` | works as is |
| PCA9554A, TCA9554A (also `PCA9554ADBR` from the parts list and the original Pimoroni board) | `0x3f` | needs the line below |

For `0x3f` add this line to your program right after `import buttonshim`:

```python
buttonshim.setup(address=0x3f)
```

`setup` also accepts the number of the I2C bus, for example `buttonshim.setup(bus=3)`.

To find out which address your board has, run `i2cdetect -y 1`.

## Installing

### Full install (recommended):

Run this in the terminal on your Raspberry Pi, as your normal user:

```bash
curl -fsSL https://raw.githubusercontent.com/Rodov/button-shim/master/install.sh | bash
```

The script enables I2C if it is off, installs the library for Python 3, copies the examples to
`~/Pimoroni/buttonshim/examples` and checks that the board responds. Run it again to update.

Then try an example. Each button lights the LED in its own colour:

```bash
python3 ~/Pimoroni/buttonshim/examples/rainbow.py
```

Do not use `get.pimoroni.com/buttonshim`, `apt install python3-buttonshim` or `pip install buttonshim`:
they install the original library with the address `0x3f`.

### Install in a virtual environment:

I2C has to be enabled already (`sudo raspi-config`, Interface Options). In the activated environment run:

```bash
pip install "https://github.com/Rodov/button-shim/archive/refs/heads/master.zip#subdirectory=library"
```

### Uninstall:

```bash
sudo python3 -m pip uninstall buttonshim
```

On Raspberry Pi OS Bookworm and newer add `--break-system-packages` to the end of the command.

### Development:

Clone this repository and run `./install.sh` in it to install your local copy.
Run the tests with `python3 test.py` in the `library` directory, no board is needed.

## Pwnagotchi 2.8.9 and 1.5

[pwnagotchi/button_shim.py](pwnagotchi/button_shim.py) is a plugin for Pwnagotchi
[2.8.9](https://github.com/jayofelony/pwnagotchi/releases/tag/v2.8.9) and [1.5](https://github.com/evilsocket/pwnagotchi):

| Button | Action | LED |
| --- | --- | --- |
| A, hold for 2 seconds | Power off | red until it is almost done |
| B, hold for 2 seconds | Reboot | yellow |
| C | Switch between the AUTO mode (with AI) and the MANU mode, restarts the service | green = AUTO, red = MANU |
| D | Phone (`bt-tether`) on / off | blue = please wait, up to a minute, green = connected, red = off |
| E | Geotags (`paw-gps` or `gps`) on / off | green = on, red = off |

A purple LED means that the action is not possible, the reason is on the screen and in the log.

Run this on the Pwnagotchi, it needs internet access:

```bash
curl -fsSL https://raw.githubusercontent.com/Rodov/button-shim/master/pwnagotchi/install.sh | sudo bash
```

If D ends with purple, the phone did not connect: turn on Bluetooth tethering on it. `bt-tether` stays on and keeps
trying once a minute, press D twice to try again at once.

The phone has to be set up in `/etc/pwnagotchi/config.toml` (`main.plugins.bt-tether.devices...`).

Button E uses the `paw-gps` plugin if it is installed: the coordinates come from the PAW server on the phone, by default
from `http://192.168.44.1:8080/gps.xhtml`, set another address in `main.plugins.paw-gps.ip`. Purple means that PAW does
not answer, `paw-gps` stays on. Without `paw-gps` the button uses the `gps` plugin and a receiver
(`main.plugins.gps.device`). To choose the plugin yourself, add `main.plugins.button_shim.gps_plugin = "gps"`.

Firmware 2.8.9 installs new versions of itself by default, and they may have no AI. To stay on 2.8.9, add
`main.plugins.auto-update.install = false`.

The log is `/etc/pwnagotchi/log/pwnagotchi.log` in 2.8.9 and `/var/log/pwnagotchi.log` in 1.5.

## Documentation & Support

* Guides and tutorials - https://learn.pimoroni.com/button-shim
* Function reference - http://docs.pimoroni.com/buttonshim/
* GPIO Pinout - https://pinout.xyz/pinout/button_shim
* Get help - http://forums.pimoroni.com/c/support

## Unofficial / Third-party libraries

* Go library by Tom Mitchell - https://github.com/tomnz/button-shim-go
