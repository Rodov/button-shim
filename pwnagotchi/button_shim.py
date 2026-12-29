import copy
import logging
import os
import subprocess
import threading
import time

import buttonshim
import requests

import pwnagotchi
import pwnagotchi.plugins as plugins
from pwnagotchi import utils
from pwnagotchi.ui import view

CONFIG_PATH = '/etc/pwnagotchi/config.toml'
PHONE_TIMEOUT = 60
PAW_ADDRESS = '192.168.44.1:8080'

RED = (255, 0, 0)
YELLOW = (255, 200, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
PURPLE = (200, 0, 255)
OFF = (0, 0, 0)


class NotReady(Exception):
    """Something has to be connected or configured first"""


class ButtonShim(plugins.Plugin):
    __author__ = 'Rodov'
    __version__ = '1.3.0'
    __license__ = 'MIT'
    __description__ = 'Button SHIM: power off, reboot, AUTO/MANU, phone and GPS buttons'

    def __init__(self):
        self.options = dict()
        self._busy = threading.Lock()
        self._personality = None

    def on_loaded(self):
        # The AI changes these values while it runs, keep the ones of the user
        self._personality = copy.deepcopy(pwnagotchi.config['personality'])

        try:
            buttonshim.setup()
        except IOError as e:
            logging.error("[button_shim] %s", e)
            return

        buttonshim.on_hold(buttonshim.BUTTON_A, lambda button: self._run(self._power_off))
        buttonshim.on_hold(buttonshim.BUTTON_B, lambda button: self._run(self._reboot))
        buttonshim.on_press(buttonshim.BUTTON_C, lambda button, pressed: self._run(self._toggle_mode))
        buttonshim.on_press(buttonshim.BUTTON_D, lambda button, pressed: self._run(self._toggle_phone))
        buttonshim.on_press(buttonshim.BUTTON_E, lambda button, pressed: self._run(self._toggle_gps))
        logging.info("[button_shim] ready")

    def on_unload(self, ui):
        buttonshim.on_hold(None)(None)
        buttonshim.on_press(None)(None)
        buttonshim.set_pixel(*OFF)

    def _run(self, action):
        # Ignore other buttons until the current action is finished
        if not self._busy.acquire(False):
            return

        try:
            action()
        except NotReady as e:
            logging.warning("[button_shim] %s", e)
            self._show(PURPLE, str(e))
        except Exception as e:
            logging.exception("[button_shim] %s", e)
            self._show(PURPLE, "Button failed, see the log")
        finally:
            self._busy.release()

    def _show(self, colour, text):
        buttonshim.set_pixel(*colour)
        if view.ROOT:
            view.ROOT.on_custom(text)
        time.sleep(3)
        buttonshim.set_pixel(*OFF)

    def _save_config(self):
        config = copy.deepcopy(pwnagotchi.config)
        config['personality'] = self._personality
        utils.save_config(config, CONFIG_PATH)

    def _enable_plugin(self, name):
        if name not in plugins.database:
            raise NotReady("Plugin %s not found" % name)

        options = pwnagotchi.config['main']['plugins'].setdefault(name, {})
        options['enabled'] = True
        self._save_config()

        # Not plugins.toggle_plugin(), because in some 1.5 versions
        # it does not pass the options to the plugin
        plugins.load_from_file(plugins.database[name])
        plugins.loaded[name].options = options
        plugins.one(name, 'loaded')
        plugins.one(name, 'config_changed', pwnagotchi.config)
        plugins.one(name, 'ui_setup', view.ROOT)
        plugins.one(name, 'ready', view.ROOT._agent)

    def _disable_plugin(self, name):
        plugins.toggle_plugin(name, False)
        self._save_config()

    def _power_off(self):
        logging.info("[button_shim] power off")
        buttonshim.set_pixel(*RED)
        # The board stays powered after the system stops, so turn the LED off.
        # pwnagotchi.shutdown() waits 10 seconds for the display before that.
        threading.Timer(9, buttonshim.set_pixel, OFF).start()
        pwnagotchi.shutdown()

    def _reboot(self):
        logging.info("[button_shim] reboot")
        buttonshim.set_pixel(*YELLOW)
        pwnagotchi.reboot()

    def _toggle_mode(self):
        auto = view.ROOT._agent.mode == 'manual'
        mode = 'AUTO' if auto else 'MANU'
        logging.info("[button_shim] mode: %s", mode)

        # The AI only works in the AUTO mode, version 1.1.0 of this plugin could turn it off
        ai = pwnagotchi.config.get('ai')
        if auto and ai and not ai['enabled']:
            ai['enabled'] = True
            self._save_config()

        self._show(GREEN if auto else RED, "Restarting in %s mode ..." % mode)
        pwnagotchi.restart(mode)

    def _phones(self):
        options = pwnagotchi.config['main']['plugins'].get('bt-tether', {})
        phones = [d for d in options.get('devices', {}).values() if d.get('enabled') and d.get('mac')]
        if options.get('mac'):
            phones.append(options)
        return phones

    def _phone_connected(self):
        # The status of bt-tether stays "connected" after the connection is lost,
        # so look for the network interface with the address of the Pwnagotchi
        addresses = subprocess.check_output(['ip', '-4', '-o', 'addr']).decode()
        return any('bnep' in line and ' %s/' % phone.get('ip') in line
                   for line in addresses.splitlines() for phone in self._phones())

    def _wait_for_phone(self, bt_tether):
        # bt-tether waits for a minute before the first attempt and after each
        # failed one, this makes it try again at once
        end = time.time() + PHONE_TIMEOUT
        while time.time() < end:
            for device in list(bt_tether.devices.values()):
                device.tries = 0
                device.status._updated = None
            time.sleep(5)
            if self._phone_connected():
                # A phone without Bluetooth tethering accepts the connection and drops it
                time.sleep(2)
                if self._phone_connected():
                    return True
        return False

    def _toggle_phone(self):
        name = 'bt-tether'
        enable = name not in plugins.loaded
        logging.info("[button_shim] phone: %s", enable)

        if enable:
            if not self._phones():
                raise NotReady("Set up the phone in config.toml first")

            buttonshim.set_pixel(*BLUE)
            subprocess.call(['systemctl', 'start', 'bluetooth'])
            time.sleep(2)
            self._enable_plugin(name)
            bt_tether = plugins.loaded[name]
            if not self._wait_for_phone(bt_tether):
                logging.warning("[button_shim] bt-tether status: %s", getattr(bt_tether, 'status', None))
                raise NotReady("No phone yet, turn on Bluetooth tethering on it")
        else:
            buttonshim.set_pixel(*BLUE)
            events = [plugins.locks.get('%s::%s' % (name, event)) for event in ('on_loaded', 'on_ui_update')]
            self._disable_plugin(name)
            # bt-tether leaves the phone connected and may still be connecting to it.
            # Wait until it is done, then drop the connection.
            for running in events:
                if running and running.acquire(timeout=60):
                    running.release()
            for phone in self._phones():
                path = '/org/bluez/hci0/dev_' + phone['mac'].upper().replace(':', '_')
                subprocess.call(['busctl', 'call', 'org.bluez', path, 'org.bluez.Device1', 'Disconnect'])
            subprocess.call(['systemctl', 'stop', 'bluetooth'])

        self._show(GREEN if enable else RED, "Phone is %s" % ("connected" if enable else "off"))

    def _check_paw(self, options):
        # paw-gps only asks for the coordinates when it gets a handshake,
        # without this check nobody would notice that the phone does not answer
        if not options.get('ip'):
            options['ip'] = PAW_ADDRESS
        try:
            requests.get('http://%s/gps.xhtml' % options['ip'], timeout=5).raise_for_status()
        except requests.RequestException as e:
            logging.warning("[button_shim] PAW: %s", e)
            raise NotReady("PAW does not answer, check the phone")

    def _toggle_gps(self):
        # paw-gps takes the coordinates from the phone, gps from a receiver
        name = self.options.get('gps_plugin') or ('paw-gps' if 'paw-gps' in plugins.database else 'gps')
        enable = name not in plugins.loaded
        logging.info("[button_shim] %s: %s", name, enable)

        if enable and name == 'gps':
            device = pwnagotchi.config['main']['plugins'].get(name, {}).get('device')
            # host:port is the address of gpsd, firmware 1.5 does not support it
            gpsd = ':' in str(device) and not pwnagotchi.__version__.startswith('1.')
            if not device or not (gpsd or os.path.exists(device)):
                raise NotReady("GPS receiver not found")

        buttonshim.set_pixel(*BLUE)
        if enable:
            self._enable_plugin(name)
            if name == 'paw-gps':
                self._check_paw(plugins.loaded[name].options)
        else:
            self._disable_plugin(name)
        self._show(GREEN if enable else RED, "GPS is %s" % ("on" if enable else "off"))
