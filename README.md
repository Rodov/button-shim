https://shop.pimoroni.com/products/button-shim

Five tactile push buttons and one super-bright RGB LED indicator, ideal for adding extra input and visual notifications to your Raspberry Pi alongside most other HATs and pHATs!

## This fork

Pimoroni no longer makes the Button SHIM. This version of the library is for remade boards
(such as [this design](https://github.com/kainsamara/button-shim)) with a PCA9554/TCA9554 chip,
which use the I2C address `0x27`. The original library only works with `0x3f`.

With an original Pimoroni board (or a PCA9554A/TCA9554A chip), add this line to your program right after `import buttonshim`:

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

## Documentation & Support

* Guides and tutorials - https://learn.pimoroni.com/button-shim
* Function reference - http://docs.pimoroni.com/buttonshim/
* GPIO Pinout - https://pinout.xyz/pinout/button_shim
* Get help - http://forums.pimoroni.com/c/support

## Unofficial / Third-party libraries

* Go library by Tom Mitchell - https://github.com/tomnz/button-shim-go
