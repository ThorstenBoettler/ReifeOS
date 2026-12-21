# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_loop.py und opt/pi-ager/pi_ager_cl_switch_control.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's monitoring, the reference for the tests of step 2.7.

The blocks between the markers "unverändert" and "Ende" are copied from Pi-Ager without
any change, which is why ruff skips this file:

* from ``pi_ager_loop.py``: the averaging of temperature and humidity
  (``average_data``), the limits of the cabinet temperature, the events of the UPS,
  the power monitor and the switch, and the monitoring of the humidifier, each with
  its global state;
* from ``pi_ager_cl_switch_control.py``: the thread that lets the switch turn the
  light on and the UV light off.

Only what surrounds them is new, stand-ins for Pi-Ager's modules:

* ``pi_ager_database`` reads the config from :data:`config` and the time from
  :data:`current_time`;
* ``pi_ager_gpio_config`` reads the three inputs from :data:`inputs` (``True`` = high,
  as on the pins); ``gpio`` records the outputs of the switch thread in :data:`outputs`;
* every event Pi-Ager hands to its messenger lands in :data:`events` as
  ``(event, text)``, every ``os.system`` call in :data:`commands`;
* ``time.sleep`` does nothing, except in the switch thread: there it ends the loop
  after one pass (:func:`switch_pass`).

Load a fresh copy for every run, the module keeps its state in globals like Pi-Ager.
"""

from collections import deque

config = {}
"""Pi-Ager's config table (key -> value)."""
current_time = 0
inputs = {"ups_bat_low": True, "power_monitor": True, "switch": True}
"""Levels of the input pins, ``True`` = high (battery ok, power ok, switch open)."""
outputs = {}
"""Pin -> level written by the switch thread."""
events = []
commands = []


class _Names:
    config_settings_table = "config"
    relay_on = False
    relay_off = True

    def __getattr__(self, name):
        if name.endswith("_key"):
            return name.removesuffix("_key")
        raise AttributeError(name)


pi_ager_names = _Names()


class _Database:
    @staticmethod
    def get_table_value(table, key):
        assert table == "config"
        return config[key]

    @staticmethod
    def get_current_time():
        return current_time


pi_ager_database = _Database()


class _GpioConfig:
    gpio_uv = 25
    gpio_light = 8
    gpio_switch = 22

    @staticmethod
    def check_ups_bat_low():
        return inputs["ups_bat_low"]

    @staticmethod
    def check_power_monitor():
        return inputs["power_monitor"]

    @staticmethod
    def check_switch():
        return inputs["switch"]


pi_ager_gpio_config = _GpioConfig()


class _Gpio:
    @staticmethod
    def input(pin):
        assert pin == pi_ager_gpio_config.gpio_switch
        return inputs["switch"]

    @staticmethod
    def output(pin, level):
        outputs[pin] = level


gpio = _Gpio()


class _Logger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class cl_fact_logger:
    @staticmethod
    def get_instance():
        return _Logger()


class _Messenger:
    def handle_event(self, event, info_text=None):
        events.append((event, info_text))

    def handle_exception(self, cx_error):
        raise cx_error


class cl_fact_logic_messenger:
    def get_instance(self=None):
        return _Messenger()


class _Os:
    @staticmethod
    def system(command):
        commands.append(command)


os = _Os()


class _StopLoop(Exception):
    pass


class _Time:
    in_switch_loop = False

    def sleep(self, seconds):
        if self.in_switch_loop:
            raise _StopLoop

    @staticmethod
    def strftime(*args):
        return ""

    @staticmethod
    def localtime():
        return None


time = _Time()


class _Globals:
    switch_control_light = 0
    switch_control_uv_light = 0
    requested_state_light = True
    requested_state_uv_light = True


globals = _Globals()


class _Threading:
    class Thread:
        def __init__(self):
            pass

    @staticmethod
    def main_thread():
        class _Main:
            @staticmethod
            def is_alive():
                return True

        return _Main()


threading = _Threading()


def _(text):
    return text


# --- unverändert aus pi_ager_loop.py, Zeilen 40-91 ---
#-------------------------------------------------------------------------------------
#
# for temperature outside high or low limit, generate event, hysteresis used to prevent lots of events, these flags 
# store limit reached state
internal_temperature_low_limit_reached = False
internal_temperature_high_limit_reached = False
internal_temperature_low_limit = None
internal_temperature_high_limit = None
internal_temperature_hysteresis = None
#
#-------------------------------------------------------------------------------------


# class for mean value evaluation of temperature and humidity
class average_data:
    def __init__(self, maxlen = 30):
        list_of_values = []
        self.value_fifo  = deque(list_of_values, maxlen)     # list of values initially empty 

    def insert_value(self, value):
        self.value_fifo.append( value )
    
    def eval_average(self):
        l = len(self.value_fifo)
        if (l == 0):
            return None
        s = sum(self.value_fifo)
        average = s/l
        return average
    
    def change_maxlen(self, maxlen):
        self.value_fifo  = deque(self.value_fifo, maxlen) 
        
    def clear_fifo( self ):
        self.value_fifo.clear()

    def eval_fifo_len(self):
        return len(self.value_fifo)
        
# instance and initialize classes for average data
average_data_temp = average_data()
average_data_hum = average_data()
 
#-------------------------------------------------------------------------------------
# for UPS Bat Low, Power Monitor and Switch, check to issue events
ups_bat_low = True      # akku ok
bat_low_true_count = 0  # counter for bat_low true
bat_low_false_count = 0 # counter for bat_low false
bat_low_count_max = 3   # max count for bat_low true and false 
power_monitor = True    # power supply ok
pi_switch = True        # switch open
#-------------------------------------------------------------------------------------
# --- Ende pi_ager_loop.py, Zeilen 40-91 ---

# --- unverändert aus pi_ager_loop.py, Zeilen 712-860 ---
def generate_ups_bat_events():
    global ups_bat_low          # akku ok
    global bat_low_true_count   # counter for bat_low true
    global bat_low_false_count  # counter for bat_low false
    global bat_low_count_max    # max count for bat_low true and false 
    
    shutdown_on_batlow = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.shutdown_on_batlow_key))
    ups_bat_low_temp = pi_ager_gpio_config.check_ups_bat_low()
    cl_fact_logger.get_instance().debug('UPS battery state is ' + ('ok' if ups_bat_low_temp else 'low'))
    
    if ups_bat_low_temp == False:
        bat_low_false_count += 1
        bat_low_true_count = 0
    else:
        bat_low_true_count += 1
        bat_low_false_count = 0
        
    if ups_bat_low == True and bat_low_false_count >= bat_low_count_max:
        # generate event
        ups_bat_low = False
        try:
            cl_fact_logger.get_instance().info(_('UPS battery is low'))
            cl_fact_logic_messenger().get_instance().handle_event('ups_bat_low') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
            if shutdown_on_batlow == 1:
                cl_fact_logger.get_instance().info(_('Shutdown Pi-Ager now'))
                time.sleep(3)
                # do_system_shutdown()
                os.system("shutdown -h now")
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass
        
    if ups_bat_low == False and bat_low_true_count >= bat_low_count_max:
        # generate event
        ups_bat_low = True
        try:
            cl_fact_logger.get_instance().info(_('UPS battery is ok'))
            cl_fact_logic_messenger().get_instance().handle_event('ups_bat_ok') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass
                        
def generate_power_monitor_events():
    global power_monitor
    
    power_monitor_temp = pi_ager_gpio_config.check_power_monitor()
    cl_fact_logger.get_instance().debug('Power monitor state is ' + ('powergood' if power_monitor_temp else 'powerfail'))
    if power_monitor == True and power_monitor_temp == False:
        # generate event
        try:
            cl_fact_logger.get_instance().info(_('Power monitor signals powerfail'))
            cl_fact_logic_messenger().get_instance().handle_event('powerfail') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass
            
    if power_monitor == False and power_monitor_temp == True:
        # generate event
        try:
            cl_fact_logger.get_instance().info(_('Power monitor signals powergood'))
            cl_fact_logic_messenger().get_instance().handle_event('powergood')  #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
            # cl_fact_nextion.get_instance().reset_page_after_powergood()         #activate last current page
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass
            
    power_monitor = power_monitor_temp 
    
def generate_switch_event():
    global pi_switch
    
    pi_switch_temp = pi_ager_gpio_config.check_switch()
    cl_fact_logger.get_instance().debug('Switch state is ' + ('off' if pi_switch_temp else 'on'))
    if pi_switch == True and pi_switch_temp == False:
        # generate event
        try:
            cl_fact_logger.get_instance().info(_('Switch is shorted to GND'))
            cl_fact_logic_messenger().get_instance().handle_event('switch_on') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass
            
    if pi_switch == False and pi_switch_temp == True:
        # generate event
        try:
            cl_fact_logger.get_instance().info(_('Switch is open'))
            cl_fact_logic_messenger().get_instance().handle_event('switch_off') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
        except Exception as cx_error:
            exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
            pass            
            
    pi_switch = pi_switch_temp 
    
def generate_low_limit_reached_event(event_msg):
    # generate event
    try:
        cl_fact_logic_messenger().get_instance().handle_event('Int_Temp_Low_Limit', event_msg) #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
    except Exception as cx_error:
        exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
        pass
        
def generate_high_limit_reached_event(event_msg):
    # generate event
    try:
        cl_fact_logic_messenger().get_instance().handle_event('Int_Temp_High_Limit', event_msg) #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
    except Exception as cx_error:
        exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
        pass
        
def check_internal_temperature_limits(temp_avg):
    global internal_temperature_low_limit_reached
    global internal_temperature_high_limit_reached
    global internal_temperature_low_limit
    global internal_temperature_high_limit
    global internal_temperature_hysteresis
    
    # check if settings in config table changed
    internal_temperature_low_limit_temp = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.internal_temperature_low_limit_key)
    internal_temperature_high_limit_temp = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.internal_temperature_high_limit_key)
    internal_temperature_hysteresis_temp = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.internal_temperature_hysteresis_key) 
    if internal_temperature_hysteresis_temp != internal_temperature_hysteresis:
        internal_temperature_low_limit_reached = False
        internal_temperature_high_limit_reached = False
    if internal_temperature_low_limit_temp != internal_temperature_low_limit:
        internal_temperature_low_limit_reached = False
    if internal_temperature_high_limit_temp != internal_temperature_high_limit:
        internal_temperature_high_limit_reached = False

    internal_temperature_low_limit = internal_temperature_low_limit_temp
    internal_temperature_high_limit = internal_temperature_high_limit_temp
    internal_temperature_hysteresis = internal_temperature_hysteresis_temp
    
    if temp_avg != None:
        if temp_avg <= internal_temperature_low_limit and internal_temperature_low_limit_reached == False:
            internal_temperature_low_limit_reached = True
            event_msg = 'Internal temperature low limit ' + str(internal_temperature_low_limit) + '°C ' + 'reached'
            generate_low_limit_reached_event(event_msg)
            cl_fact_logger.get_instance().info(event_msg)
        if temp_avg >= (internal_temperature_low_limit + internal_temperature_hysteresis):
            internal_temperature_low_limit_reached = False
            cl_fact_logger.get_instance().debug('Internal temperature ' + str(temp_avg) + '°C higher than ' + str(internal_temperature_low_limit + internal_temperature_hysteresis) + '°C. (low limit + hysteresis)')
        if temp_avg >= internal_temperature_high_limit and internal_temperature_high_limit_reached == False:
            internal_temperature_high_limit_reached = True
            event_msg = 'Internal temperature high limit ' + str(internal_temperature_high_limit) + '°C ' + 'reached'
            generate_high_limit_reached_event(event_msg)
            cl_fact_logger.get_instance().info(event_msg)
        if temp_avg <= (internal_temperature_high_limit - internal_temperature_hysteresis):
            internal_temperature_high_limit_reached = False            
            cl_fact_logger.get_instance().debug('Internal temperature ' + str(temp_avg) + '°C lower than ' + str(internal_temperature_high_limit - internal_temperature_hysteresis) + '°C. (high limit - hysteresis)')
# --- Ende pi_ager_loop.py, Zeilen 712-860 ---

# --- unverändert aus pi_ager_loop.py, Zeilen 972-1015 ---
def generate_humidifier_failed_event(event_msg):
    # generate event
    try:
        cl_fact_logic_messenger().get_instance().handle_event('humidifier_failure', event_msg) #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
    except Exception as cx_error:
        exception_known = cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
        pass
        
        
humidifier_monitoring_delay_timer_running = False
humidifier_monitoring_delay_starttime = 0
    
def check_monitoring_humidifier(humidity_avg, humidity_setpoint, delay_monitoring_humidifier, delay_changed, mode, tolerance_monitoring_humidifier, check_monitoring_hum):
    global humidifier_monitoring_delay_timer_running
    global humidifier_monitoring_delay_starttime

    if (check_monitoring_hum == 0):
        humidifier_monitoring_delay_timer_running = False
        return
        
    if (mode == 0):  #  humidifier stopped
        humidifier_monitoring_delay_timer_running = False
        return
    
                              
    if (mode == 0):         # humidifier stopped
        humidifier_monitoring_delay_timer_running = False
        return
  
    if (delay_changed == True):
                                                                                                   
        humidifier_monitoring_delay_timer_running = False
    
    if (humidity_avg < (humidity_setpoint - tolerance_monitoring_humidifier)):
        if (humidifier_monitoring_delay_timer_running == True):
            if (pi_ager_database.get_current_time() >= humidifier_monitoring_delay_starttime + delay_monitoring_humidifier * 60):    # convert minutes to seconds, wait for delay reached
                humidifier_monitoring_delay_starttime = pi_ager_database.get_current_time()       # reset timer, but continue, issue event
                event_msg = 'humidity below ' + str(humidity_setpoint) + '%. There may be a problem with the humidifier'
                generate_humidifier_failed_event(event_msg)     # generate event
        else:
            humidifier_monitoring_delay_starttime = pi_ager_database.get_current_time()
            humidifier_monitoring_delay_timer_running = True
    else:   # setpoint reached, stop timer
        humidifier_monitoring_delay_timer_running = False
# --- Ende pi_ager_loop.py, Zeilen 972-1015 ---

# --- unverändert aus pi_ager_cl_switch_control.py, Zeilen 26-79 ---
class cl_switch_control_thread(threading.Thread):

    def __init__(self):
        super().__init__() 
        self.stop_received = False
        
    def run(self):
        try:
            cl_fact_logger.get_instance().info(_('Start switch control loop at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
            self.do_swich_control_loop()
            
        except Exception as cx_error:
            cl_fact_logic_messenger().get_instance().handle_exception(cx_error)
        
        finally:
            cl_fact_logger.get_instance().info(_('Switch control loop stopped at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
            
            
    def do_swich_control_loop(self):
        while not self.stop_received and threading.main_thread().is_alive():
            # copy states from global to local to avoid race conditions
            current_switch_state = gpio.input(pi_ager_gpio_config.gpio_switch)
            switch_control_uv_light = globals.switch_control_uv_light
            switch_control_light = globals.switch_control_light
            requested_state_uv_light = globals.requested_state_uv_light
            requested_state_light = globals.requested_state_light
            
            if switch_control_uv_light == 0:    # requested state is output state
                gpio.output(pi_ager_gpio_config.gpio_uv, requested_state_uv_light)
            elif switch_control_uv_light == 1:    # turn off UV light when switch is open else output requested state
                if current_switch_state == True:    # switch open
                    gpio.output(pi_ager_gpio_config.gpio_uv, pi_ager_names.relay_off)
                else:
                    gpio.output(pi_ager_gpio_config.gpio_uv, requested_state_uv_light)
            elif switch_control_uv_light == 2:    # turn off UV light when switch is closed else output requested state
                if current_switch_state == False:    # switch closed
                    gpio.output(pi_ager_gpio_config.gpio_uv, pi_ager_names.relay_off)
                else:
                    gpio.output(pi_ager_gpio_config.gpio_uv, requested_state_uv_light)

            if switch_control_light == 0:    # requested state is output state
                gpio.output(pi_ager_gpio_config.gpio_light, requested_state_light)
            elif switch_control_light == 1:    # turn on light when switch is open else output requested state
                if current_switch_state == True:    # switch open
                    gpio.output(pi_ager_gpio_config.gpio_light, pi_ager_names.relay_on)
                else:
                    gpio.output(pi_ager_gpio_config.gpio_light, requested_state_light)
            elif switch_control_light == 2:    # turn on light when switch is closed else output requested state
                if current_switch_state == False:    # switch closed
                    gpio.output(pi_ager_gpio_config.gpio_light, pi_ager_names.relay_on)
                else:
                    gpio.output(pi_ager_gpio_config.gpio_light, requested_state_light)

            time.sleep(0.4)
# --- Ende pi_ager_cl_switch_control.py, Zeilen 26-79 ---


def switch_pass(control_light, control_uv, light, uv):
    """One pass of the switch thread; the pin levels of light and UV light afterwards.

    ``light``/``uv`` are the states the main loop asks for, as pin levels (``False`` =
    relay on, Pi-Ager's negative logic).
    """
    globals.switch_control_light = control_light
    globals.switch_control_uv_light = control_uv
    globals.requested_state_light = light
    globals.requested_state_uv_light = uv
    thread = cl_switch_control_thread()
    time.in_switch_loop = True
    try:
        thread.do_swich_control_loop()
    except _StopLoop:
        pass
    finally:
        time.in_switch_loop = False
    return outputs[pi_ager_gpio_config.gpio_light], outputs[pi_ager_gpio_config.gpio_uv]
