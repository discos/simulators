import threading
import time
from simulators import utils
from simulators.common import ListeningSystem, parser
from simulators.active_surface.usd import USD


servers = [
    (
        [
            {'address': ('0.0.0.0', 11000 + line), 'parser': 'parse_serial'},
            {'address': ('0.0.0.0', 11100 + line), 'parser': 'parse_config'},
        ],
        {'min_usd_index': 1, 'max_usd_index': 17}
    )
    for line in range(96)
]


class System(ListeningSystem):
    """The active surface is composed of 8 sectors, and each sector
    has 12 lines of actuators.  The antenna control software must open
    one TCP socket for each line.  This class represents a line.
    Each line is capable to translate commands for up to 32 USDs.
    The SRT has a maximum number of USDs per line equal to 17, with the first
    one having index 1.

    :param min_usd_index: the index of the starting USD on the line
    :param max_usd_index: the index of the ending USD on the line
    :type min_usd_index: int
    :type max_usd_index: int"""

    functions = {
        0x01: "_soft_reset",
        0x02: "_soft_trigger",
        0x10: "_get_version",
        0x11: "_soft_stop",
        0x12: "_get_position",
        0x13: "_get_status",
        0x14: "_get_driver_type",
        0x20: "_set_min_frequency",
        0x21: "_set_max_frequency",
        0x22: "_set_slope_delayer",
        0x23: "_set_reference_position",
        0x25: "_set_io_pins",
        0x26: "_set_resolution",
        0x27: "_set_current_reduction",
        0x28: "_set_response_delay",
        0x29: "_set_delayed_execution",
        0x30: "_set_absolute_position",
        0x31: "_set_relative_position",
        0x32: "_rotate",
        0x35: "_set_velocity",
        0x2A: "_set_stop_io",
        0x2B: "_set_positioning_io",
        0x2C: "_set_home_io",
        0x2D: "_set_working_mode",
    }

    byte_switchall = '\x00'
    byte_ack = '\x06'
    byte_nak = '\x15'

    max_usd_per_line = 32

    delay_step = 0.000256  # 256 microseconds
    slope_time = 10  # msec

    bits_per_byte = 10

    def __init__(self, min_usd_index=0, max_usd_index=31):
        if min_usd_index < 0 or min_usd_index > 31:
            raise ValueError(
                'Choose a minimum USD index between 0 and 31!'
            )
        if max_usd_index < 0 or max_usd_index > 31:
            raise ValueError(
                'Choose a maximum USD index between 0 and 31!'
            )
        if max_usd_index < min_usd_index:
            raise ValueError(
                'max_usd_index cannot be lower than min_usd_index!'
            )
        self._lock = threading.RLock()
        self._set_default()
        self._set_config_default()
        self.baud_rate = 19200
        self.reboot_delay = 7
        self._reboot_until = 0.0
        self.min_usd_index = min_usd_index
        self.drivers = {}
        for index in range(min_usd_index, max_usd_index + 1):
            self.drivers[index] = USD(index)

    def _is_rebooting(self):
        return time.time() < self._reboot_until

    def _set_default(self):
        """Resets the received command string to its default value.
        It is called when a tail character is received or when a command is
        received malformed."""
        self.msg = ''
        self.msg_to_all = False
        self.expected_bytes = 0

    def _set_config_default(self):
        """Resets the received configuration command string to its default
        value."""
        self.config_msg = ''

    @parser
    def parse_config(self, byte):
        """Parses EG-SR-7100A configuration commands (`FIND` and 49-byte
        `SETT`) byte by byte."""
        if self._is_rebooting():
            self._set_config_default()
            return True

        if not self.config_msg and byte not in ('F', 'S'):
            return False

        self.config_msg += byte

        if len(self.config_msg) <= 4:
            if not (
                'FIND'.startswith(self.config_msg)
                or 'SETT'.startswith(self.config_msg)
            ):
                self._set_config_default()
                return False
            if self.config_msg == 'FIND':
                self._set_config_default()
                with self._lock:
                    baud_code = 0xFA if self.baud_rate == 19200 else 0xF4
                resp = bytearray(50)
                resp[0:4] = b'IMIN'
                resp[31] = baud_code
                return resp.decode('latin-1')
            return True

        if len(self.config_msg) == 50:
            msg = self.config_msg
            self._set_config_default()
            target_code = ord(msg[31])
            with self._lock:
                if target_code == 0xF4:
                    new_baud = 9600
                elif target_code == 0xFA:
                    new_baud = 19200
                else:
                    raise ValueError(
                        f'Unknown baud rate code: {hex(target_code)}'
                    )
                if new_baud != self.baud_rate:
                    self.baud_rate = new_baud
                    self._reboot_until = time.time() + self.reboot_delay
                resp = bytearray(50)
                resp[0:4] = b'SETC'
                resp[31] = target_code
                return resp.decode('latin-1')
        return True

    @parser
    def parse_serial(self, byte):
        if self._is_rebooting():
            self._set_default()
            return True

        self.msg += byte

        if len(self.msg) == 1:
            if self.msg[0] != '\xFA' and self.msg[0] != '\xFC':
                self._set_default()
                return False
            return True
        elif len(self.msg) == 2:
            if ord(self.msg[1]) == 0x00:
                self.msg_to_all = True
            else:
                binary = bin(ord(self.msg[1]))[2:].zfill(8)
                self.expected_bytes = int(binary[:3], 2)
                if self.expected_bytes > 7 or self.expected_bytes < 1:
                    exp_bytes = self.expected_bytes
                    self._set_default()
                    raise ValueError(
                        'Wrong byte_nbyte_address value: '
                        + f'got {exp_bytes}, expected 7.'
                    )
            return True
        elif len(self.msg) == 3:
            if self.msg_to_all is True:
                self.expected_bytes = ord(self.msg[2])
                if self.expected_bytes > 7 or self.expected_bytes < 1:
                    exp_bytes = self.expected_bytes
                    self._set_default()
                    raise ValueError(
                        f"Wrong byte_nbyte value: got {exp_bytes}, expected 7."
                    )
            else:
                self.expected_bytes -= 1
            return True
        else:
            if self.expected_bytes == 0:
                return self._parse(self.msg)
            else:
                self.expected_bytes -= 1
                return True

    def _parse(self, msg):
        """While the `parse` method receives the incoming commands and checks
        for their correctness, this method performs the actual parsing and
        launches the execution of the desired command procedures.

        :param msg: the whole received message that has to be parsed.
        :type msg: str"""
        self._set_default()

        if utils.checksum(msg[:-1]) != msg[-1]:
            raise ValueError("Checksum error.")

        byte_start = ord(msg[0])

        if msg[1] == self.byte_switchall:
            driver = None

            nparams = ord(msg[2])
            cparams = msg[4:(4 + nparams - 1)]

            command = ord(msg[3])
        else:
            binary = bin(ord(msg[1]))[2:].zfill(8)

            driver = int(binary[3:], 2)

            nparams = int(binary[:3], 2)
            cparams = msg[3:(3 + nparams - 1)]

            command = ord(msg[2])

        name = self.functions.get(command)
        if name is not None:
            with self._lock:
                baud_rate = self.baud_rate
            request_tx_time = len(msg) * self.bits_per_byte / baud_rate
            time.sleep(request_tx_time)

            if driver is not None:
                target = self.drivers.get(driver)
                if target is None or target.baud_rate != baud_rate:
                    return True

            for d in self.drivers.values():
                d.update_state()
            params = [driver, byte_start, [ord(x) for x in cparams], baud_rate]
            method = getattr(self, name)

            t0 = time.time()
            retval = method(params)
            if driver is not None:
                if (
                    self.drivers[driver].delay_multiplier == 255
                    or (
                        command == 0x2D
                        and self.drivers[driver].baud_rate != baud_rate
                    )
                ):
                    return True
                else:
                    response_delay = (
                        self.drivers[driver].delay_multiplier
                        * self.delay_step
                    )
                    elapsed_time = time.time() - t0
                    time.sleep(max(0, response_delay - elapsed_time))
                if retval is not None:
                    response_tx_time = (
                        len(retval) * self.bits_per_byte / baud_rate
                    )
                    time.sleep(response_tx_time)
                return retval
            else:
                return True
        else:
            raise ValueError("Unknown command: " + hex(command))

    def _soft_reset(self, params):
        """Calls the desired USD's `soft_reset` method. If a broadcast command
        is received it calls the said method for every USD of the line. The
        possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[2]:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.soft_reset()
                return None
            else:
                self.drivers[params[0]].soft_reset()
                return self.byte_ack

    def _soft_trigger(self, params):
        """Calls the desired USD's `soft_trigger` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[2]:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.soft_trigger()
                return None
            else:
                self.drivers[params[0]].soft_trigger()
                return self.byte_ack

    def _get_version(self, params):
        """Calls the desired USD's `get_version` method. If a broadcast command
        is received it calls the said method for every USD of the line.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[0] is None:
            return None
        if params[2]:
            return self.byte_nak
        else:
            usd_index = params[0]
            retval = self.byte_ack + chr(params[1])
            if params[1] == 0xFC:
                byte_nbyte_address = (
                    bin(1)[2:].zfill(3)
                    + bin(usd_index)[2:].zfill(5)
                )
                retval += utils.binary_to_string(
                    byte_nbyte_address,
                    little_endian=False
                )
            retval += chr(sum(self.drivers[params[0]].get_version()) + 0xF)
            return retval + utils.checksum(retval)

    def _soft_stop(self, params):
        """Calls the desired USD's `soft_stop` method. If a broadcast command
        is received it calls the said method for every USD of the line. The
        possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[2]:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.soft_stop()
                return None
            else:
                self.drivers[params[0]].soft_stop()
                return self.byte_ack

    def _get_position(self, params):
        """Calls the desired USD's `get_position` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The response is the actual position of the driver.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[0] is None:
            return None
        if params[2]:
            return self.byte_nak
        else:
            usd_index = params[0]
            retval = self.byte_ack + chr(params[1])
            if params[1] == 0xFC:
                byte_nbyte_address = (
                    bin(4)[2:].zfill(3)
                    + bin(usd_index)[2:].zfill(5)
                )
                retval += utils.binary_to_string(
                    byte_nbyte_address,
                    little_endian=False
                )
            pos = self.drivers[params[0]].get_position()
            retval += utils.int_to_string(
                pos,
                n_bytes=4,
                little_endian=False
            )
            return retval + utils.checksum(retval)

    def _get_status(self, params):
        """Calls the desired USD's `get_status` method. If a broadcast command
        is received it calls the said method for every USD of the line. The
        response is the actual status of the driver.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[0] is None:
            return None
        if params[2]:
            return self.byte_nak
        else:
            usd_index = params[0]
            retval = self.byte_ack + chr(params[1])
            if params[1] == 0xFC:
                byte_nbyte_address = (
                    bin(3)[2:].zfill(3)
                    + bin(usd_index)[2:].zfill(5)
                )
                retval += utils.binary_to_string(
                    byte_nbyte_address,
                    little_endian=False
                )
            retval += self.drivers[params[0]].get_status()
            return retval + utils.checksum(retval)

    def _get_driver_type(self, params):
        """Calls the desired USD's `get_driver_type` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The response is the type of the driver.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted.
        :type params: list"""
        if params[0] is None:
            return None
        if params[2]:
            return self.byte_nak
        else:
            usd_index = params[0]
            retval = self.byte_ack + chr(params[1])
            if params[1] == 0xFC:
                byte_nbyte_address = (
                    bin(1)[2:].zfill(3)
                    + bin(usd_index)[2:].zfill(5)
                )
                retval += utils.binary_to_string(
                    byte_nbyte_address,
                    little_endian=False
                )
            driver_type = self.drivers[params[0]].get_driver_type()
            retval += utils.int_to_string(
                driver_type,
                n_bytes=1,
                little_endian=False
            )
            return retval + utils.checksum(retval)

    def _set_min_frequency(self, params):
        """Calls the desired USD's `set_min_frequency` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired frequency, received in the form of 2 consecutive bytes.
        :type params: list"""
        if len(params[2]) != 2:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            frequency = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_min_frequency(frequency)
                return None
            else:
                if self.drivers[params[0]].set_min_frequency(frequency):
                    return self.byte_ack
                else:
                    return self.byte_nak

    def _set_max_frequency(self, params):
        """Calls the desired USD's `set_max_frequency` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired frequency, received in the form of 2 consecutive bytes.
        :type params: list"""
        if len(params[2]) != 2:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            frequency = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_max_frequency(frequency)
                return None
            else:
                if self.drivers[params[0]].set_max_frequency(frequency):
                    return self.byte_ack
                else:
                    return self.byte_nak

    def _set_slope_delayer(self, params):
        """Calls the desired USD's `set_slope_delayer` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired slope delayer, received as a single byte.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            delayer = params[2][0] + 1

            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_slope_delayer(delayer)
                return None
            else:
                self.drivers[params[0]].set_slope_delayer(delayer)
                return self.byte_ack

    def _set_reference_position(self, params):
        """Calls the desired USD's `set_reference_position` method. If a
        broadcast command is received it calls the said method for every USD of
        the line. The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired reference position, received as 4 consecutive bytes.
        :type params: list"""
        if len(params[2]) != 4:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            reference_pos = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )

            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_reference_position(reference_pos)
                return None
            else:
                self.drivers[params[0]].set_reference_position(reference_pos)
                return self.byte_ack

    def _set_io_pins(self, params):
        """Calls the desired USD's `set_io_pins` method. If a broadcast command
        is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired IO pins configuration.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_io_pins(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_io_pins(params[2][0])
                return self.byte_ack

    def _set_resolution(self, params):
        """Calls the desired USD's `set_resolution` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired resolution configuration.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            resolution = bin(params[2][0])[2:].zfill(4)
            if int(resolution[0], 2) == 1:
                resolution = None
            else:
                resolution = int(resolution[-3:], 2)

            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_resolution(resolution)
                return None
            else:
                self.drivers[params[0]].set_resolution(resolution)
                return self.byte_ack

    def _set_current_reduction(self, params):
        """Calls the desired USD's `set_current_reduction` method. If a
        broadcast command is received it calls the said method for every USD of
        the line. The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration for the current
            reduction of the USD after it moves to a given position.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            binary_string = bin(params[2][0])[2:].zfill(8)
            standby_mode = int(binary_string[0:2], 2)
            standby_delay_multiplier = int(binary_string[2:], 2)
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_current_reduction(
                        standby_mode,
                        standby_delay_multiplier
                    )
                return None
            else:
                self.drivers[params[0]].set_current_reduction(
                    standby_mode,
                    standby_delay_multiplier
                )
                return self.byte_ack

    def _set_response_delay(self, params):
        """Calls the desired USD's `set_response_delay` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired delay multiplier that sets the delay after the given
            USD sends its response, received as a single byte.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_response_delay(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_response_delay(params[2][0])
                return self.byte_ack

    def _set_delayed_execution(self, params):
        """Calls the desired USD's `set_delayed_execution` method. If a
        broadcast command is received it calls the said method for every USD of
        the line. The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration for the delayed
            execution.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_delayed_execution(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_delayed_execution(params[2][0])
                return self.byte_ack

    def _set_absolute_position(self, params):
        """Calls the desired USD's `set_absolute_position` method. If a
        broadcast command is received it calls the said method for every USD of
        the line. The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired absolute position to which the USD should move,
            received as 4 consecutive bytes.
        :type params: list"""
        if len(params[2]) != 4:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            absolute_position = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )

            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_absolute_position(absolute_position)
                return None
            else:
                driver = self.drivers[params[0]]
                if driver.set_absolute_position(absolute_position):
                    return self.byte_ack
                else:
                    return self.byte_nak

    def _set_relative_position(self, params):
        """Calls the desired USD's `set_relative_position` method. If a
        broadcast command is received it calls the said method for every USD of
        the line. The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired position relative to the current one, to which the USD
            should move, received as 4 consecutive bytes.
        :type params: list"""
        if len(params[2]) != 4:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            relative_position = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )

            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_relative_position(relative_position)
                return None
            else:
                driver = self.drivers[params[0]]
                if driver.set_relative_position(relative_position):
                    return self.byte_ack
                else:
                    return self.byte_nak

    def _rotate(self, params):
        """Calls the desired USD's `rotate` method. If a broadcast command is
        received it calls the said method for every USD of the line. The
        possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a signed integer, which sign indicates the direction of the
            rotation of the USD.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            sign = utils.sign(
                utils.twos_to_int(bin(params[2][0])[2:].zfill(8))
            )
            # Start an infinite rotation, sign = direction
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.rotate(sign)
                return None
            else:
                if self.drivers[params[0]].rotate(sign):
                    return self.byte_ack
                else:
                    return self.byte_nak

    def _set_velocity(self, params):
        """Calls the desired USD's `set_velocity` method. If a broadcast
        command is received it calls the said method for every USD of the line.
        The possible response are `byte_ack` or `byte_nak`.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            the desired rotation velocity of the USD, received as 3 consecutive
            bytes.
        :type params: list"""
        if len(params[2]) != 3:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            velocity = utils.string_to_int(
                ''.join([chr(x) for x in params[2]]),
                little_endian=False
            )

            if velocity > 100000 or velocity < -100000:
                if params[0] is None:
                    return None
                else:
                    return self.byte_nak
            else:
                if params[0] is None:
                    for driver in self._target_drivers(params[3]):
                        driver.set_velocity(velocity)
                    return None
                else:
                    if self.drivers[params[0]].set_velocity(velocity):
                        return self.byte_ack
                    else:
                        return self.byte_nak

    def _set_stop_io(self, params):
        """Calls the desired USD's `set_stop_io` method. If a broadcast command
        is received it calls the said method for every USD of the line.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration of the io pins able to
            stop the USD movement in an arbitrary way.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_stop_io(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_stop_io(params[2][0])
                return self.byte_ack

    def _set_positioning_io(self, params):
        """Calls the desired USD's `set_positioning_io` method. If a broadcast
        command is received it calls the said method for every USD of the line.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration of the io pins to set
            whenever a USD ends its movement.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_positioning_io(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_positioning_io(params[2][0])
                return self.byte_ack

    def _set_home_io(self, params):
        """Calls the desired USD's `set_home_io` method. If a broadcast command
        is received it calls the said method for every USD of the line.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration of the io pins able to
            stop the USD from moving and setting the current position as the
            reference one.
        :type params: list"""
        if len(params[2]) != 1:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_home_io(params[2][0])
                return None
            else:
                self.drivers[params[0]].set_home_io(params[2][0])
                return self.byte_ack

    def _set_working_mode(self, params):
        """Calls the desired USD's `set_working_mode` method. If a broadcast
        command is received it calls the said method for every USD of the line.

        :param params: a list of parameters containing the desired driver index
            (`None` for a broadcast command), and the `byte_start` which
            indicates which kind of response has to be returned to the client.
            In case the `byte_start` parameter equals '\xFC' the response
            should contain the address of the USD, if the `byte_start` equals
            '\xFA', the said address should be omitted. The last parameter is
            a byte containing the desired configuration for the working mode of
            the given USD.
        :type params: list"""
        if len(params[2]) != 2:
            if params[0] is None:
                return None
            else:
                return self.byte_nak
        else:
            if params[0] is None:
                for driver in self._target_drivers(params[3]):
                    driver.set_working_mode(params[2])
                return None
            else:
                self.drivers[params[0]].set_working_mode(params[2])
                return self.byte_ack

    def _target_drivers(self, baud_rate):
        return [
            d for d in self.drivers.values()
            if d.baud_rate == baud_rate
        ]
