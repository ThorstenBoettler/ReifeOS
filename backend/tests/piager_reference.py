# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_loop.py, opt/pi-ager/pi_ager_helper.py und
# opt/pi-ager/sensors/pi_ager_cl_sensor.py.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's original control code, the reference for the tests of step 2.3.

Everything between the markers "(unverändert ...)" and "Ende" is copied from Pi-Ager
without any change; lines from inside ``doMainLoop`` are only indented less, because
they run in a function of their own here. That is why ruff skips this file. Only what
surrounds those blocks is new:

* stand-ins for Pi-Ager's modules: the database is a dict of config values and tables,
  the GPIO pins are a dict (active low, as in Pi-Ager), the logger does nothing, and
  ``pi_ager_names`` turns ``xyz_key`` into ``"xyz"``;
* :func:`set_sensors` does what ``get_sensordata`` does with the values of the sensors
  (rounding, dew point and absolute humidity from the sensor class);
* :func:`run_pass` is the control part of one pass of ``doMainLoop``: reading the
  settings, the operating modes, humidifier and dehumidifier, circulation fan and
  exhaust fan. Timers, light, UV and defrost are not part of step 2.3: their status
  variables stay off, ``delay_cooler`` is 0 and ``defrost_status`` is False.

Load a fresh copy for every run with ``tests/test_control_climate.py:load_reference``,
the module keeps its state in globals like Pi-Ager does.
"""

import math
import types


class _Names:
    """pi_ager_names: every ``xyz_key`` is the config key ``"xyz"``."""

    relay_on = False  # active low: 0 V switches the relay on
    relay_off = True
    config_settings_table = "config"
    current_values_table = "current_values"
    humidifier_params_table = "humidifier_params"
    temperature_control_params_table = "temperature_control_params"
    sensorsecondtype_key = "secondsensortype"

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

config = {}
"""Pi-Ager's config table, key -> value."""
tables = {}
"""Pi-Ager's parameter tables, name -> rows as tuples (id, setpoint_temp, a, b)."""
current_time = 0
pins = {pin: pi_ager_names.relay_off for pin in vars(pi_ager_gpio_config).values()}


class _Gpio:
    def input(self, pin):
        return pins[pin]

    def output(self, pin, value):
        pins[pin] = value


gpio = _Gpio()


class _Database:
    def get_table_value(self, table, key):
        assert table == "config", table
        return config[key]

    def update_table_val(self, table, key, value):
        assert table == "config", table
        config[key] = value

    def get_current(self, table, all_rows):
        return tables[table]

    def get_current_time(self):
        return current_time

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


# --- pi_ager_loop.py, Zeilen 258-281 (unverändert) ---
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

# --- Ende pi_ager_loop.py, Zeilen 258-281 ---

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
    status_circulating_air = False  # timer of the circulation fan, step 2.4

# --- pi_ager_loop.py, Zeilen 1521-1524 (unverändert, 12 Leerzeichen weniger eingerückt) ---
    modus = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.modus_key)

    setpoint_temperature = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)
    setpoint_humidity = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key))
# --- Ende pi_ager_loop.py, Zeilen 1521-1524 ---
# --- pi_ager_loop.py, Zeilen 1533-1546 (unverändert, 12 Leerzeichen weniger eingerückt) ---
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
# --- Ende pi_ager_loop.py, Zeilen 1533-1546 ---
# --- pi_ager_loop.py, Zeilen 1602-1602 (unverändert, 12 Leerzeichen weniger eingerückt) ---
    dehumidifier_modus = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_modus_key))
# --- Ende pi_ager_loop.py, Zeilen 1602-1602 ---
# --- pi_ager_loop.py, Zeilen 1871-1981 (unverändert, 12 Leerzeichen weniger eingerückt) ---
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

# --- Ende pi_ager_loop.py, Zeilen 1871-1981 ---
# --- pi_ager_loop.py, Zeilen 2006-2033 (unverändert, 12 Leerzeichen weniger eingerückt) ---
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
# --- Ende pi_ager_loop.py, Zeilen 2006-2033 ---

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
