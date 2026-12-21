# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/mcp3204.py und opt/pi-ager/pi_ager_mcp3204.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's meat probes and current sensor on the MCP3204, the reference for step 2.8.

The blocks between the markers "unverändert" and "Ende" are copied from Pi-Ager without
any change, which is why ruff skips this file:

* from ``mcp3204.py``: the class ``MCP3204`` that talks to the converter over SPI;
* from ``pi_ager_mcp3204.py``: the class ``CONVERT_MCP`` that turns its readings into
  a temperature (NTC, Steinhart-Hart) or a current (LEM transducer, AC or DC).

Only what surrounds them is new: a stand-in for the package ``spidev``. Its ``xfer2``
answers like an MCP3204 whose channels read what :data:`raw_values` says (a function of
the channel, called once per conversion), and records every transfer in
:data:`transfers`, with the bus settings in :data:`opened`.
"""

import math
import statistics
import sys
import time
import types

raw_values = lambda channel: 2048  # noqa: E731
"""What the converter reads on a channel, 0 to 4095."""
transfers: list[list[int]] = []
opened: list[tuple[int, int, int]] = []
"""(spi device, chip select, max_speed_hz) of every SpiDev opened."""


class _SpiDev:
    def __init__(self, device, channel):
        self.device = device
        self.channel = channel
        self.max_speed_hz = 0

    def xfer2(self, data):
        opened.append((self.device, self.channel, self.max_speed_hz))
        transfers.append(list(data))
        channel = ((data[0] & 1) << 2) | (data[1] >> 6)
        raw = raw_values(channel)
        return [0, (raw >> 8) & 15, raw & 255]

    def close(self):
        pass


spidev = types.SimpleNamespace(SpiDev=_SpiDev)


# --- mcp3204.py, unverändert ------------------------------------------------------------
class MCP3204:
        def __init__(self, spi_device=1, spi_channel=0):
            self.conn = None
            self.spi_device= spi_device
            self.spi_channel = spi_channel
            self.conn = spidev.SpiDev(spi_device, spi_channel)
            self.conn.max_speed_hz = 100000 # 0,1MHz

        def __enter__(self):
             return self

        def __exit__(self, exc_type, exc_value, exc_traceback):
            self.close()

        def __del__( self ):
            self.close()

        def close(self):
            if self.conn != None:
                self.conn.close()
                self.conn = None

        def bitstring(self, n):
            s = bin(n)[2:]
            return '0'*(8-len(s)) + s

        def read(self, adc_channel=0):
# build command
#            cmd  = 128 # start bit
#            cmd +=  64 # single end / diff
#            if (adc_channel % 2) == 1:
#               cmd += 8
#            if ((adc_channel/2) % 2) == 1:
#                cmd += 16
#            if ((adc_channel/4) % 2) == 1:
#                cmd += 32

            # send & receive data
#            reply_bytes = self.conn.xfer2([cmd, 0, 0, 0])

            #
#            reply_bitstring = ''.join(self.bitstring(n) for n in reply_bytes)
            # print(reply_bitstring)

            # see also... http://akizukidenshi.com/download/MCP3204.pdf (page.20)
#            reply = reply_bitstring[7:19]
#            return int(reply, 2)

            cmd1 = 4 | 2 | ((adc_channel & 4) >> 2)
            cmd2 = (adc_channel & 3) << 6
            reply_bytes = self.conn.xfer2([cmd1,cmd2, 0])
            reply = ((reply_bytes[1] & 15) << 8) + reply_bytes[2]
            return reply
            
        def readAverage(self, adc_channel=0, nAverage=10, bDebug=0):
            raw = 0
            for i in range(nAverage):
                raw += self.read(adc_channel)
            fMean = raw / nAverage

            if bDebug:
                print('nAverage={:d}: mean value={:7.2f}ticks'.format(nAverage, fMean))
            return fMean

# --- Ende ------------------------------------------------------------------------------


mcp3204 = types.SimpleNamespace(MCP3204=MCP3204)


# --- pi_ager_mcp3204.py, unverändert ----------------------------------------------------
class CONVERT_MCP:

    def __init__(self):
        self.messWiderstand = 47
        self.sensorName = ''

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, exc_traceback):
        pass

    def __del__( self ):
        pass

    def getValue(self, sensorParameters, adcChannel):
        value = None
        unit = None
            
        # get sensor name
        self.sensorName = sensorParameters['name']
        
        # Read sensortype parameter
        if (self.sensorName[:3] == '---' ):
            return value, unit
            
        if (adcChannel < 0 or adcChannel > 3):
            return value, unit

        # check if sensor is attached, only valid for temperature sensors
        unit = 'T'
        if self.sensorName[:3] != 'LEM':
            # get raw data from mcp
            with mcp3204.MCP3204(spi_device=1, spi_channel=0) as mcp:
                rawVal = mcp.readAverage(adcChannel)

            if (rawVal < 15) or (rawVal > 4080):
                return value, unit
        
            rawVal = 4095 - rawVal
            Rtheta = self.messWiderstand*((4096.0/rawVal) - 1)
            a = sensorParameters['a']
            b = sensorParameters['b']
            c = sensorParameters['c']
            Rn = sensorParameters['Rn']
            try: 
                v = math.log(Rtheta/Rn)
                value = (1/(a + b*v + c*v*v)) - 273
                value = round(value, 3)
            except: #bei unsinnigen Werten (z.B. ein- ausstecken des Sensors im Betrieb) Wert 999.9
                value = None
                pass
        else:
            # LEM current transducers, perform rectifier in software
            unit = 'A'
            mode = sensorParameters['Mode']
            if (mode == 'AC'):
            # AC measurement
                nAverage = sensorParameters['nAverage']  
                RefVoltage = sensorParameters['RefVoltage'] 
                Sensitivity = sensorParameters['Sensitivity']
                Turns = sensorParameters['Turns']
            
            # get raw data from mcp, scale with RefVoltage, Sensitivity and Turns
                vValues = []
                with mcp3204.MCP3204(spi_device=1, spi_channel=0) as mcp:
                    for i in range(nAverage):
                        rawVal = mcp.read(adcChannel)
                        if (rawVal < 15) or (rawVal > 4080):
                           return value, unit
                        vVal = rawVal * 3.3/4095.0
                        vVal = vVal - RefVoltage
                        vVal = vVal / Sensitivity / Turns * 1000.0
                        vValues.append( vVal )

            # compute RMS
                ms = 0.0
                for i in range(nAverage):
                    ms += (vValues[i] * vValues[i])
                ms /= nAverage
                value = round(math.sqrt(ms), 3)
#            avg = statistics.mean(vValues)
#            value = round(avg, 2)
            else:
            # DC Measurement
                nAverage = sensorParameters['nAverage']  
                RefVoltage = sensorParameters['RefVoltage'] 
                Sensitivity = sensorParameters['Sensitivity']
                Turns = sensorParameters['Turns']
            # get raw data from mcp, scale with RefVoltage, Sensitivity and Turns
                with mcp3204.MCP3204(spi_device=1, spi_channel=0) as mcp:
                    rawVal = mcp.readAverage(adcChannel,nAverage)
                    if (rawVal < 15) or (rawVal > 4080):
                       return value, unit
                    vVal = rawVal * 3.3/4095.0
                    
                vVal = vVal - RefVoltage
                value = round(vVal / Sensitivity / Turns * 1000.0 , 3)
                
        return value, unit

# --- Ende ------------------------------------------------------------------------------
