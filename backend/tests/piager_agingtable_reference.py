# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei opt/pi-ager/pi_ager_cl_agingtable.py.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's aging table thread, the reference for the tests of the aging programs.

The methods of ``cl_aging_thread`` between the markers "(unverändert ...)" and "Ende"
are copied from Pi-Ager without any change, which is why ruff skips this file. Left out
are ``run`` (it only starts the loop and handles exceptions), the unused
``continue_after_power_failure`` and the import of the sensor type inside
``read_dictionary_write_settings`` (line 113, a stand-in is defined below). Only what
surrounds those methods is new:

* stand-ins for Pi-Ager's modules: the database is the dict :data:`tables` with the
  tables ``config``, ``current_values`` and ``debug``, the aging table is
  :data:`agingtable_rows`; every ``write_settings`` is recorded in :data:`written`
  with the time; the logger and the helpers that recompute the offsets (ReifeOS
  evaluates them for every setpoint) do nothing; ``pi_ager_names`` turns ``xyz_key``
  into ``"xyz"`` and ``agingtable_xyz_field`` into ``"xyz"``;
* ``time.sleep`` advances :data:`current_time` (``time.time()``) and then calls
  :data:`on_tick`, so a test can start or stop the aging table or end the thread
  (``stop_received``) at a given second;
* the loop runs with Pi-Ager's debug setting ``agingtable_hours_in_seconds_debug``, so
  an hour lasts :data:`tables` ``["debug"]["agingtable_hours_in_seconds_debug"]``
  seconds (:func:`setup`).

Load a fresh copy for every run (``tests/test_control_program.py:load_reference``), the
module keeps its state in globals like Pi-Ager does.
"""

import datetime


class _Names:
    """pi_ager_names: ``xyz_key`` is the key ``"xyz"``, ``agingtable_xyz_field`` ``"xyz"``."""

    config_settings_table = "config"
    current_values_table = "current_values"
    debug_table = "debug"
    logspacer = "****************"

    def __getattr__(self, name):
        if name.endswith("_key"):
            return name.removesuffix("_key")
        if name.startswith("agingtable_") and name.endswith("_field"):
            return name.removeprefix("agingtable_").removesuffix("_field")
        raise AttributeError(name)


pi_ager_names = _Names()

tables = {"config": {}, "current_values": {}, "debug": {}}
agingtable_name = "test"
agingtable_rows = []
"""The rows of the aging table, as dicts with Pi-Ager's column names."""
written = []
"""``(time, modus, setpoint_temperature, setpoint_humidity, circulation_air_period,
circulation_air_duration, exhaust_air_period, exhaust_air_duration)`` per write."""
current_time = 0
on_tick = None


def setup(rows, config, hour_s):
    """Aging table, config values and the length of an hour; the aging table is off."""
    agingtable_rows[:] = [dict(row) for row in rows]
    tables["config"].update(
        {
            "agingtable_startperiod": 1,
            "agingtable_starthour": 1,
            "cooling_hysteresis": 1.6,
            "heating_hysteresis": 5.0,
            "humidifier_hysteresis": 3.0,
            "dehumidifier_hysteresis": 2.0,
            "delay_humidify": 5,
            "delay_cooler": 60,
            **config,
        }
    )
    tables["current_values"].update(
        {"status_agingtable": 0, "agingtable_period": 0, "agingtable_period_hour": 1}
    )
    tables["debug"].update(
        {"loglevel_console": 10, "agingtable_hours_in_seconds_debug": hour_s}
    )


class _Time:
    def sleep(self, seconds):
        global current_time
        current_time += seconds
        if on_tick is not None:
            on_tick()

    def time(self):
        return current_time


time = _Time()


class _Database:
    def get_current_time(self):
        return int(time.time())

    def get_table_value(self, table, key):
        return tables[table].get(key)

    def update_value_in_table(self, table, key, value):
        tables[table][key] = value

    def write_current_value(self, key, value):
        tables["current_values"][key] = value

    def write_stop_in_database(self, key):
        tables["current_values"][key] = 0

    def read_agingtable_name_from_config(self):
        return agingtable_name

    def get_agingtable_as_rows(self, agingtable):
        return [dict(row) for row in agingtable_rows]

    def write_settings(
        self,
        modus,
        setpoint_temperature,
        setpoint_humidity,
        circulation_air_period,
        circulation_air_duration,
        exhaust_air_period,
        exhaust_air_duration,
    ):
        tables["config"].update(
            {
                "modus": modus,
                "setpoint_temperature": setpoint_temperature,
                "setpoint_humidity": setpoint_humidity,
                "circulation_air_period": circulation_air_period,
                "circulation_air_duration": circulation_air_duration,
                "exhaust_air_period": exhaust_air_period,
                "exhaust_air_duration": exhaust_air_duration,
            }
        )
        written.append(
            (
                current_time,
                modus,
                setpoint_temperature,
                setpoint_humidity,
                circulation_air_period,
                circulation_air_duration,
                exhaust_air_period,
                exhaust_air_duration,
            )
        )


pi_ager_database = _Database()


class _Helper:
    def eval_humidifier_delay_offset(self, setpoint_temperature):
        pass

    def eval_cooler_heater_offsets(self, setpoint_temperature):
        pass


pi_ager_helper = _Helper()


class _Logger:
    def info(self, *args):
        pass

    debug = critical = info


class cl_fact_logger:
    @staticmethod
    def get_instance():
        return _Logger()


class cl_fact_main_sensor_type:
    """Stand-in for the import in line 113: only the sensor name for the log."""

    def get_instance(self):
        return self

    def _get_type_ui(self):
        return "SHT3x"


def _(text):
    return text


class cl_aging_thread:
    def __init__(self):
        self.stop_received = False

    # --- pi_ager_cl_agingtable.py, Zeilen 48-72 (unverändert) ---
    def get_dictionary_out_of_sqliterow(self, row):
        """
        function for reading the dictionary and setting the values
        """

        period_dictionary = {}
        period_dictionary[pi_ager_names.agingtable_modus_field] = row[pi_ager_names.agingtable_modus_field]
        period_dictionary[pi_ager_names.agingtable_setpoint_temperature_field] = row[pi_ager_names.agingtable_setpoint_temperature_field]
        period_dictionary[pi_ager_names.agingtable_setpoint_humidity_field] = row[pi_ager_names.agingtable_setpoint_humidity_field]
        period_dictionary[pi_ager_names.agingtable_circulation_air_duration_field] = row[pi_ager_names.agingtable_circulation_air_duration_field]
        period_dictionary[pi_ager_names.agingtable_circulation_air_period_field] = row[pi_ager_names.agingtable_circulation_air_period_field]
        period_dictionary[pi_ager_names.agingtable_exhaust_air_duration_field] = row[pi_ager_names.agingtable_exhaust_air_duration_field]
        period_dictionary[pi_ager_names.agingtable_exhaust_air_period_field] = row[pi_ager_names.agingtable_exhaust_air_period_field]
        period_dictionary[pi_ager_names.agingtable_hours_field] = row[pi_ager_names.agingtable_hours_field]

        return period_dictionary


    def get_duration_sleep(self, period_hours):
        """
        function for reading the pause duration until a new value has to be written
        """
        global hour_in_seconds
        sleep_time = period_hours * hour_in_seconds    # Anzahl der Stunden von "column" mit 3600 (Sekunden) multipliziert fuer wartezeit bis zur naechsten Periode
        return sleep_time
    # --- Ende pi_ager_cl_agingtable.py, Zeilen 48-72 ---

    # --- pi_ager_cl_agingtable.py, Zeilen 109-112 (unverändert) ---
    def read_dictionary_write_settings(self, period_dictionary, period_first_hour = 0):
        """
        function for writing the settings into the DB
        """
    # --- Ende pi_ager_cl_agingtable.py, Zeilen 109-112 ---
        # (pi_ager_cl_agingtable.py, Zeile 113, ausgelassen: Import von cl_fact_main_sensor_type)
    # --- pi_ager_cl_agingtable.py, Zeilen 114-450 (unverändert) ---

        global period_endtime
        global period_starttime_seconds
        global hour_in_seconds
        global delay_humidify
        global delay_cooling_compressor
        global cooling_hysteresis
        global heating_hysteresis
        global humidifier_hysteresis
        global dehumidifier_hysteresis

        cl_fact_logger.get_instance().debug('read_dictionary_write_settings()')

        # Allgemeingueltige Werte aus Datenbank
        self.get_general_config_values()

        # Variablen aus Dictionary setzen
        for key, value in iter(period_dictionary.items()):
            if value == None or value == '':                      # wenn ein Wert leer ist muss er aus der letzten settings.json ausgelesen  werden
                value = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, key)
                period_dictionary[key] = value
            else:
                value = int(value)
                period_dictionary[key] = value

        global duration_sleep
        duration_sleep = self.get_duration_sleep(int (period_dictionary['hours'])) # Anzahl der Stunden von "column" mit 3600 (Sekunden) multipliziert fuer wartezeit bis zur naechsten Periode

        # Aufbereitung fuer die Lesbarkeit im Logfile und Fuellen der Variablen
        modus = int(period_dictionary['modus'] + 0.5)                # Rundet auf Ganzzahl, Integer da der Modus immer Integer sein sollte

        #-------Logstring---------
        if modus == 0:
            operating_mode = "\n" + '.................................' + _('operation mode') + ': ' + _('cooling')
        elif modus == 1:
            operating_mode = "\n" + '.................................' + _('operation mode') + ': ' + _('cooling with humidify')
        elif modus == 2:
            operating_mode = "\n" + '.................................' + _('operation mode') + ': ' + _('heating with humidify')
        elif modus == 3:
            operating_mode = "\n" + '.................................' + _('operation mode') + ': ' + _('automatic with humidify')
        elif modus == 4:
            operating_mode = "\n" + '.................................' + _('operation mode') + ': ' + _('automatic with dehumidify and humidify')
        else:
            operating_mode = "\n" + '.................................' + _('operation mode wrong or set incorrectly')

        delay_cooling_compressor_logstring = ""
        setpoint_humidity_logstring = ""
        humidifier_hysteresis_logstring = ""
        dehumidifier_hysteresis_logstring = ""

        setpoint_temperature_logstring = "\n" + '.................................' + _('setpoint temperature') + ": " + str(period_dictionary['setpoint_temperature']) + " C"
        primary_hysteresis_logstring = "\n" +  '.................................' + _('primary temperature control hysteresis') + ": " + str(cooling_hysteresis) + " C"
        secondary_hysteresis_logstring = "\n" +  '.................................' + _('secondary temperature control hysteresis') + ": " + str(heating_hysteresis) + " C"

        if (modus == 0 or modus == 1 or modus == 3 or modus == 4):
            delay_cooling_compressor_logstring = "\n" + '.................................' + _('cooling compressor delay') + ": " + str(delay_cooling_compressor) + ' ' + _("seconds")

        if (modus ==  1 or modus == 2 or modus == 3 or modus == 4):
            setpoint_humidity_logstring = "\n" + '.................................' + _('setpoint humidity') + ": " + str(period_dictionary['setpoint_humidity']) + "%"
            humidifier_hysteresis_logstring = "\n" + '.................................' + _('humidifier hysteresis') + ": " + str(humidifier_hysteresis) + "%"
            dehumidifier_hysteresis_logstring = "\n" + '.................................' + _('dehumidifier hysteresis') + ": " + str(dehumidifier_hysteresis) + "%"
            delay_humidify_logstring = "\n" + '.................................' + _('humidification delay') + ": " + str(delay_humidify) + ' ' + _("minutes")

        circulation_air_period_format = int(period_dictionary['circulation_air_period'])/60
        circulation_air_period_logstring = "\n" + '.................................' + _('timer circulation air OFF duration') + ": " + str(circulation_air_period_format) + ' ' + _("minutes")
        circulation_air_duration_format = int(period_dictionary['circulation_air_duration'])/60
        circulation_air_duration_logstring = "\n" + '.................................' + _('timer circulation air ON duration') + ": " + str(circulation_air_duration_format) + ' ' + _("minutes")
        exhaust_air_period_format = int(period_dictionary['exhaust_air_period'])/60
        exhaust_air_period_logstring = "\n" + '.................................' + _('timer exhaust air OFF duration') + ": " + str(exhaust_air_period_format) + ' ' + _("minutes")
        exhaust_air_duration_format = int(period_dictionary['exhaust_air_duration'])/60
        exhaust_air_duration_logstring = "\n" + '.................................' + _('timer exhaust air ON duration') + ": " + str(exhaust_air_duration_format) + ' ' + _("minutes")
        period_hours_logstring="\n" + '.................................' + _('duration') + ": " + str(period_dictionary['hours']) + ' ' + (_('hours') if period_dictionary['hours'] > 1 else _('hour'))
        sensor_logstring = '.................................' + _('sensortype') + ": " + cl_fact_main_sensor_type().get_instance()._get_type_ui( )

        # write settings from aging table
        pi_ager_database.write_settings(modus, period_dictionary['setpoint_temperature'], period_dictionary['setpoint_humidity'], period_dictionary['circulation_air_period'], period_dictionary['circulation_air_duration'], period_dictionary['exhaust_air_period'], period_dictionary['exhaust_air_duration'])

        # get humidifier parameter from DB
        # eval delay and offset depending on setpoint temperature
        # save new delay and offset into database
        pi_ager_helper.eval_humidifier_delay_offset( period_dictionary['setpoint_temperature'])

        # update cooler and heater hysteresis offsets
        pi_ager_helper.eval_cooler_heater_offsets( period_dictionary['setpoint_temperature'])

        period_starttime_seconds = pi_ager_database.get_current_time() - period_first_hour * hour_in_seconds
        pi_ager_database.write_current_value(pi_ager_names.agingtable_period_starttime_key, period_starttime_seconds)
        period_endtime = datetime.datetime.now() + datetime.timedelta(hours = period_dictionary['hours'] - period_first_hour) # hours = parameter von datetime.timedelta

        logstring = _('values') + ': ' + operating_mode + setpoint_temperature_logstring + primary_hysteresis_logstring + secondary_hysteresis_logstring  + delay_cooling_compressor_logstring + "\n" + setpoint_humidity_logstring + humidifier_hysteresis_logstring + dehumidifier_hysteresis_logstring + delay_humidify_logstring + "\n" + circulation_air_period_logstring + circulation_air_duration_logstring + "\n" + exhaust_air_period_logstring + exhaust_air_duration_logstring + "\n" + period_hours_logstring + "\n" + sensor_logstring + "\n"
        cl_fact_logger.get_instance().info(logstring)

    def eval_final_time(self, rows, start_period, start_hour):
        """
        evaluate final time, when aging starts in rows[period] and with first_hour in period
        """
        row_number = 0                              # Setzt Variable row_number auf 0
        total_hours = int(rows[int(start_period)]["hours"]) - start_hour    # Setzt Variable duration auf 0
        total_rows = len(rows)
        if total_rows > (start_period + 1):
            for var in list(range(int(start_period) + 1, int(total_rows))):
                total_hours += int(rows[var]["hours"])      # errechnet die Gesamtdauer

        finaltime = datetime.datetime.now() + datetime.timedelta(hours = total_hours)  # hours = parameter von datetime.timedeltatotal_periods = row_number - 1
        return finaltime


    def get_general_config_values(self):
        """
        read some general config values from db: switch_on/off and delay for temperature and humidity control for log only
        """
        global delay_humidify
        global delay_cooling_compressor
        global cooling_hysteresis
        global heating_hysteresis
        global humidifier_hysteresis
        global dehumidifier_hysteresis

        cooling_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.cooling_hysteresis_key)
        heating_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.heating_hysteresis_key)
        humidifier_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.humidifier_hysteresis_key)
        dehumidifier_hysteresis = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.dehumidifier_hysteresis_key)

        delay_humidify = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.delay_humidify_key)
        delay_cooling_compressor = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.delay_cooler_key)

    def doAgingtableLoop(self):
        """
        main function for the agingtable
        """
        global period_settings
        global period_starttime_seconds
        global period_endtime
        global duration_sleep
        global hour_in_seconds

        while True:
            time.sleep(1)
            if self.stop_received:   # or not threading.main_thread().is_alive():
                break   # stop thread

            status_agingtable = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_agingtable_key)
            if status_agingtable == 0:
                continue

            last_period = int(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.agingtable_period_key))              # remember last period
            last_period_hour = int(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.agingtable_period_hour_key))    # remember last period_hour

            manual_start_period = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.agingtable_startperiod_key))
            manual_start_hour = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.agingtable_starthour_key))
            pi_ager_database.update_value_in_table(pi_ager_names.config_settings_table, pi_ager_names.agingtable_starthour_key, 1)
            pi_ager_database.update_value_in_table(pi_ager_names.config_settings_table, pi_ager_names.agingtable_startperiod_key, 1)

            period_settings = {}

            # Allgemeingueltige Werte aus Datenbank
            self.get_general_config_values()

            # Reifetabelle aus Datenbank
            agingtable = pi_ager_database.read_agingtable_name_from_config()    # Variable agingtable = Name der Reifetabelle
            agingtable = agingtable.lower()
            finaltime = None

            debug_modus = pi_ager_database.get_table_value(pi_ager_names.debug_table, pi_ager_names.loglevel_console_key)
            if debug_modus == 10:
                hour_in_seconds = pi_ager_database.get_table_value(pi_ager_names.debug_table, pi_ager_names.agingtable_hours_in_seconds_debug_key)  # zum testen Wert aus DB holen: eine Stunde vergeht in einer Sekunde
            else:
                hour_in_seconds = 3600  #Anzahl der Sek. in einer Stunde

            # Hauptprogramm

            cl_fact_logger.get_instance().info(pi_ager_names.logspacer)
            logstring = _('the climate values are now controlled by the automatic program') + ' ' + agingtable
            cl_fact_logger.get_instance().info(logstring)
            rows = pi_ager_database.get_agingtable_as_rows(agingtable)

            row_number = 0                              # Setzt Variable row_number auf 0
            total_duration = 0                          # Setzt Variable duration auf 0
            dict_agingtable={}

            for row in rows:
                total_duration += int(row["hours"])                           # errechnet die Gesamtdauer
                dict_agingtable[row_number] = self.get_dictionary_out_of_sqliterow(row)
                row_number += 1                                             # Zeilenanzahl wird hochgezaehlt (fuer Dictionary Nummer und total_periods)

            total_periods = row_number - 1

            cl_fact_logger.get_instance().debug('total duration (hours): ' + str(total_duration))
            cl_fact_logger.get_instance().debug('total periods: ' + str(total_periods + 1))

            # make shure not to start with a period out of range
            if (last_period > total_periods):
                last_period = 0
                pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, last_period)
                pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, 1)

            # how many days in last_period
            actual_dictionary = dict_agingtable[last_period] #ausgewaehlte periode aus dem Reifetabellendictionary auswaehlen
            hours_in_period = int(actual_dictionary['hours'])
            if (last_period_hour > hours_in_period):
                last_period_hour = hours_in_period
                pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, last_period_hour)

            period = last_period
            start_hour = last_period_hour
            cl_fact_logger.get_instance().debug('Last period: ' + str(period + 1) + '. Last start_hour: ' + str(start_hour))

            # Start der Reifetabelle ab bestimmter Zeit oder wenn Reifevorgang unterbrochen wurde
            continue_agingtable = False

            # Start Reifetabelle vom Anfang
            begin_agingtable = False

            if manual_start_hour != 1 or manual_start_period != 1: # Wenn ueber das Frontend ein Startstunde oder eine Startperiode eingetragen wurde
                if (manual_start_period > (total_periods + 1)):
                    manual_start_period = total_periods + 1
                actual_dictionary = dict_agingtable[manual_start_period - 1] #ausgewaehlte periode aus dem Reifetabellendictionary auswaehlen
                hours_in_period = int(actual_dictionary['hours'])
                if (manual_start_hour > hours_in_period):
                    manual_start_hour = hours_in_period
                duration_sleep = self.get_duration_sleep(hours_in_period) #Laufzeit der Periode auslesen
                period_starttime_seconds = pi_ager_database.get_current_time() - (manual_start_hour - 1) * hour_in_seconds # eigentlicher Startzeitpunkt der Periode zur Berechnung der Sleeptime
                period = manual_start_period - 1
                start_hour = manual_start_hour
                cl_fact_logger.get_instance().debug('Manual period: ' + str(period) + '. Manual start_hour: ' + str(start_hour))
                continue_agingtable = True # Boolean fuer das erkennen der manuellen Startzeit

            # Wenn period == 0 und start_day == 1 wird die Reifetabelle neu gestartet, ansonsten an der aktuellen period fortgesetzt
            elif period == 0 and start_hour == 1:
                period_starttime_seconds = 0
                duration_sleep = 0
                actual_dictionary = None  # setzt aktuelles Dictionary zurueck
                begin_agingtable = True

#            elif not self.continue_after_power_failure(dict_agingtable[period]):

                # To Do: ALARM (Piezo) einfügen
#                logstring = 'interruption agingtable' + ' "' + agingtable + '" ' + 'in period ' + str(int(period)) + '!!!'
#                cl_fact_logger.get_instance().critical(logstring)
#                pi_ager_database.write_stop_in_database(pi_ager_names.status_agingtable_key)
#                pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, 0)
#                status_agingtable = 0

            else: # setze agingtable fort nach Unterbrechung. Wir machen keine Toleranzprüfung mehr. (Sensorwerte sind im Toleranzbereich, Reifetabelle kann normal fortgesetzt werden)
                duration_sleep = self.get_duration_sleep(hours_in_period) # Laufzeit der Periode auslesen
                period_starttime_seconds = pi_ager_database.get_current_time() - (start_hour - 1) * hour_in_seconds # eigentlicher Startzeitpunkt der Periode zur Berechnung der Sleeptime
                continue_agingtable = True

            pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, period)
            pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, start_hour) #Stunde der Periode in DB schreiben
            old_current_hour = start_hour

            while True:
                time.sleep(1)
                if self.stop_received:  # Shutdown received
                    break

                status_agingtable = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_agingtable_key)
                if (status_agingtable == 0):    # user turned off aging table
                    pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, 0)
                    pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, 1)
                    break

                current_time = pi_ager_database.get_current_time()
                duration_sleep_left = period_starttime_seconds + duration_sleep - current_time

                # check here if first or next period must be activated
                if begin_agingtable or continue_agingtable or (current_time >= period_starttime_seconds + duration_sleep):

                    if period == total_periods + 1:
                        logstring = _('Program') + ' "' + agingtable + '" ' + _('ends the control.') + '\n Pi Ager ' + _('continues to work with the last values.')
                        cl_fact_logger.get_instance().info(logstring)
                        # aging table finished
                        pi_ager_database.write_stop_in_database(pi_ager_names.status_agingtable_key)
                        pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, 0)
                        pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, 1)
                        break

                    pi_ager_database.write_current_value(pi_ager_names.agingtable_period_key, period)
                    cl_fact_logger.get_instance().debug('period' + ': ' + str(int(period + 1)))
                    actual_dictionary = dict_agingtable[period]

                    if continue_agingtable: # if start with period within agingtable
                        old_current_hour = start_hour
                        pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, start_hour) #Stunde der Periode in DB schreiben
                        logstring = _('start with period ') + str(int(period + 1)) + ' ' + _('of') + ' ' + str(int(total_periods + 1))
                        cl_fact_logger.get_instance().info(logstring)
                        finaltime = self.eval_final_time(rows, period, start_hour - 1)
                        self.read_dictionary_write_settings(actual_dictionary, start_hour - 1)
                        logstring = _('next change of values') + ': ' + period_endtime.strftime('%d.%m.%Y  %H:%M')
                        cl_fact_logger.get_instance().info(logstring)
                        logstring = _('end of program') + ': ' + finaltime.strftime('%d.%m.%Y  %H:%M')
                        cl_fact_logger.get_instance().info(logstring)
                        continue_agingtable = False

                    elif begin_agingtable:   # if start with first period
                        logstring = _('start values period 1 of') + ' ' + str(int(total_periods + 1))
                        cl_fact_logger.get_instance().info(logstring)
                        finaltime = datetime.datetime.now() + datetime.timedelta(hours = total_duration)  # hours = parameter von datetime.timedelta
                        self.read_dictionary_write_settings(actual_dictionary)
                        logstring = _('next change of values') + ': ' + period_endtime.strftime('%d.%m.%Y  %H:%M')
                        cl_fact_logger.get_instance().info(logstring)
                        logstring = _('end of program') + ': ' + finaltime.strftime('%d.%m.%Y  %H:%M')
                        cl_fact_logger.get_instance().info(logstring)
                        begin_agingtable = False

                    else:   # if any other period != 0
                        logstring = _('new values for period') + ' ' + str(int(period + 1)) + ' ' + _('of') + ' ' + str(int(total_periods + 1))
                        cl_fact_logger.get_instance().info(logstring)
                        self.read_dictionary_write_settings(actual_dictionary)
                        logstring = _('next change of values') + ': ' + (period_endtime.strftime('%d.%m.%Y  %H:%M'))
                        cl_fact_logger.get_instance().info(logstring)

                        if finaltime == None:
                            finaltime = self.eval_final_time(rows, period, start_hour - 1)
                            # period_starttime = datetime.datetime.fromtimestamp(period_starttime_seconds)
                            # finaltime = period_starttime + datetime.timedelta(days = total_duration)

                        logstring = _('end of program') + ': ' + finaltime.strftime('%d.%m.%Y  %H:%M')
                        cl_fact_logger.get_instance().info(logstring)

                    period += 1
                    cl_fact_logger.get_instance().info(pi_ager_names.logspacer)

                elif (duration_sleep_left % 3600) == 0:    # log every hour
                    cl_fact_logger.get_instance().info(_('in agingtable duration_sleep-loop. duration_sleep left') + ': ' + str(datetime.timedelta(seconds=duration_sleep_left)))
                else:
                    if (duration_sleep_left % 60) == 0:    # log every minute
                        cl_fact_logger.get_instance().debug('in agingtable duration_sleep-loop. duration_sleep left: ' + str(datetime.timedelta(seconds=duration_sleep_left)))

                # remaining_days = (period_starttime_seconds + duration_sleep - current_time - 1) // day_in_seconds
                # current_day = int (actual_dictionary['days']) - remaining_days # aktueller Tag ist Tage aus Reifetabelle - die restlichen Tage
                current_hour = (current_time - period_starttime_seconds) // hour_in_seconds + 1
                if (current_hour != old_current_hour):
                    pi_ager_database.write_current_value(pi_ager_names.agingtable_period_hour_key, current_hour) # Stunde der Periode in DB schreiben
                    old_current_hour = current_hour
                    cl_fact_logger.get_instance().debug('New current hour : ' + str(current_hour))
    # --- Ende pi_ager_cl_agingtable.py, Zeilen 114-450 ---
