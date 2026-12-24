#!/bin/bash

# Installs the Button SHIM library (I2C address 0x27) on a Raspberry Pi.
#
#   curl -fsSL https://raw.githubusercontent.com/Rodov/button-shim/master/install.sh | bash
#
# When started from a clone of the repository, installs that copy.

set -euo pipefail

archive="https://github.com/Rodov/button-shim/archive/refs/heads/master.tar.gz"
address="0x27"
original_address="0x3f"
i2c_bus=1

inform() { echo "==> $1"; }
warning() { echo "WARNING: $1" >&2; }
fail() { echo "ERROR: $1" >&2; exit 1; }

# Everything is in a function, so that bash reads the whole script
# from the pipe before it starts to run it
main() {
    local user home workdir src script pip_args pip_help group_added=false

    user="${SUDO_USER:-$(id -un)}"
    home="$(getent passwd "$user" | cut -d: -f6)"

    command -v apt-get > /dev/null || fail "apt-get not found, this script is for Raspberry Pi OS"
    [ "$(id -u)" -eq 0 ] || command -v sudo > /dev/null || fail "sudo not found, run this script as root"

    as_root() {
        if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi
    }

    as_user() {
        if [ "$(id -un)" = "$user" ]; then "$@"; else sudo -H -u "$user" "$@"; fi
    }

    inform "Installing system packages"
    as_root apt-get update < /dev/null
    as_root apt-get install -y python3 python3-pip python3-smbus i2c-tools curl ca-certificates < /dev/null

    if [ ! -e "/dev/i2c-$i2c_bus" ]; then
        inform "Enabling I2C"
        if command -v raspi-config > /dev/null; then
            as_root raspi-config nonint do_i2c 0 < /dev/null || warning "raspi-config could not enable I2C"
        else
            warning "raspi-config not found, enable I2C yourself"
        fi
    fi

    if [ "$user" != "root" ] && getent group i2c > /dev/null && ! id -nG "$user" | grep -qw i2c; then
        inform "Allowing $user to use I2C"
        as_root usermod -aG i2c "$user"
        group_added=true
    fi

    # Less than 1 MB, left for the system to clean up with the rest of /tmp
    workdir="$(mktemp -d)"
    chmod 755 "$workdir"

    script="${BASH_SOURCE[0]:-}"
    if [ -n "$script" ] && [ -f "$(dirname "$script")/library/setup.py" ]; then
        src="$(cd "$(dirname "$script")" && pwd)"
        inform "Using the copy in $src"
        cp -r "$src/library" "$src/examples" "$workdir/"
    else
        inform "Downloading the library"
        curl -fsSL "$archive" -o "$workdir/source.tar.gz"
        tar -xzf "$workdir/source.tar.gz" -C "$workdir" --strip-components=1 --no-same-owner
    fi

    inform "Installing the library"
    # python3-smbus from apt is used, so pip does not have to install dependencies
    pip_args=(--no-deps --upgrade --force-reinstall)
    pip_help="$(python3 -m pip install --help)"
    # Since Bookworm pip refuses to install outside of a virtual environment without this option.
    # Files go to /usr/local, packages installed by apt are not changed.
    if [[ "$pip_help" == *--break-system-packages* ]]; then
        pip_args+=(--break-system-packages)
    fi
    if [[ "$pip_help" == *--root-user-action* ]]; then
        pip_args+=(--root-user-action=ignore)
    fi
    (cd / && as_root python3 -m pip install "${pip_args[@]}" "$workdir/library" < /dev/null)

    local expected installed
    expected="$(sed -n "s/^__version__ = '\(.*\)'/\1/p" "$workdir/library/buttonshim/__init__.py")"
    installed="$(cd / && as_user python3 -c 'import buttonshim; print(buttonshim.__version__, buttonshim.__file__)')" ||
        fail "the library was installed, but Python cannot import it"
    if [ "${installed%% *}" != "$expected" ]; then
        fail "Python uses another copy of the library: ${installed#* } (version ${installed%% *}).
Remove it with: python3 -m pip uninstall buttonshim"
    fi

    inform "Copying examples to $home/Pimoroni/buttonshim/examples"
    local target="$home/Pimoroni/buttonshim/examples" file name
    as_user mkdir -p "$target"
    for file in "$workdir"/examples/*.py; do
        name="$(basename "$file")"
        # Keep the user's changes
        if [ -e "$target/$name" ] && ! cmp -s "$file" "$target/$name"; then
            as_user mv "$target/$name" "$target/$name.bak"
        fi
        as_user cp "$file" "$target/$name"
    done

    inform "Looking for the board"
    responds() { as_root i2cget -y "$i2c_bus" "$1" 0x00 > /dev/null 2>&1 < /dev/null; }
    if [ ! -e "/dev/i2c-$i2c_bus" ]; then
        warning "I2C is not available yet. Reboot and run: sudo i2cget -y $i2c_bus $address 0x00"
    elif responds "$address"; then
        echo "Button SHIM responds at address $address"
    elif responds "$original_address"; then
        warning "a board responds at $original_address, this is the address of the original Button SHIM.
Add this line to your programs after \"import buttonshim\": buttonshim.setup(address=$original_address)"
    else
        warning "no board found at address $address. Turn the Raspberry Pi off and check the soldering."
    fi

    echo
    inform "Done, buttonshim $expected is installed"
    if $group_added; then
        echo "Log out and back in (or reboot) first, so that $user gets access to I2C."
    fi
    echo "Try it: python3 $target/rainbow.py"
}

main "$@"
