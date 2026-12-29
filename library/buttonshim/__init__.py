import atexit
import errno
import logging
import time
from threading import Lock, Thread
from colorsys import hsv_to_rgb

try:
    import queue
except ImportError:
    import Queue as queue

try:
    import smbus
except ImportError:
    import smbus2 as smbus

ADDRESSES = (0x27, 0x3f)
"""I2C addresses to look for the board at: 0x27 for a PCA9554/TCA9554, 0x3f for a PCA9554A/TCA9554A (original Pimoroni board)"""

ADDR = None
"""I2C address of the board, None until it is found"""

BUS = 1
"""Number of the I2C bus, 1 means /dev/i2c-1"""

__version__ = '0.2.0'

_bus = None

LED_DATA = 7
LED_CLOCK = 6

REG_INPUT = 0x00
REG_OUTPUT = 0x01
REG_POLARITY = 0x02
REG_CONFIG = 0x03

NUM_BUTTONS = 5

BUTTON_A = 0
"""Button A"""
BUTTON_B = 1
"""Button B"""
BUTTON_C = 2
"""Button C"""
BUTTON_D = 3
"""Button D"""
BUTTON_E = 4
"""Button E"""

NAMES = ['A', 'B', 'C', 'D', 'E']
"""Sometimes you want to print the plain text name of the button that's triggered.

You can use::

    buttonshim.NAMES[button_index]

To accomplish this.

"""

ERROR_LIMIT = 10
"""Consecutive I2C errors after which the board is considered disconnected"""

RETRY_DELAY = 1.0
"""Seconds between attempts to reach a disconnected board"""

FPS = 60

LED_GAMMA = [
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2,
    2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5,
    6, 6, 6, 7, 7, 7, 8, 8, 8, 9, 9, 9, 10, 10, 11, 11,
    11, 12, 12, 13, 13, 13, 14, 14, 15, 15, 16, 16, 17, 17, 18, 18,
    19, 19, 20, 21, 21, 22, 22, 23, 23, 24, 25, 25, 26, 27, 27, 28,
    29, 29, 30, 31, 31, 32, 33, 34, 34, 35, 36, 37, 37, 38, 39, 40,
    40, 41, 42, 43, 44, 45, 46, 46, 47, 48, 49, 50, 51, 52, 53, 54,
    55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70,
    71, 72, 73, 74, 76, 77, 78, 79, 80, 81, 83, 84, 85, 86, 88, 89,
    90, 91, 93, 94, 95, 96, 98, 99, 100, 102, 103, 104, 106, 107, 109, 110,
    111, 113, 114, 116, 117, 119, 120, 121, 123, 124, 126, 128, 129, 131, 132, 134,
    135, 137, 138, 140, 142, 143, 145, 146, 148, 150, 151, 153, 155, 157, 158, 160,
    162, 163, 165, 167, 169, 170, 172, 174, 176, 178, 179, 181, 183, 185, 187, 189,
    191, 193, 194, 196, 198, 200, 202, 204, 206, 208, 210, 212, 214, 216, 218, 220,
    222, 224, 227, 229, 231, 233, 235, 237, 239, 241, 244, 246, 248, 250, 252, 255]

# The LED is an APA102 driven via the i2c IO expander.
# We must set and clear the Clock and Data pins
# Each byte of a frame in _led_queue represents a snapshot of the pin state

_brightness = 0.5

_led_queue = queue.Queue()

_t_poll = None

_running = False

_states = 0b00011111

_setup_lock = Lock()

_log = logging.getLogger(__name__)


class Handler():
    def __init__(self):
        self.press = None
        self.release = None

        self.hold = None
        self.hold_time = 0

        self.repeat = False
        self.repeat_time = 0

        self.t_pressed = 0
        self.t_repeat = 0
        self.hold_fired = False


_handlers = [Handler() for x in range(NUM_BUTTONS)]


def _find_board(bus):
    """Return the address of the board, or raise IOError if there is none"""
    error = None

    for address in ADDRESSES:
        try:
            config = bus.read_byte_data(address, REG_CONFIG)
        except IOError as e:
            error = error or e
            continue

        # The button pins are always inputs, both after power on and after setup.
        # Other devices, like LCD adapters, can have the same address: leave them alone.
        if config & 0b00011111 == 0b00011111:
            return address

    places = " or ".join("0x{:02x}".format(address) for address in ADDRESSES)
    if error is None:
        raise IOError(errno.ENODEV, "Button SHIM not found, other devices use the address {} on I2C bus {}".format(places, BUS))
    raise IOError(error.errno, "Button SHIM not found at address {} on I2C bus {} ({})".format(places, BUS, error.strerror))


def _init_chip(bus):
    bus.write_byte_data(ADDR, REG_CONFIG, 0b00011111)
    bus.write_byte_data(ADDR, REG_POLARITY, 0b00000000)
    bus.write_byte_data(ADDR, REG_OUTPUT, 0b00000000)


def _write_frame(bus, frame):
    for chunk in _chunk(frame, 32):
        bus.write_i2c_block_data(ADDR, REG_OUTPUT, chunk)


def _run():
    global _states
    _last_states = 0b00011111
    _errors = 0
    _frame = None
    _frame_pending = False

    while _running:
        if not _frame_pending:
            try:
                _frame = _led_queue.get(False)
                _frame_pending = True
            except queue.Empty:
                pass

        try:
            if _errors:
                # The board may have lost power, which resets its registers
                _init_chip(_bus)

            if _frame_pending:
                _write_frame(_bus, _frame)
                _frame_pending = False

            _states = _bus.read_byte_data(ADDR, REG_INPUT)

        except IOError:
            _errors += 1

            # Skip to the most recent colour and send it again after recovery
            while True:
                try:
                    _frame = _led_queue.get(False)
                except queue.Empty:
                    break
            _frame_pending = _frame is not None

            if _errors == ERROR_LIMIT:
                _log.warning("Button SHIM does not respond at address 0x%02x, waiting for it to come back", ADDR)

            time.sleep(1.0 / FPS if _errors < ERROR_LIMIT else RETRY_DELAY)
            continue

        if _errors >= ERROR_LIMIT:
            _log.warning("Button SHIM is responding again")

        _errors = 0

        for x in range(NUM_BUTTONS):
            last = (_last_states >> x) & 1
            curr = (_states >> x) & 1
            handler = _handlers[x]

            # If last > curr then it's a transition from 1 to 0
            # since the buttons are active low, that's a press event
            if last > curr:
                handler.t_pressed = time.time()
                handler.hold_fired = False

                if callable(handler.press):
                    handler.t_repeat = time.time()
                    Thread(target=handler.press, args=(x, True)).start()

                continue

            if last < curr and callable(handler.release):
                Thread(target=handler.release, args=(x, False)).start()
                continue

            if curr == 0:
                if callable(handler.hold) and not handler.hold_fired and (time.time() - handler.t_pressed) > handler.hold_time:
                    Thread(target=handler.hold, args=(x,)).start()
                    handler.hold_fired = True

                if handler.repeat and callable(handler.press) and (time.time() - handler.t_repeat) > handler.repeat_time:
                    _handlers[x].t_repeat = time.time()
                    Thread(target=_handlers[x].press, args=(x, True)).start()

        _last_states = _states

        time.sleep(1.0 / FPS)


def _quit():
    global _running

    _running = False
    _t_poll.join(RETRY_DELAY * 2)

    try:
        _write_frame(_bus, _build_frame(0, 0, 0))
    except IOError:
        pass


def setup(address=None, bus=None):
    """Connect to the Button SHIM.

    This is done automatically, and the address of the board, 0x27 or 0x3f,
    is found automatically too. You only need to call it if your board has
    another address or is on another bus. Call it before anything else::

        buttonshim.setup(bus=3)

    :param address: Optional: I2C address of the board (default: look for it)
    :param bus: Optional: number of the I2C bus (default 1)

    """
    global _t_poll, _bus, _running, ADDR, BUS

    with _setup_lock:
        if _bus is not None:
            if address not in (None, ADDR) or bus not in (None, BUS):
                raise RuntimeError("Button SHIM is already set up, call setup() before anything else")
            return

        if address is not None:
            ADDR = address

        if bus is not None:
            BUS = bus

        try:
            new_bus = smbus.SMBus(BUS)
        except IOError as e:
            raise IOError(e.errno, "Cannot open I2C bus {}, check that I2C is enabled ({})".format(BUS, e.strerror))

        if ADDR is None:
            try:
                ADDR = _find_board(new_bus)
            except IOError:
                new_bus.close()
                raise

        try:
            _init_chip(new_bus)
        except IOError as e:
            new_bus.close()
            raise IOError(e.errno, "Button SHIM not found at address 0x{:02x} on I2C bus {} ({})".format(ADDR, BUS, e.strerror))

        _bus = new_bus
        _led_queue.put(_build_frame(0, 0, 0))

        _running = True
        _t_poll = Thread(target=_run)
        _t_poll.daemon = True
        _t_poll.start()

        atexit.register(_quit)


def _chunk(l, n):
    for i in range(0, len(l), n):
        yield l[i:i + n]


def _append_byte(frame, byte):
    for x in range(8):
        data = (1 << LED_DATA) if byte & 0b10000000 else 0
        frame.append(data)
        frame.append(data | (1 << LED_CLOCK))
        byte <<= 1


def _build_frame(r, g, b):
    frame = []

    # 32 zero bits start the frame, 16 more at the end clock the colour through
    for byte in (0, 0, 0, 0, 0b11101111, LED_GAMMA[b], LED_GAMMA[g], LED_GAMMA[r], 0, 0):
        _append_byte(frame, byte)

    return frame


def on_hold(buttons, handler=None, hold_time=2):
    """Attach a hold handler to one or more buttons.

    This handler is fired when you hold a button for hold_time seconds.

    When fired it will run in its own Thread.

    It will be passed one argument, the button index::

        @buttonshim.on_hold(buttonshim.BUTTON_A)
        def handler(button):
            # Your code here

    :param buttons: A single button, or a list of buttons
    :param handler: Optional: a function to bind as the handler
    :param hold_time: Optional: the hold time in seconds (default 2)

    """
    setup()

    if buttons is None:
        buttons = [BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_E]

    if isinstance(buttons, int):
        buttons = [buttons]

    def attach_handler(handler):
        for button in buttons:
            _handlers[button].hold = handler
            _handlers[button].hold_time = hold_time

    if handler is not None:
        attach_handler(handler)
    else:
        return attach_handler


def on_press(buttons, handler=None, repeat=False, repeat_time=0.5):
    """Attach a press handler to one or more buttons.

    This handler is fired when you press a button.

    When fired it will be run in its own Thread.

    It will be passed two arguments, the button index and a
    boolean indicating whether the button has been pressed/released::

        @buttonshim.on_press(buttonshim.BUTTON_A)
        def handler(button, pressed):
            # Your code here

    :param buttons: A single button, or a list of buttons
    :param handler: Optional: a function to bind as the handler
    :param repeat: Optional: Repeat the handler if the button is held
    :param repeat_time: Optional: Time, in seconds, after which to repeat

    """
    setup()

    if buttons is None:
        buttons = [BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_E]

    if isinstance(buttons, int):
        buttons = [buttons]

    def attach_handler(handler):
        for button in buttons:
            _handlers[button].press = handler
            _handlers[button].repeat = repeat
            _handlers[button].repeat_time = repeat_time

    if handler is not None:
        attach_handler(handler)
    else:
        return attach_handler


def on_release(buttons=None, handler=None):
    """Attach a release handler to one or more buttons.

    This handler is fired when you let go of a button.

    When fired it will be run in its own Thread.

    It will be passed two arguments, the button index and a
    boolean indicating whether the button has been pressed/released::

        @buttonshim.on_release(buttonshim.BUTTON_A)
        def handler(button, pressed):
            # Your code here

    :param buttons: A single button, or a list of buttons
    :param handler: Optional: a function to bind as the handler

    """
    setup()

    if buttons is None:
        buttons = [BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_E]

    if isinstance(buttons, int):
        buttons = [buttons]

    def attach_handler(handler):
        for button in buttons:
            _handlers[button].release = handler

    if handler is not None:
        attach_handler(handler)
    else:
        return attach_handler


def set_brightness(brightness):
    global _brightness

    setup()

    if not isinstance(brightness, int) and not isinstance(brightness, float):
        raise ValueError("Brightness should be an int or float")

    if brightness < 0.0 or brightness > 1.0:
        raise ValueError("Brightness should be between 0.0 and 1.0")

    _brightness = brightness


def set_pixel(r, g, b):
    """Set the Button SHIM RGB pixel

    Display an RGB colour on the Button SHIM pixel.

    :param r: Amount of red, from 0 to 255
    :param g: Amount of green, from 0 to 255
    :param b: Amount of blue, from 0 to 255

    You can use HTML colours directly with hexadecimal notation in Python. EG::

        buttonshim.set_pixel(0xFF, 0x00, 0xFF)

    """
    setup()

    if not isinstance(r, int) or r < 0 or r > 255:
        raise ValueError("Argument r should be an int from 0 to 255")

    if not isinstance(g, int) or g < 0 or g > 255:
        raise ValueError("Argument g should be an int from 0 to 255")

    if not isinstance(b, int) or b < 0 or b > 255:
        raise ValueError("Argument b should be an int from 0 to 255")

    r, g, b = [int(x * _brightness) for x in (r, g, b)]

    _led_queue.put(_build_frame(r, g, b))


if __name__ == "__main__":
    @on_press([BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_E])
    def handle_press(button, state):
        print("PRESS: Button {} ({}) is {}".format(button, NAMES[button], state))

    @on_release([BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_E])
    def handle_release(button, state):
        print("RELEASE: Button {} ({}) is {}".format(button, NAMES[button], state))

    while True:
        hue = (time.time() * 100 % 360) / 360.0
        r, g, b = [int(c * 255) for c in hsv_to_rgb(hue, 1.0, 1.0)]

        set_pixel(r, g, b)

        time.sleep(0.1)
