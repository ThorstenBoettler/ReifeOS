# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/ATC_MiThermometer/ATC_xxxxxx.py und
# opt/pi-ager/sensors/pi_ager_cl_sensor_MiThermometer.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's MiThermometer, the reference for the tests of ours.

The blocks between the markers "unverändert" and "Ende" are copied from Pi-Ager without
any change, which is why ruff skips this file:

* from ``ATC_MiThermometer/ATC_xxxxxx.py``: the class ``ScanPrint``, the bluepy delegate
  that picks the thermometer's packets, decodes them and writes them into ``atc_data``;
* from ``sensors/pi_ager_cl_sensor_MiThermometer.py``: the class
  ``cl_sensor_MiThermometer``, which reads ``atc_data`` in the main loop, adds the
  humidity offset and gives up on data older than 120 s.

Only what surrounds them is new: stand-ins for bluepy's ``DefaultDelegate``, for
``time`` (the tests set :data:`clock`), for the base class ``cl_sensor`` (humidity offset
:data:`humidity_offset`, the dew point is left out) and for Pi-Ager's database, names,
logger and messenger. The database is the dict :data:`tables` (``{table: {key: value}}``),
the messenger events land in :data:`events`.
"""

import types

clock = None
"""Seconds since 1970 as an int, set by the tests: ``clock()``."""
tables = {"atc_device_name": {"name": "ATC_800BF3"}, "current_values": {}}
humidity_offset = 0.0
events = []


def reset():
    tables.clear()
    tables.update({"atc_device_name": {"name": "ATC_800BF3"}, "current_values": {}})
    events.clear()


class _DefaultDelegate:
    def __init__(self):
        pass


btle = types.SimpleNamespace(DefaultDelegate=_DefaultDelegate)
time = types.SimpleNamespace(time=lambda: clock())


def _write_atc_data(temperature, humidity, battvolt, battpercent, last_change):
    tables["atc_data"] = {
        "temperature": temperature,
        "humidity": humidity,
        "battvolt": battvolt,
        "battpercent": battpercent,
        "last_change": last_change,
    }


ATC_db_helper = types.SimpleNamespace(
    get_table_value_from_field=lambda table, field: tables.get(table, {}).get(field),
    get_current_time=lambda: int(clock()),
    write_atc_data=_write_atc_data,
)
pi_ager_names = types.SimpleNamespace(
    current_values_table="current_values", MiSensor_battery_key="MiSensor_battery"
)


def _update_table_val(table, key, value):
    tables[table][key] = value


pi_ager_database = types.SimpleNamespace(
    get_table_row=lambda table, row_id: tables.get(table),
    update_table_val=_update_table_val,
)


class _Logger:
    def debug(self, message):
        pass


cl_fact_logger = types.SimpleNamespace(get_instance=lambda: _Logger())


class _Messenger:
    def get_instance(self):
        return self

    def handle_event(self, event, info=None):
        events.append(event)


def cl_fact_logic_messenger():
    return _Messenger()


class cl_sensor:
    def get_humidity_offset(self):
        return humidity_offset

    def get_dewpoint(self, temperature, humidity):
        return (None, None)


# --- ATC_MiThermometer/ATC_xxxxxx.py, unverändert -------------------------------------
class ScanPrint(btle.DefaultDelegate):

    def __init__(self, opts):
        btle.DefaultDelegate.__init__(self)
        self.opts = opts
        self.device_name = ATC_db_helper.get_table_value_from_field('atc_device_name', 'name')
        if (self.device_name == None):
            self.device_name = '          '
        self.address = ("a4:c1:38:" + self.device_name[4:6] + ":" + self.device_name[6:8] + ":" + self.device_name[8:]).lower()
#        print(self.address)

    def handleDiscovery(self, dev, isNewDev, isNewData):
        if isNewDev:
            status = "new"
        elif isNewData:
            if self.opts.new:
                return
            status = "update"
        else:
            if not self.opts.all:
                return
            status = "old"

        if dev.rssi < self.opts.sensitivity:
            return

        # filter desired device, addresses must match
        if (dev.addr != self.address):
            return
            
#        print ('    Device (%s): %s (%s), %d dBm %s' %
#               (status,
#                   ANSI_WHITE + dev.addr + ANSI_OFF,
#                   dev.addrType,
#                   dev.rssi,
#                  ('' if dev.connectable else '(not connectable)'))
#               )
        device_name = '          '
        advertise_data = ''
        for (sdid, desc, val) in dev.getScanData():
            if sdid in [8, 9]:
#                print ('\t' + desc + ': \'' + ANSI_CYAN + val + ANSI_OFF + '\'')
                device_name = val
            else:
#                print ('\t' + desc + ': <' + val + '>')
                advertise_data = val
        
#        print("device name : " + device_name + ". data : " + advertise_data)
        temperature = int.from_bytes(bytearray.fromhex(advertise_data[16:20]),byteorder='little',signed=True) / 100.
        humidity = int.from_bytes(bytearray.fromhex(advertise_data[20:24]),byteorder='little',signed=False) / 100.
        batteryVoltage = int.from_bytes(bytearray.fromhex(advertise_data[24:28]),byteorder='little',signed=False) / 1000.
        batteryPercent =  int.from_bytes(bytearray.fromhex(advertise_data[28:30]),byteorder='little',signed=False)
        timestamp = ATC_db_helper.get_current_time()
        # formatted_time = datetime.fromtimestamp(timestamp)
        # syslog.syslog(syslog.LOG_INFO, f'Temperature: {temperature:.2f}. Humidity: {humidity:3.1f}. Battery voltage: {batteryVoltage:.2f}. Battery percent: {batteryPercent}. Timestamp: {formatted_time}')
        ATC_db_helper.write_atc_data( temperature, humidity, batteryVoltage, batteryPercent, timestamp)
        
#        if not dev.scanData:
#            print ('\t(no data)')
#        print
# --- Ende ------------------------------------------------------------------------------


# --- sensors/pi_ager_cl_sensor_MiThermometer.py, unverändert --------------------------
class cl_sensor_MiThermometer(cl_sensor):
    
    def __init__(self, i_sensor_type, i_active_sensor):
        # cl_fact_logger.get_instance().debug(cl_fact_logger.get_instance().me())
        self.o_active_sensor = i_active_sensor  # MAIN or SECOND
        self.o_sensor_type = i_sensor_type      # class to get second sensor name e.g.
        self.temperature = None
        self.humidity = None
        self.address = None
        self.battery = None
        self.data_timestamp = None
        self.dewpoint = None
        self.absolute_humidity = None
        self.measured_data = None
        self.event_out_of_range = False
        
    def get_current_data(self):
        # cl_fact_logger.get_instance().debug(cl_fact_logger.get_instance().me())
        Mi_Timeout = 120
        mi_data = pi_ager_database.get_table_row('atc_data', 1)
#        mi_data = pi_ager_database.get_table_value_from_field(pi_ager_names.atc_mi_thermometer_data_table, pi_ager_names.mi_data_key)
        if (mi_data != None):
#            splited_data = mi_data.split(' ')
            try:
#                self.address = splited_data[1]
#                self.temperature = float(splited_data[2])
#                self.humidity = float(splited_data[3])
#                self.battery = float(splited_data[4])
#                self.data_timestamp = int(splited_data[5])  # time in seconds when data was generated
#                self.address = splited_data[1]
                self.temperature = mi_data['temperature']
                self.humidity = mi_data['humidity']
                self.battery = mi_data['battvolt']
                self.data_timestamp = mi_data['last_change']  # time in seconds when data was generated
                current_time = int(time.time()) # current time in seconds 
                if (current_time - self.data_timestamp) > Mi_Timeout:   # when difference is greater than Mi_Timeout, then bluetooth connection may be broken
                    if self.event_out_of_range == False:
                        self.event_out_of_range = True
                        cl_fact_logger.get_instance().debug('MiSensor possibly out of range!')
                        cl_fact_logic_messenger().get_instance().handle_event('Mi_Sensor_failed') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
                    pi_ager_database.update_table_val(pi_ager_names.current_values_table, pi_ager_names.MiSensor_battery_key, None)    
                    return(None,None,None,None)
                
                hum_offset = self.get_humidity_offset()
                self.humidity += hum_offset
                if (self.humidity > 100.0):
                    self.humidity = 100.0
                if (self.humidity < 0.0):
                    self.humidity = 0.0
                    
                (self.dewpoint, self.absolute_humidity) = super().get_dewpoint(self.temperature, self.humidity)
                self.measured_data = (self.temperature, self.humidity, self.dewpoint, self.absolute_humidity)
                cl_fact_logger.get_instance().debug('MiThermometerData : ' + str(self.measured_data))
                pi_ager_database.update_table_val(pi_ager_names.current_values_table, pi_ager_names.MiSensor_battery_key, self.battery)
                cl_fact_logger.get_instance().debug('MiThermometer battery (V) : ' + str(self.battery))
                if self.event_out_of_range == True:
                        self.event_out_of_range = False
                        cl_fact_logger.get_instance().debug('MiSensor within range again!')
                        cl_fact_logic_messenger().get_instance().handle_event('Mi_Sensor_ok') #if the second parameter is empty, the value is taken from the field envent_text in table config_messenger_event 
                return(self.measured_data)
            except:
                cl_fact_logger.get_instance().debug('MiThermometerData : ' + 'Data error')
                pi_ager_database.update_table_val(pi_ager_names.current_values_table, pi_ager_names.MiSensor_battery_key, None) 
                return(None,None,None,None)
        else:
            cl_fact_logger.get_instance().debug('MiThermometerData : ' + 'Data error')
            pi_ager_database.update_table_val(pi_ager_names.current_values_table, pi_ager_names.MiSensor_battery_key, None) 
            return(None,None,None,None)
# --- Ende ------------------------------------------------------------------------------
