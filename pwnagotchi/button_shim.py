import copy
import logging
import os
import subprocess
import threading
import time

import buttonshim

import pwnagotchi
import pwnagotchi.plugins as plugins
from pwnagotchi import utils
from pwnagotchi.ui import view

CONFIG_PATH = '/etc/pwnagotchi/config.toml'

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
    __version__ = '1.1.0'
    __license__ = 'MIT'
    __description__ = 'Button SHIM: power off, reboot, AI, phone and GPS buttons'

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
        buttonshim.on_press(buttonshim.BUTTON_C, lambda button, pressed: self._run(self._toggle_ai))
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

    def _toggle_ai(self):
        if 'ai' not in pwnagotchi.config:
            raise NotReady("This firmware has no AI")

        ai = pwnagotchi.config['ai']
        # The AI does not run in the manual mode
        enable = not ai['enabled'] or view.ROOT._agent.mode == 'manual'
        logging.info("[button_shim] AI: %s", enable)

        ai['enabled'] = enable
        self._save_config()
        self._show(GREEN if enable else RED, "AI is %s, restarting ..." % ("on" if enable else "off"))
        # The AI can only be started and stopped together with the service
        pwnagotchi.restart('AUTO')

    def _toggle_phone(self):
        name = 'bt-tether'
        enable = name not in plugins.loaded
        logging.info("[button_shim] phone: %s", enable)

        if enable:
            options = pwnagotchi.config['main']['plugins'].get(name, {})
            devices = options.get('devices', {}).values()
            if not options.get('mac') and not any(d.get('enabled') and d.get('mac') for d in devices):
                raise NotReady("Set up the phone in config.toml first")

            buttonshim.set_pixel(*BLUE)
            subprocess.call(['systemctl', 'start', 'bluetooth'])
            time.sleep(2)
            self._enable_plugin(name)
        else:
            buttonshim.set_pixel(*BLUE)
            events = [plugins.locks.get('%s::%s' % (name, event)) for event in ('on_loaded', 'on_ui_update')]
            self._disable_plugin(name)
            # bt-tether leaves the phone connected and may still be connecting to it.
            # Wait until it is done, then drop the connection.
            for running in events:
                if running and running.acquire(timeout=60):
                    running.release()
            subprocess.call(['systemctl', 'stop', 'bluetooth'])

        self._show(GREEN if enable else RED, "Phone is %s" % ("on" if enable else "off"))

    def _toggle_gps(self):
        name = self.options.get('gps_plugin', 'gps')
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
        else:
            self._disable_plugin(name)
        self._show(GREEN if enable else RED, "GPS is %s" % ("on" if enable else "off"))
