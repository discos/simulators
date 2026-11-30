import random
from datetime import datetime, timedelta, timezone
from simulators import utils
from simulators.receiver import DEFINITIONS as DEF


class Slave:

    def __init__(self, address):
        self.address = address
        self.port_settings = {}
        self.frame_size = chr(126)
        self.time_offset = timedelta(0)
        self._reset()

    def _reset(self):
        self.last_cmd_date = None
        self.last_cmd = '\x00'
        self.last_cmd_id = '\x00'
        self.last_cmd_answer = '\x00'

    @staticmethod
    def _datetime_to_time(date):
        answer = chr(int(str(date.year)[:2]))
        answer += chr(int(str(date.year)[2:]))
        answer += chr(int(str(date.month)))
        answer += chr(int(str(date.day)))
        answer += chr(int(str(date.hour)))
        answer += chr(int(str(date.minute)))
        answer += chr(int(str(date.second)))
        answer += chr(int(str(int(round(date.microsecond / 10000.)))))
        return answer

    def _set_last_cmd(self, cmd, cmd_id, answer):
        self.last_cmd = cmd
        self.last_cmd_id = cmd_id
        self.last_cmd_answer = answer
        self.last_cmd_date = datetime.now(timezone.utc)

    def inquiry(self):
        data = ''
        data += self.last_cmd
        data += self.last_cmd_id
        data += self.last_cmd_answer

        if self.last_cmd_date is None:
            data += '\x00' * 8
        else:
            data += self._datetime_to_time(
                self.last_cmd_date - self.time_offset
            )

        return [DEF.CMD_ACK, data]

    def reset(self):
        self._reset()
        return DEF.CMD_ACK

    def version(self, cmd_id, extended):
        self._set_last_cmd(
            DEF.CMD_EXT_VERSION if extended else DEF.CMD_ABBR_VERSION,
            cmd_id,
            DEF.CMD_ACK
        )
        return [DEF.CMD_ACK, DEF.VERSION]

    def save(self, cmd_id, extended):
        # The configuration should be saved but we ignore this feature for now
        self._set_last_cmd(
            DEF.CMD_EXT_SAVE if extended else DEF.CMD_ABBR_SAVE,
            cmd_id,
            DEF.CMD_ACK
        )
        return DEF.CMD_ACK

    def restore(self, cmd_id, extended):
        # Should read the saved configuration and perform a reset
        # Since we don't save any configuration with the same command
        # we leave the configuration as it is, we answer with an ACK
        self._set_last_cmd(
            DEF.CMD_EXT_RESTORE if extended else DEF.CMD_ABBR_RESTORE,
            cmd_id,
            DEF.CMD_ACK
        )
        return DEF.CMD_ACK

    def get_address(self, cmd_id, extended):
        self._set_last_cmd(
            DEF.CMD_EXT_GET_ADDR if extended else DEF.CMD_ABBR_GET_ADDR,
            cmd_id,
            DEF.CMD_ACK
        )
        return [DEF.CMD_ACK, self.address]

    def set_address(self, cmd_id, extended, address, slaves):
        retval = DEF.CMD_ACK
        if len(address) != 1:
            retval = DEF.CMD_ERR_FORM
        elif address not in DEF.SLAVE_ADDR_ACCEPTED or address in slaves:
            retval = DEF.CMD_ERR_DATA
        else:
            self.address = address
        self._set_last_cmd(
            DEF.CMD_EXT_SET_ADDR if extended else DEF.CMD_ABBR_SET_ADDR,
            cmd_id,
            retval
        )
        return retval

    def get_time(self, cmd_id, extended):
        self._set_last_cmd(
            DEF.CMD_EXT_GET_TIME if extended else DEF.CMD_ABBR_GET_TIME,
            cmd_id,
            DEF.CMD_ACK
        )
        data = self._datetime_to_time(
            datetime.now(timezone.utc) - self.time_offset
        )
        return [DEF.CMD_ACK, data]

    def set_time(self, cmd_id, extended, time):
        retval = DEF.CMD_ACK
        try:
            if len(time) != 8:
                raise IndexError
            date = datetime(
                int(f'{ord(time[0]):02d}{ord(time[1]):02d}'),
                ord(time[2]),
                ord(time[3]),
                ord(time[4]),
                ord(time[5]),
                ord(time[6]),
                min(ord(time[7]) * 10000, 999999),
                timezone.utc
            )
            self.time_offset = datetime.now(timezone.utc) - date
        except IndexError:
            retval = DEF.CMD_ERR_FORM
        except ValueError:
            retval = DEF.CMD_ERR_DATA
        self._set_last_cmd(
            DEF.CMD_EXT_SET_TIME if extended else DEF.CMD_ABBR_SET_TIME,
            cmd_id,
            retval
        )
        return retval

    def get_frame(self, cmd_id, extended):
        self._set_last_cmd(
            DEF.CMD_EXT_GET_FRAME if extended else DEF.CMD_ABBR_GET_FRAME,
            cmd_id,
            DEF.CMD_ACK
        )
        return [DEF.CMD_ACK, self.frame_size]

    def set_frame(self, cmd_id, extended, size):
        if len(size) != 1:
            retval = DEF.CMD_ERR_FORM
        elif size not in DEF.FRAME_SIZE_ACCEPTED:
            retval = DEF.CMD_ERR_FRAME_SIZE
        else:
            self.frame_size = size
            retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_SET_FRAME if extended else DEF.CMD_ABBR_SET_FRAME,
            cmd_id,
            retval
        )
        return retval

    def get_port(self, cmd_id, extended, params):
        data = ''
        if len(params) != 3:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                key = (data_type, port_type, port_number)
                data += self.port_settings.get(key, '\x00')
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_GET_PORT if extended else DEF.CMD_ABBR_GET_PORT,
            cmd_id,
            retval
        )
        return [retval, data]

    def set_port(self, cmd_id, extended, params):
        if len(params) != 4:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number, port_setting = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                key = (data_type, port_type, port_number)
                self.port_settings[key] = port_setting
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_SET_PORT if extended else DEF.CMD_ABBR_SET_PORT,
            cmd_id,
            retval
        )
        return retval

    def get_data(self, cmd_id, extended, params):
        data = ''
        if len(params) != 3:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                key = (data_type, port_type, port_number)
                data += self.port_settings.get(key, '\x00')
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_GET_DATA if extended else DEF.CMD_ABBR_GET_DATA,
            cmd_id,
            retval
        )
        return [retval, data]

    def set_data(self, cmd_id, extended, params):
        if len(params) < 4:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params[:3]
            port_setting = params[3:]
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                key = (data_type, port_type, port_number)
                self.port_settings[key] = port_setting
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_SET_DATA if extended else DEF.CMD_ABBR_SET_DATA,
            cmd_id,
            retval
        )
        return retval


class Dewar(Slave):

    def __init__(self, address):
        # The following variables are stored in the DIO port
        self.LO_selector = 0        # bit 0, 0: LO1, 1: LO2
        self.vacuum_sensor = 1      # bit 4, 0: off, 1: on
        self.vacuum_pump = 1        # bit 5, 0: off, 1: on
        self.vacuum_pump_fault = 0  # bit 6, 0: ok, 1: fault
        self.vacuum_valve = 1       # bit 7, 0: off, 1: on
        self.cool_head = 1          # bit 8, 0: off, 1: on
        self.calibration = 0        # bit 11, 0: off, 1: on
        self.ext_calibration = 0    # bit 12, 0: off, 1: on
        self.single_dish = 0        # bit 13, 0: on, 1: off
        self.vlbi = 0               # bit 14, 0: on, 1: off
        self.LO_2_locked = 0        # bit 18, r/o
        self.is_remote = 1          # bit 25, r/o
        self.is_single_dish = 0     # bit 29, r/o
        self.is_vlbi = 0            # bit 30, r/o
        self.v_cool_head = 1.043
        self.v_cool_head_win = 0.975
        self.v_vacuum = 3.8215
        self.v_lna = 1.120
        self.v_lna_win = 1.092
        self.v_env = 1.192

        Slave.__init__(self, address)

    @staticmethod
    def _random_walk(val, min_val, max_val, step):
        val += random.uniform(-step, step)
        return max(min_val, min(max_val, val))

    def get_data(self, cmd_id, extended, params):
        retval = DEF.CMD_ACK
        data = ''
        if len(params) != 3:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            elif (port_type == DEF.PORT_TYPE_AD24 and
                  data_type == DEF.DATA_TYPE_F32):
                self.v_cool_head = self._random_walk(
                    self.v_cool_head, 1.000, 1.060, 0.001
                )  # ~55 K .. 82 K
                self.v_cool_head_win = self._random_walk(
                    self.v_cool_head_win, 0.940, 1.010, 0.001
                )  # ~88 K .. 112 K
                self.v_vacuum = self._random_walk(
                    self.v_vacuum, 3.500, 3.950, 0.002
                )  # ~1.8e-7 .. 8.4e-7 mbar
                self.v_lna = self._random_walk(
                    self.v_lna, 1.100, 1.135, 0.0005
                )  # ~16 K .. 28 K
                self.v_lna_win = self._random_walk(
                    self.v_lna_win, 1.075, 1.110, 0.0005
                )  # ~28 K .. 42 K
                self.v_env = self._random_walk(
                    self.v_env, 1.100, 1.250, 0.001
                )  # ~20 °C .. 29.5 °C

                voltages = [
                    self.v_cool_head,
                    self.v_cool_head_win,
                    self.v_vacuum,
                    self.v_lna,
                    self.v_lna_win,
                    0.0,
                    self.v_env,
                    0.0
                ]

                for v in voltages:
                    data += utils.real_to_string(v, little_endian=False)

                retval = DEF.CMD_ACK
            elif (port_type == DEF.PORT_TYPE_DIO and
                    data_type == DEF.DATA_TYPE_B01):
                if port_number == DEF.PORT_NUMBER_00:
                    # LO selector
                    value = self.LO_selector
                elif port_number == DEF.PORT_NUMBER_04:
                    # Vacuum sensor
                    value = self.vacuum_sensor
                elif port_number == DEF.PORT_NUMBER_05:
                    # Vacuum pump
                    value = self.vacuum_pump
                elif port_number == DEF.PORT_NUMBER_06:
                    # Vacuum pump fault
                    value = self.vacuum_pump_fault
                elif port_number == DEF.PORT_NUMBER_07:
                    # Vacuum valve
                    value = self.vacuum_valve
                elif port_number == DEF.PORT_NUMBER_08:
                    # Cool head
                    value = self.cool_head
                elif port_number == DEF.PORT_NUMBER_11:
                    # Calibration
                    value = self.calibration
                elif port_number == DEF.PORT_NUMBER_12:
                    # External calibration
                    value = self.calibration
                elif port_number == DEF.PORT_NUMBER_13:
                    # Single dish mode
                    value = self.single_dish
                elif port_number == DEF.PORT_NUMBER_14:
                    # VLBI mode
                    value = self.vlbi
                elif port_number == DEF.PORT_NUMBER_16:
                    # LO1 selected
                    value = 1 if self.LO_selector == 0 else 0
                elif port_number == DEF.PORT_NUMBER_17:
                    # LO2 selected
                    value = 1 if self.LO_selector == 1 else 0
                elif port_number == DEF.PORT_NUMBER_18:
                    # LO2 locked
                    value = 1 if self.LO_selector == 1 else 0
                elif port_number == DEF.PORT_NUMBER_24:
                    # Cool head on
                    value = self.cool_head
                elif port_number == DEF.PORT_NUMBER_26:
                    # Is remote on
                    value = self.is_remote
                elif port_number == DEF.PORT_NUMBER_29:
                    # Is single dish mode
                    value = self.is_single_dish
                elif port_number == DEF.PORT_NUMBER_30:
                    # Is VLBI mode
                    value = self.is_vlbi
                data += chr(value)
            else:
                key = (data_type, port_type, port_number)
                data += self.port_settings.get(key, '\x00')
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_GET_DATA if extended else DEF.CMD_ABBR_GET_DATA,
            cmd_id,
            retval
        )
        return [retval, data]

    def set_data(self, cmd_id, extended, params):
        retval = DEF.CMD_ACK
        if len(params) < 4:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params[:3]
            port_setting = params[3:]
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                while (data_type == DEF.DATA_TYPE_B01 and
                        port_type == DEF.PORT_TYPE_DIO):
                    if len(port_setting) != 1:
                        retval = DEF.CMD_ERR_DATA
                        break
                    value = ord(port_setting)
                    if value not in [0, 1]:
                        retval = DEF.CMD_ERR_DATA
                        break
                    if port_number == DEF.PORT_NUMBER_00:
                        # LO selector
                        self.LO_selector = value
                        self.LO2_locked = 1 if value == 1 else 0
                    elif port_number == DEF.PORT_NUMBER_04:
                        # Vacuum sensor
                        self.vacuum_sensor = value
                    elif port_number == DEF.PORT_NUMBER_05:
                        # Vacuum pump
                        self.vacuum_pump = value
                    elif port_number == DEF.PORT_NUMBER_07:
                        # Vacuum valve
                        self.vacuum_valve = value
                    elif port_number == DEF.PORT_NUMBER_08:
                        # Cool head
                        self.cool_head = value
                    elif port_number == DEF.PORT_NUMBER_11:
                        # Calibration
                        self.calibration = value
                    elif port_number == DEF.PORT_NUMBER_12:
                        # External calibration
                        self.calibration = value
                    elif port_number == DEF.PORT_NUMBER_13:
                        # Single dish mode
                        self.single_dish = value
                        if value == 0:
                            self.is_single_dish = 1
                            self.is_vlbi = 0
                    elif port_number == DEF.PORT_NUMBER_14:
                        # VLBI mode
                        self.vlbi = value
                        if value == 0:
                            self.is_single_dish = 0
                            self.is_vlbi = 1
                    break
        self._set_last_cmd(
            DEF.CMD_EXT_SET_DATA if extended else DEF.CMD_ABBR_SET_DATA,
            cmd_id,
            retval
        )
        return retval


class Switch(Slave):
    def __init__(self, address):
        # The following variables are stored in the DIO port
        # LO_selector and Out1 open during power up or at power failure
        self.LO_selector = 0        # bit 0, 0: open, 1: open (out)
        self.Out1 = 0               # bit 1, 0: open, 1: close (out)
        self.Out2 = 0               # bit 2, 0: open, 1: close (out)
        self.vacuum_sensor = 1      # bit 4, 0: off, 1: on
        self.vacuum_pump = 1        # bit 5, 0: off, 1: on
        self.vacuum_pump_fault = 0  # bit 6, 0: ok, 1: fault
        self.vacuum_valve = 1       # bit 7, 0: off, 1: on
        self.cool_head = 1          # bit 8, 0: off, 1: on
        self.calibration = 0        # bit 11, 0: off, 1: on
        self.ext_calibration = 0    # bit 12, 0: off, 1: on
        self.single_dish = 0        # bit 13, 0: on, 1: off
        self.vlbi = 0               # bit 14, 0: on, 1: off
        self.LO_1_status = 0        # bit 16, r/o (in)
        self.LO_2_status = 0        # bit 17, r/o (in)
        self.LO_2_locked = 0        # bit 18, r/o (in)
        self.LO_control_lr = 0      # bit 19, r/o (in)
        self.is_remote = 1          # bit 25, r/o
        self.is_single_dish = 0     # bit 29, r/o
        self.is_vlbi = 0            # bit 30, r/o

        # reference: User manual of the INAF software for monitoring and
        # controlling the tri-band receiver(page 11)
        self.swa, self.swd = 2, 2    # 0 = pos1, 1 = pos2, 2 = floating
        self.swb, self.swc = 2, 2    # 0 = pos1, 1 = pos2, 2 = floating

        Slave.__init__(self, address)

    def get_data(self, cmd_id, extended, params):
        retval = DEF.CMD_ACK
        data = ''
        if len(params) != 3:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            elif (port_type == DEF.PORT_TYPE_AD24 and
                    data_type == DEF.DATA_TYPE_F32):
                data += '\x00' * 4 * 8
                retval = DEF.CMD_ACK
            elif (port_type == DEF.PORT_TYPE_DIO and
                    data_type == DEF.DATA_TYPE_B01):
                if port_number == DEF.PORT_NUMBER_00:
                    # LO selector
                    value = self.LO_selector
                elif port_number == DEF.PORT_NUMBER_01:
                    # Out1
                    value = self.Out1
                elif port_number == DEF.PORT_NUMBER_02:
                    # Out2
                    value = self.Out2
                elif port_number == DEF.PORT_NUMBER_04:
                    # Vacuum sensor
                    value = self.vacuum_sensor
                elif port_number == DEF.PORT_NUMBER_05:
                    # Vacuum pump
                    value = self.vacuum_pump
                elif port_number == DEF.PORT_NUMBER_06:
                    # Vacuum pump fault
                    value = self.vacuum_pump_fault
                elif port_number == DEF.PORT_NUMBER_07:
                    # Vacuum valve
                    value = self.vacuum_valve
                elif port_number == DEF.PORT_NUMBER_08:
                    # Cool head
                    value = self.cool_head
                elif port_number == DEF.PORT_NUMBER_11:
                    # Calibration
                    value = self.calibration
                elif port_number == DEF.PORT_NUMBER_12:
                    # External calibration
                    value = self.calibration
                elif port_number == DEF.PORT_NUMBER_13:
                    # Single dish mode
                    value = self.single_dish
                elif port_number == DEF.PORT_NUMBER_14:
                    # VLBI mode
                    value = self.vlbi
                elif port_number == DEF.PORT_NUMBER_16:
                    # LO1 status
                    if self.Out2 == 1:    # read all pos1
                        value = 1 if self.swa == 0 else 0
                    if self.Out2 == 0:    # read all pos2
                        value = 1 if self.swa == 1 else 0
                elif port_number == DEF.PORT_NUMBER_17:
                    # LO2 status
                    if self.Out2 == 1:    # read all pos1
                        value = 1 if self.swb == 0 else 0
                    if self.Out2 == 0:    # read all pos2
                        value = 1 if self.swb == 1 else 0
                elif port_number == DEF.PORT_NUMBER_18:
                    # LO2 Lock Status
                    if self.Out2 == 1:    # read all pos1
                        value = 1 if self.swc == 0 else 0
                    if self.Out2 == 0:    # read all pos2
                        value = 1 if self.swc == 1 else 0
                elif port_number == DEF.PORT_NUMBER_19:
                    # LO Control L/R
                    if self.Out2 == 1:    # read all pos1
                        value = 1 if self.swd == 0 else 0
                    if self.Out2 == 0:    # read all pos2
                        value = 1 if self.swd == 1 else 0
                elif port_number == DEF.PORT_NUMBER_24:
                    # Cool head on
                    value = self.cool_head
                elif port_number == DEF.PORT_NUMBER_26:
                    # Is remote on
                    value = self.is_remote
                elif port_number == DEF.PORT_NUMBER_29:
                    # Is single dish mode
                    value = self.is_single_dish
                elif port_number == DEF.PORT_NUMBER_30:
                    # Is VLBI mode
                    value = self.is_vlbi
                data += chr(value)
            else:
                key = (data_type, port_type, port_number)
                data += self.port_settings.get(key, '\x00')
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_GET_DATA if extended else DEF.CMD_ABBR_GET_DATA,
            cmd_id,
            retval
        )
        return [retval, data]

    def set_data(self, cmd_id, extended, params):
        retval = DEF.CMD_ACK
        if len(params) < 4:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params[:3]
            port_setting = params[3:]
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            else:
                while (data_type == DEF.DATA_TYPE_B01 and
                        port_type == DEF.PORT_TYPE_DIO):
                    if len(port_setting) != 1:
                        retval = DEF.CMD_ERR_DATA
                        break
                    value = ord(port_setting)
                    if value not in [0, 1]:
                        retval = DEF.CMD_ERR_DATA
                        break
                    if port_number == DEF.PORT_NUMBER_00:
                        # LO selector
                        self.LO_selector = value
                    elif port_number == DEF.PORT_NUMBER_01:
                        # Out1
                        self.Out1 = value
                        if self.Out1 == 1:  # observation modes
                            if self.LO_selector == 1:
                                self.swa, self.swd = 0, 0
                                self.swb, self.swc = 1, 1
                            else:
                                self.swa, self.swd = 1, 1
                                self.swb, self.swc = 0, 0
                        else:               # initial state
                            self.swa, self.swd = 2, 2
                            self.swb, self.swc = 2, 2
                    elif port_number == DEF.PORT_NUMBER_02:
                        # Out2
                        self.Out2 = value
                    elif port_number == DEF.PORT_NUMBER_04:
                        # Vacuum sensor
                        self.vacuum_sensor = value
                    elif port_number == DEF.PORT_NUMBER_05:
                        # Vacuum pump
                        self.vacuum_pump = value
                    elif port_number == DEF.PORT_NUMBER_07:
                        # Vacuum valve
                        self.vacuum_valve = value
                    elif port_number == DEF.PORT_NUMBER_08:
                        # Cool head
                        self.cool_head = value
                    elif port_number == DEF.PORT_NUMBER_11:
                        # Calibration
                        self.calibration = value
                    elif port_number == DEF.PORT_NUMBER_12:
                        # External calibration
                        self.calibration = value
                    elif port_number == DEF.PORT_NUMBER_13:
                        # Single dish mode
                        self.single_dish = value
                        if value == 0:
                            self.is_single_dish = 1
                            self.is_vlbi = 0
                    elif port_number == DEF.PORT_NUMBER_14:
                        # VLBI mode
                        self.vlbi = value
                        if value == 0:
                            self.is_single_dish = 0
                            self.is_vlbi = 1
                    break
        self._set_last_cmd(
            DEF.CMD_EXT_SET_DATA if extended else DEF.CMD_ABBR_SET_DATA,
            cmd_id,
            retval
        )
        return retval


class Feed:

    def __init__(self):
        # The following lists represent:
        # Drain Voltage, left
        # Drain Current, left
        # Gate Voltage, left
        # Drain Voltage, right
        # Drain Current, right
        # Gate Voltage, right
        # For each one of the 5 stages

        self.VDL = [0.50, 0.45, 0.50, 0.50, 0.50]
        self.IDL = [0.53, 0.99, 0.50, 0.50, 0.50]
        self.VGL = [-2.08, -1.86, -2.00, -2.00, -2.00]
        self.VDR = [0.50, 0.45, 0.50, 0.50, 0.50]
        self.IDR = [0.53, 0.99, 0.50, 0.50, 0.50]
        self.VGR = [-2.08, -1.86, -2.00, -2.00, -2.00]

    def random_walk(self, stage):
        def walk(val, min_val, max_val, step):
            val += random.uniform(-step, step)
            return max(min_val, min(max_val, val))

        self.VDL[stage] = walk(self.VDL[stage], 0.40, 0.55, 0.001)
        self.VDR[stage] = walk(self.VDR[stage], 0.40, 0.55, 0.001)

        id_nom = [0.53, 0.99, 0.50, 0.50, 0.50][stage]
        self.IDL[stage] = walk(
            self.IDL[stage], id_nom * 0.90, id_nom * 1.10, 0.002
        )
        self.IDR[stage] = walk(
            self.IDR[stage], id_nom * 0.90, id_nom * 1.10, 0.002
        )

        vg_nom = [-2.08, -1.86, -2.00, -2.00, -2.00][stage]
        self.VGL[stage] = walk(
            self.VGL[stage], vg_nom - 0.10, vg_nom + 0.10, 0.001
        )
        self.VGR[stage] = walk(
            self.VGR[stage], vg_nom - 0.10, vg_nom + 0.10, 0.001
        )


class LNA(Slave):

    def __init__(self, address, feeds=1):
        self.feeds = [Feed() for _ in range(feeds)]

        self.AD = 0
        self.EN = 0
        self.L_ON = 0
        self.R_ON = 0
        Slave.__init__(self, address)

    def get_data(self, cmd_id, extended, params):
        data = ''
        if len(params) != 3:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            elif data_type == DEF.DATA_TYPE_F32:
                if port_type == DEF.PORT_TYPE_AD24:
                    if port_number == DEF.PORT_NUMBER_00_07:
                        stage = int(self.AD / 3)
                        value = int(self.AD % 3)
                        en = max(self.EN - 1, 0)
                        if self.EN > 2:
                            en += 6
                        for i in range(4):
                            index = en + 2 * i
                            try:
                                self.feeds[index].random_walk(stage)
                                if value == 0:
                                    # VD
                                    data += utils.real_to_string(
                                        self.feeds[index].VDL[stage],
                                        little_endian=False
                                    )
                                    data += utils.real_to_string(
                                        self.feeds[index].VDR[stage],
                                        little_endian=False
                                    )
                                elif value == 1:
                                    # ID
                                    data += utils.real_to_string(
                                        self.feeds[index].IDL[stage],
                                        little_endian=False
                                    )
                                    data += utils.real_to_string(
                                        self.feeds[index].IDR[stage],
                                        little_endian=False
                                    )
                                elif value == 2:
                                    # VG
                                    data += utils.real_to_string(
                                        self.feeds[index].VGL[stage],
                                        little_endian=False
                                    )
                                    data += utils.real_to_string(
                                        self.feeds[index].VGR[stage],
                                        little_endian=False
                                    )
                            except IndexError:
                                data += '\x00' * 8
                        retval = DEF.CMD_ACK
                    else:
                        data += '\x00' * 32
                        retval = DEF.CMD_ACK
            else:
                key = (data_type, port_type, port_number)
                data += self.port_settings.get(key, '\x00')
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_GET_DATA if extended else DEF.CMD_ABBR_GET_DATA,
            cmd_id,
            retval
        )
        return [retval, data]

    def set_data(self, cmd_id, extended, params):
        retval = None
        if len(params) < 4:
            retval = DEF.CMD_ERR_FORM
        else:
            data_type, port_type, port_number = params[:3]
            port_setting = params[3:]
            if data_type not in DEF.DATA_TYPES:
                retval = DEF.CMD_ERR_DATA_TYPE
            elif port_type not in DEF.PORT_TYPES:
                retval = DEF.CMD_ERR_PORT_TYPE
            elif port_number not in DEF.PORT_NUMBERS:
                retval = DEF.CMD_ERR_PORT_NUMBER
            elif port_type == DEF.PORT_TYPE_DIO:
                if data_type == DEF.DATA_TYPE_B01:
                    if len(port_setting) != 1:
                        retval = DEF.CMD_ERR_DATA
                    elif port_number == DEF.PORT_NUMBER_08:
                        # Setting left LNAs
                        self.L_ON = ord(port_setting)
                        retval = DEF.CMD_ACK
                    elif port_number == DEF.PORT_NUMBER_09:
                        # Setting right LNAs
                        self.R_ON = ord(port_setting)
                        retval = DEF.CMD_ACK
                elif data_type == DEF.DATA_TYPE_U08:
                    if len(port_setting) != 1:
                        retval = DEF.CMD_ERR_DATA
                    if port_number == DEF.PORT_NUMBER_00_07:
                        port_setting = utils.string_to_binary(
                            port_setting,
                            little_endian=False
                        )
                        self.AD = int(port_setting[4:8], 2)
                        self.EN = int(port_setting[:4], 2)
                        retval = DEF.CMD_ACK
            if not retval:
                key = (data_type, port_type, port_number)
                self.port_settings[key] = port_setting
                retval = DEF.CMD_ACK
        self._set_last_cmd(
            DEF.CMD_EXT_SET_DATA if extended else DEF.CMD_ABBR_SET_DATA,
            cmd_id,
            retval
        )
        return retval
