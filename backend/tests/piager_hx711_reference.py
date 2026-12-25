# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/sensors/pi_ager_cl_sensor_hx711.py und opt/pi-ager/pi_ager_cl_scale.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's scales, the reference for the tests of ours.

The blocks between the markers "unverändert" and "Ende" are copied from Pi-Ager without
any change, which is why ruff skips this file:

* from ``sensors/pi_ager_cl_sensor_hx711.py``: the classes ``cl_sensor_hx711`` (reading
  the HX711 bit by bit) and ``cl_scale`` (weight with reference unit, offset and the
  filter over the last readings);
* from ``pi_ager_cl_scale.py``: the scale thread up to its tare and calibration steps
  (``tara_scale``, ``get_first_calibrate_measure``, ``calculate_reference_unit``).

Only what surrounds them is new: stand-ins for ``RPi.GPIO`` and ``time`` that hand every
call to :data:`chip` and :data:`clock` (set by the tests to a simulated HX711 and a
simulated clock), and for Pi-Ager's database, names and logger. The database is the
dict :data:`tables` (``{table: {key: value}}``).
"""

import types
from statistics import mean as pi_mean
from statistics import stdev as pi_stdev

chip = None
"""The simulated HX711: ``set_sck(level)``, ``dout()`` and ``setup(pin, direction)``."""
clock = None
"""The simulated clock: ``perf_counter()`` and ``sleep(seconds)``."""
pins = {}
"""``{pin: "sck" | "dout"}``, filled by ``GPIO.setup``."""


class _Gpio:
    BCM = "BCM"
    OUT = "out"
    IN = "in"

    def setwarnings(self, flag):
        pass

    def setmode(self, mode):
        pass

    def setup(self, pin, direction):
        pins[pin] = "sck" if direction == self.OUT else "dout"
        if direction == self.OUT:
            chip.set_sck(False)  # RPi.GPIO starts an output low

    def output(self, pin, level):
        assert pins[pin] == "sck"
        chip.set_sck(bool(level))

    def input(self, pin):
        assert pins[pin] == "dout"
        return chip.dout()

    def cleanup(self):
        pass


GPIO = _Gpio()
time = types.SimpleNamespace(
    perf_counter=lambda: clock.perf_counter(),
    sleep=lambda seconds: clock.sleep(seconds),
    strftime=lambda fmt, t=None: "00:00:00",
    localtime=lambda: None,
)


# --- sensors/pi_ager_cl_sensor_hx711.py, unverändert ------------------------------------
class cl_sensor_hx711:
    def __init__(self, dout=10, pd_sck=9, gain=128):
        self.PD_SCK = pd_sck
        self.DOUT = dout

        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self.PD_SCK, GPIO.OUT)
        GPIO.setup(self.DOUT, GPIO.IN)

        # The value returned by the hx711 that corresponds to your
        # reference unit AFTER dividing by the SCALE.
        self.REFERENCE_UNIT = 1

        self.GAIN = 0
        self.OFFSET = 0
        self.lastVal = 0
        self.bitsToRead = 24
        self.twosComplementThreshold = 1 << (self.bitsToRead-1)
        self.twosComplementOffset = -(1 << (self.bitsToRead))
        self.powerDown()
        self.setGain(gain)

    def isReady(self):
        return GPIO.input(self.DOUT) == 0

    def setGain(self, gain):
        if gain == 128:
            self.GAIN = 1
        elif gain == 64:
            self.GAIN = 3
        elif gain == 32:
            self.GAIN = 2

        GPIO.output(self.PD_SCK, False)
#        print("Set gain, perform, dummy read")
        self.read()     # dummy read to setup new gain 
        
    def waitForReady(self):
        n = 0
        while (not self.isReady() and n < 500):
            n += 1
            time.sleep(0.001)

    def correctTwosComplement(self, unsignedValue):
        if unsignedValue >= self.twosComplementThreshold:
            return unsignedValue + self.twosComplementOffset
        else:
            return unsignedValue

    def read(self):
        read_repeat_counter = 0
        read_repeat_counter_max = 10
        while (read_repeat_counter <= read_repeat_counter_max):
            read_repeat_counter += 1
            GPIO.output(self.PD_SCK, False)     # leave sleep mode
            self.waitForReady()
            unsignedValue = 0
            timing_error = False
            for i in range(0, self.bitsToRead):
                start_counter = time.perf_counter()
                GPIO.output(self.PD_SCK, True)
                bitValue = GPIO.input(self.DOUT)
                GPIO.output(self.PD_SCK, False)
                bitValue = GPIO.input(self.DOUT)        # repeat reading, timing constraints
                end_counter = time.perf_counter()
                if ((end_counter - start_counter) >= 0.00010):  # choose 100 us, zero not precise enough, check if the hx711 did not turn off...
                    timing_error = True
#                    print(f"Timing error read data. Timeout {(end_counter - start_counter):f}")
                unsignedValue = unsignedValue << 1
                unsignedValue = unsignedValue | bitValue

            if timing_error == True:    # retry
#                print("Timing error read data")
                self.powerDown()
                continue
                
        # set channel and gain factor for next reading
            timing_error = False
            for i in range(self.GAIN):
                start_counter = time.perf_counter()
                GPIO.output(self.PD_SCK, True)
                bitValue = GPIO.input(self.DOUT)        # dummy read
                GPIO.output(self.PD_SCK, False)
                bitValue = GPIO.input(self.DOUT)        # dummy read
                end_counter = time.perf_counter()
                if end_counter - start_counter >= 0.00010:  # 0.00006 check if the hx711 did not turn off...
                    timing_error = True
#                    print(f"Timing error set gain. Timeout {(end_counter - start_counter):f}")
            
            if timing_error == True:    # retry
                self.powerDown()
                continue
               
            value = self.correctTwosComplement(unsignedValue)
            if (value == -1):  # some time 0xffffff is read from hx711, reading failed
#                print("Read data returns -1")
                self.powerDown()
                continue
                
            self.powerDown()
            return value
            
        return 0     # error, no valid conversion after read_repeat_counter_max retries

    def getRawWeight(self):
        value = self.read()
        value /= self.REFERENCE_UNIT
        value -= self.OFFSET
        return value

    def setOffset(self, offset):
        self.OFFSET = offset

    def setReferenceUnit(self, reference_unit):
        if reference_unit == 0:
            self.REFERENCE_UNIT = 1
        else:
            self.REFERENCE_UNIT = reference_unit

    # HX711 datasheet states that setting the PDA_CLOCK pin on high
    # for a more than 60 microseconds would power off the chip.
    # I used 100 microseconds, just in case.
    # I've found it is good practice to reset the hx711 if it wasn't used
    # for more than a few seconds.
    #
    # Due to latest HX711 Datasheet powerDown followed by powerUp does NOT reset 
    # HX711, the gain settings are not changed!
    #
    def powerDown(self):
        GPIO.output(self.PD_SCK, True)
        time.sleep(0.0001)      # 0.0001

    def powerUp(self):
        GPIO.output(self.PD_SCK, False)
        time.sleep(0.4)    # 0.0001s too short, after reset 400 ms settling time needed

class cl_scale(cl_sensor_hx711):
    def __init__(self, samples=20, dout=10, pd_sck=9, gain=128):
        super().__init__(dout, pd_sck, gain)
        self.gain = gain
        self.dout = dout
        self.pd_sck = pd_sck
        self.bitsToRead = 24
        self.samples = samples
        self.history = []

    def getWeightAppendHistory(self):
        value = self.getRawWeight()
        self.history.append(value)

    def getWeightFiltered(self):
        """Useful for continuous measurements."""
        while len(self.history) < 3:
            self.getWeightAppendHistory()
        self.getWeightAppendHistory()
        # cut to old values
        self.history = self.history[-self.samples:]

        # if more than 3 samples in history, sort values by magnitude
        # and remove min and max value
        if (len(self.history) > 3):
             temp_hist = sorted(self.history)
             temp_hist = temp_hist[1:len(temp_hist) - 1]
        else:
             temp_hist = self.history
             
        avg = pi_mean(temp_hist)
        if (len(temp_hist) < 2):
            sigma = 0
        else:
            sigma = pi_stdev(temp_hist)

        if (len(temp_hist) < 2):
           valid_values = temp_hist
        else:
           valid_values = list(filter(
               lambda val: abs(val - avg) <= sigma, temp_hist
           ))

#        if (len(valid_values) < self.samples):
#           print("valid_values : %d" % len(valid_values))

        if len(valid_values) == 0:
           return avg

#        print(*temp_hist)
#        print(*valid_values)

        avg = pi_mean(valid_values)
        return avg

    def getWeightFilteredFlushingHistory(self, samples=None):
        """Get weight for once in a while. It clears history first."""
        self.history = []
        [self.getWeightAppendHistory() for i in range(samples or self.samples)]
        return self.getWeightFiltered()

    def setSamples(self, samples):
        self.samples = samples
# --- Ende ------------------------------------------------------------------------------

tables = {}
"""Pi-Ager's tables as ``{table: {key: value}}``."""


class _Database:
    @staticmethod
    def update_value_in_table(table, key, value):
        tables[table][key] = value

    @staticmethod
    def write_stop_in_database(key):
        tables["current_values"][key] = 0

    @staticmethod
    def write_current_value(key, value):
        tables["current_values"][key] = value

    @staticmethod
    def get_table_value(table, key):
        return tables[table][key]


class _Logger:
    def debug(self, text):
        pass

    def info(self, text):
        pass


pi_ager_database = _Database()
pi_ager_names = types.SimpleNamespace(
    current_values_table="current_values",
    offset_scale_key="offset",
    referenceunit_key="referenceunit",
    calibrate_weight_key="calibrate_weight",
)
cl_fact_logger = types.SimpleNamespace(get_instance=lambda: _Logger())
cl_fact_logic_messenger = None
threading = types.SimpleNamespace(Thread=object)


def _(text):
    return text


# --- pi_ager_cl_scale.py, unverändert ---------------------------------------------------
class cl_scale_thread(threading.Thread):
    
    def __init__(self, scale_id):
        super().__init__() 
        self.scale_id = scale_id
        self.stop_received = False
        
    def run(self):
        try:
            cl_fact_logger.get_instance().debug('logging initialised __________________________')
            if self.scale_id == 0:
                cl_fact_logger.get_instance().info(_('Start scale loop1 at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
                pi_ager_database.write_current_value(pi_ager_names.scale1_thread_alive_key, 1)
            else:
                cl_fact_logger.get_instance().info(_('Start scale loop2 at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
                pi_ager_database.write_current_value(pi_ager_names.scale2_thread_alive_key, 1)
                
            self.doScaleLoop()

        except Exception as cx_error:
            cl_fact_logic_messenger().get_instance().handle_exception(cx_error)

        finally:
            if self.scale_id == 0:
                pi_ager_database.write_current_value(pi_ager_names.calibrate_scale1_key, 0)
                pi_ager_database.write_current_value(pi_ager_names.status_tara_scale1_key, 0)
                pi_ager_database.write_current_value(pi_ager_names.scale1_thread_alive_key, 0)
                cl_fact_logger.get_instance().info(_('Scale loop1 stopped at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
            else:
                pi_ager_database.write_current_value(pi_ager_names.calibrate_scale2_key, 0)
                pi_ager_database.write_current_value(pi_ager_names.status_tara_scale2_key, 0)
                pi_ager_database.write_current_value(pi_ager_names.scale2_thread_alive_key, 0)
                cl_fact_logger.get_instance().info(_('Scale loop2 stopped at') + ' ' + time.strftime('%H:%M:%S', time.localtime()))
                
            pi_ager_database.write_current_value(pi_ager_names.calibrate_weight_key, 0)
                    
    def tara_scale(self, scale, tara_key, settings_table):
        cl_fact_logger.get_instance().debug('tara_scale start ' + time.strftime('%H:%M:%S', time.localtime()))

        scale.setOffset(0)
        newOffset = scale.getWeightFilteredFlushingHistory() # delete values out of history and get new weight without offset applied
        scale.setOffset( newOffset )
        
        scale.getWeightFilteredFlushingHistory()    # fill history with new values based on new offset
        
        pi_ager_database.update_value_in_table(settings_table, pi_ager_names.offset_scale_key, newOffset)
        pi_ager_database.write_stop_in_database(tara_key)
    
        cl_fact_logger.get_instance().debug('tara performed: ' + str(round(newOffset, 3)) + 'gr' + ' ' + time.strftime('%H:%M:%S', time.localtime()))

    def get_scale_settings(self, scale_setting_rows):
        cl_fact_logger.get_instance().debug('get_scale_settings() ' + time.strftime('%H:%M:%S', time.localtime()))    
        scale_settings = {}
        for scale_setting_row in scale_setting_rows:
            scale_settings[scale_setting_row[pi_ager_names.key_field]] = scale_setting_row[pi_ager_names.value_field]

        return scale_settings
    
    def get_first_calibrate_measure(self, scale, scale_settings_table, calibrate_scale_key):
        cl_fact_logger.get_instance().debug('get_first_calibrate_measure() ' + time.strftime('%H:%M:%S', time.localtime()))

        calibrate_value_before_weight = scale.getWeightFilteredFlushingHistory()
        
        pi_ager_database.write_current_value(calibrate_scale_key, 2)
        cl_fact_logger.get_instance().debug('get_first_calibrate_measure() done. Ref.-Unit = ' + str(round(calibrate_value_before_weight, 3)) + ' ' + time.strftime('%H:%M:%S', time.localtime()))
        return calibrate_value_before_weight
    
    def calculate_reference_unit(self, scale, calibrate_scale_key, scale_settings_table, calibrate_value_first_measure):
        cl_fact_logger.get_instance().debug('calculate_reference_unit() ' + time.strftime('%H:%M:%S', time.localtime()))
        old_ref_unit = pi_ager_database.get_table_value(scale_settings_table, pi_ager_names.referenceunit_key)
        # get weight value set by the user
        calibrate_weight = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.calibrate_weight_key)
        calibrate_value_after_weight = scale.getWeightFilteredFlushingHistory()
        new_reference_unit = (calibrate_value_after_weight - calibrate_value_first_measure)/calibrate_weight * old_ref_unit
        
        if new_reference_unit == 0: # possible handling error, when weight was not attached in the second phase to the the loadcell
            pi_ager_database.write_current_value(calibrate_scale_key, 5)
        else:
            pi_ager_database.update_value_in_table(scale_settings_table, pi_ager_names.referenceunit_key, new_reference_unit)
            scale.setReferenceUnit(new_reference_unit)
            pi_ager_database.write_current_value(calibrate_scale_key, 4)
            
        cl_fact_logger.get_instance().debug('calculate_reference_unit() done. Ref.-Unit = ' + str(round(new_reference_unit, 3)) + ' ' + time.strftime('%H:%M:%S', time.localtime()))
# --- Ende ------------------------------------------------------------------------------
