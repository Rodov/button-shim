#!/bin/bash

# Installs the Button SHIM plugin on a Pwnagotchi with firmware 2.8.9 or 1.5.
#
#   curl -fsSL https://raw.githubusercontent.com/Rodov/button-shim/master/pwnagotchi/install.sh | sudo bash

set -euo pipefail

plugin_url="https://raw.githubusercontent.com/Rodov/button-shim/master/pwnagotchi/button_shim.py"
library_url="https://github.com/Rodov/button-shim/archive/refs/heads/master.zip#subdirectory=library"
config="/etc/pwnagotchi/config.toml"

inform() { echo "==> $1"; }
fail() { echo "ERROR: $1" >&2; exit 1; }

# Everything is in a function, so that bash reads the whole script
# from the pipe before it starts to run it
main() {
    local version plugin_dir downloaded pip_args pip_help

    [ "$(id -u)" -eq 0 ] || fail "run this script with sudo"
    version="$(cd / && python3 -c 'from pwnagotchi._version import __version__; print(__version__)' 2> /dev/null)" ||
        fail "Pwnagotchi not found"
    [[ "$version" == 2.8.9 || "$version" == 1.5* ]] ||
        fail "this plugin is for Pwnagotchi 2.8.9 and 1.5, you have $version"

    # Versions before 0.2.0 do not find the address of the board
    if (cd / && python3 -c 'import buttonshim; buttonshim.ADDRESSES' 2> /dev/null); then
        inform "The Button SHIM library is already installed"
    else
        inform "Installing the Button SHIM library"
        pip_args=(--upgrade)
        pip_help="$(cd / && python3 -m pip install --help)"
        # Firmware 2.8.9 is based on Bookworm, where pip refuses to install without this option.
        # Pwnagotchi itself is installed the same way there.
        if [[ "$pip_help" == *--break-system-packages* ]]; then
            pip_args+=(--break-system-packages)
        fi
        (cd / && python3 -m pip install "${pip_args[@]}" "$library_url" < /dev/null)
        (cd / && python3 -c 'import buttonshim; buttonshim.ADDRESSES') || fail "Python cannot import the library"
    fi

    inform "Downloading the plugin"
    downloaded="$(mktemp)"
    curl -fsSL "$plugin_url" -o "$downloaded"

    inform "Updating $config"
    if [ -e "$config" ] && [ ! -e "$config.bak-button-shim" ]; then
        cp "$config" "$config.bak-button-shim"
    fi
    plugin_dir="$(cd / && python3 - "$config" << 'PYTHON'
import os
import sys

import pwnagotchi
import toml
from pwnagotchi.utils import DottedTomlEncoder

path = sys.argv[1]
text = open(path).read() if os.path.exists(path) else ""
config = toml.loads(text)
main = config.setdefault("main", {})
added = ""

# Firmware 2.8.9 has a folder for plugins in its default settings, 1.5 has none
defaults = toml.load(os.path.join(os.path.dirname(pwnagotchi.__file__), "defaults.toml"))
plugin_dir = main.get("custom_plugins", defaults["main"].get("custom_plugins"))
if not plugin_dir:
    plugin_dir = main["custom_plugins"] = "/usr/local/share/pwnagotchi/installed-plugins/"
    added += 'main.custom_plugins = "%s"\n' % plugin_dir

plugin = main.setdefault("plugins", {}).setdefault("button_shim", {})
if not plugin.get("enabled"):
    plugin["enabled"] = True
    added += "main.plugins.button_shim.enabled = true\n"

if added:
    # Adding lines keeps the comments of the user. If these settings are already
    # in the file with other values, it has to be written anew.
    new_text = added + "\n" + text
    try:
        valid = toml.loads(new_text) == config
    except Exception:
        valid = False
    if not valid:
        new_text = toml.dumps(config, encoder=DottedTomlEncoder())
    with open(path, "w") as f:
        f.write(new_text)

print(plugin_dir)
PYTHON
)"

    mkdir -p "$plugin_dir"
    install -m 644 "$downloaded" "$plugin_dir/button_shim.py"

    inform "Looking for the board"
    local address
    if address="$(cd / && python3 -c '
import buttonshim
print("0x%02x" % buttonshim._find_board(buttonshim.smbus.SMBus(buttonshim.BUS)))' 2> /dev/null)"; then
        echo "Button SHIM responds at address $address"
    else
        echo "WARNING: the board does not respond at address 0x27 or 0x3f. Check I2C and the soldering." >&2
    fi

    inform "Restarting Pwnagotchi"
    systemctl restart pwnagotchi

    inform "Done. The settings from before the first install are in $config.bak-button-shim"
}

main "$@"
