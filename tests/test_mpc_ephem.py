#!/usr/bin/env python

# Copyright 2026 Martin Junius
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# ChangeLog
# Version 0.1 / 2026-06-30
#       Test neoop.mpc.ephem, neoop.mpc.ephemdata

from icecream import ic

from astropy.units       import Quantity, Magnitude

from neoop.mpc.ephem import Ephem
from neoop.mpc.ephemdata import EphemData, WObsData
from neoop.neo.local import LocalCircumstances

ic.enable()
# obj = "C/2026 L1"
obj = "C/2026 B3"
vmag = Magnitude(18.8)

# Observer location and local circumstances
local = LocalCircumstances.from_location("M49")
ic(local)

eph = Ephem()
eph.get_ephemeris(obj, local)
ic(eph)

eph = Ephem.from_object(obj, local)
ic(eph)

motion = eph["Motion"]
ic(motion, motion[0])

edata = EphemData("COMET", obj, sort_time=None, ephem=None, times=None, exposure=None, mag=None, motion=None)
edata.wobs = WObsData(designation=obj, full_name="", rise_time="", transit_time="", set_time="",
                      max_time_obs="", ra=None, dec=None, vmag=vmag, helio_range=None, topo_range=None,
                      obj_obs_sun=None, obj_obs_moon=None, galatic_lat=None, type="COMET", last_obs=None)
edata.add_ephem_mpc(local)
edata.add_exposure()
ic(edata)
print(edata.ephem["Targetname", "Obstime", "RA", "DEC", "Mag", 
                  "Motion", "PA", "Az", "Alt", "Moon_dist", "Moon_alt"])
