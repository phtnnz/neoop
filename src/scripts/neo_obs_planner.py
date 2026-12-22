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
# Version 0.1 / 2026-01-06
#       Copy of neoephem 0.1, importing neoephem functions, moved/adapted
#       functions from neocp 0.7 to neoutils, new options -s --start / -e --end /,
#       -C --csv / -o --output for CSV output, first working NEO obs planning
# Version 0.2 / 2026-01-06
#       Somewhat usable now, moved CSV output to separate function
# Version 0.3 / 2026-03-02
#       Output to neo_obs_data_dir, added log file
# Version 0.4 / 2026-03-15
#       Added -m --min-alt option
# Version 0.5 / 2026-05-18
#       Planner output aligned with neocp output
# Version 1.0 / 2026-05-25
#       Joint planner for NEOCP, SBWOBS and other objects, added all code and
#       options from neocp.py
# Version 1.1 / 2026-06-13
#       Removed -U --update-neocp option, no local files cached anymore
# Version 2.0 / 2026-06-16
#       Refactored version in new subdirectory neoop/
# Version 2.1 / 2026-06-16
#       New option --verbose-ephem for ephemerides output, fixed mag limits
# Version 2.2 / 2026-07-04
#       Added output of Moon altitude
# Version 2.3 / 2026-08-18
#       Use mid track exposure time, added to output
# Version 2.4 / 2026-09-01
#       Added --find-orb option
# Version 2.5 / 2026-11-04
#       Added --skip option

VERSION     = "2.5 / 2026-11-04"
AUTHOR      = "Martin Junius"
NAME        = "neo-obs-planner"
DESCRIPTION = "NEOCP/NEO/comet observation planner"

import sys
import argparse

from icecream import ic
# Disable debugging
ic.disable()

# AstroPy
from astropy.time import Time
import astropy.units as u
from astropy.table import Row
from astroquery.mpc import MPC
import astropy.utils

# Local modules
from neoop.utils.verbose import verbose, warning, error, message
from neoop.astro.utils   import fmt_time
from neoop.neo.config    import config
from neoop.neo.classes   import EphemData, EphemDataList, LocalCircumstances, Exposure
from neoop.pyfo.pyfo     import FindOrb
from neoop.mpc.observations import Obs
import neoop.neo.files   ##FIXME: better approach
import neoop.neo.plot    # provides EphemDataList.plot
import neoop.jpl.sbwobs  # provides EphemDataList.from_sbwobs
import neoop.mpc.neocp   # provides EphemDataList.from_neocp

DEFAULT_LOCATION = config.code



class Options:
    """Global command line options"""
    find_orb: bool = False          # --find-orb



def find_orb(edata: EphemData, local: LocalCircumstances, mid_time: Time) -> Row:
    neocp = edata.type == "NEOCP" or edata.type == "PCCP"
    obs = Obs.from_object(edata.obj, mpcformat=True, neocp=neocp)
    fo = FindOrb.from_obs(local, edata.obj, obs, nautical=False, start=mid_time)
    return fo.table[0]



def obs_planner_1(edata_list: EphemDataList, local: LocalCircumstances) -> None:
    # Start planner at naut. dusk / start time from options
    next_start_time = local.naut_dusk
    objects = list()
    skipped = list()

    message("======================================================================================================================")
    message("                 Score       Mag #Obs      Arc NotSeen  Time start ephemeris/ end ephemeris                 Max motion")
    message("          /Uncertainty                                  Time before         / after meridian                        PA")
    message("                                                        Time start exposure / end exposure             Moon dist / alt")
    message("                                                        Time mid exposure                                             ")
    message("                                                        # x Exp = total exposure time")
    message("                                                        RA, DEC, Alt, Az")

    edata: EphemData
    for edata in edata_list:
        obj = edata.obj
        eph = edata.ephem

        exp_start = None
        exp_end = None

        etimes = edata.times
        start = etimes.start
        end = etimes.end
        alt_start = etimes.alt_start
        alt_end = etimes.alt_end
        before = etimes.before
        after = etimes.after

        message("----------------------------------------------------------------------------------------------------------------------")
        type    = edata.type
        if edata.neocp:
            score   = edata.neocp.score
            mag     = edata.neocp.mag
            nobs    = edata.neocp.nobs
            arc     = edata.neocp.arc
            notseen = edata.neocp.notseen
        elif edata.dlx:
            score   = edata.dlx.uncertainty
            mag     = edata.mag
            nobs    = None
            arc     = None
            last    = edata.dlx.last_obs
            notseen = (Time.now() - last).to(u.day)
        elif edata.wobs:
            score   = None
            mag     = edata.mag
            nobs    = None
            arc     = None
            last    = edata.wobs.last_obs
            notseen = (Time.now() - last).to(u.day) if last is not None else None
        else:
            score   = None
            mag     = edata.mag
            nobs    = None
            arc     = None
            notseen = None

        s_score   = f"{score:3d}"     if score   is not None else "   "
        s_nobs    = f"{nobs:3d}"      if nobs    is not None else "   "
        s_arc     = f"{arc:5.2f}"     if arc     is not None else "       "
        s_notseen = f"{notseen:4.1f}" if notseen is not None else "      "
        message(f"{obj:12s} {type:5s} {s_score}  {mag}  {s_nobs}  {s_arc}  {s_notseen}  {fmt_time(start)} / {fmt_time(end)}   {edata.motion:5.1f}")

        # check overlap with previous object
        if next_start_time > start:
            start = next_start_time
        if alt_start and next_start_time > alt_start:
            alt_start = next_start_time
        if alt_end and next_start_time > alt_end:
            alt_start = None
            alt_end = None
        if before and next_start_time > before:
            before = None
        if after and next_start_time > after:
            after = next_start_time
        if next_start_time > end:
            end = None

        total_time = edata.exposure.total_time

        # # Handled in ephemdata module!
        # # Skip, if ephemeris is only 1 line
        # if len(eph) < 2:
        #     message(f"SKIPPED: only {len(eph)} line(s) of ephemeris data")
        #     skipped.append(obj)
        #     continue

        ic(next_start_time.iso)
        ic(obj, start, end, total_time, alt_start, alt_end, before, after)

        # try to fit in alt_start ... alt_end interval
        if alt_start:
            # before meridian
            if before and alt_start + total_time <= before:
                exp_start = alt_start
                exp_end = alt_start + total_time
            # after meridian
            elif after and end and after + total_time <= end:
                exp_start = after
                exp_end = after + total_time
            # no meridian passing
            elif end and alt_start + total_time <= end:
                exp_start = alt_start
                exp_end = alt_start + total_time
        
        # no slot found, try to fit in start ... end interval
        if not exp_start:
            # before meridian
            if before and start + total_time <= before:
                exp_start = start
                exp_end = start + total_time
            # after meridian
            elif after and end and after + total_time <= end:
                exp_start = after
                exp_end = after + total_time
            # no meridian passing
            elif end and start + total_time <= end:
                exp_start = start
                exp_end = start + total_time

        ic(exp_start, exp_end)

        # Skip, if failed to allocate total_time
        if not exp_start:
            message(f"SKIPPED: can't allocate exposure time {total_time:.2f} ({start} -- {end})")
            skipped.append(obj)
            continue

        # Ephemeris row best matching start time
        exp_mid_time = exp_start + edata.exposure.delay_mid()
        row = eph.get_row_for_time(exp_mid_time)
        ic(row)
        moon_dist = row["Moon_dist"]
        moon_alt = row["Moon_alt"]

        if not edata.force:
            ##### Skip object for various reasons ... #####
            # Skip, if percentage of total exposure time is less than threshold
            if edata.exposure.percentage < config.min_perc_required:
                message(f"SKIPPED: only {edata.exposure.percentage:.0f}% of required total exposure time (< {config.min_perc_required}%)")
                skipped.append(obj)
                continue

            # Skip, if moon distance is too small
            min_moon_dist = config.min_moon_dist * u.degree
            if moon_dist < min_moon_dist:
                message(f"SKIPPED: moon distance {moon_dist:.0f} < {min_moon_dist:.0f}")
                skipped.append(obj)
                continue

            # Skip, if below threshold for # obs
            if not nobs is None and nobs < config.min_n_obs:
                message(f"SKIPPED: only {nobs} obs (< {config.min_n_obs})")
                if row["Uncertainty"]:
                    message(f"{row["Uncertainty"]}")
                skipped.append(obj)
                continue

            # Skip, if not seen for more than threshold days
            max_notseen = config.max_notseen * u.day
            if edata.neocp and not notseen is None and notseen > max_notseen:
                message(f"SKIPPED: not seen for {notseen:.1f} (> {max_notseen:.1f})")
                skipped.append(obj)
                continue

            # Skip, if arc is less than threshold
            min_arc = config.min_arc * u.day
            if not arc is None and arc < min_arc:
                message(f"SKIPPED: arc {arc:.2f} too small (< {min_arc})")
                if row["Uncertainty"]:
                    message(f"{row["Uncertainty"]}")
                skipped.append(obj)
                continue
        # /if

        # Good to go!
        # Remember end of exposure
        next_start_time = exp_end
        etimes.plan_start = exp_start
        etimes.plan_end = exp_end

        ra, dec = row["RA"].to(u.hourangle), row["DEC"]
        alt, az = row["Alt"], row["Az"]
        pa      = row["PA"]
        objects.append(obj)

        message(f"{'':56s}{fmt_time(before)} / {fmt_time(after)}              {pa:3.0f}")
        message(f"{'':56s}{fmt_time(exp_start)} / {fmt_time(exp_end)}    {moon_dist:3.0f} / {moon_alt:3.0f}")
        message(f"{'':56s}{fmt_time(exp_mid_time)}")
        message(f"{'':56s}{edata.exposure}")
        message(f"{'':56s}RA {ra:.4f}, DEC {dec:.4f}, Alt {alt:.0f}, Az {az:.0f}")

        # Re-compute coordinates for mid exposure time using find_orb
        if Options.find_orb:
            row = find_orb(edata, local, exp_mid_time)
            ic(row)
            ra, dec = row["RA"].to(u.hourangle), row["DEC"]
            alt, az = row["Alt"], row["Az"]
            moon_dist = row["Moon_dist"]
            moon_alt = row["Moon_alt"]
            message(f"{'':34s}find_orb mid exposure RA {ra:.4f}, DEC {dec:.4f}, Alt {alt:.0f}, Az {az:.0f}")

        edata.ra, edata.dec = ra, dec
        edata.alt, edata.az = alt, az
        edata.moon_dist, edata.moon_alt = moon_dist, moon_alt


    # end for
    message("----------------------------------------------------------------------------------------------------------------------")
    message(f"{len(objects)} object(s) planned: {", ".join(objects)}")
    message(f"{len(skipped)} object(s) skipped: {", ".join(skipped)}")



def main():
    arg = argparse.ArgumentParser(
        prog        = NAME,
        description = DESCRIPTION,
        epilog      = "Version " + VERSION + " / " + AUTHOR)
    arg.add_argument("-v", "--verbose", action="store_true", help="verbose messages")
    arg.add_argument("--verbose-ephem", action="store_true", help="verbose ephemerides")
    arg.add_argument("-d", "--debug", action="store_true", help="more debug messages")
    arg.add_argument("-l", "--location", help=f"coordinates, named location or MPC station code, default {DEFAULT_LOCATION}")
    arg.add_argument("-f", "--file", help="read list of objects from file")
    arg.add_argument("-s", "--start", help="start time (UTC) (default nautical dusk)")
    arg.add_argument("-e", "--end", help="end time (UTC) (default nautical dawn)")
    arg.add_argument("-o", "--output", help="write CSV observation plan to OUTPUT file")
    arg.add_argument("-C", "--csv", action="store_true", help="output CSV observation plan/exposure list")
    arg.add_argument("-P", "--plot", action="store_true", help="create altitude and sky plot with objects")

    arg.add_argument("--clear", action="store_true", help="clear MPC cache")

    arg.add_argument("-M", "--mag-limit", type=float, help="override *mag_limits from config (default see below)")
    arg.add_argument("--neocp-mag-limit", type=float, help=f"override neocp_mag_limit from config (default {config.neocp_mag_limit})")
    arg.add_argument("--sbwobs-mag-limit", type=float, help=f"override sbwobs_mag_limit from config (default {config.sbwobs_mag_limit})")

    arg.add_argument("-m", "--min-alt", type=float, help=f"override min_alt from config (default {config.min_alt})")
    arg.add_argument("--neocp", action="store_true", help="plan observable NEOCP objects")
    arg.add_argument("--sbwobs", action="store_true", help="plan observable objects from JPL WOBS service")
    arg.add_argument("--asteroids", action="store_true", help=f"sbwobs: get asteroids default={config.sb_kind}")
    arg.add_argument("--neo", action="store_true", help=f"sbwobs: get NEOs default={config.sb_group}")
    arg.add_argument("--pha", action="store_true", help=f"sbwobs: get PHAs")
    arg.add_argument("--comets", action="store_true", help=f"sbwobs: get comets (overrides asteroids options)")
 
    arg.add_argument("-p", "--prefix", help=f"prefix for planner data, default {neoop.neo.files.prefix}")
    arg.add_argument("--force", help=f"skip checks for FORCE objects, include in observation plan")
    arg.add_argument("--skip", help=f"don't observe SKIP objects, remove from observation plan")
    arg.add_argument("--find-orb", action="store_true", help=f"compute ephemeris for mid exposure using find_orb")

    arg.add_argument("object", nargs="*", help="object name")

    args = arg.parse_args()

    if args.debug:
        ic.enable()
        ic(sys.version_info, sys.path, args)
    if args.verbose:
        verbose.set_prog(NAME)
        verbose.enable()

    Options.find_orb = args.find_orb

    # prevent Astropy from downloading IERS data
    astropy.utils.iers.conf.auto_download = False
    astropy.utils.iers.conf.auto_max_age = None
    # astropy.utils.data.conf.allow_internet = False

    # override defaults from config
    if args.mag_limit:
        config.neocp_mag_limit = args.mag_limit
        config.sbwobs_mag_limit = args.mag_limit
    if args.neocp_mag_limit:
        config.neocp_mag_limit = args.neocp_mag_limit
    if args.sbwobs_mag_limit:
        config.sbwobs_mag_limit = args.sbwobs_mag_limit
    if not args.min_alt is None:
        config.min_alt = args.min_alt
    if args.asteroids:
        config.sb_kind = "a"
    if args.neo:
        config.sb_group = "neo"
    if args.pha:
        config.sb_group = "pha"
    if args.comets:
        args.sbwobs = True
        config.sb_kind = "c"
        config.sb_group = None

    # Observer location and local circumstances
    local = LocalCircumstances.from_location(args.location if args.location else DEFAULT_LOCATION)

    # Update DEC limits in config
    min_dec, max_dec = local.get_dec_limits(config.min_alt*u.deg)
    config.min_dec = int(min_dec.degree)
    config.max_dec = int(max_dec.degree)

    # Prefix for cached NEOCP data
    if args.prefix:
        neoop.neo.files.set_prefix(args.prefix)

    # Forced objects
    forced_objs = list()
    if args.force:
        forced_objs = args.force.split(",")
    skipped_objs = list()
    if args.skip:
        skipped_objs = args.skip.split(",")

    edata_list = EphemDataList()

    # Objects from NEOCP
    if args.neocp:
        edata_list.extend( EphemDataList.from_neocp(local) )

    # Objects from SBWOBS
    if args.sbwobs:
        customize_list = config.customize_list
        get_lastobs    = config.get_lastobs
        ic(customize_list, get_lastobs)
        edata_list.extend( EphemDataList.from_sbwobs(local, customize_list, get_lastobs=get_lastobs) )

    # Objects from file / command line
    type = "-"
    objects = list()
    if args.file:
        with open(args.file, "r") as file:
            for line in file:
                objects.append(line.strip())
    if args.object:
        objects.extend(args.object)
    if objects:
        edata_list.extend_objects(objects)

    ic(edata_list, objects)
    if not edata_list:
        error("no objects from query, file or command line")
    
    # Clear astroquery cache
    if args.clear:
        MPC.clear_cache()    

    # Override start/end time
    if args.start:
        local.naut_dusk = Time(args.start)
    if args.end:
        local.naut_dawn = Time(args.end)
    verbose.print_lines(local)

    # Get ephemerides from MPC (JPL doesn't provide moon phase/distance)
    edata_list.add_ephem_mpc(local)

    # Get exposure data from mag and motion
    edata_list.add_exposure()
    ic(edata_list)

    # Rebuild list: process only objects with ephemeris, exposure data and not skipped
    edata: EphemData
    verbose("skipped objects:", ", ".join(skipped_objs))
    edata_list = EphemDataList([ edata for edata in edata_list 
                                 if edata.ephem and edata.exposure and not edata.obj in skipped_objs ])

    # Process objects
    edata_list.add_ephem_times()
    verbose(f"original object sequence: {edata_list.objects_str()}")
    # for edata in edata_list:
    #     verbose.print_lines(edata.ephem["Targetname", "Obstime", "RA", "DEC", "Mag", 
    #                                    "Motion", "PA", "Az", "Alt", "Moon_dist", "Moon_alt"])
    #     verbose(edata.exposure)
    #     verbose(edata.times)
    # verbose.print_lines(edata_list)

    edata_list.sort_by_time()
    verbose(f"sorted object sequence: {edata_list.objects_str()}")

    verbose("forced objects:", ", ".join(forced_objs))
    # Set force flag for all in forced_objs
    edata: EphemData
    for edata in edata_list:
        if edata.obj in forced_objs:
            edata.force = True

    verbose("")
    log_file = neoop.neo.files.path("obs-planner-1.log")
    with verbose.logfile(log_file):
        # NEOCP planner
        verbose(f"obs-planner-1 {fmt_time(neoop.neo.files.now)} {neoop.neo.files.now.scale.upper()}")

        # Output ephemeris
        if args.verbose_ephem:
            edata_list.verbose_ephem()

        # Run obs planner
        obs_planner_1(edata_list, local)
        if args.csv:
            edata_list.csv_output(args.output or neoop.neo.files.path("neo-obs-plan.csv"))
            edata_list.csv_output_exposure(neoop.neo.files.path("neo-exposure.csv"))

        # Plot objects and Moon
        if args.plot:
            plot_file = neoop.neo.files.path("neo-obs-plot.png")
            verbose(f"altitude and sky plot for objects: {plot_file}")
            edata_list.plot(plot_file, local)



if __name__ == "__main__":
    main()
