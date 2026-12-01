# weewx-photovoltaics

Extension to WeeWX for processing data of photovoltaics inverters

This extension actually supports:
* Hager E3/DC power plant
* Hoymiles inverter
* MyPV ACTHOR
* Shelly devices
* netzfrequenzmessung.de API

Display example:

<p align="center"><img src="example-display-800.png" /></p>

## Prerequisites

For Hager E3/DC inverter:

```shell
source ~/weewx-venv/bin/activate
pip install pye3dc
```

In case of a WeeWX packet installation:

```shell
sudo pip install --break-system-packages pye3dc
```

For Hoymiles inverter:

```shell
source ~/weewx-venv/bin/activate
pip install hoymiles-wifi
```

In case of a WeeWX packet installation:

```shell
sudo apt-get install python3-crcmod
sudo apt-get install python3-protobuf
sudo apt-get install python3-cryptography
pip install --break-system-packages hoymiles-wifi
```
 
[weewx-GTS](https://github.com/roe-dl/weewx-GTS)


## Installation instructions

1) download

   ```
   wget -O weewx-photovoltaics.zip https://github.com/roe-dl/weewx-photovoltaics/archive/master.zip
   ```

2) run the installer

   WeeWX up to version 4.X

   ```shell
   sudo wee_extension --install weewx-photovoltaics.zip
   ```

   WeeWX from version 5.0 on and WeeWX packet installation

   ```shell
   sudo weectl extension install weewx-photovoltaics.zip
   ```

   WeeWX from version 5.0 on and WeeWX pip installation into an virtual environment

   ```shell
   source ~/weewx-venv/bin/activate
   weectl extension install weewx-photovoltaics.zip
   ```
   
3) edit configuration in `weewx.conf`

   See section [Configuration instructions](#configuration-instructions)

5) restart weewx

   for SysVinit systems:

   ```shell
   sudo /etc/init.d/weewx stop
   sudo /etc/init.d/weewx start
   ```

   for systemd systems:

   ```shell
   sudo systemctl stop weewx
   sudo systemctl start weewx
   ```

## Configuration instructions

Make sure the following data is present in your `weewx.conf` and replace
all `replace_me` values by real values of your installation.

For the E3/DC system you have to set the API key or RSCP password on the
control panel of the device first. It is different from the user password.

```
[DataBindings]
    ...
    [[pv_binding]]
        database = pv_sqlite
        table_name = archive
        manager = weewx.manager.DaySummaryManager
        schema = user.photovoltaics.schema

[Databases]
    ...
    [[pv_sqlite]]
        database_name = photovoltaics.sdb
        database_type = SQLite

[Engine]
    [[Services]]
        prep_services = ..., user.photovoltaics.E3dcUnits
        data_services = ..., user.photovoltaics.E3dcService

[E3DC]
    grid_frequency_source = heataccuMainsFrequency, epGridConnectedDur
    grid_frequency_limits = 49.82,50.18
    [[Netzfrequenzmessung]]
        # for European grid only
        # see https://www.netzfrequenzmessung.de for terms of use
        enable = false
        protocol = netzfrequenzmessungde
        query_interval = 1
    [[S10EPRO]]
        # Hager E3/DC
        protocol = RSCP
        host = replace_me
        username = replace_me
        password = replace_me
        api_key = replace_me
        query_interval = 1           # optional
        #mqtt_topic = "e3dc/weewx"   # normally not required
    [[ACTHOR]]
        # MyPV ACTHOR
        protocol = MyPV
        host = replace_me
        #mqtt_topic = "acthor/weewx" # normally not required
    [[DTU]]
        # Hoymiles
        enable = false
        protocol = DTU
        host = replace_me
        # See note in the Hoymiles section
        query_interval = 60
        # maximum number of trackers per inverter (optional, default 4)
        #trackers = 4
        # inverters (name the sections useful)
        [[[inverter1]]]
            # serial number of the inverter
            serial_number = replace_me
            # observation type name prefix (optional)
            prefix = replace_me
            # observation type name suffix (optional)
            suffix = replace_me
        ...
    [[MyDevice]]
        # Shelly
        # You can have several Shelly sections. Use different section names.
        enable = false
        protocol = Shelly
        host = replace_me
        # use encrypted HTTPS connection or plaintext HTTP connection
        use_tls = false
        query_interval = 10
        prefixes = ...
        suffixes = ...
    [[MQTT]]
        # MQTT output
        protocol = MQTT
        enable = true
        topic = "e3dc/weewx"

```

* `grid_frequency_source`: The first value of the list is the observation
  type, where the grid frequency comes from, for example
  `heataccuMainsFrequency`. You can use observation types provided by
  other extensions or the driver here, too.
  The second value of the list is the condition
  to be met, that the value from the source is really the grid frequency
  and not the inverter frequency in island mode. The condition is also
  an observation type. If its value is above 0.0 the condition is true.
  Prepend the name of the observation type by `!` to invert the
  condition. There is no default.
* `grid_frequency_limits`: limits of grid frequency. Optional. If provided,
  a list of 2 values, the lower limit and the upper limit, both are 
  inclusive, default `49.82,50.18`. While the grid frequency is out of those
  limits, the time is reported as 'grid not in order' in `pmGridOkDur`
  and `pmGridNotOkDur`. Requires `grid_frequency_source` to be set.
  Set it to `0,100` to switch it off.
* `grid_voltage_limits`: limits of grid voltage. Optional. If provided,
  a list of 2 values, the lower limit and the upper limit, both are
  inclusive, default `207.0,253.0`. While one of the grid voltages is out
  of those limits, the time is reported as 'grid not in order' in
  `pmGridOkDur` and `pmGridNotOkDur`.
* `enable`: Switch that device on or off. Optional. Default is on.
* `protocol`: Defines the type of device to connect to. Actually
  `RSCP` (for E3/DC), `MyPV` (for AC-THOR), `MQTT` (for MQTT output),
  and `netzfrequenzmessungde` (for the API of netzfrequenzmessung.de)
  are possible.
* `host`: host name or IP address of the device to connect
  (mandatory except protocol `netzfrequenzmessungde` and `MQTT`)
* `query_interval`: interval to retrieve data from the device
  (optional, default 1 second)

## Observation types

This extension provides several additional observation types
holding readings from the PV inverter.

To access these observation types you need to specify `data_binding =
pv_binding` 

### E3/DC Battery storage

Tag | Unit | Alternative Unit | Description
----|------|------------------|-----------
`emsBatteryPower` | W | kW | actual charge (postive) or discharge (negative) power
`emsBatteryCharge` | % | | charge level
`emsBatteryChargePower` | W | kW | actual charge power
`emsBatteryDischargePower` | W | kW | actual discharge power
`sumBatteryChargeEnergy` | Wh | kWh | calculated charge energy
`sumBatteryDischargeEnergy` | Wh | kWh | calculated discharge energy

### E3/DC Supply

Tag | Unit | Alternative Unit | Description
----|------|------------------|----------------
`emsGridPower` | W | kW | actual grid power, positive values mean consumption
`emsGridPurchasePower` | W | kW | actual grid power purchased
`emsGridFeedinPower` | W | kW | actual power feeded into grid
`emsSolarPower` | W | kW | actual solar production power
`emsAddPower` | W | kW | actual power of an additional supply
`sumSolarEnergy` | Wh | kWh | solar energy produced
`sumGridPurchaseEnergy` | Wh | kWh | energy received from grid
`sumGridFeedinEnergy` | Wh | kWh | energy feeded into grid
`sumAddEnergy` | Wh | kWh | energy produced by additional supply

### E3/DC Consumption

Tag | Unit | Alternative Unit | Description
----|------|------------------|------------
`emsHousePower` | W | kW | inhouse consumption power
`emsWallPower` | W | kW | wallbox consumption power
`emsSelfConsumption` | % | | self-consumption level
`emsAutarky` | % | | autarky level
`sumHouseEnergy` | Wh | kWh | calculated inhouse consumption energy
`sumWallEnergy` | Wh | kWh | calculated wallbox consumption energy

### E3/DC Static values

Tag | Unit | Alternative Unit
----|------|-----------------
`installedPVPeakPower` | W | kW
`installedBatteryCapacity` | Wh | kWh
`pvMaxAcPower` | W | kW
`pvMaxBatChargePower` | W | kW
`pvMaxBatDischargePower` | W | kW

### E3/DC Power meter

Readings of the power meter included in the E3/DC system

Tag | Unit | Description
----|------|-----------------
`pmGridPowerL1` | W | actual power at phase L1
`pmGridPowerL2` | W | actual power at phase L2
`pmGridPowerL3` | W | actual power at phase L3
`pmGridVoltageL1` | V  | actual voltage at phase L1
`pmGridVoltageL2` | V | actual voltage at phase L2
`pmGridVoltageL3` | V | actual voltage at phase L3
`pmGridEnergyL1` | kWh | electricity meter at phase L1 *)
`pmGridEnergyL2` | kWh | electricity meter at phase L2 *)
`pmGridEnergyL3` | kWh | electricity meter at phase L3 *)
`pmGridVoltageMin` | V | minimum voltage of all phases during archive interval
`pmGridVoltageMax` | V | maximum voltage of all phases during archive interval

*) upwards counting for getting energy from the grid, downwards counting for
feeding energy into the grid, even negative values are possible

### E3/DC PVI DC

solar tracker readings 

Tag | Unit | Description
----|------|-----------------
`pviDCpowerT0` | W | actual power of tracker 1
`pviDCpowerT1` | W | actual power of tracker 2
`pviDCvoltageT0` | V | actual voltage of tracker 1
`pviDCvoltageT1` | V | actual voltage of tracker 2
`pviDCcurrentT0` | A | actual current of tracker 1
`pviDCcurrentT1` | A | actual current of tracker 2
`pviDCenergyT0` | Wh | earned energy so far for tracker 1
`pviDCenergyT1` | Wh | earned energy so far for tracker 2

### E3/DC PVI AC

PV inverter AC output

Tag | Unit | Description
----|------|-----------------
`pviACpowerL1` | W | AC power L1
`pviACpowerL2` | W | AC power L2
`pviACpowerL3` | W | AC power L3
`pviACapparentPowerL1` | VA | AC apparent power L1
`pviACapparentPowerL2` | VA | AC apparent power L2
`pviACapparentPowerL3` | VA | AC apparent power L3
`pviACreactivePowerL1` | var | AC reactive power L1
`pviACreactivePowerL2` | var | AC reactive power L2
`pviACreactivePowerL3` | var | AC reactive power L3
`pviACvoltageL1` | V | AC voltage L1
`pviACvoltageL2` | V | AC voltage L2
`pviACvoltageL3` | V | AC voltage L3
`pviACcurrentL1` | A | AC current L1
`pviACcurrentL2` | A | AC current L2
`pviACcurrentL3` | A | AC current L3
`pviACenergyL1` | Wh | energy L1
`pviACenergyL2` | Wh | energy L2
`pviACenergyL3` | Wh | energy L3

### E3/DC PV status values

Tag | Unit | Description
----|------|-----------------
`pmGridOkDur` | hour | how long the grid was ok (which means the voltages and the frequency are in range)
`pmGridNotOkDur` | hour | how long the grid was NOT ok (which means the voltages or the frequency were out of range)
`pmGridOkAvailableDur` | hour | comparison value to `epGridOkDur`
`epGridConnectedDur` | hour | how long the house grid is connected to the grid (which means EP_IS_GRID_CONNECTED is true)
`epGridConnectedAvailableDur` | hour | comparison value to `epGridConnectedDur`
`epIslandDur` | hour | how long was the system in island mode
`epIslandAvailableDur` | hour | comparison value to `epIslandDur`:
`epCommunicationFailureDur` | hour | how long was the communication to the inverter unsuccessful

Meaning of the values:

Condition | Meaning
----------|-------------
`pmGridOkDur`==0.0 | The grid voltages or the grid frequency were out of range during the whole archive cycle.
`pmGridOkDur`<`pmGridOkAvailableDur` | The grid voltages or the grid frequency were out of range part of the archive cycle.
`pmGridOkDur`==`pmGridOkAvailableDur` | The grid voltages or the grid frequency were in range during the whole archive cycle.
`epGridConnectedDur`==0.0 | The connection to the grid was switched off during the whole archive cycle.
`epGridConnectedDur`<`epGridConnectedAvailableDur` | Part of the archive cycle the connection to the grid was switched off.
`epGridConnectedDur`==`epGridConnectedAvailableDur` | The connection to the grid was swiched on during the whole archive cycle.
`epIslandDur`==0.0 | The inverter was not in island mode during the whole archive cycle.
`epIslandDur`<`epIslandAvailableDur` | Part of the archive cycle the inverter was in island mode.
`epIslandDur`==`epIslandAvailableDur` | The inverter was in island mode during the whole archive cycle.

A value of the `...Available...` observation types less than the length
of the archive cycle (in case of `$current...`) or aggregation period 
(in case of `$day...` etc.) means that not all data requests
from the inverter were successful or WeeWX was restarted.

You could write in the template:
```
#if $day.pmGridOkDur.raw is not None and $day.pmGridOkAvailableDur.raw is not None and $day.pmgGridOkDur.raw<$day.pmGridOkAvailableDur.raw
There were grid supply problems during the day.
#end if
```

Which values are considered in range:
* voltage: 207 V to 253 V
* frequency: 49.82 Hz to 50.18 Hz

### myPV ACTHOR

Tag | Unit |
----|------|
`heataccuTemp` | °C
`heataccuVoltage` | V
`heataccuPower` | W
`heataccuMainsVoltage` | V
`heataccuMainsCurrent` | A
`heataccuMainsFrequency` | Hz

Note: The field `unixtime` in `data.jsn` is bogus. MyPV acknowledged that
bug and announced to remove it with the next release.

### Hoymiles inverters

You can connect to a DTU device, which in turn connects to several Hoymiles
inverters. In `weewx.conf` you can set a prefix and/or suffix for the
observation type names of each inverter to distinguish them. 
In case of a prefix, the first character
of base name is turned to uppercase. For example, if the prefix was `hms`
and the tag `pviACvoltage`, the resulting tag is `hmsPviACvoltage`.
The suffix can be used to name the phase the inverter is connected
to, like `L1`, `L2`, or `L3`.

As the number of inverters on one DTU is variable and the observation
type names are configurable, columns need to be added to the
database manually by `weectl database add-column ... --data-binding=pv_binding`

Note: The Hoymiles inverters do not provide data during the night.
WeeWX shows `N/A` then.

Note from [pypi.org](https://pypi.org/project/hoymiles-wifi/):
Setting the update interval (i.e. option `query_interval`) below approximately 32 seconds may disable Hoymiles cloud functionality. To ensure proper communication with Hoymiles servers, keep the update interval at or above this threshold.
Setting the update interval to 1–2 seconds could also cause disruptions in the App's connection.

From my experience an interval of 60 seconds is required to keep the 
Hoymiles cloud updates running.

#### Hoymiles PVI AC

Tag | Unit | Description
----|------|-------------
`pviACvoltage` | V | inverter AC output voltage
`pviACcurrent` | A | inverter AC output current
`pviACfrequency` | Hz | frequency at the inverter (2 decimals only)
`pviACpower` | W | inverter AC output power
`pviACreactivePower` | var | inverter AC output reactive power
`pviTemp` | °C | inverter temperature
`sumSolarEnergy` | Wh | AC energy earned during the archive interval

#### Hoymiles PVI DC

Tag | Unit | Description
----|------|-------------
`pviDCvoltageT*` | V | actual tracker voltage (`*` = [0,1,2,3])
`pviDCcurrentT*` | A | actual tracker current (`*` = [0,1,2,3])
`pviDCpowerT*` | W | actual tracker power (`*` = [0,1,2,3])
`pviDCenergyT*` | Wh | earned energy since installation (`*` = [0,1,2,3])
`pviDCenergyDailyT*` | Wh | earned energy of today (`*` = [0,1,2,3])
`pviDCenergy` | Wh | earned energy of all trackers together since installation
`pviDCenergyDaily` | Wh | earned energy of today of all trackers together

To get the energy of a period of time use the `.diff` aggregator for
`pviDCenergy*` and the `.sum` aggregator for `sumSolarEnergy`.

### Shelly devices

You can retrieve readings out of Shelly devices. More than one device is
possible. 

`prefix` in the following table is replaced by a prefix according to the configuration:
* If an entry `prefixes` is present, use it as prefix. It is a list.
  The first element is used for id 0, the second for id 1 etc.
  For example, if the configuration is `prefixes = lamp, fridge`,
  the observation types for the current would by `lampCurrent` for
  id 0 and `fridgeCurrent` for id 1
* Otherwise the prefix is the section name concatenated with the
  id.

You can also set a suffix, which is appended to the tag. Use the
`suffixes` entry.

Tag | Unit | Description
----|------|-------------
`prefixVoltage` | V | voltage
`prefixCurrent` | V | current
`prefixPower` | W | active power
`prefixFrequency` | Hz | frequency (1 decimal only)
`prefixConsumedEnergy` | Wh | total consumed energy since installation
`prefixProducedEnergy` | Wh | total energy returned by the device since installation
`prefixOnDur` | s | in case of a switch the time it was ON during the archive interval
`prefixSumConsumedEnergy` | Wh | consumed energy during the archive interval
`prefixSumProducedEnergy` | Wh | returned energy during the archive interval

For the 3-phase devices append `L1`, `L2`, or `L3` for the phase.

To get the energy of a period of time use the `.diff` aggregator for the
energy tags without `Sum` in their name and the `.sum` aggregator otherwise.

### netzfrequenzmessung.de

The website [netzfrequenzmessung.de](https://www.netzfrequenzmessung.de)
provides an API to query the grid frequency. You can fetch data from
there. Please observe their terms of use.

Note: The measurements apply to your location, if it is part of the
CESA grid in Europe (which also includes Morocco, Algeria, Tunisia, 
and Turkey) and no major incident is active, that temporarily divides 
the grid into independent parts.

Tag | Unit | Description
----|------|--------------
`internetGridFrequency` | Hz | grid frequency as measured by netzfrequenzmessung.de

### General observation types

Tag | Unit | Description
----|------|--------------
`gridFrequency` | Hz | grid frequency as defined by the `grid_frequency_source` configuration entry (The value is `None` in island mode, if the frequency is measured in the house grid.)

### Sun

These observation types are only provided if they are not already there,
for example calculated by the WeeWX Skyfield almanac extension.

Tag | Unit | Description
----|------|------------
`solarAzimuth` | ° | solar azimuth (compass direction of the sun)
`solarAltitude` | ° | solar altitude
`solarPath` | % | percentage of the time elapsed between sunrise and sunset

What is the difference between `solarAzimuth`, `solarAltitude` and 
`$almanac.sun.az`, `$almanac.sun.alt`, respectively?

* `solarAzimuth` and `solarAltitude` are output to MQTT and thus allow
  live updates on web sites.
* As `solarAzimuth` and `solarAltitude` are observation types, they
  can be saved to the database (as they indeed are) and displayed
  in diagrams.

The values are calculated by the `Almanac` class that provides the
`$almanac` tag.

All those values honour temperature (`outTemp`) and pressure (`pressure`).

## Database

Readings are saved to `photovoltaics.sdb`

## MQTT

Readings can be output to MQTT. You need an MQTT broker for that.

## Usage in skins

### Display values (CheetahGenerator)

The observeration types described above can be used as any observation
type in WeeWX.

Examples:
```
$current.emsBatteryPower
$day($data_binding='pv_binding').emsGridPower.max
$week($data_binding='pv_binding').sumSolarEnergy.sum
$month($data_binding='pv_binding').emsHousePower.energy_integral
```

To get the energy for a time span, there are two ways:

* observation types `sum...Energy` together with aggregation type `sum`
* observation types `ems...Power` together with aggregation type
  `energy_integral`

The latter of them two requires the weewx-GTS extension to be installed.

Please note: The `sum...Energy` observation types integrate the respective
power over the archive interval. That results in a higher accuracy
than the E3/DC display shows, as there 15 minutes averages are used
for calculation. And it results in little differences in the readings.

#### Full load hours

Often people are interested in a measure of the degree of utilisation.
That measure is called full load hour (in german: Vollaststunde,
spezifischer Ertrag)
and measured in kWh/kWp or simply hours.

The following example shows how you could calculate und display full
load hours for various time periods within a template:
```
#from weewx.units import ValueTuple, ValueHelper
...
  <table class="table-striped">
    <tbody>
    <tr>
      <td></td>
      <td>Heute</td>
      <td>Gestern</td>
      <td>Diese Woche</td>
      <td>Diesen Monat</td>
      <td>Dieses Jahr</td>
    </tr>
#set $kwp=$current.installedPVPeakPower.kilowatt.raw
#if $kwp is not None and $kwp>0
#set $hday=$day(data_binding="pv_binding").emsSolarPower.energy_integral.kilowatt_hour.raw/$kwp*3600.0
#set $hday_vh=ValueHelper(ValueTuple($hday,'second','group_deltatime'),formatter=$station.formatter)
#set $hyday=$yesterday(data_binding="pv_binding").emsSolarPower.energy_integral.kilowatt_hour.raw/$kwp*3600.0
#set $hyday_vh=ValueHelper(ValueTuple($hyday,'second','group_deltatime'),formatter=$station.formatter)
#set $hweek=$week(data_binding="pv_binding").emsSolarPower.energy_integral.kilowatt_hour.raw/$kwp*3600.0
#set $hweek_vh=ValueHelper(ValueTuple($hweek,'second','group_deltatime'),formatter=$station.formatter)
#set $hmonth=$month(data_binding="pv_binding").emsSolarPower.energy_integral.kilowatt_hour.raw/$kwp*3600.0
#set $hmonth_vh=ValueHelper(ValueTuple($hmonth,'second','group_deltatime'),formatter=$station.formatter)
#set $hyear=$year(data_binding="pv_binding").emsSolarPower.energy_integral.kilowatt_hour.raw/$kwp*3600.0
#set $hyear_vh=ValueHelper(ValueTuple($hyear,'second','group_deltatime'),formatter=$station.formatter)
    <tr>
      <td>Vollaststunden</td>
      <td style="text-align:right">$hday_vh.format("%(hour)d:%(minute)02d:%(second)02d h")</td>
      <td style="text-align:right">$hyday_vh.format("%(hour)d:%(minute)02d:%(second)02d h")</td>
      <td style="text-align:right">$hweek_vh.format("%(hour)d:%(minute)02d:%(second)02d h")</td>
      <td style="text-align:right">$hmonth_vh.format("%(hour)d:%(minute)02d:%(second)02d h")</td>
      <td style="text-align:right">$hyear_vh.format("%(hour)d h")</td>
    </tr>
#end if
    </tbody>
  </table>
```

#### Energy consumption during day and night time

During the light day you can use the PV energy for yourself and reduce
energy costs. When it is dark you need energy from the grid or a
battery pack. To think about a battery you need to know how much
energy is consumed by night. So this is an example how to calculate it
for the day:
```
#from weewx.units import ValueTuple, ValueHelper
...
#set $n1=$daylight(horizon=2,use_center=1).emsHousePower.energy_integral.kilowatt_hour.raw-$day(data_binding="pv_binding").heataccuPower.energy_integral.kilowatt_hour.raw
#set $n1_vh=ValueHelper(ValueTuple($n1,'kilowatt_hour','group_energy'),formatter=$station.formatter)
#set $n2=$day.emsHousePower.energy_integral.kilowatt_hour.raw-$daylight(horizon=2,use_center=1).emsHousePower.energy_integral.kilowatt_hour.raw
#set $n2_vh=ValueHelper(ValueTuple($n2,'kilowatt_hour','group_energy'),formatter=$station.formatter)
<p>heating: $day(data_binding="pv_binding").heataccuPower.energy_integral.kilowatt_hour</p>
<p>daylight consumption (without heating): $n1_vh</p>
<p>night consumption: $n1_vh</p>
```

To calculate those values for the week is more difficult:
```
#set $weekEd=0.0
#set $weekEn=0.0
#for $span in $LMTweek(data_binding="pv_binding").days
#for $pp in $span.daylights(horizon=1,use_center=1)
#set $houseday=$pp.emsHousePower.energy_integral.kilowatt_hour.raw
#end for
#set $heat=$span.heataccuPower.energy_integral.kilowatt_hour.raw
#set $house=$span.emsHousePower.energy_integral.kilowatt_hour.raw
#if $houseday is not None and $heat is not None and $house is not None
#set $weekEd+=$houseday-$heat
#set $weekEn+=$house-$houseday
#end if
#end for
#set $weekEd_vh=ValueHelper(ValueTuple($weekEd,'kilowatt_hour','group_energy'),formatter=$station.formatter)
#set $weekEn_vh=ValueHelper(ValueTuple($weekEn,'kilowatt_hour','group_energy'),formatter=$station.formatter)
<p>week heating: $week(data_binding="pv_binding").heataccuPower.energy_integral.kilowatt_hour</p>
<p>week daylight consumption: $weekEd_vh</p>
<p>week night consumption: $weekEn_vh</p>
```

To use those examples [weewx-GTS](https://github.com/roe-dl/weewx-GTS)
neeeds to be installed. It provides the `$daylight` and `.daylights`
time spans.

Those examples assume it is light enough for the PV modules to produce
energy if the altitude of the sun is above 2°.

### Diagrams (ImageGenerator)

in `skin.conf`:
```
[ImageGenerator]
    ...
    [[day_images]]
        ...
        [[[dayPV]]]
            data_binding = pv_binding
            [[[[emsSolarPower]]]]
                label = Sonne
                color = "#ffc83f"
            [[[[emsGridPower]]]]
                label = Netz
            [[[[emsBatteryPower]]]]
                label = Batterie
            [[[[emsHousePower]]]]
                label = Verbrauch

        [[[dayPVcharge]]]
            data_binding = pv_binding
            yscale = 0,100,10
            [[[[emsBatteryCharge]]]]
                label = Ladestand der Batterie
```
Repeat those definitions with `week`, `month`, and `year`

To show those diagrams add the appropriate img tags in a template:
```
<img src="dayPV.png" />
<img src="dayPVcharge.png />
```

### Belchertown skin

Example, what to add to `graphs.conf`:
```
[PV-Anlage]
    title = "PV-Anlage"
    show_button = true
    button_text = "PV-Anlage"
    data_binding = pv_binding
    page_content = """
some general text"""

    [[pvGraphToday]]
        time_length = today
        tooltip_date_format = "LLL"
        gapsize = 300 
        title = PV-Leistung heute
        yAxis_label = Leistung
        exporting = 1
        [[[emsSolarPower]]]
            name = "PV-Leistung (5-Minuten-Durchschnitt)"
            color = "#ffc83f"

    [[solarRadGraph]]
        time_length = today
        tooltip_date_format = "LLL"
        gapsize = 300 
        title = "Sonnenstrahlung und UV-Index heute"
        exporting = 1
        [[[radiation]]]
            name = Sonnenstrahlung
            zIndex = 1
            color = "#ffc83f"
        [[[maxSolarRad]]]
            name = Theoretischer Maximalwert
            type = area
            color = "#f7f2b4"
            yAxis_label = "W/m&sup2;"
        [[[UV]]]
            yAxis = 1
            yAxis_min = 0
            yAxis_max = 14
            color = "#90ed7d"
            yAxis_label = "UV"
            name = "UV-Index"
            zIndex = 2

    [[pvGraphWeek]]
        time_length = 604800 # Last 7 days
        tooltip_date_format = "LLLL"
        aggregate_type = avg
        aggregate_interval = 3600 # 1 hour
        gapsize = 3600 # 1 hour in seconds
        start_at_whole_hour = true
        title = PV-Leistung Woche
        yAxis_label = Leistung
        exporting = 1
        [[[emsSolarPower]]]
            name = "PV-Leistung (Stundendurchschnitt)"
            color = "#ffc83f"

    [[PVEnergy]]
        time_length = 2592000 # Last 30 days
        tooltip_date_format = "dddd LL"
        gapsize = 86400 # 1 day in seconds
        title = "PV-Ertrag"
        aggregate_interval = 86400
        yAxis_label = Energie
        yAxis_label_unit = "Wh"
        start_at_midnight = true
        exporting = 1
        [[[emsSolarPower]]]
            name = Tagesertrag
            aggregate_type = energy_integral
            type = column
            color = "#ffc83f"

    [[PVmax]]
        time_length = 2592000 # Last 30 days
        tooltip_date_format = "dddd LL"
        gapsize = 86400 # 1 day in seconds
        title = "Tägliches Leistungsmaximum"
        aggregate_interval = 86400
        yAxis_label = Leistung
        #yAxis_label_unit = "W"
        start_at_midnight = true
        exporting = 1
        [[[emsSolarPower]]]
            name = Tagesleistungsmaximum
            aggregate_type = max
            type = spline
            color = "#ffc83f"
```

See `skins/Belchertown/about/photovoltaics.html.tmpl` for an example
PV page with live update of solar power by MQTT. Please note: The
example assumes the readings to be stored in weewx.sdb rather than
photovoltaics.sdb. So add `data_binding = pv_binding` to change
that if necessary.

To show a diagram about solar course you could use the following configuration:
```
    [[sunpath]]
        time_length = 172800
        title = "Sonnenstand"
        yAxis_label = Winkel
        [[[solarPath]]]
            zIndex = 2
            yAxis = 1
            yAxis_min = -25
            yAxis_max = 100
            yAxis_tickInterval = 25
            yAxis_label = "Zeit (%)"
        [[[solarAzimuth]]]
            yAxis = 0
            yAxis_min = -90
            yAxis_max = 360
            yAxis_tickInterval = 90
        [[[solarAltitude]]]
            yAxis = 0
            yAxis_min = -90
            yAxis_max = 360
            yAxis_tickInterval = 90
```

## Frequency monitoring

If the ´grid_frequency_source` configuration parameter is set, this
extension monitors the grid frequency for readings out of range.
The acceptable range is set by the `grid_frequency_limits` configuration
key, which has the default of 49.82 to 50.18, if not set.

You need at least 2 decimals of frequency to use this feature. Otherwise
it makes no sense because of the limits.

Measurements are fetched as defined by the query interval (default is
approximately one second). For WeeWX,
all those measurements are accumulated over the archive interval.
That is too much a timespan if you want to see something in case
of a devoloping power outage. 

But all the measurements are cached for about one hour, and in case
of a range violation it is written to the file `frequency.log` in
WeeWX's database directory.

Please beware that that file can get huge if you have a lot of
such incidents.

If you want to investigate an incident, copy the file to your
computer and open it by your favorite spreadsheet application.
It is in simple CSV format. 

Of course, measurements taken with the query interval may still be too 
infrequent to reveal anything of interest.

## Links

* [Python-E3/DC-driver](https://github.com/fsantini/python-e3dc)
* [E3/DC photovolatics inverter](https://www.e3dc.com)
* [myPV ACTHOR 9 and 9s](https://www.my-pv.com/de/produkte/ac-thor-9s)
* [example page](https://www.woellsdorf-wetter.de/photovoltaics/)
* [photovoltaics icons](https://github.com/roe-dl/photovoltaicsicons)
* [Python hoymiles-wifi driver](https://pypi.org/project/hoymiles-wifi/)
* [Shelly API documentation](https://shelly-api-docs.shelly.cloud/gen2/)
