#!/usr/bin/python3 
#
# WeeWX service to read data from E3/DC power station
#
# Copyright (C) 2021-2026 Johanna Karen Roedenbeck
# thanks to Tom Keffer and Matthew Wall for WeeWX weather software
# RSCP API copyright Hager Energy GmbH
# MQTT output inspired by weewx-mqtt by Matthew Wall

VERSION = "0.8"

import threading
import configobj
import time
import json
import sys
import traceback
import os.path
import http.client

try:
    from e3dc import E3DC,AuthenticationError,CommunicationError,FrameError,PollError,SendError
    has_e3dc = True
except ImportError:
    has_e3dc = False

try:
    from hoymiles_wifi.dtu import DTU
    from hoymiles_wifi.hoymiles import is_encrypted_dtu
    import asyncio
    #from google.protobuf.json_format import MessageToDict, MessageToJson
    has_dtu = True
except ImportError:
    has_dtu = False

# deal with differences between python 2 and python 3
try:
    # Python 3
    import queue
except ImportError:
    # Python 2
    # noinspection PyUnresolvedReferences
    import Queue as queue

try:
    from urllib.parse import urlparse
except ImportError:
    from urlparse import urlparse


if __name__ != '__main__':
    from weewx.engine import StdService
    import weewx.units
    import weewx.accum
    import weewx.almanac
    import weewx.xtypes
    import weeutil.weeutil
    import weewx.defaults
else:
    # for standalone testing
    import collections
    class StdService(object):
        def __init__(self, engine, config_dict):
            pass
        def bind(self,p1,p2):
            #print("bind %s %s" % (p1.__name__,p2.__name__))
            pass
    class weewx(object):
        NEW_LOOP_PACKET = 1
        NEW_ARCHIVE_RECORD = 2
        class UnknownType(Exception):
            pass
        class UnknownAggregation(Exception):
            pass
        class CannotCalculate(Exception):
            pass
        class units(object):
            def convertStd(p1, p2):
                return p1
            def convert(p1, p2):
                return (p1[0],p2,p1[2])
            obs_group_dict = collections.ChainMap()
            default_unit_label_dict = collections.ChainMap()
            default_unit_format_dict = collections.ChainMap()
            class ValueHelper(object):
                def __init__(self, x):
                    self.x = x
                @property
                def raw(self):
                    return self.x
        class accum(object):
            accum_dict = collections.ChainMap()
            class Accum(object):
                def __init__(self, x):
                    pass
                def addRecord(self,x,**kvargs):
                    pass
            class OutOfSpan(ValueError):
                pass
        class almanac(object):
            class Almanac(object):
                def __init__(self, time_ts, lat, lon,
                 altitude=None,
                 temperature=None,
                 pressure=None,
                 horizon=None,
                 moon_phases=None,
                 formatter=None,
                 converter=None):
                    pass
                def sunrise(self):
                    return weewx.units.ValueHelper(None)
                def sunset(self):
                    return weewx.units.ValueHelper(None)
        class xtypes(object):
            pass
    class weeutil(object):
        class weeutil(object):
            def to_int(x):
                return int(x)
            def to_float(x):
                return float(x)
            def startOfInterval(x,y):
                return time.time()
            def TimeSpan(x,y):
                return (x,y)
            def startOfDay(x):
                return x
    class Event(object):
        def __init__(self):
            self.packet = { 'usUnits':16 }
    class Engine(object):
        class stn_info(object):
            latitude_f = 51.123
            longitude_f = 13.040
            altitude_vt = (0,'meter','group_altitude')
        class db_binder(object):
            def get_manager(binding='wx_binding'):
                return None
        archive_interval = 300
        class db_binder(object):
            def get_manager(**kvargs):
                pass

try:
    # Test for new-style weewx logging by trying to import weeutil.logger
    import weeutil.logger
    import logging
    log = logging.getLogger("user.E3DC")

    def logdbg(msg):
        log.debug(msg)

    def loginf(msg):
        log.info(msg)

    def logerr(msg):
        log.error(msg)

except ImportError:
    # Old-style weewx logging
    import syslog

    def logmsg(level, msg):
        syslog.syslog(level, 'user.E3DC: %s' % msg)

    def logdbg(msg):
        logmsg(syslog.LOG_DEBUG, msg)

    def loginf(msg):
        logmsg(syslog.LOG_INFO, msg)

    def logerr(msg):
        logmsg(syslog.LOG_ERR, msg)


from e3dc._rscpLib import rscpFindTag

class WxE3DC(E3DC):
    
    #from e3dc._rscpLib import rscpFindTag
    
    def get_PM_data(self, pmIndex, keepAlive=False):
        
        req = ('PM_REQ_DATA', 'Container', [ 
                  ('PM_INDEX', 'Uint16', pmIndex), 
                  ('PM_REQ_POWER_L1', 'None', None), 
                  ('PM_REQ_POWER_L2', 'None', None), 
                  ('PM_REQ_POWER_L3', 'None', None), 
                  ('PM_REQ_MAX_PHASE_POWER', 'None', None),
                  ('PM_REQ_ENERGY_L1', 'None', None), 
                  ('PM_REQ_ENERGY_L2', 'None', None), 
                  ('PM_REQ_ENERGY_L3', 'None', None),
                  ('PM_REQ_VOLTAGE_L1', 'None', None), 
                  ('PM_REQ_VOLTAGE_L2', 'None', None), 
                  ('PM_REQ_VOLTAGE_L3', 'None', None),
                  ('PM_REQ_TYPE', 'None', None)])
        """
                  ('PM_REQ_16','None',None),
                  ('PM_REQ_17','None',None),
                  ('PM_REQ_19','None',None),
                  ('PM_REQ_1A','None',None),
                  ('PM_REQ_1B','None',None),
                  ('PM_REQ_1C','None',None),
                  ('PM_REQ_1D','None',None),
                  ('PM_REQ_1E','None',None),
                  ('PM_REQ_1F','None',None)])
        """
        
        reply = self.sendRequest(req, keepAlive)
        
        x = dict()
        for ii in req[2]:
            if ii[0].find('REQ')>0:
                key = ii[0].replace('_REQ_','_')
                val = rscpFindTag(reply, key)
                if val is not None:
                    key = ii[0].replace('_REQ_','_%s_' % pmIndex)
                    x[key] = val[2]
        
        return x

    def get_PVI_AC_data(self, pviIndex, phase, keepAlive=False):
        req = self.sendRequest(
            (
                "PVI_REQ_DATA",
                "Container",
                [
                        ("PVI_INDEX", "Uint16", pviIndex),
                        ("PVI_REQ_AC_POWER", "Uint16", phase),
                        ("PVI_REQ_AC_VOLTAGE", "Uint16", phase),
                        ("PVI_REQ_AC_CURRENT", "Uint16", phase),
                        ("PVI_REQ_AC_APPARENTPOWER", "Uint16", phase),
                        ("PVI_REQ_AC_REACTIVEPOWER", "Uint16", phase),
                        ("PVI_REQ_AC_ENERGY_ALL", "Uint16", phase),
                        ("PVI_REQ_AC_ENERGY_GRID_CONSUMPTION", "Uint16", phase),
                ],
            ),
            keepAlive,
        )
        return {
          'PVI_AC_POWER': rscpFindTag(rscpFindTag(req, "PVI_AC_POWER"), "PVI_VALUE")[2],
          'PVI_AC_VOLTAGE': rscpFindTag(rscpFindTag(req, "PVI_AC_VOLTAGE"), "PVI_VALUE")[2], 
          'PVI_AC_CURRENT': rscpFindTag(rscpFindTag(req, "PVI_AC_CURRENT"), "PVI_VALUE")[2],
          'PVI_AC_APPARENTPOWER': rscpFindTag(rscpFindTag(req, "PVI_AC_APPARENTPOWER"), "PVI_VALUE")[2],
          'PVI_AC_REACTIVEPOWER': rscpFindTag(
                        rscpFindTag(req, "PVI_AC_REACTIVEPOWER"), "PVI_VALUE"
                    )[2],
          'PVI_AC_ENERGY_ALL': rscpFindTag(
                        rscpFindTag(req, "PVI_AC_ENERGY_ALL"), "PVI_VALUE"
                    )[2],
          'PVI_AC_ENERGY_GRID_CONSUMPTION': rscpFindTag(
                        rscpFindTag(req, "PVI_AC_ENERGY_GRID_CONSUMPTION"), "PVI_VALUE"
                    )[2]
          }
    
    def get_PVI_DC_data(self, pviIndex, string, keepAlive=False):
        req = self.sendRequest(
            (
                "PVI_REQ_DATA",
                "Container",
                [
                        ("PVI_INDEX", "Uint16", pviIndex),
                        ("PVI_REQ_DC_POWER", "Uint16", string),
                        ("PVI_REQ_DC_VOLTAGE", "Uint16", string),
                        ("PVI_REQ_DC_CURRENT", "Uint16", string),
                        ("PVI_REQ_DC_STRING_ENERGY_ALL", "Uint16", string),
                ],
            ),
            keepAlive
        )
        return {
            'PVI_DC_POWER': rscpFindTag(rscpFindTag(req, "PVI_DC_POWER"), "PVI_VALUE")[2],
            'PVI_DC_VOLTAGE': rscpFindTag(rscpFindTag(req, "PVI_DC_VOLTAGE"), "PVI_VALUE")[2],
            'PVI_DC_CURRENT': rscpFindTag(rscpFindTag(req, "PVI_DC_CURRENT"), "PVI_VALUE")[2],
            'PVI_DC_ENERGY_ALL': rscpFindTag(
                        rscpFindTag(req, "PVI_DC_STRING_ENERGY_ALL"), "PVI_VALUE"
                    )[2]
        }
 
    def get_EP_data(self, keepAlive=False):
        x = dict()
        tags = {'EP_REQ_IS_READY_FOR_SWITCH','EP_REQ_IS_GRID_CONNECTED','EP_REQ_IS_ISLAND_GRID','EP_REQ_IS_INVALID_STATE','EP_REQ_IS_POSSIBLE'}
        last = len(tags)-1
        for idx, tag in enumerate(tags):
            reply = self.sendRequest((tag,'Bool',None),True if idx<last else keepAlive)
            reply_tag = tag.replace('_REQ_','_')
            x[reply_tag] = rscpFindTag(reply,reply_tag)[2]
        return x


class Cache(list):
    """ Cache the last measurements 
    
        Instances of this class are used to cache the last `size` measurements
        to later write them down to a file in case of an incident. Writing
        the cache to the file is not included in this class because it 
        depends on the kind of data in the cache.
        
        If the cache was recently written, the `silence` attribute makes
        sure, it is not written again too fast.
    """

    def __init__(self, size, silence=1000):
        super(Cache, self).__init__([None]*size)
        self.pointer = 0
        if silence<1: silence = 1
        self.wait = -silence
        self.silence = silence
    
    def put(self, data):
        """ put a new value into the cache and discard the oldest one """
        self[self.pointer] = data
        self.pointer = (self.pointer+1)%len(self)
    
    def get(self):
        """ get the actual cache """
        return self[self.pointer:]+self[:self.pointer]
    
    def set_ready(self, wait):
        """ mark the cache to be written after `wait` calls """
        if self.wait<0: self.wait += wait+self.silence
    
    def is_ready(self):
        """ check if the cache is ready to be written """
        if self.wait>-self.silence: self.wait -= 1
        return self.wait==0


# unit labels for optional MQTT output
try:
    from user.mqtt import UNIT_REDUCTIONS
except ImportError:
    UNIT_REDUCTIONS = {
        'watt_per_meter_squared': 'Wpm2',
        'uv_index': None,
        'percent': None,
        'unix_epoch': None }

ACCUM_SUM = { 'extractor':'sum' }
ACCUM_STRING = { 'accumulator':'firstlast','extractor':'last' }
ACCUM_LAST = { 'extractor':'last' }
ACCUM_MIN = { 'extractor':'min' }
ACCUM_MAX = { 'extractor':'max' }
    
E3DC_OBS = {
    # storage
    'consumption_battery':('emsBatteryPower','watt','group_power',None),
    'stateOfCharge':('emsBatteryCharge','percent','group_percent',None),
    'charge':('emsBatteryChargePower','watt','group_power',None),
    'discharge':('emsBatteryDischargePower','watt','group_power',None),
    'sumBatteryChargeEnergy':('sumBatteryChargeEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sumBatteryDischargeEnergy':('sumBatteryDischargeEnergy','watt_hour','group_energy',ACCUM_SUM),
    # supply
    'production_grid':('emsGridPower','watt','group_power',None),
    'gridIn':('emsGridPurchasePower','watt','group_power',None),
    'gridOut':('emsGridFeedinPower','watt','group_power',None),
    'production_solar':('emsSolarPower','watt','group_power',None),
    'production_add':('emsAddPower','watt','group_power',None),
    'sumSolarEnergy':('sumSolarEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sumGridInEnergy':('sumGridPurchaseEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sumGridOutEnergy':('sumGridFeedinEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sumAddEnergy':('sumAddEnergy','watt_hour','group_energy',ACCUM_SUM),
    # consumption
    'consumption_house':('emsHousePower','watt','group_power',None),
    'consumption_wallbox':('emsWallPower','watt','group_power',None),
    'selfConsumption':('emsSelfConsumption','percent','group_percent',None),
    'autarky':('emsAutarky','percent','group_percent',None),
    'sumHouseEnergy':('sumHouseEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sumWallEnergy':('sumWallEnergy','watt_hour','group_energy',ACCUM_SUM),
    # balance
    'balance':('emsBalance','watt','group_power',None),
    # static values
    'installedPeakPower':('installedPVPeakPower','watt','group_power',None),
    'installedBatteryCapacity':('installedBatteryCapacity','watt_hour','group_energy',None),
    'maxAcPower':('pvMaxAcPower','watt','group_power',None),
    'maxBatChargePower':('pvMaxBatChargePower','watt','group_power',None),
    'maxBatDischargePower':('pvMaxBatDischargePower','watt','group_power',None),
    # PM
    'PM_6_POWER_L1':('pmGridPowerL1','watt','group_power',None),
    'PM_6_POWER_L2':('pmGridPowerL2','watt','group_power',None),
    'PM_6_POWER_L3':('pmGridPowerL3','watt','group_power',None),
    'PM_6_VOLTAGE_L1':('pmGridVoltageL1','volt','group_volt',None),
    'PM_6_VOLTAGE_L2':('pmGridVoltageL2','volt','group_volt',None),
    'PM_6_VOLTAGE_L3':('pmGridVoltageL3','volt','group_volt',None),
    'PM_6_ENERGY_L1':('pmGridEnergyL1','watt_hour','group_energy',ACCUM_LAST),
    'PM_6_ENERGY_L2':('pmGridEnergyL2','watt_hour','group_energy',ACCUM_LAST),
    'PM_6_ENERGY_L3':('pmGridEnergyL3','watt_hour','group_energy',ACCUM_LAST),
    'pmGridVoltageMax':('pmGridVoltageMax','volt','group_volt',ACCUM_MAX),
    'pmGridVoltageMin':('pmGridVoltageMin','volt','group_volt',ACCUM_MIN),
    'pmGridOkDur':('pmGridOkDur','hour','group_deltatime',ACCUM_SUM),
    'pmGridOkAvailableDur':('pmGridOkAvailableDur','hour','group_deltatime',ACCUM_SUM),
    'pmGridNotOkDur':('pmGridNotOkDur','hour','group_deltatime',ACCUM_SUM),
    # EP
    'epGridConnectedDur':('epGridConnectedDur','hour','group_deltatime',ACCUM_SUM),
    'epIslandDur':('epIslandDur','hour','group_deltatime',ACCUM_SUM),
    'epGridConnectedAvailableDur':('epGridConnectedAvailableDur','hour','group_deltatime',ACCUM_SUM),
    'epIslandAvailableDur':('epIslandAvailableDur','hour','group_deltatime',ACCUM_SUM),
    'epCommunicationFailureDur':('epCommunicationFailureDur','hour','group_deltatime',ACCUM_SUM),
    # PVI
    'PVI_DC_VOLTAGE_T0':('pviDCvoltageT0','volt','group_volt',None),
    'PVI_DC_CURRENT_T0':('pviDCcurrentT0','amp','group_amp',None),
    'PVI_DC_POWER_T0':('pviDCpowerT0','watt','group_power',None),
    'PVI_DC_ENERGY_ALL_T0':('pviDCenergyT0','watt_hour','group_energy',ACCUM_LAST),

    'PVI_DC_VOLTAGE_T1':('pviDCvoltageT1','volt','group_volt',None),
    'PVI_DC_CURRENT_T1':('pviDCcurrentT1','amp','group_amp',None),
    'PVI_DC_POWER_T1':('pviDCpowerT1','watt','group_power',None),
    'PVI_DC_ENERTY_ALL_T1':('pviDCenergyT1','watt_hour','group_energy',ACCUM_LAST),

    'PVI_AC_APPARENTPOWER_L1':('pviACapparentPowerL1','watt','group_power',None),
    'PVI_AC_POWER_L1':('pviACpowerL1','watt','group_power',None),
    'PVI_AC_REACTIVEPOWER_L1':('pviACreactivePowerL1','watt','group_power',None),
    'PVI_AC_VOLTAGE_L1':('pviACvoltageL1','volt','group_volt',None),
    'PVI_AC_CURRENT_L1':('pviACcurrentL1','amp','group_amp',None),
    'PVI_AC_ENERGY_ALL_L1':('pviACenergyL1','watt_hour','group_energy',ACCUM_LAST),

    'PVI_AC_APPARENTPOWER_L2':('pviACapparentPowerL2','watt','group_power',None),
    'PVI_AC_POWER_L2':('pviACpowerL2','watt','group_power',None),
    'PVI_AC_REACTIVEPOWER_L2':('pviACreactivePowerL2','watt','group_power',None),
    'PVI_AC_VOLTAGE_L2':('pviACvoltageL2','volt','group_volt',None),
    'PVI_AC_CURRENT_L2':('pviACcurrentL2','amp','group_amp',None),
    'PVI_AC_ENERGY_ALL_L2':('pviACenergyL2','watt_hour','group_energy',ACCUM_LAST),

    'PVI_AC_APPARENTPOWER_L3':('pviACapparentPowerL3','watt','group_power',None),
    'PVI_AC_POWER_L3':('pviACpowerL3','watt','group_power',None),
    'PVI_AC_REACTIVEPOWER_L3':('pviACreactivePowerL3','watt','group_power',None),
    'PVI_AC_VOLTAGE_L3':('pviACvoltageL3','volt','group_volt',None),
    'PVI_AC_CURRENT_L3':('pviACcurrentL3','amp','group_amp',None),
    'PVI_AC_ENERGY_ALL_L3':('pviACenergyL3','watt_hour','group_energy',ACCUM_LAST),

    }

MYPV_OBS = {
    'temp1':('heataccuTemp','degree_C','group_temperature',None),
    'volt_out':('heataccuVoltage','volt','group_volt',None),
    'power_act':('heataccuPower','watt','group_power',None),
    'volt_mains':('heataccuMainsVoltage','volt','group_volt',None),
    'curr_mains':('heataccuMainsCurrent','amp','group_amp',None),
    'freq':('heataccuMainsFrequency','hertz','group_frequency',None)
    }

SHELLY_OBS = {
    # 3-phase
    'a_voltage':('VoltageL1','volt','group_volt',None),
    'b_voltage':('VoltageL2','volt','group_volt',None),
    'c_voltage':('VoltageL3','volt','group_volt',None),
    'a_current':('CurrentL1','volt','group_amp',None),
    'b_current':('CurrentL2','volt','group_amp',None),
    'c_current':('CurrentL3','volt','group_amp',None),
    'n_current':('CurrentN','volt','group_amp',None),
    'a_freq':('FrequencyL1','hertz','group_frequency',None),
    'b_freq':('FrequencyL2','hertz','group_frequency',None),
    'c_freq':('FrequencyL3','hertz','group_frequency',None),
    'a_pf':('PowerFactorL1',None,None,None),
    'b_pf':('PowerFactorL2',None,None,None),
    'c_pf':('PowerFactorL3',None,None,None),
    'a_act_power':('PowerL1','watt','group_power',None),
    'b_act_power':('PowerL2','watt','group_power',None),
    'c_act_power':('PowerL3','watt','group_power',None),
    'a_aprt_power':('ApparentPowerL1','watt','group_power',None), # VA
    'b_aprt_power':('ApparentPowerL2','watt','group_power',None), # VA
    'c_aprt_power':('ApparentPowerL3','watt','group_power',None), # VA
    'total_act_power':('Power','watt','group_power',None),
    'total_aprt_power':('ApparentPower','watt','group_power',None), # VA
    'a_total_act_energy':('ConsumedEnergyL1','watt_hour','group_energy',None),
    'b_total_act_energy':('ConsumedEnergyL2','watt_hour','group_energy',None),
    'c_total_act_energy':('ConsumedEnergyL3','watt_hour','group_energy',None),
    'a_total_act_ret_energy':('ProducedEnergyL1','watt_hour','group_energy',None),
    'b_total_act_ret_energy':('ProducedEnergyL2','watt_hour','group_energy',None),
    'c_total_act_ret_energy':('ProducedEnergyL3','watt_hour','group_energy',None),
    'total_act':('ConsumedEnergy','watt_hour','group_energy',None),
    'total_act_ret':('ProducedEnergy','watt_hour','group_energy',None),
    # 1-phase
    'voltage':('Voltage','volt','group_volt',None),
    'current':('Current','amp','group_amp',None),
    'freq':('Frequency','hertz','group_frequency',None),
    'act_power':('Power','watt','group_power',None),
    'ret_act_power':('RetPower','watt','group_power',None),
    'total_act_energy':('ConsumedEnergy','watt_hour','group_energy',ACCUM_LAST),
    'total_act_ret_energy':('ProducedEnergy','watt_hour','group_energy',ACCUM_LAST),
    # switch
    'pf':('PowerFactor',None,None,None),
    'apower':('Power','watt','group_power',None),
    'aprtpower':('ApparentPower','watt','group_power',None), # VA
    'on':('OnDur','second','group_deltatime',ACCUM_SUM),
    # calculated values
    'sum_total_act_energy':('SumConsumedEnergy','watt_hour','group_energy',ACCUM_SUM),
    'sum_total_act_ret_energy':('SumProducedEnergy','watt_hour','group_energy',ACCUM_SUM),
}

DTU_SGS_OBS = {
    'voltage':('pviACvoltage','volt','group_volt',None),
    'frequency':('pviACfrequency','hertz','group_frequency',None),
    'active_power':('pviACpower','watt','group_power',None),
    'reactive_power':('pviACreactivePower','watt','group_power',None),
    'power_factor':('pviACpowerFactor',None,None,None),
    'current':('pviACcurrent','amp','group_amp',None),
    'temperature':('pviTemp','degree_C','group_temperature',None),
    # calculated values
    'energy_daily':('pviDCenergyToday','watt_hour','group_energy',ACCUM_LAST),
    'energy_total':('pviDCenergy','watt_hour','group_energy',ACCUM_LAST),
    'U*I*cos(phi)':('calculatedPower','watt','group_power',None),
    'sum_energy_total':('sumSolarEnergy','watt_hour','group_energy',ACCUM_SUM),
}

DTU_PV_OBS = {
    'voltage':('pviDCvoltage','volt','group_volt',None),
    'current':('pviDCcurrent','amp','group_amp',None),
    'power':('pviDCpower','watt','group_power',None),
    'energy_total':('pviDCenergy','watt_hour','group_energy',ACCUM_LAST),
    'energy_daily':('pviDCenergyToday','watt_hour','group_energy',ACCUM_LAST),
}

NETZFREQUENZMESSUNGDE_OBS = {
    'frequency':('internetGridFrequency','hertz','group_frequency',None)
    }

WX_OBS = [
    'dateTime','interval',
    'radiation','maxSolarRad',
    'solarAzimuth','solarAltitude','solarPath']

def get_obs_dict(protocol):
    """ get the observation type dictionary from protocol """
    if protocol.upper()=='RSCP':
        return E3DC_OBS
    if protocol.upper()=='MYPV':
        return MYPV_OBS
    if protocol.upper()=='DTU':
        return DTU_SGS_OBS
    if protocol.lower()=='shelly':
        return SHELLY_OBS
    if protocol.lower()=='netzfrequenzmessungde':
        return NETZFREQUENZMESSUNGDE_OBS
    return dict()

##############################################################################
#    Database schema                                                         #
##############################################################################

"""
This schema is used to create a separate database to store the data of the 
solar power plant and additional devices. It is created out of the 
translation tables before. If the weather station includes a radiation 
sensor, its readings are included here, too.
"""

exclude_from_summary = ['dateTime', 'usUnits', 'interval'] + [
    E3DC_OBS[e][0] for e in E3DC_OBS if E3DC_OBS[e][3]==ACCUM_LAST ] + [
    'solarAzimuth', 'solarAltitude', 'solarPath' ]
    
table = [('dateTime',             'INTEGER NOT NULL UNIQUE PRIMARY KEY'),
         ('usUnits',              'INTEGER NOT NULL'),
         ('interval',             'INTEGER NOT NULL'),
         ('solarAzimuth',         'REAL'),
         ('solarAltitude',        'REAL'),
         ('solarPath',            'REAL'),
         ('radiation',            'REAL'),
         ('maxSolarRad',          'REAL'),
         ('gridFrequency',        'REAL')] + [
         (E3DC_OBS[key][0],'REAL') for key in E3DC_OBS] + [
         (MYPV_OBS[key][0],'REAL') for key in MYPV_OBS] + [
         (NETZFREQUENZMESSUNGDE_OBS[key][0],'REAL') for key in NETZFREQUENZMESSUNGDE_OBS]

day_summaries = [(e[0], 'scalar') for e in table
                 if e[0] not in exclude_from_summary] 

schema = {
    'table': table,
    'day_summaries' : day_summaries
}

##############################################################################

def _get_obs_type(tag):
    if tag is None: return None
    result = tag.split('_')
    rtn = result[0].lower()
    for ii in result[1:]:
        rtn = rtn + ii.capitalize()
    return rtn

##############################################################################
#    Base thread for retrieving data                                         #
##############################################################################

class BaseThread(threading.Thread):

    def __init__(self, thread_name, protocol):
        super(BaseThread,self).__init__()
        self.name = thread_name
        self.protocol = protocol
        # mark thread as active
        self.running = True
        # buffer for the received data
        self.lock = threading.Lock()
        self.evt = threading.Event()
        self.data = []
        self.last_get_ts = time.time()
        self.obs_dict = dict()
        
    def shutDown(self):
        """ request shutdown of the thread """
        self.running = False
        self.evt.set()
        loginf("thread '%s': shutdown requested" % self.name)

    def get_data(self):
        """ get buffered data and empty buffer """
        try:
            self.lock.acquire()
            try:
                last_ts = self.data[-1]['time']
                interval = last_ts - self.last_get_ts
                self.last_get_ts = last_ts
            except (LookupError,TypeError,ValueError,ArithmeticError):
                interval = None
            data = self.data
            self.data = []
        finally:
            self.lock.release()
        #loginf("get_data interval %s data %s" % (interval,data))
        return data,interval

    def put_data(self, x):
        """ store newly received data to buffer and to MQTT queue if any """
        if x:
            if self.mqtt_queue and self.mqtt_topic:
                try:
                    self.mqtt_queue.put(
                                (self.mqtt_topic,x,self.protocol),
                                block=False)
                except queue.Full:
                    # If the queue is full (which should not happen),
                    # ignore the packet
                    pass
                except (KeyError,ValueError,LookupError,ArithmeticError) as e:
                    logerr("thread '%s': %s" % (self.name,e))
            try:
                self.lock.acquire()
                self.data.append(x)
            finally:
                self.lock.release()

##############################################################################
#    Thread to retriev data from Hoymiles inverter
##############################################################################

class DTUThread(BaseThread):

    DECIMALS = {
        'voltage': 0.1,                # SGS (AC), PV (DC)
        'frequency': 0.01,             # SGS (AC)
        'active_power': 0.1,           # SGS (AC)
        'current': 0.01,               # SGS (AC), PV (DC)
        'power_factor': 0.001,         # SGS (AC)
        'temperature': 0.1,            # SGS
        'warning_number':1,            # SGS
        'link_status':1,               # SGS
        'modulation_index_signal': 1,  # SGS
        'power':0.1,                   # PV (DC)
        'energy_total': 1.0,           # PV (DC)
        'energy_daily': 1.0,           # PV (DC)
        'error_code': 1,               # PV (DC)
    }
    
    def  __init__(self, thread_name, protocol, address, inverter_list, query_interval, mqtt_queue, mqtt_topic):
        super(DTUThread, self).__init__(thread_name, protocol)
        self.address = address
        self.query_interval = weeutil.weeutil.to_float(query_interval)
        self.mqtt_queue = mqtt_queue
        self.mqtt_topic = mqtt_topic
        self.last_energy = dict()
        # set the observation tpyes according to the configured list of inverters
        if inverter_list:
            self.inv_key = lambda sn,obs: '%s:%s' % (sn,obs)
            for name, conf in inverter_list:
                sn = conf.get('serial_number')
                prefix = conf.get('prefix','')
                suffix = conf.get('suffix','')
                if not prefix and not suffix: prefix = name
                loginf("thread '%s', host '%s': observation types of inverter '%s', S/N '%s' have prefix '%s', suffix '%s'" % (self.name, self.address, name, sn, prefix, suffix))
                for obs, val in DTU_SGS_OBS.items():
                    self.obs_dict[self.inv_key(sn,obs)] = (
                        '%s%s%s%s' % (
                            prefix.lower(),
                            val[0][0].upper() if prefix else val[0][0],
                            val[0][1:],
                            suffix
                        ),
                        val[1],val[2],val[3]
                    )
                for track in range(4):
                    for obs, val in DTU_PV_OBS.items():
                        self.obs_dict['%s:T%s' % (self.inv_key(sn,obs),track+1)] = (
                            '%s%s%s%sT%s' % (
                                prefix.lower(),
                                val[0][0].upper() if prefix else val[0][0],
                                val[0][1:],
                                suffix,
                                track
                            ),
                            val[1],val[2],val[3]
                        )
                sumSolarEnergy_name = '%s%sumSolarEnergy%s' % (
                    prefix,
                    'S' if prefix else 's',
                    suffix,
                )
        else:
            self.inv_key = lambda sn,obs: str(obs)
            self.obs_dict = DTU_SGS_OBS
        loginf("thread '%s', host '%s': initialized" % (self.name,self.address))

    async def open_device(self):
        """ open connection to DTU and receive encryption info """
        dtu = DTU(self.address)
        info = await dtu.async_app_information_data()
        if not info:
            logerr('Could not read DTU information. Waiting 60 seconds.')
            return None
        #loginf('info %s' % MessageToDict(info))
        loginf("thread '%s', host '%s': DTU S/N %s, PV inverter S/N %s" % (
            self.name, self.address,
            info.dtu_serial_number,
            ', '.join([str(i.pv_serial_number) for i in info.pv_info])
        ))
        # encryption data
        dtu.dtu_time_offset = info.timestamp - round(time.time())
        dtu.is_encrypted = bool(is_encrypted_dtu(info.dtu_info.dfs))
        dtu.enc_rand = info.dtu_info.enc_rand
        return dtu
    
    async def read_data(self, dtu):
        """ get data from DTU """
        return await dtu.async_get_real_data_new()

    def process_reply(self, reply):
        """ process actual data 
        
            Note: During the night no measurements are sent. The reply 
                  contains the serial number and the warning number
                  only.
        """
        # data fields: device_serial_number, timestamp, ap, firmware_version, sgs_data, pv_data
        x = dict()
        energy = dict()
        # inverter readings
        # data fields: serial_number, firmware_version, voltage, frequency, active_power, current, power_factor, temperature, warning_number, link_status, modulation_index_signal
        for sgs in reply.sgs_data:
            # inverter serial number
            sn = sgs.serial_number
            # inverter readings
            for obs, val in sgs.ListFields():
                try:
                    obs_name = obs.name
                    #loginf('%s %s' % (obs_name,val))
                    x[self.inv_key(sn,obs_name)] = round(weeutil.weeutil.to_float(val)*DTUThread.DECIMALS[obs_name],3) if obs_name in DTUThread.DECIMALS else val
                except (ValueError, TypeError, ArithmeticError):
                    pass
            # initialize energy calculation
            try:
                energy[sn] = {
                    'ac':sgs.active_power,
                    'power':0,
                    'power_ct':0,
                    'energy_total':0,
                    'energy_total_ct':0,
                    'energy_daily':0,
                    'energy_daily_ct':0,
                }
            except LookupError:
                pass
            try:
                x[self.inv_key(sn,'U*I*cos(phi)')] = round(sgs.voltage*DTUThread.DECIMALS['voltage']*sgs.current*DTUThread.DECIMALS['current']*sgs.power_factor*DTUThread.DECIMALS['power_factor'],1)
            except (ValueError, TypeError, ArithmeticError):
                pass
            #loginf('active_power %s, U*I*cos(phi) %s, power factor %s' % (sgs.active_power*0.1,sgs.voltage*0.1*sgs.current*0.01*sgs.power_factor*0.001,sgs.power_factor*0.001))
        # pv module readings
        # data fields: serial_number, port_number, voltage, current, power, energy_total, energy_daily, error_code
        for pv in reply.pv_data:
            #loginf('pvData %s' % pv)
            # inverter serial number
            sn = pv.serial_number
            # tracker
            track = pv.port_number
            # pv module readings
            for obs, val in pv.ListFields():
                try:
                    obs_name = obs.name
                    if obs_name in DTUThread.DECIMALS:
                        x['%s:T%s' % (self.inv_key(sn,obs_name),track)] = round(weeutil.weeutil.to_float(val)*DTUThread.DECIMALS[obs_name],3)
                    if obs_name in {'energy_total', 'energy_daily', 'power'}:
                        energy[sn][obs_name] += val
                        energy[sn]['%s_ct' % obs_name] += 1
                except (ValueError, TypeError, ArithmeticError, LookupError):
                    pass
        # energy
        for sn, val in energy.items():
            new_energy = {'energy_daily':0, 'energy_total':None}
            # eta
            try:
                eta = float(val['ac'])/float(val['power'])
                x[self.inv_key(sn,'eta')] = eta
                #loginf('eta %s' % eta)
            except (ValueError, TypeError, ArithmeticError):
                eta = None
            # energy
            # Note: The readings are integer. So there is no accuracy issue
            #       with an ever increasing value as Python has no maximum
            #       integer.
            for obs in {'energy_daily', 'energy_total'}:
                try:
                    if val['%s_ct' % obs]:
                        el = val[obs]
                        x[self.inv_key(sn,obs)] = round(
                            weeutil.weeutil.to_float(el)*DTUThread.DECIMALS[obs],
                            3
                        )
                        new_energy[obs] = el
                        last = self.last_energy.get(sn,dict()).get(obs)
                        if last is not None and el>=last:
                            diff = weeutil.weeutil.to_float(el-last)
                            x[self.inv_key(sn,'sum_%s' % obs)] = diff*eta*DTUThread.DECIMALS[obs] if diff!=0 else 0.0
                except (ValueError, TypeError, ArithmeticError):
                    pass
            # remember the last energy readings
            try:
                self.last_energy[sn] = {
                    'energy_daily': new_energy.get('energy_daily'),
                    'energy_total': new_energy.get('energy_total'),
                    'timestamp': reply.timestamp,
                }
            except (ValueError, TypeError, LookupError):
                pass
        # queue data
        if x: self.put_data(x)
    
    def run(self):
        loginf("thread '%s', host '%s': starting" % (self.name, self.address))
        try:
            dtu = None
            last_status = 0
            failure_wait = 60
            while self.running:
                # open connection to DTU
                if dtu is None:
                    dtu = asyncio.run(self.open_device())
                # read data
                if dtu is not None:
                    # read data
                    reply = asyncio.run(self.read_data(dtu))
                    if reply:
                        self.process_reply(reply)
                        failure_wait = 60
                    else:
                        dtu = None
                    self.evt.wait(self.query_interval)
                else:
                    # opening connection failed
                    self.evt.wait(failure_wait)
                    if failure_wait<300: failure_wait *= 2
        except Exception as e:
            logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
            for ii in traceback.format_tb(e.__traceback__):
                for jj in ii.splitlines():
                    logerr("thread '%s', host '%s': *** %s" % (self.name,self.address,jj.replace('\n',' ').strip()))
        finally:
            loginf("thread '%s', host '%s' stopped" % (self.name,self.address))


##############################################################################
#    Thread to retrieve data from myPV
##############################################################################

class MyPVThread(BaseThread):

    #import http.client
    
    def __init__(self, thread_name, protocol, address, query_interval, mqtt_queue, mqtt_topic):
        super(MyPVThread,self).__init__(thread_name, protocol)
        self.address = address
        self.query_interval = weeutil.weeutil.to_float(query_interval)
        self.mqtt_queue = mqtt_queue
        self.mqtt_topic = mqtt_topic
        self.acthor9s = None
        self.obs_dict = MYPV_OBS
        loginf("thread '%s', host '%s': initialized" % (self.name,self.address))
        
    def read_device_config(self):
        """ read config out of device """
        loginf("thread '%s', host '%s': read device config" % (self.name,self.address))
        reply = None
        try:
            connection = http.client.HTTPConnection(self.address)
            connection.request('GET','/setup.jsn')
            response = connection.getresponse()
            if response.status==200:
                reply = response.read()
            else:
                logerr("thread '%s', host '%s': Status %s - %s" % (self.name,self.address,response.status,response.reason))
        except http.client.HTTPException as e:
            logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
        except OSError as e:
            loginf("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
        finally:
            connection.close()
        if reply:
            x = json.loads(reply)
            loginf("thread '%s', host '%s': S/N %s" % (self.name,self.address,x.get('serialno','unknown')))
            # value: 1 for AC-THOR, 2 for AC-THOR 9s
            self.acthor9s = x.get('acthor9s')
            try:
                self.acthor9s = weeutil.weeutil.to_int(self.acthor9s)
            except Exception:
                pass
            loginf("thread '%s', host '%s': type %s - %s" % (self.name,self.address,self.acthor9s,'AC-THOR'))
            if self.acthor9s==1:
                # AC-THOR --> MYPV_OBS already contains the right key
                pass
            elif self.acthor9s==2:
                # AC-THOR 9s --> replace 'power_act' by 'power_ac9'
                MYPV_OBS['power_ac9'] = MYPV_OBS.pop('power_act')


    def run(self):
        self.read_device_config()
        loginf("thread '%s', host '%s': starting" % (self.name,self.address))
        try:
            last_status = 0
            while self.running:
                reply = None
                try:
                    connection = http.client.HTTPConnection(self.address)
                    connection.request('GET','/data.jsn')
                    response = connection.getresponse()
                    if response.status!=last_status:
                        last_status = response.status
                        loginf("thread '%s', host '%s': Status %s - %s" % (self.name,self.address,response.status,response.reason))
                    if response.status==200:
                        reply = response.read()
                except http.client.HTTPException as e:
                    if last_status!=11111:
                        logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
                    last_status = 11111
                except OSError as e:
                    if last_status!=22222:
                        logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
                    last_status = 22222
                finally:
                    connection.close()
                if reply:
                    x = json.loads(reply)
                    # temperatures are in 10th of degree Centigrade
                    # currents are in 10th of amperes
                    for ii in x:
                        if len(ii)>=4 and ii[0:4] in ('temp','curr'):
                            try:
                                x[ii] = weeutil.weeutil.to_float(x[ii])/10.0
                            except (ArithmeticError,TypeError,ValueError):
                                pass
                        if ii=='freq':
                            try:
                                x[ii] = weeutil.weeutil.to_float(x[ii])/1000.0
                            except (ArithmeticError,TypeError,ValueError):
                                pass
                    # x['time'] = x['unixtime'] # unixtime is bogus
                    x['time'] = time.time()
                    # Experience says that the frequency measurement may be
                    # erroneous if the power is on. Therefore the value is
                    # removed if it is out of the usual range in this case. 
                    # There is no confirmation for that behavior from the 
                    # manufacturer.
                    try:
                        if self.acthor9s==1:
                            active = weeutil.weeutil.to_float(x['power_act'])>0.0
                        elif self.acthor9s==2:
                            active = weeutil.weeutil.to_float(x['power_ac9'])>0.0
                        else:
                            active = None
                        if active and 0.0<x['freq']<49.7:
                            del x['freq']
                    except (ArithmeticError, TypeError, ValueError, LookupError):
                        pass
                    #loginf(x)
                    self.put_data(x)
                self.evt.wait(self.query_interval)
        except Exception as e:
            logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
            for ii in traceback.format_tb(e.__traceback__):
                for jj in ii.splitlines():
                    logerr("thread '%s', host '%s': *** %s" % (self.name,self.address,jj.replace('\n',' ').strip()))
        finally:
            loginf("thread '%s', host '%s' stopped" % (self.name,self.address))


##############################################################################
#    Thread to retrieve data from Shelly devices                             #
##############################################################################

class ShellyThread(BaseThread):

    COMPONENTS = {
        # 3-phase power meter
        'em':{'a_voltage','b_voltage','c_voltage','a_current','b_current','c_current','a_act_power','b_act_power','c_act_power','a_aprt_power','b_aprt_power','c_aprt_power','a_pf','b_pf','c_pf','a_freq','b_freq','c_freq','n_current','total_current','total_act_power','total_aprt_power'},
        'emdata':{'a_total_act_energy','b_total_act_energy','c_total_act_energy','a_total_act_ret_energy','b_total_act_ret_energy','c_total_act_ret_energy','total_act','total_act_ret'},
        # 1-phase power meter
        'em1': {'voltage', 'current', 'freq', 'act_power'},
        'em1data': {'total_act_energy', 'total_act_ret_energy'},
        'pm1': {'voltage', 'current', 'apower', 'aprtpower', 'pf', 'freq',},
        # switch
        'switch': {'voltage', 'current', 'freq', 'apower', 'pf'},
    }

    def __init__(self, thread_name, protocol, username, password, address, useTLS, prefixes, suffixes, query_interval=1.0):
        super(ShellyThread, self).__init__(thread_name, protocol)
        self.username = username
        self.password = password
        self.address = address
        self.useTLS = weeutil.weeutil.to_bool(useTLS)
        self.query_interval = weeutil.weeutil.to_float(query_interval)
        # Shelly devices can send to MQTT themselves.
        self.mqtt_queue = None
        self.mqtt_topic = None
        # Read config and set observation type dictionary
        device_data, ids, self.obs_dict = self.read_device_config(
            thread_name,
            self.username, self.password,
            self.useTLS, self.address,
            prefixes, suffixes, 
            log_prefix="thread '%s', host '%s': " % (self.name,self.address),
            log_data=True
        )
        self.device_name = device_data.get('name','')
        self.last_energy = {id:dict() for id in set(ids)}
        loginf("thread '%s', host '%s': obs_dict %s" % (
            self.name, self.address, self.obs_dict))

    @classmethod
    def read_device_config(cls, thread_name, username, password, useTLS, host, prefixes, suffixes, log_prefix='', log_data=False):
        """ read device type and set `self.obs_dict` accordingly """
        if prefixes:
            if not isinstance(prefixes, list): prefixes = [prefixes]
        else:
            prefixes = None
        if suffixes:
            if not isinstance(suffixes, list): suffixes = [suffixes]
        else:
            suffixes = None
        # read the config out of the device
        reply, connection, _ = cls.wget(None, username, password, useTLS, host, '/rpc/Shelly.GetConfig', 200, log_prefix=log_prefix)
        connection.close()
        # convert to JSON reply to dict
        logdbg('%s bytes: %s' % (len(reply),reply))
        reply = json.loads(reply)
        # get device configuration
        device_data = reply.get('sys',dict()).get('device',dict())
        if log_data:
            loginf("%sdevice '%s', mac address %s, firmware '%s'" % (
                log_prefix, device_data.get('name',''), device_data.get('mac','unknown'), device_data.get('fw_id',''))
            )
        obs_dict = dict()
        ids = []
        for component, data in reply.items():
            id = data.get('id')
            if id is None and ':' in component: id = int(component.split(':')[1])
            ids.append(id)
            # contains of the name and the id
            comp = component.split(':')[0]
            if comp in ShellyThread.COMPONENTS:
                if log_data:
                    loginf("%schannel %s %s" % (
                        log_prefix, component, data.get('name','')))
                # get the observation type prefix
                try:
                    prefix = prefixes[id]
                except (TypeError, LookupError):
                    prefix = '%s%s' % (thread_name.lower(),id)
                # get the observation type suffix, if any
                try:
                    suffix = suffixes[id]
                except (TypeError, LookupError):
                    suffix = ''
                # set observation type dictionary entries
                obss = ShellyThread.COMPONENTS[comp]
                if comp in {'switch','pm1'}:
                    obss.add('total_act_energy')
                    obss.add('total_act_ret_energy')
                    if comp=='switch':
                        obss.add('on')
                for obs in {'total_act_energy', 'total_act_ret_energy'}:
                    if obs in obss:
                        obss.add('sum_%s' % obs)
                for obs in obss:
                    obs_data = SHELLY_OBS[obs]
                    obs_dict['%s:%s' % (obs,id)] = (
                        '%s%s%s' % (prefix,obs_data[0],suffix),
                        obs_data[1],
                        obs_data[2],
                        obs_data[3]
                    )
        return device_data, ids, obs_dict
    
    def process_energy(self, x, id):
        """ calculate energy """
        # Note: Shelly returns energy in float. With an ever increasing
        #       value, accuracy is lost some day in far future.
        for obs in {'total_act_energy', 'total_act_ret_energy'}:
            try:
                new_val = x['%s:%s' % (obs, id)]
                last_val = self.last_energy[id].get(obs)
                try:
                    if last_val is not None and new_val>=last_val:
                        x['sum_%s:%s' % (obs, id)] = weeutil.weeutil.to_float(new_val-last_val)
                except (TypeError, ValueError, ArithmeticError):
                    pass
                self.last_energy[id][obs] = new_val
            except LookupError:
                pass
    
    def process_reply(self, reply):
        """ process readings 
        
            All readings are float. But because they come from outside, we do
            not rely on it.
        """
        x = dict()
        ti = reply.get('sys',dict()).get('unixtime',time.time())
        for component, data in reply.items():
            # channel id
            id = data.get('id')
            # contains of the name and the id
            comp = component.split(':')[0]
            # readings
            try:
                if comp in {'switch','pm1'}:
                    # all data
                    for obs in ShellyThread.COMPONENTS[comp]:
                        if obs in data:
                            x['%s:%s' % (obs,id)] = weeutil.weeutil.to_float(data[obs])
                    x['total_act_energy:%s' % id] = weeutil.weeutil.to_float(data['aenergy']['total'])
                    x['total_act_ret_energy:%s' % id] = weeutil.weeutil.to_float(data['ret_aenergy']['total'])
                    if comp=='switch':
                        last_ti = self.last_energy[id].get('output_timestamp')
                        diff = ti-last_ti if last_ti is not None else self.query_interval
                        x['on:%s' % id] = diff if data['output'] else 0
                        self.last_energy[id]['output_timestamp'] = ti
                    self.process_energy(x, id)
                elif comp in ShellyThread.COMPONENTS:
                    # EM, EM1, EMData, EM1Data
                    for obs in ShellyThread.COMPONENTS[comp]:
                        if obs in data:
                            x['%s:%s' % (obs,id)] = weeutil.weeutil.to_float(data[obs])
                    if comp=='em1data':
                        self.process_energy(x, id)
            except (LookupError, ValueError):
                pass
        if x:
            self.put_data(x)

    @staticmethod
    def wget(connection, username, password, useTLS, host, url_path, last_status, log_prefix='', max_len=4096):
        """ request data from the device """
        reply = None
        try:
            if connection is None:
                if useTLS:
                    connection = http.client.HTTPSConnection(host)
                else:
                    connection = http.client.HTTPConnection(host)
            connection.request('GET',url_path,headers={'Host':host})
            response = connection.getresponse()
            if response.status!=last_status:
                last_status = response.status
                loginf("%sStatus %s - %s" % (log_prefix,response.status,response.reason))
            if response.status==200:
                reply = response.read(max_len)
        except http.client.HTTPException as e:
            if last_status!=11111:
                logerr("%s%s - %s" % (log_prefix,e.__class__.__name__,e))
            last_status = 11111
            try:
                connection.close()
            except Exception:
                pass
            connection = None
        except OSError as e:
            if last_status!=22222:
                logerr("%s%s - %s" % (log_prefix,e.__class__.__name__,e))
            last_status = 22222
            try:
                connection.close()
            except Exception:
                pass
            connection = None
        return reply, connection, last_status
    
    def run(self):
        loginf("thread '%s', host '%s': starting" % (self.name,self.address))
        try:
            last_status = 0
            connection = None
            while self.running:
                reply, connection, last_status = self.wget(connection,
                    self.username, self.password,
                    self.useTLS,
                    self.address, '/rpc/Shelly.GetStatus',last_status,
                    log_prefix="thread '%s', host '%s': " % (self.name,self.address))
                if reply:
                    x = json.loads(reply)
                    self.process_reply(x)
                self.evt.wait(self.query_interval)
        except Exception as e:
            logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
            for ii in traceback.format_tb(e.__traceback__):
                for jj in ii.splitlines():
                    logerr("thread '%s', host '%s': *** %s" % (self.name,self.address,jj.replace('\n',' ').strip()))
        finally:
            loginf("thread '%s', host '%s' stopped" % (self.name,self.address))

    
##############################################################################
#    Thread to retrieve data from the E3/DC S10 station                      #
##############################################################################

class E3dcThread(BaseThread):

    def __init__(self, thread_name, protocol, username, password, address, api_key, query_interval=1.0, grid_voltage_limits=(207.0,253.0), mqtt_queue=None, mqtt_topic=None):
        super(E3dcThread,self).__init__(thread_name,protocol)
        self.username = username
        self.password = password
        self.address = address
        self.api_key = api_key
        self.query_interval = weeutil.weeutil.to_float(query_interval)
        self.grid_voltage_limits = grid_voltage_limits
        self.mqtt_queue = mqtt_queue
        self.mqtt_topic = mqtt_topic
        self.obs_dict = E3DC_OBS
        loginf("thread '%s', host '%s': initialized" % (self.name,self.address))
        
    def run(self):
        loginf("thread '%s', host '%s': starting" % (self.name,self.address))
        try:
            connection = WxE3DC(E3DC.CONNECT_LOCAL, 
                                username=self.username, 
                                password=self.password, 
                                ipAddress = self.address, 
                                key = self.api_key)
            loginf("thread '%s', host '%s': S/N %s%s" % (self.name,self.address,connection.serialNumberPrefix,connection.serialNumber))
            loginf("thread '%s', host '%s': installed PV power %.1f kW, installed battery capacity %.1f kW, maximum AC power %.1f kW" % (self.name,self.address,connection.installedPeakPower/1000.0,connection.installedBatteryCapacity/1000.0,connection.maxAcPower/1000.0))
            last_ts = time.time()
            err_ct = 0
            last_is_grid_ok = None
            last_is_island = None
            while self.running:
                try:
                    if err_ct<5: err_ct += 1
                    result = connection.poll(keepAlive=True)
                except AuthenticationError:
                    logerr("thread '%s': authentication failed" % self.name)
                    time.sleep(60*err_ct)
                    continue
                #except e3dc.NotAvailableError:
                #    logerr("thread '%s': not available" % self.name)
                #    time.sleep(60*err_ct)
                #    continue
                #except e3dc.SendError as e:
                #    logerr("thread '%s': send error %s" % (self.name,e))
                #    time.sleep(10*err_ct)
                #    continue
                except CommunicationError as e:
                    logerr("thread '%s': communication error %s" % (self.name,e))
                    time.sleep(10*err_ct)
                    continue
                except Exception as e:
                    logerr("thread '%s': %s - %s" % (self.name,e.__class__.__name__,e))
                    time.sleep(10*err_ct)
                    continue
                try:
                    result2 = connection.get_PM_data(6,keepAlive=True)
                except (AuthenticationError,CommunicationError,Exception) as e:
                    logerr("thread '%s': PM %s - %s" % (self.name,e.__class__.__name__,e))
                    #weeutil.logger.log_traceback(log.warning,'***')
                    result2 = {}
                try:
                    result3 = self.get_pvi_data(connection)
                except (AuthenticationError,CommunicationError,Exception):
                    result3 = {}
                try:
                    result4 = connection.get_EP_data(keepAlive=True)
                except Exception as e:
                    result4 = {'ERROR':'%s %s' % (e.__class__.__name__,e)}
                #loginf("run %s" % result2)
                err_ct = 0
                # flatten the result dict
                x = {}
                for lvl1 in result:
                    if lvl1 in ('time',):
                        x[lvl1] = result[lvl1].timestamp()
                    elif isinstance(result[lvl1],dict):
                        for lvl2 in result[lvl1]:
                            key = '%s_%s' % (lvl1,lvl2)
                            if result[lvl1][lvl2] is not None:
                                try:
                                    x[key] = weeutil.weeutil.to_float(
                                                            result[lvl1][lvl2])
                                except (ValueError,TypeError,LookupError):
                                    pass
                    else:
                        if result[lvl1] is not None:
                            try:
                                x[lvl1] = weeutil.weeutil.to_float(
                                                                  result[lvl1])
                            except (ValueError,TypeError,LookupError):
                                pass
                # result2 PM
                try:
                    # check that all readings can be converted to float
                    for lvl1 in result2:
                        try:
                            result2[lvl1] = weeutil.weeutil.to_float(
                                                                 result2[lvl1])
                        except (ValueError,TypeError,LookupError):
                            pass
                    # insert 
                    x.update(result2)
                except Exception:
                    pass
                # result3 PVI
                x.update(result3)
                # grid state
                voltages = dict()
                voltages_ok = []
                voltages_val = []
                for phase in ('L1','L2','L3'):
                    try:
                        v = result2['PM_6_VOLTAGE_%s' % phase]
                        voltages_ok.append(self.grid_voltage_limits[0]<=v<=self.grid_voltage_limits[1])
                        voltages_val.append(v)
                        voltages[phase] = '%.1fV' % v
                    except (LookupError,ValueError,TypeError,ArithmeticError):
                        voltages_ok.append(None)
                        voltages[phase] = 'unknown'
                is_voltages_ok = False if False in voltages_ok else (True if voltages_ok and all(voltages_ok) else None)
                is_grid_connected = result4.get('EP_IS_GRID_CONNECTED')
                is_grid_ok = None if is_voltages_ok is None or is_grid_connected is None else (is_voltages_ok==True and is_grid_connected==True)
                is_island = result4.get('EP_IS_ISLAND_GRID')
                if is_grid_ok!=last_is_grid_ok or is_island!=last_is_island:
                    # grid state changed
                    if 'ERROR' in result4:
                        grid_ok_str = result4['ERROR']
                    else:
                        grid_ok_str = 'grid ok' if is_grid_ok==True else ('grid failure' if is_grid_ok==False else str(is_grid_ok))
                    island_str = 'on' if is_island==True else ('off' if is_island==False else 'unknown')
                    voltages_ok_str = 'ok' if is_voltages_ok==True else ('out of range' if is_voltages_ok=='False' else str(is_voltages_ok))
                    connected_str = 'grid connected' if is_grid_connected==True else ('grid not connected' if is_grid_connected==False else 'unknown grid connection state')
                    loginf('Grid status: %s, island mode %s, %s, grid voltages %s L1 %s L2 %s L3 %s' % (
                        grid_ok_str, island_str, connected_str, voltages_ok_str, 
                        voltages['L1'], voltages['L2'], voltages['L3']
                    ))
                    last_is_grid_ok = is_grid_ok
                    last_is_island = is_island
                if voltages_val:
                    x['pmGridVoltageMin'] = min(voltages_val)
                    x['pmGridVoltageMax'] = max(voltages_val)
                # calculate time period since last record
                if last_ts>0:
                    try:
                        since_last = (x['time']-last_ts) / 3600.0
                    except (TypeError,ValueError,ArithmeticError,LookupError):
                        since_last = None
                else:
                    since_last = None
                # add derived values
                try:
                    bat = x['consumption_battery']
                    if bat>=0.0:
                        bat_in = bat
                        bat_out = 0
                    else:
                        bat_in = 0
                        bat_out = -bat
                    x['charge'] = bat_in
                    x['discharge'] = bat_out
                    if since_last:
                        x['sumBatteryChargeEnergy'] = bat_in * since_last
                        x['sumBatteryDischargeEnergy'] = bat_out * since_last
                except (ArithmeticError,ValueError,TypeError,LookupError):
                    pass
                try:
                    grid = x['production_grid']
                    if grid>=0.0:
                        grid_in = grid
                        grid_out = 0
                    else:
                        grid_in = 0
                        grid_out = -grid
                    x['gridIn'] = grid_in
                    x['gridOut'] = grid_out
                    if since_last:
                        x['sumGridInEnergy'] = grid_in * since_last
                        x['sumGridOutEnergy'] = grid_out * since_last
                except (ArithmeticError,ValueError,TypeError,LookupError):
                    pass
                # should be always 0.0
                try:
                    x['balance'] = (x['consumption_battery'] 
                                   + x['consumption_house']
                                   + x['consumption_wallbox']
                                   - x['production_grid']
                                   - x['production_solar']
                                   - x['production_add'])
                except (ArithmeticError,ValueError,TypeError,LookupError):
                    pass
                # calculate energy out of power and time
                if since_last:
                    try:
                        x['sumSolarEnergy'] = x['production_solar'] * since_last
                    except (ArithmeticError,ValueError,TypeError,LookupError):
                        pass
                    try:
                        x['sumHouseEnergy'] = x['consumption_house'] * since_last
                    except (ArithmeticError,ValueError,TypeError,LookupError):
                        pass
                    try:
                        x['sumWallEnergy'] = x['consumption_wall'] * since_last
                    except (ArithmeticError,ValueError,TypeError,LookupError):
                        pass
                    try:
                        x['sumAddEnergy'] = x['production_add'] * since_last
                    except (ArithmeticError,ValueError,TypeError,LookupError):
                        pass
                # grid and island time
                try:
                    if is_island is not None:
                        x['epIslandDur'] = since_last if is_island else 0.0
                        x['epIslandAvailableDur'] = since_last
                    if is_grid_connected is not None:
                        x['epGridConnectedDur'] = since_last if is_grid_connected else 0.0
                        x['epGridConnectedAvailableDur'] = since_last
                    if is_voltages_ok is not None:
                        x['pmGridOkDur'] = since_last if is_voltages_ok else 0.0
                        x['pmGridOkAvailableDur'] = since_last
                    x['epCommunicationFailureDur'] = since_last if 'ERROR' in result4 else 0.0
                except (ArithmeticError,ValueError,TypeError,LookupError):
                    pass
                # add static values
                try:
                    x['installedPeakPower'] = connection.installedPeakPower
                    x['installedBatteryCapacity'] = connection.installedBatteryCapacity
                    x['maxAcPower'] = connection.maxAcPower
                    x['maxBatChargePower'] = connection.maxBatChargePower
                    x['maxBatDischargePower'] = connection.maxBatDischargePower
                except (ArithmeticError,ValueError,TypeError,LookupError):
                    pass
                # store the result for further processing
                try:
                    if 'time' in x and x['time']>last_ts:
                        last_ts = x['time']
                        self.put_data(x)
                except (ValueError,TypeError,LookupError) as e:
                    logerr("thread '%s': cannot put into queue %s" % (self.name,e))
                # wait
                self.evt.wait(self.query_interval)
        except Exception as e:
            logerr("thread '%s', host '%s': %s - %s" % (self.name,self.address,e.__class__.__name__,e))
            for ii in traceback.format_tb(e.__traceback__):
                for jj in ii.splitlines():
                    logerr("thread '%s': *** %s" % (self.name,jj.replace('\n',' ').strip()))
        finally:
            loginf("thread '%s', host '%s' stopped" % (self.name,self.address))
    
    def get_pvi_data(self, connection):
        """ 
            AC:
                AC_MAX_PHASE_COUNT
                
                Value der Anfrage beinhaltet die angefragte Phase
                
                AC_MAX_POWER, AC_POWER, AC_VOLTAGE, AC_CURRENT,
                AC_APPARENTPOWER, AC_REACTIVE_POWER, AC_ENERGY_ALL,
                AC_MAX_APPARENTPOWER, AC_ENERGY_DAY,
                AC_ENERGY_GRID_CONSUMPTION
            
            DC:
                DC_MAX_STRING_COUNT
                
                DC_POWER, DC_VOLTAGE, DC_CURRENT, DC_MAX_POWER,
                DC_MIN_VOLTAGE, DC_MAX_CURRENT, DC_MIN_CURRENT,
                DC_STRING_ENERGY_ALL
                
        """
        pviIndex = 0
        x = dict()
        """
        for tracker in range(0,2):
            pvi = connection.get_pvi_data(pviTracker=tracker,keepAlive=True)
            if pvi:
                for key in pvi:
                    trs = str(pvi['pviTracker'])
                    if key not in ['stringIndex','pviTracker']:
                        x['pvi'+trs+key] = pvi[key]
        """
        for tracker in range(0,2):
            tracker_name = 'T'+str(tracker)
            dc_data = connection.get_PVI_DC_data(pviIndex,tracker,keepAlive=True)
            for key in dc_data:
                x[key+'_'+tracker_name] = dc_data[key]
        for phase in range(0,3):
            phase_name = 'L'+str(phase+1)
            ac_data = connection.get_PVI_AC_data(pviIndex,phase,keepAlive=True)
            for key in ac_data:
                x[key+'_'+phase_name] = ac_data[key]
        #print(x)
        return x
    

##############################################################################
# Thread to output data to MQTT                                              #
##############################################################################

"""
    Note: If paho.mqtt is not available, MQTT output is silently discarded.
"""

try:

    import paho.mqtt.publish as mqtt

    class MqttThread(threading.Thread):

        def __init__(self, mqtt_queue, server_url, mqtt_port, obs_list=None):
            super(MqttThread,self).__init__()
            self.name = 'MQTT'
            self.mqtt_queue = mqtt_queue
            self.mqtt_port = mqtt_port
            self.running = True
            url = urlparse(server_url)
            if url.username and url.password:
                self.mqtt_auth = {'username':url.username,'password':url.password}
            else:
                self.mqtt_auth = None
            if mqtt_port:
                self.mqtt_port = mqtt_port
            elif url.port:
                self.mqtt_port = url.port
            else:
                self.mqtt_port = 1883
            self.mqtt_hostname = url.hostname
            if obs_list:
                self.wx_obs_list = obs_list
            else:
                self.wx_obs_list = WX_OBS
            loginf("thread '%s': broker %s port %s" % (self.name,self.mqtt_hostname,self.mqtt_port))
            loginf("thread '%s' initialized" % self.name)
        
        def shutDown(self):
            self.running = False
            loginf("thread '%s': shutdown requested" % self.name)
        
        def run(self):
            loginf("thread '%s' starting" % self.name)
            try:
                while self.running:
                    try:
                        reply = self.mqtt_queue.get(timeout=1.5)
                    except queue.Empty:
                        continue
                    try:
                        topic = reply[0]
                        queuesource = reply[2]
                        reply = reply[1]
                        x = dict()
                        if queuesource.upper()=='RSCP':
                            # data from E3/DC
                            if 'time' in reply:
                                x['dateTime'] = reply['time']
                            elif 'sysStatus' in reply:
                                x['sysStatus'] = reply['sysStatus']
                            for key in E3DC_OBS:
                                if key in reply:
                                    u = E3DC_OBS[key][1]
                                    if u and u in UNIT_REDUCTIONS:
                                        u = UNIT_REDUCTIONS[u]
                                    if u:
                                        mqtt_key = E3DC_OBS[key][0]+'_'+u
                                    else:
                                        mqtt_key = E3DC_OBS[key][0]
                                    val = reply[key]
                                    x[mqtt_key] = val
                        elif queuesource.upper()=='MYPV':
                            # data from ACTHOR
                            # Note: unixtime is bogus
                            if 'time' in reply:
                                x['dateTime'] = reply['time']
                            for key in MYPV_OBS:
                                if key in reply:
                                    u = MYPV_OBS[key][1]
                                    if u and u in UNIT_REDUCTIONS:
                                        u = UNIT_REDUCTIONS[u]
                                    if u:
                                        mqtt_key = MYPV_OBS[key][0]+'_'+u
                                    else:
                                        mqtt_key = MYPV_OBS[key][0]
                                    val = reply[key]
                                    x[mqtt_key] = val
                        elif queuesource.lower()=='netzfrequenzmessungde':
                            # data from netzfrequenzmessung.de
                            if 'time' in reply and 'frequency' in reply:
                                x['dateTime'] = reply['time']
                                x['internetGridFrequency'] = reply['frequency']
                        else:
                            # data from WeeWX archive record or loop packet
                            for key in self.wx_obs_list:
                                if key in reply:
                                    if key=='dateTime':
                                        mqtt_key = key
                                    else:
                                        u = weewx.units.getStandardUnitType(
                                                reply['usUnits'],key,None)[0]
                                        if u and u in UNIT_REDUCTIONS:
                                            u = UNIT_REDUCTIONS[u]
                                        mqtt_key = key+'_'+u if u else key
                                    if key!='usUnits':
                                        x[mqtt_key] = reply[key]
                        # build MQTT messages
                        msgs = [(topic+'/loop',json.dumps(x),0,False)]
                        for key in x:
                            msgs.append((topic+'/'+key,x[key],0,False))
                        # send MQTT messages
                        if msgs:
                            mqtt.multiple(msgs,
                                hostname = self.mqtt_hostname ,port=self.mqtt_port,
                                client_id = "",
                                keepalive = 60,
                                will = None,
                                auth=self.mqtt_auth,
                                tls = None,
                                transport = "tcp")
                        
                    except Exception as e:
                        logerr("thread '%s', topics '%s/#': %s - %s" % (self.name,topic,e.__class__.__name__,e))
                        pass
                    try:
                        self.mqtt_queue.task_done()
                    except ValueError:
                        pass
            except Exception as e:
                logerr("thread '%s': %s - %s" % (self.name,e.__class__.__name__,e))
                for ii in traceback.format_tb(e.__traceback__):
                    for jj in ii.splitlines():
                        logerr("thread '%s': *** %s" % (self.name,jj.replace('\n',' ').strip()))
            finally:
                loginf("thread '%s' stopped" % self.name)

    has_mqtt = True
    
except ImportError as e:

    has_mqtt = False
    logerr(e)


##############################################################################
#   retrieve data from netfrequenzmessung.de                                 #
##############################################################################

class NetzfrequenzmessungDeThread(BaseThread):

    SERVER_URL = 'https://dat.netzfrequenzmessung.de:9080/frequenz.xml'
    
    def __init__(self, thread_name, protocol, server_url=None, query_interval=1.0, mqtt_queue=None, mqtt_topic=None):
        super(NetzfrequenzmessungDeThread, self).__init__(thread_name, protocol)
        url = NetzfrequenzmessungDeThread.SERVER_URL if server_url is None else server_url
        if not url.lower().startswith('https://'):
            raise ValueError('invalid URL %s' % url)
        url = url[8:]
        self.address, url = url.split('/',1)
        self.url_path = '/'+url
        query_interval = weeutil.weeutil.to_float(query_interval)
        self.query_interval = query_interval if query_interval>=1.0 else 1.0
        self.mqtt_queue = mqtt_queue
        self.mqtt_topic = mqtt_topic
        self.obs_dict = NETZFREQUENZMESSUNGDE_OBS
        logdbg("thread '%s': host '%s', path '%s', query interval %s" % (self.name,self.address,self.url_path,self.query_interval))
        loginf("thread '%s', host '%s': initialized" % (self.name,self.address))
    
    def run(self):
        loginf("thread '%s': starting" % self.name)
        try:
            last_status = 0
            last_timestamp = 0
            while self.running:
                reply = None
                try:
                    connection = http.client.HTTPSConnection(self.address)
                    connection.request('GET',self.url_path)
                    response = connection.getresponse()
                    if response.status!=last_status:
                        last_status = response.status
                        loginf("thread '%s': Status %s - %s" % (self.name,response.status,response.reason))
                    if response.status==200:
                        reply = response.read(256)
                except http.client.HTTPException as e:
                    if last_status!=11111:
                        logerr("thread '%s': %s - %s" % (self.name,e.__class__.__name__,e))
                    last_status = 11111
                except OSError as e:
                    if last_status!=22222:
                        logerr("thread '%s': %s - %s" % (self.name,e.__class__.__name__,e))
                    last_status = 22222
                finally:
                    connection.close()
                if reply:
                    try:
                        timestamp, freq = self.parse_data(reply.decode(encoding='utf-8'))
                        if timestamp>last_timestamp:
                            self.put_data({'time':timestamp,'frequency':freq})
                        last_timestamp = timestamp
                    except (LookupError, TypeError, ValueError) as e:
                        if last_status!=33333:
                            logerr("thread '%s': %s - %s " % (self.name,e.__class__.__name__,e))
                        last_status = 33333
                self.evt.wait(self.query_interval)
        except Exception as e:
            logerr("thread '%s': %s - %s" % (self.name,e.__class__.__name__,e))
            for ii in traceback.format_tb(e.__traceback__):
                for jj in ii.splitlines():
                    logerr("thread '%s': *** %s" % (self.name,jj.replace('\n',' ').strip()))
        finally:
            loginf("thread '%s' stopped" % (self.name))
    
    def parse_data(self, reply):
        """ parse the XML file 
        
            Args:
                reply(str): XML data to parse
            
            Returns:
                float: timestamp in Unix epoch time
                float: grid frequency in Hertz
            
            Example XML data to parse:
                <?xml version="1.0" encoding="UTF-8"?>
                <r>
                  <f>50.016</f>
                  <z>2026-11-10T08:50:29+00:00</z>
                </r>
        """
        # check that it is XML
        if not reply.startswith('<?xml'):
            raise TypeError('no XML')
        # format check
        if '<r>' not in reply:
            raise LookupError('<r> not found')
        # find time and frequency section
        f_start = reply.find('<f>')
        f_end = reply.find('</f>')
        z_start = reply.find('<z>')
        z_end = reply.find('</z>')
        # check whether they were found
        if f_start==-1 or f_end==-1 or z_start==-1 or z_end==-1:
            raise LookupError('invalid data')
        # get data
        freq = reply[f_start+3:f_end].strip()
        ti = reply[z_start+3:z_end].strip()
        # convert time
        ti = time.strptime(ti,'%Y-%m-%dT%H:%M:%S%z')
        #loginf("ti '%s' tm_zone='%s' tm_gmtoff='%s'" % (str(ti),ti.tm_zone,ti.tm_gmtoff))
        timestamp = time.mktime(ti)-time.timezone+ti.tm_gmtoff
        #loginf(time.strftime('%Y-%m-%d %H:%M:%S %z',time.localtime(timestamp)))
        # convert frequency
        freq = weeutil.weeutil.to_float(freq)
        # return result
        return timestamp, freq


##############################################################################
#   data_services: augment LOOP packet with readings from E3/DC S10          #
##############################################################################

class E3dcService(StdService):

    def __init__(self, engine, config_dict):
        super(E3dcService,self).__init__(engine, config_dict)
        loginf("E3/DC %s service" % VERSION)
        self.log_success = config_dict.get('log_success',True)
        self.log_failure = config_dict.get('log_failure',True)
        self.debug = weeutil.weeutil.to_int(config_dict.get('debug',0))
        if self.debug>0:
            self.log_success = True
            self.log_failure = True
        self.dbm = None
        self.archive_interval = 300
        # MQTT output
        try:
            mqtt_host = config_dict['StdRESTful']['MQTT']['server_url']
        except Exception:
            mqtt_host = None
        try:
            mqtt_enable = weeutil.weeutil.to_bool(config_dict['E3DC']['MQTT'].get('enable',True))
            mqtt_host = config_dict['E3DC']['MQTT'].get('server_url',mqtt_host)
            mqtt_topic = config_dict['E3DC']['MQTT'].get('topic','e3dc/weewx')
        except Exception:
            mqtt_enable = False
            mqtt_topic = None
        if has_mqtt and mqtt_host and mqtt_enable:
            self.mqtt_queue = queue.Queue(20)
            self.mqtt_thread = MqttThread(self.mqtt_queue,mqtt_host,None)
            self.mqtt_thread.start()
        else:
            self.mqtt_queue = None
            self.mqtt_thread = None
            self.mqtt_topic = None
        # init database
        binding = config_dict['E3DC'].get('data_binding','pv_binding')
        if binding:
            binding_found = 'DataBindings' in config_dict.sections and binding in config_dict['DataBindings']
        else:
            binding_found = None
        self.dbm_init(engine,binding,binding_found)
        # station altitude
        try:
            self.altitude = weewx.units.convert(engine.stn_info.altitude_vt,'meter')[0]
        except (ValueError,TypeError,IndexError):
            self.altitude=None
        loginf("Altitude %s ==> %.0f m" % (engine.stn_info.altitude_vt,self.altitude))
        # initial value for sunrise, sunset
        try:
            alm = weewx.almanac.Almanac(time.time(),
                                        engine.stn_info.latitude_f,
                                        engine.stn_info.longitude_f,
                                        self.altitude)
            self.sunrise = alm.sunrise
            self.sunset = alm.sunset
            loginf("initial sunrise sunset %s %s" % (self.sunrise,self.sunset))
        except (LookupError,ArithmeticError,AttributeError) as e:
            logerr("cannot calculate intial sunrise sunset: %s" % e)
            self.sunrise = None
            self.sunset = None
        # helper values for calculating solarAzimuth, solarAltitude
        try:
            wx_manager = engine.db_binder.get_manager()
            timespan = weeutil.weeutil.TimeSpan(weeutil.weeutil.startOfDay(self.sunrise.raw),self.sunrise.raw)
            val = weewx.xtypes.get_aggregate('outTemp',timespan,'last',wx_manager)
            self.last_archive_outTemp = weewx.units.convert(val,'degree_C')[0]
            loginf("initial outTemp %s °C" % self.last_archive_outTemp)
            val = weewx.xtypes.get_aggregate('pressure',timespan,'last',wx_manager)
            self.last_archive_pressure = weewx.units.convert(val,'mbar')[0]
            loginf("initial pressure %s mbar" % self.last_archive_pressure)
            alm = weewx.almanac.Almanac(self.sunrise.raw,
                                        engine.stn_info.latitude_f,
                                        engine.stn_info.longitude_f,
                                        self.altitude,
                                        temperature=self.last_archive_outTemp,
                                        pressure=self.last_archive_pressure)
            self.sunrise = alm.sunrise
            self.sunset = alm.sunset
            loginf("adapted initial sunrise sunset %s %s" % (self.sunrise,self.sunset))
        except (LookupError,ArithmeticError,AttributeError,weewx.UnknownType, weewx.UnknownAggregation, weewx.CannotCalculate) as e:
            logerr("cannot determine outTemp and pressure at sunrise time: %s" % e)
            self.last_archive_outTemp = None   # degree_C
            self.last_archive_pressure = None  # mbar
        self.last_almanac_error = time.time()-300
        # tolerances
        freq_limits = config_dict.get('E3DC',dict()).get('grid_frequency_limits')
        try:
            self.grid_frequency_limits = (float(freq_limits[0]),float(freq_limits[1]))
        except (TypeError,ValueError,LookupError):
            self.grid_frequency_limits = (49.82,50.18)
        volt_limits = config_dict.get('E3DC',dict()).get('grid_voltage_limits')
        try:
            self.grid_voltage_limits = (float(volt_limits[0]),float(volt_limits[1]))
        except (TypeError,ValueError,LookupError):
            self.grid_voltage_limits = (207.0,253.0)
        # create threads to retreive data from devices
        self.threads = dict()
        if 'E3DC' in config_dict:
            ct = 0
            for name in config_dict['E3DC'].sections:
                if weeutil.weeutil.to_bool(
                        config_dict['E3DC'][name].get('enable',
                        config_dict['E3DC'].get('enable',True))):
                    if self._create_thread(name,
                            config_dict['E3DC'][name],
                            config_dict['E3DC'][name].get('mqtt_topic',
                                mqtt_topic)):
                        ct += 1
            if ct>0:
                self.bind(weewx.NEW_LOOP_PACKET, self.new_loop_packet)
                self.bind(weewx.NEW_ARCHIVE_RECORD, self.new_archive_record)
        # grid frequency
        freq_source = config_dict.get('E3DC',dict()).get('grid_frequency_source',[None,None])
        if not isinstance(freq_source,list):
            freq_source = [freq_source,None]
        self.grid_frequency_source = freq_source[0] if len(freq_source)>=1 else None
        self.grid_frequency_condition = freq_source[1] if len(freq_source)>=2 else None
        if self.grid_frequency_source and self.grid_frequency_source=='none':
            self.grid_frequency_source = None
        if self.grid_frequency_condition:
            self.grid_frequency_not = self.grid_frequency_condition.startswith('!')
            if self.grid_frequency_not:
                self.grid_frequency_condition = self.grid_frequency_condition[1:].strip()
        else:
            self.grid_frequency_not = False
        self.last_grid_frequency_condition = None
        # cache
        self.path = os.path.join(
            config_dict['WEEWX_ROOT'],
            config_dict['DatabaseTypes']['SQLite']['SQLITE_ROOT']
        )
        self.grid_frequency_cache = Cache(3500)
    
    def _create_thread(self, thread_name, thread_dict, mqtt_topic):
        protocol = thread_dict.get('protocol','')
        address = thread_dict.get('host')
        query_interval = thread_dict.get('query_interval',1)
        # MQTT output thread is created elsewhere.
        if protocol.upper()=='MQTT' or thread_name=='MQTT': return False
        # RSCP requires the `e3dc` module
        if protocol.upper()=='RSCP' and not has_e3dc: 
            logerr('Missing e3dc module. Install it using pip.')
            return False
        if protocol.upper()=='DTU' and not has_dtu:
            logerr('Missing hoymiles module. Install it using pip.')
            return False
        # IP address is mandatory.
        if not address and protocol.lower()!='netzfrequenzmessungde':
            logerr("thread '%s': missing IP address" % thread_name) 
            return False
        # Logging
        loginf("thread %s, host %s, poll interval %s" % (thread_name,address,query_interval))
        #loginf("u %s p %s k %s" % (username,password,api_key))
        self.threads[thread_name] = dict()
        if protocol.upper()=='MYPV':
            self.threads[thread_name]['thread'] = MyPVThread(
                thread_name,
                protocol,
                address,
                query_interval,
                self.mqtt_queue,
                mqtt_topic)
        elif protocol.upper()=='RSCP':
            self.threads[thread_name]['thread'] = E3dcThread(
                thread_name,
                protocol,
                thread_dict.get('username'),
                thread_dict.get('password'),
                address,
                thread_dict.get('api_key'),
                query_interval,
                self.grid_voltage_limits,
                self.mqtt_queue,
                mqtt_topic)
        elif protocol.upper()=='DTU':
            self.threads[thread_name]['thread'] = DTUThread(
                thread_name,
                protocol,
                address,
                [(inverter,thread_dict[inverter]) for inverter in thread_dict.sections],
                query_interval,
                self.mqtt_queue,
                mqtt_topic)
        elif protocol.lower()=='netzfrequenzmessungde':
            self.threads[thread_name]['thread'] = NetzfrequenzmessungDeThread(
                thread_name,
                protocol,
                thread_dict.get('server_url'),
                query_interval,
                self.mqtt_queue,
                mqtt_topic)
        elif protocol.lower()=='shelly':
            self.threads[thread_name]['thread'] = ShellyThread(
                thread_name,
                protocol,
                thread_dict.get('username'),
                thread_dict.get('password'),
                address,
                thread_dict.get('use_tls', False),
                thread_dict.get('prefixes'),
                thread_dict.get('suffixes'),
                query_interval)
        else:
            logerr("thread '%s': unknown protocol '%s'" % (thread_name,protocol))
            del self.threads[thread_name]
            return False
        self.threads[thread_name]['protocol'] = protocol
        if has_mqtt and mqtt_topic:
            self.threads[thread_name]['topic'] = mqtt_topic
        else:
            self.threads[thread_name]['topic'] = None
        self.threads[thread_name]['reply_count'] = 0
        self.threads[thread_name]['thread'].start()
        return True
    
    def shutDown(self):
        for ii in self.threads:
            try:
                self.threads[ii]['thread'].shutDown()
            except Exception:
                pass
        if has_mqtt and self.mqtt_thread:
            try:
                self.mqtt_thread.shutDown()
            except:
                pass
        # wait at max 10 seconds for shutdown to complete
        timeout = time.time()+10
        for ii in self.threads:
            try:
                w = timeout-time.time()
                if w<=0: break
                self.threads[ii]['thread'].join(w)
                if self.threads[ii]['thread'].is_alive():
                    logerr("unable to shutdown thread '%s'" % self.threads[ii]['thread'].name)
            except:
                pass
        w = timeout-time.time()
        if has_mqtt and self.mqtt_thread and w>0:
            try:
                self.mqtt_thread.join(w)
            except:
                pass
        # report threads that are still alive
        _threads = [ii for ii in self.threads]
        for ii in _threads:
            try:
                if self.threads[ii]['thread'].is_alive():
                    logerr("unable to shutdown thread '%s'" % self.threads[ii]['thread'].name)
                del self.threads[ii]['thread']
                del self.threads[ii]
            except:
                pass
        try:
            self.dbm_close()
        except Exception:
            pass
            
    def _process_data(self, thread_name):
        """ get the measured data and accumulate them """
        # get collected data
        # `get_data()` returns a list of all measurement records
        # fetched since the last call of `get_data()`.
        data,interval = self.threads[thread_name]['thread'].get_data()
        # get protocol dependent observation types list
        obs_list = self.threads[thread_name]['thread'].obs_dict
        result = { obs:[0,0] for obs in obs_list }
        # accumulate values
        for ii, val in enumerate(data):
            #loginf("1 %s" % val)
            for key in val:
                try:
                    if key in ('time','unixtime'):
                        result[key] = val[key]
                    elif key in ('sysStatus'):
                        result[key] = val[key]
                    elif key[0:3]=='sum':
                        result[key][0] += val[key]
                        result[key][1] = 1  # without + !!!
                    elif key in result:
                        if obs_list[key][3]==ACCUM_LAST or obs_list[key][3]==ACCUM_STRING:
                            result[key][0] = val[key]
                            result[key][1] = 1
                        elif obs_list[key][3]==ACCUM_SUM:
                            result[key][0] += val[key]
                            result[key][1] = 1  # without + !!!
                        elif obs_list[key][3]==ACCUM_MIN:
                            result[key][0] = min(result[key][0],val[key]) if result[key][1] else val[key]
                            result[key][1] = 1
                        elif obs_list[key][3]==ACCUM_MAX:
                            result[key][0] = max(result[key][0],val[key]) if result[key][1] else val[key]
                            result[key][1] = 1
                        else:
                            result[key][0] += val[key]
                            result[key][1] += 1
                    if self.grid_frequency_source and self.grid_frequency_source==obs_list[key][0]:
                        self.grid_frequency_cache.put((val.get('time'),val[key]))
                except Exception:
                    pass
        # extract values (average, sum, last)
        #loginf("2 %s" % result)
        x = {}
        for key in result:
            try:
                val = (
                    result[key][0] / result[key][1],
                    obs_list[key][1],
                    obs_list[key][2])
            except (TypeError,IndexError):
                val = result[key]
            except (ValueError,KeyError,ArithmeticError):
                val = None
            try:
                x[obs_list[key][0]] = val
            except (TypeError,ValueError,LookupError):
                x[key] = val
        # convert interval from seconds to minutes
        try:
            interval /= 60.0
        except (ArithmeticError,TypeError,ValueError):
            pass
        x['interval'] = (interval,'minute','group_interval')
        x['count'] = (len(data),'count','group_count')
        return x
        
    def new_loop_packet(self, event):
        """ new LOOP packet
        
            WeeWX calls this method when the driver emitted a new LOOP packet.
            The interval varies. It depends on the driver and the hardware, 
            that the driver uses. It is independent from the query interval
            used to fetch data in this service.
        """
        # collect data from all connected devices
        for thread_name in self.threads:
            # get the accumulated measurements of the LOOP cycle
            reply = self._process_data(thread_name)
            if reply:
                data = self._to_weewx(thread_name,reply,event.packet['usUnits'])
                # 'dateTime' and 'interval' must not be in data
                if data.get('dateTime'): del data['dateTime']
                if data.get('interval'): del data['interval']
                if __name__ == '__main__' and thread_name=='S10':
                    data['dateTime'] = reply.get('time')
                    data['interval'] = reply.get('interval')[0]
                    data['count'] = reply.get('count')[0]
                # log 
                if self.debug>=3: 
                    logdbg("PACKET %s:%s" % (thread_name,data))
                # update loop packet with device data
                event.packet.update(data)
                # count records received from the device
                self.threads[thread_name]['reply_count'] += reply.get('count',(0,None,None))[0]
        # get grid frequency if specified
        if self.grid_frequency_source:
            # If a condition is specified, test it. If no condition is 
            # specified, set grid frequency always. If the condition is
            # not available here or in the last LOOP packet, set grid 
            # frequency to `None`. 
            condition = event.packet.get(self.grid_frequency_condition,self.last_grid_frequency_condition) if self.grid_frequency_condition else True
            if isinstance(condition,float):
                condition = condition > 0.0
            # What was calculated before, was the 'not' condition. So
            # reverse it, if `grid_frequency_not` is NOT set.
            if condition is not None and not self.grid_frequency_not: 
                condition = not condition
            # grid frequency
            event.packet['gridFrequency'] = None if condition else event.packet.get(self.grid_frequency_source)
            # check grid frequency range
            try:
                if 'pmGridOkDur' in event.packet:
                    if event.packet['gridFrequency'] is not None and not self.grid_frequency_limits[0]<=event.packet['gridFrequency']<=self.grid_frequency_limits[1]:
                        # Grid frequency out of range
                        event.packet['pmGridOkDur'] = 0.0
                        # Set cache output counter
                        self.grid_frequency_cache.set_ready(60)
                    event.packet['pmGridNotOkDur'] = event.packet['pmGridOkAvailableDur']-event.packet['pmGridOkDur']
            except (ArithmeticError,TypeError,ValueError,LookupError):
                pass
            # write cache if necessary
            if self.grid_frequency_cache.is_ready():
                self._write_cache(self.grid_frequency_cache.get(),
                                   'frequency.log')
            # remember the last condition
            # Note: You cannot use the variable `condition` here, because
            #       that would pass the value endlessly.
            self.last_grid_frequency_condition = event.packet.get(self.grid_frequency_condition) if self.grid_frequency_condition else True
        self.almanac(event.packet)
        self.dbm_new_loop_packet(event.packet)
        if has_mqtt and self.mqtt_queue and self.mqtt_thread:
            try:
                record_m = weewx.units.to_std_system(event.packet,weewx.METRICWX)
                topics = dict()
                for ii in self.threads:
                    topic = self.threads[ii]['topic']
                    if topic: topics.update({topic:True})
                obs_list = ('dateTime','usUnits','radiation','maxSolarRad','solarAzimuth','solarAltitude','solarPath')
                x = dict()
                for ii in obs_list:
                    if ii in record_m: x[ii] = record_m[ii]
                for ii in topics:
                    if topics[ii]:
                        self.mqtt_queue.put(
                            (ii,x,'new_loop_packet'),
                            timeout=1.0)
            except Exception:
                pass
            
    def new_archive_record(self, event):
        try:
            val = weewx.units.as_value_tuple(event.record,'outTemp')
            self.last_archive_outTemp = weewx.units.convert(val,'degree_C')[0]
            logdbg("outTemp %s °C" % self.last_archive_outTemp)
        except (LookupError,ArithmeticError,AttributeError):
            pass 
        try:
            val = weewx.units.as_value_tuple(event.record,'pressure')
            self.last_archive_pressure = weewx.units.convert(val,'mbar')[0]
            logdbg("pressure %s mbar" % self.last_archive_pressure)
        except (LookupError,ArithmeticError,AttributeError):
            pass
        for thread_name in self.threads:
            # log error if we did not receive any data from the device
            if self.log_failure and not self.threads[thread_name]['reply_count']:
                logerr("no data received from %s during archive interval" % thread_name)
            # log success to see that we are still receiving data
            if self.log_success and self.threads[thread_name]['reply_count']:
                loginf("%s records received from %s during archive interval" % (self.threads[thread_name]['reply_count'],thread_name))
            # reset counter
            self.threads[thread_name]['reply_count'] = 0
        if has_mqtt and self.mqtt_queue and self.mqtt_thread:
            try:
                record_m = weewx.units.to_std_system(event.record,weewx.METRICWX)
                topics = dict()
                for ii in self.threads:
                    topic = self.threads[ii]['topic']
                    if topic: topics.update({topic:True})
                if len(topics)==1:
                    obs_list = [ii[0] for ii in schema['table']]
                else:
                    obs_list = ('dateTime','interval','usUnits','radiation','maxSolarRad','solarAzimuth','solarAltitude','solarPath')
                x = dict()
                for ii in obs_list:
                    if ii in record_m: x[ii] = record_m[ii]
                for ii in topics:
                    if topics[ii]:
                        self.mqtt_queue.put(
                            (ii,x,'new_archive_record'),
                            timeout=1.0)
                if self.debug>=3:
                    logdbg("RECORD %s" % x)
            except queue.Full:
                if self.log_failure:
                    logerr("could not send archive record to MQTT thread: timeout waiting for queue to become available")
            except (ArithmeticError,ValueError,TypeError,LookupError,AttributeError) as e:
                if self.log_failure:
                    logerr("could not send archive record to MQTT thread: %s" % e)
        self.dbm_new_archive_record(event.record)
        
    def _to_weewx(self, thread_name, reply, usUnits):
        data = {}
        for key in reply:
            if key in ('time','interval','count','sysStatus'):
                pass
            elif key in ('interval','count','sysStatus'):
                data[key] = reply[key]
            else:
                try:
                    val = reply[key]
                    val = weewx.units.convertStd(val, usUnits)[0]
                except (TypeError,ValueError,LookupError,ArithmeticError):
                    val = None
                data[key] = val
        return data
        
    def almanac(self, packet):
        """ calculate solarAzimuth, solarAltitude, solarPath """
        # If `solarAzimuth`, `solarAltitude`, and `solarPAth` already
        # in packet (which is possible in case of WeeWX from version
        # 5.2 on using Skyfield almanac), do nothing.
        if 'solarAzimuth' in packet: return
        try:
            usUnits = packet['usUnits']
            ts = packet.get('dateTime',time.time())
            alm = weewx.almanac.Almanac(ts,
                                        self.engine.stn_info.latitude_f,
                                        self.engine.stn_info.longitude_f,
                                        self.altitude,
                                        temperature=self.last_archive_outTemp,
                                        pressure=self.last_archive_pressure)
            almsun = alm.sun
            packet['solarAzimuth'] = weewx.units.convertStd((almsun.az,'degree_compass','group_direction'),usUnits)[0]
            packet['solarAltitude'] = weewx.units.convertStd((almsun.alt,'degree_compass','group_direction'),usUnits)[0]
            # In the morning before sunrise adapt the values of sunrise
            # and sunset time according to the local temperature and
            # pressure. After sunrise do not change the values to get
            # continuous values for solarPath
            if not self.sunrise or self.sunrise.raw>ts or alm.sunrise.raw>(self.sunrise.raw+43200):
                self.sunrise = alm.sunrise
                self.sunset = alm.sunset
                #loginf("sunrise sunset %s %s" % (self.sunrise,self.sunset))
            # If sunrise and sunset time is available, calculate solarPath
            # Solar path is here defined as the percentage of the time
            # elapsed between sunrise and sunset.
            if self.sunrise and self.sunset:
                try:
                    if ts>=self.sunrise.raw and ts<=self.sunset.raw:
                        packet['solarPath'] = weewx.units.convertStd(((ts-self.sunrise.raw)/(self.sunset.raw-self.sunrise.raw)*100.0,'percent','group_percent'),usUnits)[0]
                    else:
                        packet['solarPath'] = None
                    #loginf("solarPath %s" % packet['solarPath'])
                except (ArithmeticError,AttributeError) as e:
                    #logerr(e)
                    pass
        except Exception as e:
            # report the error at most once every 5 minutes
            if time.time()>=self.last_almanac_error+300:
                logerr("almanac error: %s" % e)
                self.last_almanac_error = time.time()
        
    def dbm_init(self, engine, binding, binding_found):
        self.accumulator = None
        self.old_accumulator = None
        self.dbm = None
        if not binding: 
            loginf("no database storage configured")
            return
        if not binding_found: 
            logerr("binding '%s' not found in weewx.conf" % binding)
            return
        self.dbm = engine.db_binder.get_manager(data_binding=binding,
                                                     initialize=True)
        if self.dbm:
            loginf("Using binding '%s' to database '%s'" % (binding,self.dbm.database_name))
            # Back fill the daily summaries.
            _nrecs, _ndays = self.dbm.backfill_day_summary()
        else:
            loginf("no database access")
    
    def dbm_close(self):
        if self.dbm:
            self.dbm.close()
        
    def dbm_new_loop_packet(self, packet):
        """ Copyright (C) Tom Keffer """
        # Do we have an accumulator at all? If not, create one:
        if not self.accumulator:
            self.accumulator = self._new_accumulator(packet['dateTime'])

        # Try adding the LOOP packet to the existing accumulator. If the
        # timestamp is outside the timespan of the accumulator, an exception
        # will be thrown:
        try:
            self.accumulator.addRecord(packet, add_hilo=True)
        except weewx.accum.OutOfSpan:
            # Shuffle accumulators:
            (self.old_accumulator, self.accumulator) = \
                (self.accumulator, self._new_accumulator(packet['dateTime']))
            # Try again:
            self.accumulator.addRecord(packet, add_hilo=True)
        
    def dbm_new_archive_record(self, record):
        if self.dbm:
            self.dbm.addRecord(record,
                           accumulator=self.old_accumulator,
                           log_success=self.log_success,
                           log_failure=self.log_failure)
        
    def _new_accumulator(self, timestamp):
        """ Copyright (C) Tom Keffer """
        start_ts = weeutil.weeutil.startOfInterval(timestamp,
                                                   self.archive_interval)
        end_ts = start_ts + self.archive_interval

        # Instantiate a new accumulator
        new_accumulator = weewx.accum.Accum(weeutil.weeutil.TimeSpan(start_ts, end_ts))
        return new_accumulator
    
    def _write_cache(self, cache, fn):
        """ write the grid frequency cache to a file
        
            This is done after the grid frequency got out of range. It 
            contains every single value received from the measurement
            device for the last hour, approximately. So you can probably
            see how things developed. The usual 5 minutes average is
            not useful in this case because it is too long a time.
        """
        fn = os.path.join(self.path, fn)
        def _write():
            try:
                s = ['#----------------------------------\n']
                for rec in cache:
                    if rec:
                        s.append('%s;%s\n' % (
                            time.strftime('%Y-%m-%dT%H:%M:%S%z',time.localtime(rec[0])),
                            ';'.join(['%.3f']*len(rec)) % rec
                        ))
                with open(fn, 'at') as f:
                    f.write(''.join(s))
            except Exception as e:
                logerr('Error writing cache to %s: %s %s' % (fn, e.__class__.__name__, e))
            finally:
                # We do not wait for the garbage collector to do its job,
                # because `s` is large.
                del s
        threading.Thread(target=_write).start()

        
##############################################################################
#   prep_services: augment units.py                                          #
##############################################################################

class E3dcUnits(StdService):

    def __init__(self, engine, config_dict):
        super(E3dcUnits,self).__init__(engine, config_dict)
        # unit kilowatt
        weewx.defaults.defaults['Units']['Labels'].setdefault('kilowatt',u" kW")
        weewx.defaults.defaults['Units']['StringFormats'].setdefault('kilowatt',"%.1f") 
        # group_frequency and unit hertz
        weewx.defaults.defaults['Units']['Groups'].setdefault('group_frequency','hertz')
        weewx.defaults.defaults['Units']['Labels'].setdefault('hertz',u" Hz")
        weewx.defaults.defaults['Units']['StringFormats'].setdefault('hertz',"%.3f")
        if __name__ != '__main__':
            for ii in weewx.units.std_groups:
                weewx.units.std_groups[ii].setdefault('group_frequency','hertz')
        # augment groups dict by the PV observation types
        self._augment_obs_group_dict(config_dict.get('E3DC',configobj.ConfigObj()))
        
    def _augment_obs_group_dict(self, config_dict):
        log_dict = {}
        _accum = {}
        for name in config_dict.sections:
            if weeutil.weeutil.to_bool(
                    config_dict[name].get('enable',
                    config_dict.get('enable',True))):
                # observation type dictionary for the given protocol
                obs_dict = get_obs_dict(config_dict[name].get('protocol'))
                # list of inverters covered by this section
                inverters = config_dict[name].sections if config_dict[name].sections else ['']
                # Shelly
                if obs_dict==SHELLY_OBS:
                    thread_dict = config_dict[name]
                    _, _, obs_dict = ShellyThread.read_device_config(name,
                        thread_dict.get('username'), thread_dict.get('password'),
                        thread_dict.get('use_tls',False), thread_dict.get('host'),
                        thread_dict.get('prefixes'), thread_dict.get('suffixes'),
                        log_prefix="section '%s': " % name, log_data=False)
                # In case of DTU add PVI DC observation types
                elif obs_dict==DTU_SGS_OBS:
                    obs_dict = obs_dict.copy()
                    for tracker in range(config_dict[name].get('trackers',4)):
                        for obs, val in DTU_PV_OBS.items():
                            obs_dict['%s:T%s' % (obs,tracker+1)] = (
                                '%sT%s' % (val[0],tracker),
                                val[1],val[2],val[3]
                            )
                # set WeeWX observation types
                for inverter in inverters:
                    for _, _obs_conf in obs_dict.items():
                        if _obs_conf and _obs_conf[2] is not None:
                            if inverter and config_dict[name][inverter].get('serial_number'):
                                # DTU
                                prefix = config_dict[name][inverter].get('prefix','')
                                suffix = config_dict[name][inverter].get('suffix','')
                                if not prefix and not suffix: prefix = inverter
                                tracker = -2 if _obs_conf[0][-1].isdecimal() and _obs_conf[0][-2]=='T' else len(_obs_conf[0])
                                weewx_key = '%s%s%s%s%s' % (
                                    prefix.lower(),
                                    _obs_conf[0][0].upper() if prefix else _obs_conf[0][0],
                                    _obs_conf[0][1:tracker],
                                    suffix,
                                    _obs_conf[0][tracker:]
                                )
                            else:
                                # E3DC, MYPV etc.
                                weewx_key = _obs_conf[0]
                            weewx.units.obs_group_dict[weewx_key] = _obs_conf[2]
                            log_dict[weewx_key] = _obs_conf[2]
                            if _obs_conf[3]:
                                _accum[weewx_key] = _obs_conf[3]
        weewx.units.obs_group_dict.setdefault('gridFrequency','group_frequency')
        log_dict['gridFrequency'] = 'group_frequency'
        weewx.defaults.defaults['Labels']['Generic'].setdefault('gridFrequency','Grid frequency')
        if 'ephem' in sys.modules:
            weewx.units.obs_group_dict['solarAzimuth'] = 'group_direction'
            weewx.units.obs_group_dict['solarAltitude'] = 'group_direction'
            weewx.units.obs_group_dict['solarPath'] = 'group_percent'
            _accum['solarAzimuth'] = ACCUM_LAST
            _accum['solarAltitude'] = ACCUM_LAST
            _accum['solarPath'] = ACCUM_LAST
        if _accum:
            loginf("accumulator dict %s" % _accum)
            weewx.accum.accum_dict.maps.append(_accum)
        loginf("observation group dict %s" % log_dict)


if __name__ == '__main__':
    CONF = configobj.ConfigObj("photovoltaics.conf")
    print('################################################################')
    print(schema)
    print('################################################################')
    engine = Engine()
    E3dcUnits(engine,CONF)
    srv = E3dcService(engine,CONF)
    try:
        while True:
            evt = Event()
            evt.packet['dateTime'] = time.time()
            srv.new_loop_packet(evt)
            print(evt.packet)
            print('********')
            time.sleep(3)
    finally:
        srv.shutDown()
        
    
