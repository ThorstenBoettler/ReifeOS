# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_loop.py, opt/pi-ager/pi_ager_helper.py und
# opt/pi-ager/sensors/pi_ager_cl_sensor.py.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's original control code, the reference for the tests of steps 2.3 to 2.5.

Everything between the markers "(unverändert ...)" and "Ende" is copied from Pi-Ager
without any change; lines from inside ``doMainLoop`` are only indented less, because
they run in a function of their own here. That is why ruff skips this file. Only what
surrounds those blocks is new:

* stand-ins for Pi-Ager's modules: the database is a dict of config values and tables,
  the GPIO pins are a dict (active low, as in Pi-Ager), the logger does nothing, the
  messenger collects the events in :data:`events`, ``time.time()`` is
  :data:`current_time` and ``get_current_time()`` its whole seconds (as in Pi-Ager,
  ``int(time.time())``), and ``pi_ager_names`` turns ``xyz_key`` into ``"xyz"``;
* :func:`set_sensors` does what ``get_sensordata`` does with the values of the sensors
  (rounding, dew point and absolute humidity from the sensor class);
* :func:`start` is what Pi-Ager does before the first pass: ``set_system_starttime``
  and the start of ``doMainLoop``, which reads the timer and defrost settings and sets
  up the compressor check;
* :func:`run_pass` is the control part of one pass of ``doMainLoop``: the defrost check,
  reading the current of the compressor, reading the settings, the timers of the fans,
  UV light and light, the defrost cycle, the operating modes (with the compressor
  delay), humidifier and dehumidifier, UV light, light, circulation fan, exhaust fan
  and the compressor check.
  Call :func:`set_sensors` before it, and set ``current_values["temperature_meat4"]``
  to the current of the pass (``None``: no reading). In Pi-Ager both the defrost check
  and the compressor check see the values of the previous pass (the defrost check runs
  before the sensors are read, the current comes from the database before the pass
  writes it); ReifeOS uses the values of the current pass, and so does this harness.
  Meat probe 4 is a current sensor (type 18), ``defrost["active"]`` and
  ``current_check["current_check_active"]`` are 0 unless a test sets them;
* UV light and light: the switch control thread (``pi_ager_cl_switch_control.py``)
  copies the requested states to the pins; here reading the UV pin returns the
  requested state at once, as with ``switch_control_uv_light = 0`` (no switch).

Load a fresh copy for every run with ``tests/test_control_climate.py:load_reference``,
the module keeps its state in globals like Pi-Ager does.
"""

import datetime as _datetime
import math
import types
from collections import deque


class _Names:
    """pi_ager_names: every ``xyz_key`` is the config key ``"xyz"``."""

    relay_on = False  # active low: 0 V switches the relay on
    relay_off = True
    config_settings_table = "config"
    current_values_table = "current_values"
    humidifier_params_table = "humidifier_params"
    temperature_control_params_table = "temperature_control_params"
    sensorsecondtype_key = "secondsensortype"
    defrost_table = "config_defrost"
    defrost_active_field = "active"
    defrost_temperature_field = "temperature"
    defrost_cycle_hours_field = "cycle_hours"
    defrost_temp_limit_field = "temp_limit"
    defrost_circulate_air_field = "circulate_air"
    config_current_check_table = "config_current_check"
    current_check_active_field = "current_check_active"
    current_threshold_field = "current_threshold"
    repeat_event_cycle_field = "repeat_event_cycle"
    logspacer2 = "--"

    def __getattr__(self, name):
        if name.endswith("_key"):
            return name.removesuffix("_key")
        raise AttributeError(name)


pi_ager_names = _Names()

pi_ager_gpio_config = types.SimpleNamespace(
    gpio_heater=3,
    gpio_cooling_compressor=4,
    gpio_humidifier=18,
    gpio_exhausting_air=23,
    gpio_circulating_air=24,
    gpio_uv=25,
    gpio_light=8,
    gpio_dehumidifier=7,
)

config = {"meat4_sensortype": 18}
"""Pi-Ager's config table, key -> value."""
tables = {}
"""Pi-Ager's parameter tables, name -> rows as tuples (id, setpoint_temp, a, b)."""
current_values = {
    "status_uv_manual": 1,
    "status_light_manual": 0,
    "status_defrost": 0,
    "temperature_meat4": None,
}
"""The values of Pi-Ager's current_values table the loop reads."""
defrost = {"active": 0, "temperature": 4.0, "cycle_hours": 6, "temp_limit": 8.0, "circulate_air": 1}
"""Pi-Ager's config_defrost row."""
current_check = {"current_check_active": 0, "current_threshold": 1.0, "repeat_event_cycle": 15}
"""Pi-Ager's config_current_check row."""
events = []
"""The names of the events the loop handed to the messenger."""
current_time = 0
status_pi_ager = 1
pins = {pin: pi_ager_names.relay_off for pin in vars(pi_ager_gpio_config).values()}

globals = types.SimpleNamespace(
    hands_off_light_switch=False,
    switch_control_uv_light=0,
    switch_control_light=0,
    requested_state_uv_light=pi_ager_names.relay_off,
    requested_state_light=pi_ager_names.relay_off,
)
"""Pi-Ager's globals module after globals.init()."""

pi_ager_init = types.SimpleNamespace()
"""The start times Pi-Ager keeps in pi_ager_init, set by :func:`start`."""


class _Datetime(_datetime.datetime):
    """datetime.datetime whose now() is the local time of ``current_time``."""

    @classmethod
    def now(cls, tz=None):
        return _datetime.datetime.fromtimestamp(current_time, tz)


datetime = types.SimpleNamespace(datetime=_Datetime)


class _Gpio:
    def input(self, pin):
        if pin == pi_ager_gpio_config.gpio_uv:  # what the switch control thread sets
            return globals.requested_state_uv_light
        if pin == pi_ager_gpio_config.gpio_light:
            return globals.requested_state_light
        return pins[pin]

    def output(self, pin, value):
        pins[pin] = value


gpio = _Gpio()


class _Database:
    def get_table_value(self, table, key):
        if table == "current_values":
            return current_values[key]
        assert table == "config", table
        return config[key]

    def update_table_val(self, table, key, value):
        assert table == "config", table
        config[key] = value

    def get_current(self, table, all_rows):
        return tables[table]

    def get_table_value_from_field(self, table, field):
        assert table == "config_defrost", table
        return defrost[field]

    def get_table_row(self, table, row_id):
        assert (table, row_id) == ("config_current_check", 1), (table, row_id)
        return current_check

    def get_current_time(self):
        return int(current_time)  # pi_ager_database.get_current_time: int(time.time())

    def get_status_uv_manual(self):
        return current_values["status_uv_manual"]

    def get_status_light_manual(self):
        return current_values["status_light_manual"]

    def write_current_value(self, key, value):
        pass


pi_ager_database = _Database()


class _Logger:
    def debug(self, *args):
        pass

    def info(self, *args):
        pass


class _LoggerFactory:
    @staticmethod
    def get_instance():
        return _Logger()


cl_fact_logger = _LoggerFactory()


class _Messenger:
    def handle_event(self, event):
        events.append(event)


class cl_fact_logic_messenger:
    @staticmethod
    def get_instance():
        return _Messenger()


time = types.SimpleNamespace(time=lambda: current_time)
second_sensor_name = "disabled"


class _SecondSensorType:
    def get_sensor_type_ui(self):
        return second_sensor_name


class _SecondSensorTypeFactory:
    @staticmethod
    def get_instance():
        return _SecondSensorType()


cl_fact_second_sensor_type = _SecondSensorTypeFactory()


def _(text):
    return text


defrost_status = False
logstring = ""

# status variables of doMainLoop (initial values from lines 1358-1375)
status_exhaust_fan = False
status_exhaust_air = False
status_exhaust_air_timer = False
status_humidifier = False
status_dehumidifier = False
status_circulating_air = False
last_humidity_check_state = False
sensor_temperature = None
sensor_humidity = None
sensor_dewpoint = None
sensor_humidity_abs = None
second_sensor_temperature = None
second_sensor_humidity = None
second_sensor_dewpoint = None
second_sensor_humidity_abs = None


class _Sensor:
# --- sensors/pi_ager_cl_sensor.py, Zeilen 64-89 (unverändert) ---
    def get_dewpoint(self, temperature, humidity):
#        cl_fact_logger.get_instance().debug(cl_fact_logger.get_instance().me())
        if humidity == 0:
            humidity = 1
        if (temperature >= 0):
            a = 7.5
            b = 237.3
        elif (temperature < 0 and temperature > -4):
            a = 7.6
            b = 240.7
        elif (temperature <= -4):
            a = 9.5
            b = 265.5

        R = 8314.3  #R* = 8314.3 J/(kmol*K) (universelle Gaskonstante)
        mw = 18.016 #mw = 18.016 "kg/kmol (Molekulargewicht des Wasserdampfes)
        temperature_kelvin = temperature + 273.15
        SDD = 6.1078 * 10**((a*temperature)/(b+temperature))
        DD = humidity/100 * SDD
        v = math.log10(DD/6.1078)
        self._temperature_dewpoint = round(b*v/(a-v), 2)
        self._humidity_absolute = round(10**5 * mw/R * DD/temperature_kelvin, 2)
        cl_fact_logger.get_instance().debug("Calculated DewPoint for Temp %.2f C and Hum %.2f is %.2f, HumAbs is %.2f grams/m³" % (temperature,humidity,self._temperature_dewpoint, self._humidity_absolute))

        calculated_dewpoint = (self._temperature_dewpoint, self._humidity_absolute)
        return(calculated_dewpoint)
# --- Ende sensors/pi_ager_cl_sensor.py, Zeilen 64-89 ---


def set_sensors(temperature, humidity, external_temperature=None, external_humidity=None):
    """What get_sensordata and the start of the loop do with the sensor values."""
    global sensor_temperature, sensor_humidity, sensor_dewpoint, sensor_humidity_abs
    global second_sensor_temperature, second_sensor_humidity
    global second_sensor_dewpoint, second_sensor_humidity_abs
    sensor_dewpoint, sensor_humidity_abs = _Sensor().get_dewpoint(temperature, humidity)
    sensor_temperature = round(temperature, 2)
    sensor_humidity = round(humidity, 2)
    if external_temperature is None:
        second_sensor_temperature = second_sensor_humidity = None
        second_sensor_dewpoint = second_sensor_humidity_abs = None
    else:
        second_sensor_dewpoint, second_sensor_humidity_abs = _Sensor().get_dewpoint(
            external_temperature, external_humidity
        )
        second_sensor_temperature = round(external_temperature, 2)
        second_sensor_humidity = round(external_humidity, 2)


# --- pi_ager_loop.py, Zeilen 258-379 (unverändert) ---
def control_heater(relay_state):
    """
    setting gpio for heater
    """
    global defrost_status
    if not defrost_status:
        gpio.output(pi_ager_gpio_config.gpio_heater, relay_state)

def control_cooling_compressor(relay_state):
    """
    setting gpio for cooler
    """
    global defrost_status
    if not defrost_status:
        gpio.output(pi_ager_gpio_config.gpio_cooling_compressor, relay_state)

def control_circulating_air(relay_state):
    """
    setting gpio for circulation air
    """
    global defrost_status
    if not defrost_status:
        gpio.output(pi_ager_gpio_config.gpio_circulating_air, relay_state)

def switch_light(relay_state):
    """
    setting gpio for light
    """
    if not globals.hands_off_light_switch:
        #set_gpio_value(pi_ager_gpio_config.gpio_light, relay_state)
        globals.requested_state_light = relay_state
        # cl_fact_logger.get_instance().info(f"switch light state = {relay_state}")

def switch_uv_light(relay_state):
    """
    setting gpio for uv_light
    """
    # if globals.switch_control_uv_light == 0:
        # set_gpio_value(pi_ager_gpio_config.gpio_uv, relay_state)
    globals.requested_state_uv_light = relay_state

def get_global_switch_setting():
    globals.switch_control_light = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_control_light_key))
    globals.switch_control_uv_light = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_control_uv_light_key))

def control_defrost():
    """
    control defrost process
    """
    global defrost_status
    global status_pi_ager
    global defrost_cycle_elapsed
    global sensor_temperature

    if (status_pi_ager == 0):
        if (defrost_status == 1):
            cl_fact_logger.get_instance().info(_('defrost process stopped'))
            cl_fact_logic_messenger().get_instance().handle_event('Defrost_stopped')
        defrost_status = 0
        defrost_cycle_elapsed = False
        pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 0)
        return

    defrost_active = int(pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_active_field))
    if (defrost_active == 0):
        if (defrost_status == 1):
            cl_fact_logger.get_instance().info(_('defrost process stopped'))
            cl_fact_logic_messenger().get_instance().handle_event('Defrost_stopped')
        defrost_status = 0
        defrost_cycle_elapsed = False
        pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 0)
        return

# check if setpoint temperature greater than defrost_temp_limit, then stop defrost cycle
    defrost_temp_limit =  pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_temp_limit_field)  # defrost temperature limit
    setpoint_temperature = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)    # setpoint temperature
    if (setpoint_temperature >= defrost_temp_limit):
        if (defrost_status == 1):
            cl_fact_logger.get_instance().info(_('defrost process stopped'))
            cl_fact_logic_messenger().get_instance().handle_event('Defrost_stopped')
        defrost_status = 0
        defrost_cycle_elapsed = False
        pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 0)
        return

    if (defrost_cycle_elapsed == False):
        if (defrost_status == 1):
            cl_fact_logger.get_instance().info(_('defrost process stopped'))
            cl_fact_logic_messenger().get_instance().handle_event('Defrost_stopped')
        defrost_status = 0
        pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 0)
        return

    #  here defrost cycle elapsed and defrost is active and status_pi_ager is True: check if control can be taken over
    defrost_temperature = pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_temperature_field)     # defrost temperature offset
    defrost_temperature += pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)        # absolute value defrost temperature = offset + setpoint_temperature
    if (sensor_temperature == None):    # check on valid temperature
        return
    if (sensor_temperature >= defrost_temperature): # can now finish defrost
        if (defrost_status == 1):
            cl_fact_logger.get_instance().info(_('defrost process stopped'))
            cl_fact_logic_messenger().get_instance().handle_event('Defrost_stopped')
        defrost_status = 0
        pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 0)
        defrost_cycle_elapsed = False
        cl_fact_logger.get_instance().debug('defrost finished')
        return

    # here set defrost_status to 1,  turn on circulation air, turn on heater, turn off cooler: defrost now active
    if (defrost_status == 0):
        cl_fact_logger.get_instance().info(_('defrost process started'))
        cl_fact_logic_messenger().get_instance().handle_event('Defrost_started')
    defrost_status = 1
    pi_ager_database.write_current_value(pi_ager_names.status_defrost_key, 1)
    gpio.output(pi_ager_gpio_config.gpio_heater, pi_ager_names.relay_on)
    gpio.output(pi_ager_gpio_config.gpio_cooling_compressor, pi_ager_names.relay_off)
    circulate_air = int(pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_circulate_air_field))
    if (circulate_air == 1):
        gpio.output(pi_ager_gpio_config.gpio_circulating_air, pi_ager_names.relay_on)
    else:
        gpio.output(pi_ager_gpio_config.gpio_circulating_air, pi_ager_names.relay_off)
    cl_fact_logger.get_instance().debug('defrost in progress')
# --- Ende pi_ager_loop.py, Zeilen 258-379 ---

# --- pi_ager_loop.py, Zeilen 621-710 (unverändert) ---
def invoke_off_failure_event(repeat_event_cycle):
    global next_start_time_off_failure
    global cooler_failure_off_repeat_counter

    current_time = time.time()
    if cooler_failure_off_repeat_counter == False:
        cooler_failure_off_repeat_counter = True
        cl_fact_logic_messenger().get_instance().handle_event('cooler_turned_off_failure')
        next_start_time_off_failure = current_time + repeat_event_cycle # every n seconds repeat event
    else:
        if (current_time >= next_start_time_off_failure):
            next_start_time_off_failure = current_time + repeat_event_cycle
            cl_fact_logic_messenger().get_instance().handle_event('cooler_turned_off_failure')

def invoke_on_failure_event(repeat_event_cycle):
    global next_start_time_on_failure
    global cooler_failure_on_repeat_counter

    current_time = time.time()
    if cooler_failure_on_repeat_counter == False:
        cooler_failure_on_repeat_counter = True
        cl_fact_logic_messenger().get_instance().handle_event('cooler_turned_on_failure')
        next_start_time_on_failure = current_time + repeat_event_cycle # every n seconds repeat event
    else:
        if (current_time >= next_start_time_on_failure):
            next_start_time_on_failure = current_time + repeat_event_cycle
            cl_fact_logic_messenger().get_instance().handle_event('cooler_turned_on_failure')

#-----------------------------------------------------
last_ac_current = None

def generate_cooler_failure_events():
    global cooler_failure_off_repeat_counter
    global cooler_failure_on_repeat_counter
    global cooler_state_fifo
    global cooler_state_fifo_maxlen
    global last_ac_current

    # with each measure cycle update cooler state fifo, relais = off -> -1, relais = on -> +1
    cooler_pio_status = gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) # false --> relay_on, true --> relay_off
    if (cooler_pio_status == True): # relais off
        cooler_state_fifo.appendleft( -1 )
    else:
        cooler_state_fifo.appendleft( 1 )

    if (last_ac_current == None):
        cooler_state_fifo.clear()
        return

    meat4_sensortype = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.meat4_sensortype_key))
    if (meat4_sensortype != 18):    # must be ac current sensor
        cooler_state_fifo.clear()
        return

    current_check_row = pi_ager_database.get_table_row(pi_ager_names.config_current_check_table, 1)
    status_current_check = current_check_row[pi_ager_names.current_check_active_field]

    if (status_current_check == 0): # current check must be enabled
        cooler_failure_off_repeat_counter = False
        cooler_failure_on_repeat_counter = False
        cooler_state_fifo.clear()
        return

    current_threshold = current_check_row[pi_ager_names.current_threshold_field]
    repeat_event_cycle = current_check_row[pi_ager_names.repeat_event_cycle_field] * 60     # convert to seconds
    ac_current = last_ac_current
    # cl_fact_logger.get_instance().info(f"cooler check parameter : status = {status_current_check}, threshold = {current_threshold}, repeat cycle = {repeat_event_cycle}")

    sum_of_states = sum(cooler_state_fifo)
    # check on cooler turned off for cooler_state_fifo_maxlen states
    if (sum_of_states == -cooler_state_fifo_maxlen):
        if (ac_current > current_threshold):
            # cl_fact_logger.get_instance().info(f"cooler should be turned off but is not. AC current is {ac_current} A")
            invoke_off_failure_event(repeat_event_cycle)
            return
        else:
            cooler_failure_off_repeat_counter = False
    else:
        cooler_failure_off_repeat_counter = False

    # check on cooler turned on for cooler_state_fifo_maxlen states
    if (sum_of_states == cooler_state_fifo_maxlen):
        if (ac_current <= current_threshold):
            # cl_fact_logger.get_instance().info(f"cooler should be turned on but is not. AC current is {ac_current} A")
            invoke_on_failure_event(repeat_event_cycle)
            return
        else:
            cooler_failure_on_repeat_counter = False
    else:
        cooler_failure_on_repeat_counter = False
# --- Ende pi_ager_loop.py, Zeilen 621-710 ---

# --- pi_ager_loop.py, Zeilen 868-971 (unverändert) ---
humidifier_block_timer_running = False
humidifier_block_starttime = 0
last_cooler_state = False

def generate_humidifier_block(mode):
    global humidifier_block_timer_running
    global humidifier_block_starttime
    global last_cooler_state

    current_cooler_state = not gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) # if false, compressor is on
    if (mode == 0):     # humidifier disabled, track cooler state and do nothing else
        humidifier_block_timer_running = False
        last_cooler_state = current_cooler_state
        return False

    block_time = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.delay_humidify_key))        # minutes

    if (current_cooler_state == True):      # block humidifier
        last_cooler_state = current_cooler_state
        humidifier_block_timer_running = False
        return True

    elif (current_cooler_state == False and last_cooler_state == True):   # cooler state changed, cooler turned off, start now timer
        if (block_time == 0):
            humidifier_block_timer_running = False
            last_cooler_state = current_cooler_state
            return False     # unblock humidifier
        else:
            humidifier_block_starttime = pi_ager_database.get_current_time()
            humidifier_block_timer_running = True
            last_cooler_state = current_cooler_state
            return True     # block humidifier

    elif (current_cooler_state == False and last_cooler_state == False):   # cooler state not changed, check if timer running
        if (humidifier_block_timer_running == True):
            if (pi_ager_database.get_current_time() >= humidifier_block_starttime + block_time * 60):    # convert minutes to seconds, wait for delay reached
                humidifier_block_timer_running = False
                last_cooler_state = current_cooler_state
                return False        # unblock
            else:
                last_cooler_state = current_cooler_state
                return True                                 # block is still active
        else:
            last_cooler_state = current_cooler_state
            return False                                    # unblock, timer not running

#-------------------------------------------------------------------------------------------


#--------------------------------------------------------------------------------------------
# Keeps dehumidifier active additional delay time when dehumidifier control decides to turn off
# dehumidifier, when dehumidifier status was turned on before. This works only with dry-aging
# mode = 4 (Auto mode with humidify and dehumidify).
#
# return True, when delay timer is running, else return False
#--------------------------------------------------------------------------------------------
dehumidifier_delay_starttime = 0
last_dehumidifier_state = False
dehumidifier_delay_state_machine = 0

def generate_dehumidifier_delay(mode):
    global dehumidifier_delay_starttime
    global last_dehumidifier_state
    global status_dehumidifier
    global dehumidifier_delay_state_machine

    # track and check if delay changed by user
    dehumidifier_turn_off_delay = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_turn_off_delay_key))        # minutes
    # cl_fact_logger.get_instance().info('turn off delay : ' + str( dehumidifier_turn_off_delay ))

    if (mode != 4):     # dehumidifier disabled, track dehumidifier state and do nothing else
        last_dehumidifier_state = status_dehumidifier
        dehumidifier_delay_state_machine = 0
        delay_changed = False
        return False

    match dehumidifier_delay_state_machine:
        case 0:     # wait for dehumidifier intents to turn off
            # cl_fact_logger.get_instance().info('dehumidifier state 0. status_dehumidifier: ' + str(status_dehumidifier) + ' last: ' + str(last_dehumidifier_state))
            if (status_dehumidifier == False and last_dehumidifier_state == True):   # dehumidifier state changed, dehumidifier turned off, start now timer
                if (dehumidifier_turn_off_delay == 0):
                    last_dehumidifier_state = status_dehumidifier
                    return False     # do not keep active dehumidifier
                else:
                    dehumidifier_delay_starttime = pi_ager_database.get_current_time()
                    last_dehumidifier_state = status_dehumidifier
                    dehumidifier_delay_state_machine = 1
                    return True
            else:
                last_dehumidifier_state = status_dehumidifier
                return False

        case 1:   # here continue waiting for delay counts down
            # cl_fact_logger.get_instance().info('dehumidifier state 1')
            last_dehumidifier_state = status_dehumidifier
            if (pi_ager_database.get_current_time() >= dehumidifier_delay_starttime + dehumidifier_turn_off_delay * 60):    # convert minutes to seconds, wait for delay reached
                dehumidifier_delay_state_machine = 0
                return False
            else:
                return True                                 # delay timer is still active


#-------------------------------------------------------------------------------------------

# --- Ende pi_ager_loop.py, Zeilen 868-971 ---

# --- pi_ager_loop.py, Zeilen 1018-1099 (unverändert) ---
cooler_delay_timer_running = False
cooler_delay_starttime = 0

def delay_cooling_compressor(  level ):
    """
    when cooling compressor should turned off then next turn-on request will be delayed
    level false == relay_on == cooler active
    """
    global cooler_delay_timer_running
    global cooler_delay_starttime

    # if compressor is currently on and new request (level) should turn off compressor
    current_state = gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) # if false, compressor is on
    delay_cooler = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.delay_cooler_key))

    if (delay_cooler == 0):    # stop timer if running
        if (cooler_delay_timer_running == True):
            cooler_delay_timer_running = False

        control_cooling_compressor(level)
        return

    if (current_state == False and level == True and cooler_delay_timer_running == False):  # start timer
        cooler_delay_starttime = pi_ager_database.get_current_time()
        cooler_delay_timer_running = True
        control_cooling_compressor(level)       # turn off cooler
#        cl_fact_logger.get_instance().info('cooling compressor delay timer started')

    if (cooler_delay_timer_running == True):    # check if timer finished
        if (pi_ager_database.get_current_time() >= cooler_delay_starttime + delay_cooler):
            cooler_delay_timer_running = False
#            cl_fact_logger.get_instance().info('cooling compressor delay timer ended')

    if (cooler_delay_timer_running == False):
        control_cooling_compressor(level)
#    cl_fact_logger.get_instance().info('delay_cooling_compressor function finished')

def check_int_ext_humidity():
    """
    Check difference between internal and external abs. humidity.
    If external abs. humidity is greater than internal abs. humidity and if abs. humidity check is enabled
    return True, means: turn off fan
    """
    global second_sensor_dewpoint       #  Gerechneter Taupunkt externer Sensor
    global second_sensor_humidity_abs   #  absolute Feuchte externer Sensor
    global sensor_dewpoint              #  Gerechneter Taupunkt interner Sensor
    global sensor_humidity_abs          #  absolute Feuchte interner Sensor
    global last_humidity_check_state    #

    humidity_check_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.humidity_check_hysteresis_key)

    # check if we have a second sensor
    second_sensorname = cl_fact_second_sensor_type.get_instance().get_sensor_type_ui()
    # check if dewpoint_check is enabled
    dewpoint_check = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dewpoint_check_key))
    # cl_fact_logger.get_instance().debug('Second sensor name : ' + second_sensorname)
    # cl_fact_logger.get_instance().debug('dewpoint_check flag : ' + str(dewpoint_check))
    # cl_fact_logger.get_instance().debug('hum_abs_ext : ' + str(second_sensor_humidity_abs))
    # cl_fact_logger.get_instance().debug('hum_abs_int : ' + str(sensor_humidity_abs))

    if (dewpoint_check == 0):
        # cl_fact_logger.get_instance().debug('check_int_ext_humidity determins fan untouched ')
        last_humidity_check_state = False
        pi_ager_database.write_current_value(pi_ager_names.status_humidity_check_key, 0)
        return last_humidity_check_state # if check is turned off, normal mode is allowed, exhaust fan can be turned on or off

    if second_sensorname != 'disabled' and second_sensor_humidity_abs != None:
        # cl_fact_logger.get_instance().debug('in check_int_ext_humidity')
        # if second_sensor_humidity_abs >= (sensor_humidity_abs + humidity_check_hysteresis/2.0):
        if second_sensor_humidity_abs >= sensor_humidity_abs:
            cl_fact_logger.get_instance().debug('check_int_ext_humidity determins fan off ')
            pi_ager_database.write_current_value(pi_ager_names.status_humidity_check_key, 1)
            last_humidity_check_state = True    # exhaust fan off

        # if second_sensor_humidity_abs <= (sensor_humidity_abs - humidity_check_hysteresis/2.0):
        if second_sensor_humidity_abs <= (sensor_humidity_abs - humidity_check_hysteresis):
            cl_fact_logger.get_instance().debug('check_int_ext_humidity determins fan untouched ')
            pi_ager_database.write_current_value(pi_ager_names.status_humidity_check_key, 0)
            last_humidity_check_state = False    # exhaust fan untouched

    return last_humidity_check_state

# --- Ende pi_ager_loop.py, Zeilen 1018-1099 ---

# --- pi_ager_loop.py, Zeilen 1108-1215 (unverändert) ---
def simple_cooler_temperature_control():
    # simple 2-point temperature control for cooler, always use primary temperature control hysteresis
    global sensor_temperature
    global setpoint_temperature
    global switch_on_cooling_compressor
    global switch_off_cooling_compressor
    global cooling_hysteresis_offset        # should be positiv

    # check if cooler must be set on or off
    if sensor_temperature >= setpoint_temperature + switch_on_cooling_compressor + cooling_hysteresis_offset:
        delay_cooling_compressor( pi_ager_names.relay_on)      # Kuehlung ein
    if sensor_temperature <= setpoint_temperature + switch_off_cooling_compressor + cooling_hysteresis_offset:
        delay_cooling_compressor( pi_ager_names.relay_off)     # Kuehlung aus

def simple_heater_temperature_control():
    # simple 2-point temperature control for heater, always use primary hysteresis for heater, but use heating hysteresis offset
    global sensor_temperature
    global setpoint_temperature
    global switch_on_cooling_compressor
    global switch_off_cooling_compressor
    global heating_hysteresis_offset    # should be negativ

    # check if heater must be set on or off
    if sensor_temperature <= setpoint_temperature - switch_on_cooling_compressor + heating_hysteresis_offset:
        control_heater(pi_ager_names.relay_on)
    if sensor_temperature >= setpoint_temperature - switch_off_cooling_compressor + heating_hysteresis_offset:
        control_heater(pi_ager_names.relay_off)

def auto_temperature_control():
    # Automatic 2-point temperature control with 2 actuators, one for cooling and one for heating
    # If an external temperature sensor is available, it will be included into the control algorithm
    global sensor_temperature
    global setpoint_temperature
    global second_sensor_temperature
    global cooling_hysteresis_offset
    global heating_hysteresis_offset

    cooling_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.cooling_hysteresis_key)    # primary hysteresis
    heating_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.heating_hysteresis_key)    # secondary hysteresis

    # check if an external sensor exists and if so check if external temperature is greater than setpoint temperature:
    # then activate cooling algorithm. If no external sensor is available, assume cooling cabinet as default
    if (second_sensor_temperature == None or second_sensor_temperature > setpoint_temperature):     # take primary hysteresis value for cooler
        switch_on_cooling_compressor = cooling_hysteresis/2
        switch_off_cooling_compressor = -cooling_hysteresis/2
        switch_on_heater = heating_hysteresis/2
        switch_off_heater = -heating_hysteresis/2
    else:   # activate heating alhorithm by exchanging primary and secondary hysteresis values so that heater operates with primary hysteresis
        switch_on_cooling_compressor = heating_hysteresis/2
        switch_off_cooling_compressor = -heating_hysteresis/2
        switch_on_heater = cooling_hysteresis/2
        switch_off_heater = -cooling_hysteresis/2

    # check if cooler or heater must be set on or off
    if (sensor_temperature <= setpoint_temperature + switch_off_cooling_compressor + cooling_hysteresis_offset) or (sensor_temperature <= setpoint_temperature + heating_hysteresis_offset + switch_off_heater):
        delay_cooling_compressor( pi_ager_names.relay_off)                          # Kuehlung aus
    if (sensor_temperature >= setpoint_temperature - switch_off_heater + heating_hysteresis_offset) or (sensor_temperature >= setpoint_temperature - switch_off_cooling_compressor + cooling_hysteresis_offset):
        control_heater(pi_ager_names.relay_off)                                     # Heizung aus

    if (sensor_temperature >= setpoint_temperature + switch_on_cooling_compressor + cooling_hysteresis_offset): # or (sensor_temperature >= setpoint_temperature + switch_on_heater):
        delay_cooling_compressor( pi_ager_names.relay_on)                           # Kuehlung ein
        if gpio.input(pi_ager_gpio_config.gpio_heater) == False:                    # only if heater is on, turn off heater
            control_heater(pi_ager_names.relay_off)

    if (sensor_temperature <= setpoint_temperature - switch_on_heater + heating_hysteresis_offset): # or (sensor_temperature <= setpoint_temperature - switch_on_cooling_compressor ):
        control_heater(pi_ager_names.relay_on)                                      # Heizung ein
        if gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) == False:        # only if cooler is on, turn off cooler
            delay_cooling_compressor( pi_ager_names.relay_off)                      # Kuehlung aus

def eval_switch_on_humidity( setpoint_humidity, humidifier_hysteresis, hysteresis_offset ) :
    hum_temp = setpoint_humidity - humidifier_hysteresis/2.0 + hysteresis_offset
    return hum_temp if hum_temp > 0 else 0

def eval_switch_off_humidity( setpoint_humidity, humidifier_hysteresis, hysteresis_offset, saturation_point ) :
    hum_temp = setpoint_humidity + humidifier_hysteresis/2.0 + hysteresis_offset
    hum_max = saturation_point - 1        # do not allow values greater saturation point - 1% !
    return hum_max if hum_temp > hum_max else hum_temp

def eval_switch_on_dehumidity( setpoint_humidity, dehumidifier_hysteresis, hysteresis_offset, saturation_point ) :
    hum_temp = setpoint_humidity + dehumidifier_hysteresis/2.0 + hysteresis_offset
    hum_max = saturation_point - 1
    return hum_max if hum_temp > hum_max else hum_temp

def eval_switch_off_dehumidity( setpoint_humidity, dehumidifier_hysteresis, hysteresis_offset ) :
    hum_temp = setpoint_humidity - dehumidifier_hysteresis/2.0 + hysteresis_offset
    return hum_temp if hum_temp > 0 else 0

def simple_humidity_control():
    """
    control humidifier only
    """
    global setpoint_humidity
    global humidifier_hysteresis
    global humidifier_hysteresis_offset
    global sensor_humidity
    global saturation_point
    global status_humidifier

    humidity_low = eval_switch_on_humidity( setpoint_humidity, humidifier_hysteresis, humidifier_hysteresis_offset )
    if sensor_humidity <= humidity_low:
        status_humidifier = True

    humidity_high = eval_switch_off_humidity( setpoint_humidity, humidifier_hysteresis, humidifier_hysteresis_offset, saturation_point )
    if sensor_humidity >= humidity_high:
        status_humidifier = False

    # cl_fact_logger.get_instance().info("simple_humidity_control : status_humidifier = " + str(status_humidifier) + ".")

# --- Ende pi_ager_loop.py, Zeilen 1108-1215 ---


def start(now):
    """What Pi-Ager does before the first pass, at the time ``now``."""
    global current_time
    current_time = now
    # pi_ager_init.set_system_starttime(): system_starttime=int(time.time())
    for name in (
        "system_starttime", "circulation_air_start", "exhaust_air_start", "uv_starttime",
        "uv_stoptime", "light_starttime", "light_stoptime", "defrost_cycle_start",
    ):
        setattr(pi_ager_init, name, int(now))
    _init_loop()


def _init_loop():
    """The part of doMainLoop before the loop: timer and defrost settings, compressor check."""
    global uv_period, uv_duration, uv_modus, switch_on_uv_hour, switch_on_uv_minute
    global uv_settings_changed, light_period, light_duration, light_modus
    global switch_on_light_hour, switch_on_light_minute, light_settings_changed
    global exhaust_air_period, exhaust_air_duration, circulation_air_period
    global circulation_air_duration, defrost_cycle_seconds, defrost_cycle_elapsed
    global defrost_status, cooler_failure_off_repeat_counter, cooler_failure_on_repeat_counter
    global next_start_time_off_failure, next_start_time_on_failure
    global cooler_state_fifo, cooler_state_fifo_maxlen

# --- pi_ager_loop.py, Zeilen 1380-1393 (unverändert) ---
    # Here init uv_period and light_period to detect change in loop
    uv_period = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_period_key))
    uv_duration = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_duration_key))
    uv_modus = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_modus_key))
    switch_on_uv_hour = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_uv_hour_key))
    switch_on_uv_minute = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_uv_minute_key))
    uv_settings_changed = True

    light_period = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_period_key))
    light_duration = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_duration_key))
    light_modus = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_modus_key))
    switch_on_light_hour = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_light_hour_key))
    switch_on_light_minute = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_light_minute_key))
    light_settings_changed = True
# --- Ende pi_ager_loop.py, Zeilen 1380-1393 ---
# --- pi_ager_loop.py, Zeilen 1410-1427 (unverändert) ---
    # init settings to detect change
    exhaust_air_period = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.exhaust_air_period_key))
    exhaust_air_duration = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.exhaust_air_duration_key))
    circulation_air_period = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.circulation_air_period_key))
    circulation_air_duration = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.circulation_air_duration_key))

    defrost_status = int(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_defrost_key))
    defrost_cycle_seconds = int(pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_cycle_hours_field)) * 3600
    defrost_cycle_elapsed = False

    cooler_failure_off_repeat_counter = False
    cooler_failure_on_repeat_counter = False
    next_start_time_off_failure = 0
    next_start_time_on_failure = 0

    state_list = []
    cooler_state_fifo_maxlen = 3                                         # number of cycles to store in fifo
    cooler_state_fifo  = deque(state_list, cooler_state_fifo_maxlen)     # cooler relais states, initially empty
# --- Ende pi_ager_loop.py, Zeilen 1410-1427 ---


def run_pass():
    """The control part of one pass of doMainLoop."""
    global modus, setpoint_temperature, setpoint_humidity
    global cooling_hysteresis, heating_hysteresis
    global cooling_hysteresis_offset, heating_hysteresis_offset
    global switch_on_cooling_compressor, switch_off_cooling_compressor
    global switch_on_heater, switch_off_heater
    global humidifier_hysteresis, dehumidifier_hysteresis
    global humidifier_hysteresis_offset, dehumidifier_hysteresis_offset
    global saturation_point, dehumidifier_modus, last_humidity_check_state
    global status_exhaust_fan, status_dehumidifier, status_humidifier
    global block_humidifier, keep_dehumidifier_active, status_circulating_air
    global check_result, status_exhaust_air, humidity_high, humidity_low, logstring
    global uv_period, uv_duration, uv_modus, switch_on_uv_hour, switch_on_uv_minute
    global uv_settings_changed, light_period, light_duration, light_modus
    global switch_on_light_hour, switch_on_light_minute, light_settings_changed
    global exhaust_air_period, exhaust_air_duration, circulation_air_period
    global circulation_air_duration, defrost_cycle_seconds, defrost_cycle_elapsed
    global status_exhaust_air_timer, status_uv, status_light, last_ac_current
    logstring = ""  # Pi-Ager starts it anew in every pass

# --- pi_ager_loop.py, Zeilen 1460-1461 (unverändert, 8 Leerzeichen weniger eingerückt) ---
    # control defrost process
    control_defrost()
# --- Ende pi_ager_loop.py, Zeilen 1460-1461 ---
# --- pi_ager_loop.py, Zeilen 1478-1478 (unverändert, 8 Leerzeichen weniger eingerückt) ---
    last_ac_current = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_meat4_key)
# --- Ende pi_ager_loop.py, Zeilen 1478-1478 ---
# --- pi_ager_loop.py, Zeilen 1521-1602 (unverändert, 12 Leerzeichen weniger eingerückt) ---
    modus = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.modus_key)

    setpoint_temperature = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)
    setpoint_humidity = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key))

    circulation_air_period_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.circulation_air_period_key))
    circulation_air_duration_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.circulation_air_duration_key))

    exhaust_air_period_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.exhaust_air_period_key))
    exhaust_air_duration_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.exhaust_air_duration_key))
    defrost_cycle_seconds_temp = int(pi_ager_database.get_table_value_from_field(pi_ager_names.defrost_table, pi_ager_names.defrost_cycle_hours_field)) * 3600

    cooling_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.cooling_hysteresis_key)
    heating_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.heating_hysteresis_key)
    cooling_hysteresis_offset = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.cooling_hysteresis_offset_key)
    heating_hysteresis_offset = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.heating_hysteresis_offset_key)
    switch_on_cooling_compressor = cooling_hysteresis/2
    switch_off_cooling_compressor = -cooling_hysteresis/2
    switch_on_heater = heating_hysteresis/2
    switch_off_heater = -heating_hysteresis/2

    humidifier_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.humidifier_hysteresis_key)
    dehumidifier_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_hysteresis_key)
    humidifier_hysteresis_offset = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.humidifier_hysteresis_offset_key)
    dehumidifier_hysteresis_offset = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_hysteresis_offset_key)
    saturation_point = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.saturation_point_key)

    uv_modus_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_modus_key))
    switch_on_uv_hour_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_uv_hour_key))
    switch_on_uv_minute_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_uv_minute_key))
    uv_duration_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_duration_key))
    uv_period_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_period_key))
    uv_check = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.uv_check_key))

    current_time = pi_ager_database.get_current_time()

    # check if uv settings changed
    if (uv_period_temp != uv_period or uv_duration_temp != uv_duration or uv_modus_temp != uv_modus or switch_on_uv_hour_temp != switch_on_uv_hour or switch_on_uv_minute_temp != switch_on_uv_minute):
        uv_period = uv_period_temp
        uv_modus = uv_modus_temp
        uv_duration = uv_duration_temp
        switch_on_uv_hour = switch_on_uv_hour_temp
        switch_on_uv_minute = switch_on_uv_minute_temp
        pi_ager_init.uv_starttime = current_time
        pi_ager_init.uv_stoptime = pi_ager_init.uv_starttime + uv_duration
        uv_settings_changed = True

    # check if exhaust_air period or duration changed
    if (exhaust_air_period_temp != exhaust_air_period or exhaust_air_duration_temp != exhaust_air_duration):
        exhaust_air_period = exhaust_air_period_temp
        exhaust_air_duration = exhaust_air_duration_temp
        pi_ager_init.exhaust_air_start = current_time   # Timer-Timestamp aktualisiert

    # check if circulation_air period or duration changed
    if (circulation_air_period_temp != circulation_air_period or circulation_air_duration_temp != circulation_air_duration):
        circulation_air_period = circulation_air_period_temp
        circulation_air_duration = circulation_air_duration_temp
        pi_ager_init.circulation_air_start = current_time   # Timer-Timestamp aktualisiert

    # check if defrost_cycle_seconds changed
    if (defrost_cycle_seconds_temp != defrost_cycle_seconds):
        defrost_cycle_seconds = defrost_cycle_seconds_temp
        pi_ager_init.defrost_cycle_start = current_time   # Timer-Timestamp aktualisiert

    light_modus_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_modus_key))
    switch_on_light_hour_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_light_hour_key))
    switch_on_light_minute_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.switch_on_light_minute_key))
    light_duration_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_duration_key))
    light_period_temp = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.light_period_key))

    # check if light settings changed
    if (light_period_temp != light_period or light_duration_temp != light_duration or light_modus_temp != light_modus or switch_on_light_hour_temp != switch_on_light_hour or switch_on_light_minute_temp != switch_on_light_minute):
        light_period = light_period_temp
        light_modus = light_modus_temp
        light_duration = light_duration_temp
        switch_on_light_hour = switch_on_light_hour_temp
        switch_on_light_minute = switch_on_light_minute_temp
        pi_ager_init.light_starttime = current_time
        pi_ager_init.light_stoptime = pi_ager_init.light_starttime + light_duration
        light_settings_changed = True

    dehumidifier_modus = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_modus_key))
# --- Ende pi_ager_loop.py, Zeilen 1521-1602 ---
# --- pi_ager_loop.py, Zeilen 1662-2033 (unverändert, 12 Leerzeichen weniger eingerückt) ---
    # Durch den folgenden Timer laeuft der Ventilator in den vorgegebenen Intervallen zusaetzlich zur generellen Umluft bei aktivem Heizen, Kuehlen oder Befeuchten
    # Timer fuer Luftumwaelzung-Ventilator
    if (circulation_air_period == 0 and circulation_air_duration == 0):
        status_circulating_air = False  # no timer
        logstring = logstring + ' \n ' +  _('circulation air timer inactive') + ' (' + _('fan permanent off') +')'
    elif circulation_air_period == 0:                          # gleich 0 ist an,  Dauer-EIN
        status_circulating_air = True
        logstring = logstring + ' \n ' +  _('circulation air timer inactive') + ' (' + _('fan permanent on') +')'
    elif circulation_air_duration == 0:                        # gleich 0 ist aus, Dauer-AUS
        status_circulating_air = False
        logstring = logstring + ' \n ' +  _('circulation air timer inactive') + ' (' + _('fan permanent off') +')'
    else:
        if current_time < pi_ager_init.circulation_air_start + circulation_air_duration:
            status_circulating_air = True                       # Umluft - Ventilator an
            logstring = logstring + ' \n ' +  _('circulation air timer active') + ' (' + _('fan on') +')'
            # cl_fact_logger.get_instance().debug(logstring)
        if current_time >= pi_ager_init.circulation_air_start + circulation_air_duration:
            status_circulating_air = False                      # Umluft - Ventilator aus
            logstring = logstring + ' \n ' +  _('circulation air timer active') + ' (' + _('fan off') +')'
            # cl_fact_logger.get_instance().debug(logstring)
        if current_time >= pi_ager_init.circulation_air_start + circulation_air_period + circulation_air_duration:
            pi_ager_init.circulation_air_start = current_time    # Timer-Timestamp aktualisiert

    # Timer fuer (Abluft-)Luftaustausch-Ventilator
    if (exhaust_air_period == 0 and exhaust_air_duration == 0):
        status_exhaust_air_timer = False
        logstring = logstring + ' \n ' +  _('exhaust air timer inactive') + ' (' + _('fan permanent off') +')'
    elif exhaust_air_period == 0:                      # gleich 0 ist an,  Dauer-Timer
        status_exhaust_air_timer = True
        logstring = logstring + ' \n ' +  _('exhaust air timer inactive') + ' (' + _('fan permanent on') +')'
    elif exhaust_air_duration == 0:                        # gleich 0 ist aus, kein Timer
        status_exhaust_air_timer = False
        logstring = logstring + ' \n ' +  _('exhaust air timer inactive') + ' (' + _('fan permanent off') +')'
    else:
        if current_time < pi_ager_init.exhaust_air_start + exhaust_air_duration:
            status_exhaust_air_timer = True                      # (Abluft-)Luftaustausch-Ventilator aus
            logstring = logstring + ' \n ' +  _('exhaust air timer active') + ' (' + _('fan on') +')'
            # cl_fact_logger.get_instance().debug(logstring)
        if current_time >= pi_ager_init.exhaust_air_start + exhaust_air_duration:
            status_exhaust_air_timer = False                     # (Abluft-)Luftaustausch-Ventilator an
            logstring = logstring + ' \n ' +  _('exhaust air timer active') + ' (' + _('fan off') +')'
            # cl_fact_logger.get_instance().debug(logstring)
        if current_time >= pi_ager_init.exhaust_air_start + exhaust_air_period + exhaust_air_duration:
            pi_ager_init.exhaust_air_start = current_time       # Timer-Timestamp aktualisiert

    logstring = logstring + ' \n ' + pi_ager_names.logspacer2
    # Timer fuer UV-Licht
    if uv_modus == 0:                               # Modus 0 UV-Licht aus
        status_uv = False                           # UV-Licht aus
        logstring = logstring + ' \n ' +  _('modus uv-light') + ': ' + _('off')
        # cl_fact_logger.get_instance().debug(logstring)

    if uv_modus == 1:                               # Modus 1 = EIN/AUS Dauer
        logstring = logstring + ' \n ' +  _('modus uv-light') + ': ' + _('on')
        if (uv_period == 0 and uv_duration == 0):   # beide 0: kein Timer
            status_uv = False
            logstring = logstring + ' \n ' +  _('uv-light timer inactive') + ' (' + _('uv-light permanent off') +')'
        elif uv_duration == 0:                      # EIN Dauer gleich 0, kein Timer, dauernd AUS
            status_uv = False
            logstring = logstring + ' \n ' +  _('uv-light timer inactive') + ' (' + _('uv-light permanent off') +')'
        elif uv_period == 0:                        # AUS Dauer gleich 0, kein Timer, dauernd EIN
            status_uv = True
            logstring = logstring + ' \n ' +  _('uv-light timer inactive') + ' (' + _('uv-light permanent on') +')'
        else:                                       # beide nicht null, Timer
            if pi_ager_init.uv_stoptime == pi_ager_init.system_starttime:           # first run
                pi_ager_init.uv_stoptime = pi_ager_init.uv_starttime + uv_duration
                status_uv = False
            if current_time >= pi_ager_init.uv_starttime and current_time <= pi_ager_init.uv_stoptime:
                status_uv = True                     # UV-Licht an
                logstring = logstring + ' \n ' +  _('uv-light timer active') + ' (' + _('uv-light on') +')'
                # cl_fact_logger.get_instance().debug(logstring)
                # cl_fact_logger.get_instance().debug('UV-Licht Startzeit: ' + convert(pi_ager_init.uv_starttime))
                # cl_fact_logger.get_instance().debug('UV-Licht Stoppzeit: ' + convert(pi_ager_init.uv_stoptime))
                # cl_fact_logger.get_instance().debug('UV-Licht duration: ' + str(uv_duration))
            else:
                status_uv = False                      # UV-Licht aus
                logstring = logstring + ' \n ' +  _('uv-light timer active') + ' (' + _('uv-light off') +')'
                # cl_fact_logger.get_instance().debug(logstring)
                # cl_fact_logger.get_instance().debug('UV-Licht Stoppzeit: ' + convert(pi_ager_init.uv_stoptime))
                # cl_fact_logger.get_instance().debug('UV-Licht Startzeit: ' + convert(pi_ager_init.uv_starttime))
                # cl_fact_logger.get_instance().debug('UV-Licht period: ' + str(uv_period))

            if current_time > pi_ager_init.uv_stoptime:
                pi_ager_init.uv_starttime = current_time + uv_period  # Timer-Timestamp aktualisiert
                pi_ager_init.uv_stoptime = pi_ager_init.uv_starttime + uv_duration

    if uv_modus == 2:                         # Modus 2 Zeitstempel/Dauer
        if (uv_duration == 0):
            status_uv = False                 # UV-Licht aus
            logstring = logstring + ' \n ' +  _('uv-light timestamp inactive') + ' (' + _('uv-light permanent off') +')'
        else:
            now = datetime.datetime.now()
            year_now = now.year
            month_now = now.month
            day_now = now.day

            if (uv_settings_changed == True):
                pi_ager_init.uv_starttime = datetime.datetime(year_now, month_now, day_now, switch_on_uv_hour, switch_on_uv_minute, 0, 0).timestamp()
                pi_ager_init.uv_stoptime = pi_ager_init.uv_starttime + uv_duration
                uv_settings_changed = False

            if current_time >= pi_ager_init.uv_starttime and current_time <= pi_ager_init.uv_stoptime:
                status_uv = True                     # UV-Licht an
                logstring = logstring + ' \n ' +  _('uv-light timestamp active') + ' (' + _('uv-light on') +')'
                # cl_fact_logger.get_instance().debug(logstring)
            else:
                status_uv = False                      # UV-Licht aus
                logstring = logstring + ' \n ' +  _('uv-light timestamp active') + ' (' + _('uv-light off') +')'
                # cl_fact_logger.get_instance().debug(logstring)

            if (current_time > pi_ager_init.uv_stoptime):   # begin a new cycle
                pi_ager_init.uv_starttime = datetime.datetime(year_now, month_now, day_now, switch_on_uv_hour, switch_on_uv_minute, 0, 0).timestamp()
                pi_ager_init.uv_stoptime = pi_ager_init.uv_starttime + uv_duration

    status_uv_manual = pi_ager_database.get_status_uv_manual()
    if (status_uv_manual == 0):
        logstring = logstring + ' \n ' +  _('UV light manual off')
    else:
        logstring = logstring + ' \n ' +  _('UV light automatic mode on')
    logstring = logstring + ' \n ' + pi_ager_names.logspacer2

    # Timer fuer Licht
    if light_modus == 0:                            # Modus 0 Licht aus
        status_light = False                        # Licht aus
        logstring = logstring + ' \n ' +  _('modus light') + ': ' + _('off')
        # cl_fact_logger.get_instance().debug(logstring)

    if light_modus == 1:                            # Modus 1 = EIN/AUS Dauer
        logstring = logstring + ' \n ' +  _('modus light') + ': ' + _('on')
        if (light_period == 0 and light_duration == 0):   # beide 0: kein Timer
            status_light = False
            logstring = logstring + ' \n ' +  _('light timer inactive') + ' (' + _('light permanent off') +')'
            # cl_fact_logger.get_instance().info("Light period and duration are both 0")
        elif light_duration == 0:                   # EIN Dauer gleich 0, kein Timer, dauernd AUS
            status_light = False
            logstring = logstring + ' \n ' +  _('light timer inactive') + ' (' + _('light permanent off') +')'
            # cl_fact_logger.get_instance().info("Only duration is 0")
        elif light_period == 0:                     # AUS Dauer gleich 0, kein Timer, dauernd EIN
            status_light = True
            logstring = logstring + ' \n ' +  _('light timer inactive') + ' (' + _('light permanent on') +')'
            # cl_fact_logger.get_instance().info("Only period is 0")
        else:                                       # beide nicht null, Timer
            if pi_ager_init.light_stoptime == pi_ager_init.system_starttime:         # first run
                pi_ager_init.light_stoptime = pi_ager_init.light_starttime + light_duration
                status_light = False
            if current_time >= pi_ager_init.light_starttime and current_time <= pi_ager_init.light_stoptime:
                status_light = True                     # Licht an
                logstring = logstring + ' \n ' +  _('light timer active') + ' (' + _('light on') +')'
                # cl_fact_logger.get_instance().debug(logstring)
                # cl_fact_logger.get_instance().debug('Licht Startzeit: ' + str(pi_ager_init.light_starttime))
                # cl_fact_logger.get_instance().debug('Licht Stoppzeit: ' + str(pi_ager_init.light_stoptime))
                # cl_fact_logger.get_instance().debug('Licht duration: ' + str(light_duration))
            else:
                status_light = False                    # Licht aus
                logstring = logstring + ' \n ' +  _('light timer active') + ' (' + _('light off') +')'
                # cl_fact_logger.get_instance().debug(logstring)
                # cl_fact_logger.get_instance().debug('Licht Stoppzeit: ' + str(pi_ager_init.light_stoptime))
                # cl_fact_logger.get_instance().debug('Licht Startzeit: ' + str(pi_ager_init.light_starttime))
                # cl_fact_logger.get_instance().debug('Licht period: ' + str(light_period))

            if current_time > pi_ager_init.light_stoptime:
                pi_ager_init.light_starttime = current_time + light_period  # Timer-Timestamp aktualisiert
                pi_ager_init.light_stoptime = pi_ager_init.light_starttime + light_duration

            # cl_fact_logger.get_instance().info(f"Both not 0, state is {status_light}")

    if light_modus == 2:                         # Modus 2 Zeitstempel/Dauer
        if (light_duration == 0):
            status_light = False                 # Licht aus
            logstring = logstring + ' \n ' +  _('light timestamp inactive') + ' (' + _('light permanent off') +')'
        else:
            now = datetime.datetime.now()
            year_now = now.year
            month_now = now.month
            day_now = now.day

            if (light_settings_changed == True):
                pi_ager_init.light_starttime = datetime.datetime(year_now, month_now, day_now, switch_on_light_hour, switch_on_light_minute, 0, 0).timestamp()
                pi_ager_init.light_stoptime = pi_ager_init.light_starttime + light_duration
                light_settings_changed = False

            if current_time >= pi_ager_init.light_starttime and current_time <= pi_ager_init.light_stoptime:
                status_light = True                     # Licht an
                logstring = logstring + ' \n ' +  _('light timestamp active') + ' (' + _('light on') +')'
                # cl_fact_logger.get_instance().debug(logstring)
            else:
                status_light = False                      # Licht aus
                logstring = logstring + ' \n ' +  _('light timestamp active') + ' (' + _('light off') +')'
                # cl_fact_logger.get_instance().debug(logstring)

            if (current_time > pi_ager_init.light_stoptime):    # begin a new cycle
                pi_ager_init.light_starttime = datetime.datetime(year_now, month_now, day_now, switch_on_light_hour, switch_on_light_minute, 0, 0).timestamp()
                pi_ager_init.light_stoptime = pi_ager_init.light_starttime + light_duration

    status_light_manual = pi_ager_database.get_status_light_manual()
    if (status_light_manual == 1):
        logstring = logstring + ' \n ' +  _('light manual on')
    else:
        logstring = logstring + ' \n ' +  _('light automatic mode on')

    # timer for defrost
    if current_time >= pi_ager_init.defrost_cycle_start + defrost_cycle_seconds:
        pi_ager_init.defrost_cycle_start = current_time    # Timer-Timestamp aktualisiert
        defrost_cycle_elapsed = True
        cl_fact_logger.get_instance().debug('defrost cycle elapsed')

    #-------------------------------
    # Dry aging mode processing
    #-------------------------------
    if (modus != 4):
        last_humidity_check_state = False
        pi_ager_database.write_current_value(pi_ager_names.status_humidity_check_key, 0)

    # Kuehlen
    if modus == 0:
        # turn off states possibly set by other modes
        status_exhaust_fan = False         # Feuchtereduzierung Abluft aus
        status_dehumidifier = False        # Entfeuchter aus
        status_humidifier = False           # Befeuchter aus
        control_heater(pi_ager_names.relay_off)
        # gpio.output(pi_ager_gpio_config.gpio_humidifier, pi_ager_names.relay_off)                 # Befeuchtung aus

        simple_cooler_temperature_control()

    # Kuehlen mit Befeuchtung
    if modus == 1:
        # turn off states possibly set by other modes
        status_exhaust_fan = False         # Feuchtereduzierung Abluft aus
        status_dehumidifier = False        # Entfeuchter aus
        # gpio.output(pi_ager_gpio_config.gpio_heater, pi_ager_names.relay_off)      # Heizung aus
        control_heater(pi_ager_names.relay_off)

        simple_cooler_temperature_control()

        # check if humidifier must be set on or off
        simple_humidity_control()

    # Heizen mit Befeuchtung
    if modus == 2:
        # turn off states possibly set by other modes
        status_exhaust_fan = False         # Feuchtereduzierung Abluft aus
        status_dehumidifier = False        # Entfeuchter aus
        delay_cooling_compressor( pi_ager_names.relay_off)        # Kuehlung aus

        simple_heater_temperature_control()

        # check if humidifier must be set on or off
        simple_humidity_control()

    # Automatiktemperatur mit Befeuchtung
    if modus == 3:
        # turn off states possibly set by other modes
        status_exhaust_fan = False         # Feuchtereduzierung Abluft aus
        status_dehumidifier = False        # Entfeuchter aus

        auto_temperature_control()

        # check if humidifier must be set on or off
        simple_humidity_control()

    # Automatik mit Befeuchtung und Entfeuchtung durch (Abluft-)Luftaustausch
    if modus == 4:
        # Wenn in der toten Zone der Hysterese, nehmen wir den alten Wert
        # status_dehumidifier = not gpio.input(pi_ager_gpio_config.gpio_dehumidifier)       # Entfeuchter alter Wert
        # status_exhaust_fan = not gpio.input(pi_ager_gpio_config.gpio_exhausting_air)      # Abluft alter Wert

        auto_temperature_control()

        # check if humidifier must be set on or off
        simple_humidity_control()

        # check if humidity too high => dehumidify
        humidity_high = eval_switch_on_dehumidity( setpoint_humidity, dehumidifier_hysteresis, dehumidifier_hysteresis_offset, saturation_point )
        if sensor_humidity >= humidity_high:
            if dehumidifier_modus == 1 or dehumidifier_modus == 2:  # entweder nur über Abluft oder Abluft mit Unterstützung von Entfeuchter
                status_exhaust_fan = True                           # Feuchtereduzierung Abluft-Ventilator ein
                if dehumidifier_modus == 2:                         # Entfeuchter zur Unterstützung
                    status_dehumidifier = True                      # Entfeuchter unterstützend ein
                else:
                    status_dehumidifier = False                     # Nur Abluft, Entfeuchter aus

            else:                                                   # rein über entfeuchtung
                status_exhaust_fan = False                          # Abluft aus
                status_dehumidifier = True                          # Entfeuchter ein
            # cl_fact_logger.get_instance().info("Mode 4: sensor_humidity = " +  f'{sensor_humidity:.1f}' + ' %' + ". humidity_high = " + f'{humidity_high:.1f}')

        humidity_low = eval_switch_off_dehumidity( setpoint_humidity, dehumidifier_hysteresis, dehumidifier_hysteresis_offset )
        if sensor_humidity <= humidity_low:
            if dehumidifier_modus == 1 or dehumidifier_modus == 2:
               status_exhaust_fan = False         # Feuchtereduzierung Abluft-Ventilator aus
               status_dehumidifier = False        # Entfeuchter aus
            else:
               status_dehumidifier = False        # Nur Abluft, Entfeuchter aus
            # cl_fact_logger.get_instance().info("Mode 4: sensor_humidity = " +  f'{sensor_humidity:.1f}' + ' %' + ". humidity_low = " + f'{humidity_low:.1f}')
        # cl_fact_logger.get_instance().info("Mode 4: status_dehumidifier = " + str(status_dehumidifier) + ". status_humidifier = " + str(status_humidifier))

    block_humidifier = generate_humidifier_block( modus )           # evaluate if humidifier must be blocked every measure cycle
    if (status_humidifier == True and block_humidifier == True):    # block humudifier
        status_humidifier = False
        # cl_fact_logger.get_instance().debug("Humidifier blocked by cooler active and during additional delay time.")

    keep_dehumidifier_active = generate_dehumidifier_delay(modus )  # check if dehumidifier should delay turning off
    # cl_fact_logger.get_instance().info("keep_dehumidifier_active = " + str(keep_dehumidifier_active))
    if (keep_dehumidifier_active == True):
        status_dehumidifier = True

    # Schalten des Entfeuchters und Befeuchters
    if (status_humidifier == False and status_dehumidifier == False) :
        gpio.output(pi_ager_gpio_config.gpio_humidifier, pi_ager_names.relay_off)
        gpio.output(pi_ager_gpio_config.gpio_dehumidifier, pi_ager_names.relay_off)
    elif (status_humidifier == False and status_dehumidifier == True) :
        gpio.output(pi_ager_gpio_config.gpio_humidifier, pi_ager_names.relay_off)
        gpio.output(pi_ager_gpio_config.gpio_dehumidifier, pi_ager_names.relay_on)
    elif (status_humidifier == True and status_dehumidifier == False) :
        gpio.output(pi_ager_gpio_config.gpio_humidifier, pi_ager_names.relay_on)
        gpio.output(pi_ager_gpio_config.gpio_dehumidifier, pi_ager_names.relay_off)
    else:
        gpio.output(pi_ager_gpio_config.gpio_humidifier, pi_ager_names.relay_on)
        gpio.output(pi_ager_gpio_config.gpio_dehumidifier, pi_ager_names.relay_off)

    # Schalten des UV_Licht
    if status_uv == True and status_uv_manual == 1:
        switch_uv_light(pi_ager_names.relay_on)
        # gpio.output(pi_ager_gpio_config.gpio_uv, pi_ager_names.relay_on)
    else:   #if status_uv == False or pi_ager_database.get_status_uv_manual() == 0:
        switch_uv_light(pi_ager_names.relay_off)
        status_uv = False
        # gpio.output(pi_ager_gpio_config.gpio_uv, pi_ager_names.relay_off)

    # Schalten des Licht
    # cl_fact_logger.get_instance().info(f"Status light check befor switch_light is {status_light}")
    if status_light == True or status_light_manual == 1:
        switch_light(pi_ager_names.relay_on)
        # gpio.output(pi_ager_names.gpio_light, pi_ager_names.relay_on)
    else:   #if status_light == False:   #  and pi_ager_database.get_status_light_manual() == 0:
        switch_light(pi_ager_names.relay_off)
        status_light = False
        # gpio.output(pi_ager_names.gpio_light, pi_ager_names.relay_off)

    # turn on circulation air when uv_check is true and UV-Light is ON
    if (gpio.input(pi_ager_gpio_config.gpio_uv) == False and uv_check == True):
        status_circulating_air = True

    # Schalten des Umluft - Ventilators
    if not gpio.input(pi_ager_gpio_config.gpio_heater) or not gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) or not gpio.input(pi_ager_gpio_config.gpio_humidifier) or status_circulating_air == True:
        # gpio.output(pi_ager_gpio_config.gpio_circulating_air, pi_ager_names.relay_on)               # Umluft - Ventilator an
        control_circulating_air( pi_ager_names.relay_on )
        status_circulating_air = True
    else:       # if gpio.input(pi_ager_gpio_config.gpio_heater) and gpio.input(pi_ager_gpio_config.gpio_cooling_compressor) and gpio.input(pi_ager_gpio_config.gpio_humidifier) and status_circulating_air == False:
        # gpio.output(pi_ager_gpio_config.gpio_circulating_air, pi_ager_names.relay_off)             # Umluft - Ventilator aus
        control_circulating_air( pi_ager_names.relay_off )

    # Schalten des (Abluft-)Luftaustausch-Ventilator
    # Einschalten immer, wenn der status_exhaust_air_timer true ist. Der status_exhaust_fan wird
    # verknüpft mit check_int_ext_humidity, d.h.wenn externe abs. Feuchte höher ist als interne abs. Feuchte und
    # die Feuchteprüfung aktiv ist, dann wird der Luftaustausch-Ventilator nicht eingeschaltet.
    # Priorität hat jedoch der xhaust_air_timer
    #
    cl_fact_logger.get_instance().debug("status_exhaust_air = %r" % status_exhaust_air_timer)
    cl_fact_logger.get_instance().debug("status_exhaust_fan = %r" % status_exhaust_fan)

    # verknüpfe check_int_ext_humidity mit status_exhaust_fan aus der Regelung
    check_result = check_int_ext_humidity()
    # cl_fact_logger.get_instance().info("check_result = " + str(check_result) + ". status_exhaust_fan = " + str(status_exhaust_fan) + ". status_exhaust_air_timer = " + str(status_exhaust_air_timer))
    status_exhaust_fan = status_exhaust_fan and not check_result

    if (status_exhaust_air_timer == True or status_exhaust_fan == True):
        gpio.output(pi_ager_gpio_config.gpio_exhausting_air, pi_ager_names.relay_on)
        status_exhaust_air = True
    else:
        gpio.output(pi_ager_gpio_config.gpio_exhausting_air, pi_ager_names.relay_off)
        status_exhaust_air = False
# --- Ende pi_ager_loop.py, Zeilen 1662-2033 ---
# --- pi_ager_loop.py, Zeilen 2090-2091 (unverändert, 12 Leerzeichen weniger eingerückt) ---
    # check on cooler failure
    generate_cooler_failure_events()
# --- Ende pi_ager_loop.py, Zeilen 2090-2091 ---

# --- pi_ager_helper.py, Zeilen 11-74 (unverändert) ---
# Read humidity parameter table
# find delay and offset for humidifier control by linear interpolation
# as a function of setpoint temperature
# store delay and offset into database
def eval_humidifier_delay_offset( setp_temp ):
    # get humidifier parameter from DB
    humidity_parms = pi_ager_database.get_current(pi_ager_names.humidifier_params_table, True)

    i = -1
    count = len(humidity_parms)
    for parms in humidity_parms:
        if (setp_temp < parms[1]):
            break
        i = i + 1

    if (i == -1):
        i = 0
    if (i > (count - 2)):
        i = count - 2

    index0 = i
    index1 = i + 1

    d = (setp_temp - humidity_parms[index0][1]) / (humidity_parms[index1][1] - humidity_parms[index0][1])  # setpoint temperature
    delay = humidity_parms[index0][2] + d * (humidity_parms[index1][2] - humidity_parms[index0][2])        # delay
    offset = humidity_parms[index0][3] + d * (humidity_parms[index1][3] - humidity_parms[index0][3])       # offset

    # save new delay and offset into database
    pi_ager_database.update_table_val(pi_ager_names.config_settings_table, pi_ager_names.delay_humidify_key, delay)
    pi_ager_database.update_table_val(pi_ager_names.config_settings_table, pi_ager_names.humidifier_hysteresis_offset_key, offset)
    cl_fact_logger.get_instance().debug("setpoint temp. : " + str(setp_temp) + " delay : " + str(delay) + " offset : " + str(offset))

# Read temperature control table
# find cooler and heater hysterese offsets by linear interpolation
# as a function of setpoint temperature
# store cooler and heater hysteresis offsets into database
def eval_cooler_heater_offsets( setp_temp ):
    # get temperature_control_params_table  from DB
    temperature_control_params = pi_ager_database.get_current(pi_ager_names.temperature_control_params_table, True)

    i = -1
    count = len(temperature_control_params)
    for parms in temperature_control_params:
        if (setp_temp < parms[1]):
            break
        i = i + 1

    if (i == -1):
        i = 0
    if (i > (count - 2)):
        i = count - 2

    index0 = i
    index1 = i + 1

    d = (setp_temp - temperature_control_params[index0][1]) / (temperature_control_params[index1][1] - temperature_control_params[index0][1])  # setpoint temperature
    cooler_offset = temperature_control_params[index0][2] + d * (temperature_control_params[index1][2] - temperature_control_params[index0][2])        # cooler offset
    heater_offset = temperature_control_params[index0][3] + d * (temperature_control_params[index1][3] - temperature_control_params[index0][3])       # heater offset

    # save new cooler and heater hysteresis offsets into database
    pi_ager_database.update_table_val(pi_ager_names.config_settings_table, pi_ager_names.cooling_hysteresis_offset_key, cooler_offset)
    pi_ager_database.update_table_val(pi_ager_names.config_settings_table, pi_ager_names.heating_hysteresis_offset_key, heater_offset)
    cl_fact_logger.get_instance().debug("setpoint temp. : " + str(setp_temp) + " cooler offset : " + str(cooler_offset) + " heater offset : " + str(heater_offset))

# --- Ende pi_ager_helper.py, Zeilen 11-74 ---
