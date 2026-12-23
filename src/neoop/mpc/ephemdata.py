#!/usr/bin/env python

# Copyright 2025-2026 Martin Junius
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
#       EphemData and related data structures handling
# Version 0.2 / 2026-08-19
#       Added EphemDataList.from_single_neocp() class method
# Version 0.3 / 2026-09-04
#       Added add_ephem_find_orb() methods

VERSION     = "0.3 / 2026-09-04"
AUTHOR      = "Martin Junius"
NAME        = "neoop.mpc.ephemdata"
DESCRIPTION = "MPC ephemeris and lists"

from dataclasses import dataclass
from typing import Self
from collections.abc import Callable

from icecream import ic
# Disable debugging
ic.disable()

# AstroPy
from astropy.coordinates import Angle
from astropy.time        import Time
from astropy.units       import Quantity, Magnitude
import astropy.units as u

# Local modules
from neoop.utils.verbose import verbose, warning
from neoop.utils.csvoutput import CSVOutput
from neoop.astro.utils import fmt_time
from neoop.mpc.ephem import Ephem
from neoop.neo.local import LocalCircumstances
from neoop.neo.exposure import Exposure
from neoop.neo.config import config
from neoop.mpc.observations import Obs
from neoop.pyfo.pyfo import FindOrb



# Dataclasses
@dataclass
class NEOCPData:
    """Extra data from NEOCP / PCCP list"""
    type: str                   # "PCCP" or "NEOCP"
    score: int                  # NEOCP score
    mag: Magnitude              # Magnitude
    nobs: int                   # Number of observations
    arc: Quantity               # Orbit arc (days last - first observation)
    notseen: Quantity           # Not seen for x days

    def __str__(self):
        return f"{self.type} {self.score} {self.mag} #{self.nobs} {self.arc} {self.notseen}"


@dataclass
class EphemTimes:
    """Times for planner"""
    start: Time                 # ephemeris start time
    end: Time                   # ephemeris end time
    before: Time                # time before meridian
    after: Time                 # time after meridian
    alt_start: Time             # start time of optimal altitude
    alt_end: Time               # end time of optimal altitude
    plan_start: Time            # planned start time
    plan_end: Time              # planned end time
    max_alt: Time = None        # time of max altitude


@dataclass
class WObsData:
    """Data from JPL WObs servive"""
    designation: str            # 'Designation'             object name
    full_name: str              # 'Full name'               full name
    rise_time: str              # 'Rise time'               HH:MM rise time > min-elev
    transit_time: str           # 'Transit time'            HH:MM transit time
    set_time: str               # 'Set time'                HH:MM set time < min elev
    max_time_obs: str           # 'Max. time observable'    HH:MM observable time    
    ra: Angle                   # 'R.A.'                    RA (deviates from ephemeris!)
    dec: Angle                  # 'Dec.'                    DEC (")
    vmag: Magnitude             # 'Vmag'                    V magnitude
    helio_range: Quantity       # 'Helio. range (au)'
    topo_range: Quantity        # 'Topo.range (au)'
    obj_obs_sun: Angle          # 'Object-Observer-Sun (deg)'
    obj_obs_moon: Angle         # 'Object-Observer-Moon (deg)'
    galatic_lat: Angle          # 'Galactic latitude (deg)'
    # Extra
    type: str                   # Object type: neo, pha, comet
    last_obs: Time = None       # Time of last observation in MPC database 

    def __str__(self) -> str:
        if self.last_obs:
            return f"{self.type.upper()}  {self.designation:12s} {self.rise_time:6s} {self.transit_time:6s} {self.set_time:6s}  {self.vmag.value:4.1f}     {str(self.last_obs.iso):10.10s}"
        else:
            return f"{self.type.upper()}  {self.designation:12s} {self.rise_time:6s} {self.transit_time:6s} {self.set_time:6s}  {self.vmag.value:4.1f}"


@dataclass
class DLxData:
    """Data from MPC DLU / DLN lists"""
    designation: str
    type: str
    ra: Angle
    dec: Angle
    vmag: Magnitude
    elongation: Angle
    motion: Quantity
    marker: str
    last_obs: Time
    code: str
    last_mag: Magnitude
    filter: str
    uncertainty: int
    arc: Quantity


@dataclass
class EphemData:
    """All object data incl. ephemeris"""
    type: str                   # object type: NEO, PHA, COMET, NEOCP, PCCP
    obj: str                    # object name
    sort_time: Time = None      # time for sorting objects
    ephem: Ephem = None         # ephemeris of object
    times: EphemTimes = None    # ephemeris/planned times
    exposure: Exposure = None   # exposure data object
    mag: Magnitude = None       # magnitude of object
    motion: Quantity = None     # max. motion of object
    ra: Angle = None            # planned RA
    dec: Angle = None           # planned DEC
    neocp: NEOCPData = None     # data from NEOCP list
    wobs: WObsData = None       # data from JPL SBWOBS service
    dlx: DLxData = None         # data from MPC DLU/DLN lists
    force: bool = False         # force observation of this object (e.g. from --force option)
    alt: Angle = None           # planned Alt
    az: Angle = None            # planned Az
    moon_dist: Angle = None     # planned Moon distance
    moon_alt: Angle = None      # planned Moon altitude
    pa: Angle = None            # position angle of motion

    def __str__(self) -> str:
        wobs = self.wobs
        dlx = self.dlx
        if dlx:
            return f"{wobs.type.upper():5s}  {wobs.designation:12s} {wobs.rise_time:6s} {wobs.transit_time:6s} {wobs.set_time:6s}  {float(wobs.vmag.value):4.1f}  {dlx.uncertainty}  {str(dlx.last_obs):10.10s}"
        else:
            return str(wobs)


    def add_ephem_times(self, col_obstime: str="Obstime", col_alt: str="Alt", col_az: str="Az", use_old_sort: bool=False) -> None:
        eph = self.ephem
        # Ephemeris could be empty
        if len(eph) == 0:
            raise ValueError(f"ephemeris for object {self.obj} is empty")

        self.times = EphemTimes(eph[col_obstime][0], eph[col_obstime][-1],
                                None, None, None, None, None, None)
        etimes = self.times
        etimes.before, etimes.after = eph.get_flip_times(col_obstime, col_az)
        etimes.alt_start, etimes.alt_end = eph.get_opt_alt_times(config.opt_alt * u.deg, col_obstime, col_alt)

        etimes.max_alt = eph.get_max_alt_time(col_obstime, col_alt)
        self.sort_time = etimes.max_alt
        if use_old_sort:
            # Old sort order of neocp.py
            if etimes.before:
                self.sort_time = etimes.before
        else:
            # New sort order of neo-obs-planner
            if etimes.alt_start is not None:
                self.sort_time = etimes.alt_start



    def add_ephem_mpc(self, local: LocalCircumstances) -> None:
        if self.ephem and len(self.ephem) < 2:
            verbose(f"only {len(self.ephem)} line(s) of ephemeris data for {self.obj}")
            self.ephem = None
            return
        if self.ephem:
            verbose(f"already got ephemeris for {self.obj}")
            return
        
        min_alt = config.min_alt

        obj = self.obj
        verbose(f"{obj} ephemeris from MPC")
        eph = Ephem.from_object(obj, local)
        mask = (eph["Alt"] > min_alt * u.deg) & (eph["Obstime"] >= local.naut_dusk) & (eph["Obstime"] <= local.naut_dawn)
        eph1 = Ephem(eph[mask])
        if len(eph1) == 0:
            warning(f"skipping empty ephemeris for {obj}")
            return
        mag = eph1.get_mag0()
        motion, pa = eph1.get_max_motion_and_pa()

        # If there's already a .wobs.vmag, use this value
        if self.wobs and self.wobs.vmag is not None:
            mag = self.wobs.vmag

        # Copy to EphemData
        if self.wobs:
            self.type = self.wobs.type.upper()
        self.obj = obj
        self.ephem = eph1
        self.mag = mag
        self.motion = motion
        self.pa = pa



    def add_ephem_find_orb(self, local: LocalCircumstances) -> None:
        if self.ephem:
            verbose(f"already got ephemeris for {self.obj}")
            return

        min_alt = config.min_alt

        obj = self.obj
        verbose(f"{obj} ephemeris from find_orb")
        fo = FindOrb.from_object(local, obj, neocp=self.type=="NEOCP" or self.type=="PCCP")
        eph = Ephem.from_table(fo.table)

        mask = (eph["Alt"] > min_alt * u.deg) & (eph["Obstime"] >= local.naut_dusk) & (eph["Obstime"] <= local.naut_dawn)
        eph1 = Ephem(eph[mask])
        if len(eph1) == 0:
            warning(f"skipping empty ephemeris for {obj}")
            return
        mag = eph1.get_mag0()
        motion, pa = eph1.get_max_motion_and_pa()

        # Copy to EphemData
        if self.wobs:
            self.type = self.wobs.type.upper()
        self.obj = obj
        self.ephem = eph1
        self.mag = mag
        self.motion = motion
        self.pa = pa



    def add_exposure(self) -> None:
        obj = self.obj
        if not self.ephem:
            return
        if self.motion is not None and self.mag is not None:
            self.exposure = Exposure.from_motion_mag(self.motion, self.mag)
            ic(self.obj, self.exposure)
        if not self.exposure:
            warning(f"exposure calculation for {obj} failed, too fast?")
            if self.motion is not None:
                warning(f"motion={self.motion:.2f}, limit={Exposure.motion_limit():.2f}")



    def add_comet_prefix(self) -> None:
        if not self.wobs or self.type != "comet":
            return
        if self.wobs.full_name[1] == "/":
            # Comet full name contains X/ prefix
            self.obj = self.wobs.designation = f"{self.wobs.full_name[0]}/{self.obj}"



    def add_last_obs(self) -> None:
        if not self.wobs:
            return
        obs = Obs.from_object(self.obj)
        self.wobs.last_obs = obs.get_last_obs()
        verbose(f"{self.obj}: last obs {self.wobs.last_obs.iso}")
        ic(self.obj, self.wobs.last_obs.iso)



class EphemDataDict(dict):
    def __str__(self) -> str:
        return f"objects ({len(self)}): {', '.join(sorted(self.keys()))}"



class EphemDataList(list):
    def __str__(self) -> str:
        return "\n".join(f"{edata.type} {edata.obj} {edata.sort_time.iso if edata.sort_time else ''}" for edata in self)

    @classmethod
    def from_dict(cls, obj_edata: EphemDataDict) -> Self:
        return cls(obj_edata.values())
    
    @classmethod
    def from_objects(cls, objects: list[str]) -> Self:
        return cls([ EphemData("-", obj) for obj in objects ])

    def objects(self) -> list[str]:
        return [ edata.obj for edata in self ]

    def objects_str(self) -> str:
        return ", ".join(self.objects())
    
    def len(self) -> int:
        return len(self)
    
    def extend_objects(self, objects: list[str]) -> None:
        self.extend([ EphemData("-", obj) for obj in objects ])

    def sort_by_time(self) -> None:
        self.sort(key=lambda item: item.sort_time)

    def verbose_ephem(self) -> None:
        for edata in self:
            if edata.ephem:
                verbose("")
                verbose.print_lines(edata.ephem["Targetname", "Obstime", "RA", "DEC", "Mag", 
                                                "Motion", "PA", "Az", "Alt", "Moon_dist", "Moon_alt"])

    def process(self, func: Callable, *args, **kwargs) -> None:
        for edata in self:
            func(edata, *args, **kwargs)


    def add_ephem_mpc(self, local: LocalCircumstances) -> None:
        edata: EphemData
        for edata in self:
            edata.add_ephem_mpc(local)


    def add_ephem_find_orb(self, local: LocalCircumstances) -> None:
        edata: EphemData
        for edata in self:
            edata.add_ephem_find_orb(local)


    def add_ephem_times(self, col_obstime: str="Obstime", col_alt: str="Alt", col_az: str="Az", use_old_sort: bool=False) -> None:
        edata: EphemData
        for edata in self:
            if edata.ephem:
                edata.add_ephem_times(col_obstime, col_alt, col_az, use_old_sort)
            else:
                warning(f"no ephemeris for {edata.obj}")


    def add_exposure(self) -> None:
        edata: EphemData
        for edata in self:
            edata.add_exposure()


    def csv_output(self, output: str) -> None:
        csv_output = CSVOutput()

        # Traverse objects, only those with valid plan_start time
        csv_row = None
        edata: EphemData
        for edata in self:
            obj = edata.obj
            if edata.times.plan_start:
                # CSV output:
                #   start time, end time, 
                #   target=id, observation date (YYYY-MM-DD), time ut (HH:MM), ra, dec, exposure, number, filter (L),
                #   type, mag, nobs, arc, notseen, total
                # RA output  = hourangle !!!
                # DEC output = degree
                csv_row = { "target": obj,
                            "obstime": fmt_time(edata.times.plan_start, add_tz=True),
                            "ra": float(edata.ra.value),
                            "dec": float(edata.dec.value),
                            "exposure": float(edata.exposure.single.value),
                            "number": edata.exposure.number,
                            "filter": "L",
                            "start time": fmt_time(edata.times.plan_start),
                            "end time": fmt_time(edata.times.plan_end),
                            "type": edata.type if edata.type else "-",
                            "mag": float(edata.mag.value),
                            "nobs": int(edata.neocp.nobs) if edata.neocp else "",
                            "arc": float(edata.neocp.arc.value) if edata.neocp else "",
                            "notseen": float(edata.neocp.notseen.value) if edata.neocp else "",
                            "motion": edata.motion.value,
                            "pa": edata.pa.value,
                            "moon_dist": edata.moon_dist.value,
                            "moon_alt": edata.moon_alt.value,
                            }
                ic(csv_row)
                csv_output(csv_row)

        # Output to CSV file for nina-create-sequence2
        verbose(f"planned objects for nina-create-sequence2: {output}")
        # csv_row is the last object, if any were found
        if csv_row:
            fieldnames = csv_row.keys()
            ic(fieldnames)
            csv_output.add_fields(fieldnames)
            csv_output.write(output, set_locale=False)
        else:
            warning("no objects, no CSV output")


    def csv_output_exposure(self, output: str) -> None:
        csv_output = CSVOutput()
        
        # Traverse objects, only those with valid plan_start time
        csv_row = None
        edata: EphemData
        for edata in self:
            obj = edata.obj
            if edata.times.plan_start:
                csv_row = { "target": obj,
                            "obstime": fmt_time(edata.times.plan_start, add_tz=True),
                            "target alt": float(edata.alt.value),
                            "exposure": float(edata.exposure.single.value),
                            "number": edata.exposure.number,
                            "moon dist": float(edata.moon_dist.value),
                            "moon alt": float(edata.moon_alt.value),
                            "telescope": "REMOTE",
                            "limit mag": "MAG1",
                            "limit mag stack": "MAG2",
                            "measured mag": "MAG3"
                            }
                ic(csv_row)
                csv_output(csv_row)

        verbose(f"exposure data for analysis: {output}")
        # csv_row is the last object, if any were found
        if csv_row:
            fieldnames = csv_row.keys()
            ic(fieldnames)
            csv_output.add_fields(fieldnames)
            csv_output.write(output, set_locale=False)
        else:
            warning("no objects, no CSV output")


    def plot(self, filename: str, local: LocalCircumstances, col_obstime: str="Obstime", col_alt: str="Alt", col_az: str="Az") -> None:
        ... # provided by import neo.plot


    @classmethod
    def from_sbwobs(cls, local: LocalCircumstances, list_type: str="DLU", get_lastobs: bool=False) -> Self:
        ... # provided by import jpl.sbwobs

    @classmethod
    def from_neocp(cls, local: LocalCircumstances) -> Self:
        ... # provided by import mpc.neocp

    @classmethod
    def from_single_neocp(cls, local: LocalCircumstances, obj: str, hours: int, add_list: bool=False) -> Self:
        ... # provided by import mpc.neocp
