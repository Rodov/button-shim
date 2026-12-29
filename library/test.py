"""Tests with a simulated board. Run in this directory: python3 test.py"""

import sys
import threading
import time
import types
import unittest

REG_INPUT = 0x00
REG_OUTPUT = 0x01
REG_POLARITY = 0x02
REG_CONFIG = 0x03

LED_CLOCK = 1 << 6
LED_DATA = 1 << 7


class Board:
    """PCA9554 with five buttons and an APA102"""

    def __init__(self, address):
        self.address = address
        self.connected = True
        self.fail_reads = 0
        self.buttons = 0b00011111
        self.power_on()

    def power_on(self):
        self.regs = [0xff, 0xff, 0x00, 0xff]
        self.bits = []
        self.frame = None
        self.colours = []

    def press(self, button):
        self.buttons &= ~(1 << button)

    def release(self, button):
        self.buttons |= 1 << button

    def write(self, reg, value):
        old = self.regs[reg]
        self.regs[reg] = value
        led_is_output = self.regs[REG_CONFIG] & (LED_CLOCK | LED_DATA) == 0
        if reg == REG_OUTPUT and led_is_output and value & LED_CLOCK and not old & LED_CLOCK:
            self.clock_bit(1 if value & LED_DATA else 0)

    def clock_bit(self, bit):
        self.bits.append(bit)
        if self.frame is None:
            if self.bits[-32:] == [0] * 32:
                self.frame = []
        elif self.frame or bit:
            self.frame.append(bit)
            if len(self.frame) == 32:
                header, b, g, r = [int("".join(map(str, self.frame[i:i + 8])), 2) for i in range(0, 32, 8)]
                assert header >> 5 == 0b111, "broken LED frame"
                self.colours.append((r, g, b))
                self.frame = None
                self.bits = []


class Expander:
    """PCF8574 on an LCD adapter: it has no registers, every byte goes to its pins"""

    def __init__(self, address):
        self.address = address
        self.writes = 0


board = Board(0x27)
other = None


class SMBus:
    def __init__(self, bus):
        if bus not in (1, 3):
            raise IOError(2, "No such file or directory")
        self.bus = bus

    def close(self):
        pass

    def _check(self, address, write=True):
        if other and address == other.address:
            other.writes += write
            return
        if not board.connected or address != board.address:
            raise IOError(121, "Remote I/O error")

    def write_byte_data(self, address, reg, value):
        self._check(address)
        board.write(reg, value)

    def write_i2c_block_data(self, address, reg, values):
        assert 1 <= len(values) <= 32
        self._check(address)
        for value in values:
            board.write(reg, value)

    def read_byte_data(self, address, reg):
        self._check(address, write=False)
        if other and address == other.address:
            return reg
        if board.fail_reads:
            board.fail_reads -= 1
            raise IOError(121, "Remote I/O error")
        return (board.buttons | 0b11100000) if reg == REG_INPUT else board.regs[reg]


sys.modules["smbus"] = types.ModuleType("smbus")
sys.modules["smbus"].SMBus = SMBus
sys.path.insert(0, ".")

import buttonshim  # noqa: E402


def wait_for(condition, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.005)
    return False


class ButtonShimTest(unittest.TestCase):
    def setUp(self):
        global board
        board = Board(0x27)
        buttonshim._bus = None
        buttonshim._led_queue = buttonshim.queue.Queue()
        buttonshim._handlers[:] = [buttonshim.Handler() for x in range(buttonshim.NUM_BUTTONS)]
        buttonshim.ADDR = None
        buttonshim.BUS = 1
        buttonshim.RETRY_DELAY = 0.05
        buttonshim.set_brightness(1.0)

    def tearDown(self):
        if buttonshim._bus is not None:
            buttonshim._quit()
            buttonshim.atexit.unregister(buttonshim._quit)

    def last_colour_is(self, *colour):
        gamma = tuple(buttonshim.LED_GAMMA[x] for x in colour)
        return wait_for(lambda: board.colours and board.colours[-1] == gamma)

    def test_chip_setup(self):
        self.assertEqual(board.regs[REG_CONFIG], 0b00011111)
        self.assertEqual(board.regs[REG_POLARITY], 0)

    def test_first_colour(self):
        self.assertTrue(self.last_colour_is(0, 0, 0))
        buttonshim.set_pixel(255, 128, 64)
        self.assertTrue(self.last_colour_is(255, 128, 64))

    def test_off_at_exit(self):
        buttonshim.set_pixel(255, 255, 255)
        self.assertTrue(self.last_colour_is(255, 255, 255))
        buttonshim._quit()
        self.assertEqual(board.colours[-1], (0, 0, 0))

    def test_buttons(self):
        events = []
        buttonshim.on_press(None, lambda button, pressed: events.append((button, pressed)))
        buttonshim.on_release(None, lambda button, pressed: events.append((button, pressed)))
        for button in range(5):
            del events[:]
            board.press(button)
            self.assertTrue(wait_for(lambda: events == [(button, True)]))
            board.release(button)
            self.assertTrue(wait_for(lambda: events == [(button, True), (button, False)]))

    def test_hold_and_repeat(self):
        held, pressed = [], []
        buttonshim.on_hold(buttonshim.BUTTON_A, held.append, hold_time=0.1)
        buttonshim.on_press(buttonshim.BUTTON_B, lambda b, p: pressed.append(b), repeat=True, repeat_time=0.05)
        board.press(0)
        board.press(1)
        self.assertTrue(wait_for(lambda: held == [0] and len(pressed) >= 3))

    def test_occasional_errors(self):
        presses = []
        buttonshim.on_press(buttonshim.BUTTON_A, lambda b, p: presses.append(b))
        for x in range(25):
            board.fail_reads = 1
            self.assertTrue(wait_for(lambda: board.fail_reads == 0))
        board.press(0)
        self.assertTrue(wait_for(lambda: presses == [0]))

    def test_reconnect_after_power_loss(self):
        presses = []
        buttonshim.on_press(buttonshim.BUTTON_A, lambda b, p: presses.append(b))
        buttonshim.set_pixel(0, 255, 0)
        self.assertTrue(self.last_colour_is(0, 255, 0))
        board.connected = False
        time.sleep(0.5)
        board.power_on()
        board.connected = True
        self.assertTrue(self.last_colour_is(0, 255, 0))
        board.press(0)
        self.assertTrue(wait_for(lambda: presses == [0]))

    def test_colour_set_while_disconnected(self):
        board.connected = False
        time.sleep(0.1)
        for x in range(50):
            buttonshim.set_pixel(x, 0, 0)
        buttonshim.set_pixel(0, 0, 200)
        time.sleep(0.2)
        board.power_on()
        board.connected = True
        self.assertTrue(self.last_colour_is(0, 0, 200))

    def test_colours_from_many_threads(self):
        self.assertTrue(self.last_colour_is(0, 0, 0))
        del board.colours[:]
        colours = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
        threads = [threading.Thread(target=lambda c=c: [buttonshim.set_pixel(*c) for x in range(10)]) for c in colours]
        for thread in threads:
            thread.start()
        self.assertTrue(wait_for(lambda: len(board.colours) == 40))
        for colour in colours:
            self.assertEqual(board.colours.count(colour), 10)

    def test_invalid_colours(self):
        for value in ("", -1, 256):
            self.assertRaises(ValueError, buttonshim.set_pixel, value, value, value)


class SetupTest(unittest.TestCase):
    def setUp(self):
        global board
        board = Board(0x3f)
        buttonshim._bus = None
        buttonshim.ADDR = None
        buttonshim.BUS = 1

    def tearDown(self):
        if buttonshim._bus is not None:
            buttonshim._quit()
            buttonshim.atexit.unregister(buttonshim._quit)

    def test_address_is_found(self):
        global board
        for address in (0x27, 0x3f):
            board = Board(address)
            buttonshim._bus = None
            buttonshim.ADDR = None
            buttonshim.set_pixel(255, 0, 0)
            self.assertEqual(buttonshim.ADDR, address)
            self.assertEqual(board.regs[REG_CONFIG], 0b00011111)
            self.assertTrue(wait_for(lambda: len(board.colours) == 2))
            buttonshim._quit()
            buttonshim.atexit.unregister(buttonshim._quit)
            # The program is started again, the board stays on
            buttonshim._bus = None
            buttonshim.ADDR = None
            buttonshim.setup()
            self.assertEqual(buttonshim.ADDR, address)
            buttonshim._quit()
            buttonshim.atexit.unregister(buttonshim._quit)
        buttonshim._bus = None

    def test_other_device_is_left_alone(self):
        global other
        for address, found in ((0x27, True), (0x3f, False)):
            other = Expander(address)
            self.addCleanup(globals().update, other=None)
            buttonshim._bus = None
            buttonshim.ADDR = None
            if found:
                buttonshim.setup()
                self.assertEqual(buttonshim.ADDR, 0x3f)
                buttonshim._quit()
                buttonshim.atexit.unregister(buttonshim._quit)
            else:
                board.address = None
                with self.assertRaisesRegex(IOError, "0x27 or 0x3f"):
                    buttonshim.setup()
            self.assertEqual(other.writes, 0)
        buttonshim._bus = None

    def test_given_address_and_bus(self):
        board.address = 0x20
        buttonshim.setup(address=0x20, bus=3)
        self.assertEqual(buttonshim._bus.bus, 3)
        self.assertEqual(board.regs[REG_CONFIG], 0b00011111)
        buttonshim.setup()
        self.assertRaises(RuntimeError, buttonshim.setup, 0x27)

    def test_given_address_is_the_only_one(self):
        for attempt in range(2):
            with self.assertRaisesRegex(IOError, "at address 0x27 on"):
                buttonshim.setup(address=0x27)

    def test_board_not_found(self):
        board.connected = False
        for attempt in range(2):
            with self.assertRaisesRegex(IOError, "0x27 or 0x3f"):
                buttonshim.set_pixel(0, 0, 0)
        board.connected = True
        buttonshim.set_pixel(0, 0, 0)
        self.assertEqual(buttonshim.ADDR, 0x3f)

    def test_no_bus(self):
        with self.assertRaisesRegex(IOError, "I2C is enabled"):
            buttonshim.setup(bus=9)


if __name__ == "__main__":
    unittest.main()
