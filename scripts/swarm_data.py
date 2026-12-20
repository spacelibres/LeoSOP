"""Read the pinned Swarm laser normal points and terrestrial station solutions."""
from datetime import datetime, timezone
from html import unescape
import re

import numpy as np


def edc_block(page):
    block, = re.findall(r"<p class='code'>(.*?)</p>", page, re.S)
    lines = (' '.join(unescape(line).split()) for line in re.split('<br ?/?>', block) if line.strip())
    return ('\n'.join(lines)+'\n').encode("ascii")


def station(sinex, h2, date):
    code = h2[2]
    system = code+f"{int(h2[3]):02d}"
    sod = system+f"{int(h2[4]):02d}"
    lines = sinex.splitlines()
    matching = [r.split() for r in lines if r.startswith(' '+code+' ')
                and r.split()[-1].startswith(system) and len(r.split()[-1]) == 8]
    if not matching:
        raise ValueError("No matching laser system in SLRF2020")
    point, = {r[1] for r in matching}
    active, = [r.split()[2] for r in lines if r.startswith(' '+code+' ') and r.split()[1] == point
               and len(r.split()) == 7 and r.split()[5] == '00:000:00000']
    fields = {}
    for line in lines:
        tokens = line.split()
        if (len(tokens) == 10 and tokens[2:5] == [code, point, active]
                and tokens[1][:3] in ('STA', 'VEL') and tokens[5] == "15:001:00000"):
            name = tokens[1]
            if name in fields or tokens[6] != ('m' if name.startswith('STA') else 'm/y'):
                raise ValueError("Invalid SINEX coordinate")
            fields[name] = float(tokens[8])
    dt = (date-datetime(2015, 1, 1, tzinfo=timezone.utc)).total_seconds()/31557600.
    p = np.array([fields['STA'+k]+dt*fields['VEL'+k] for k in 'XYZ'])
    if not 6.3e6 < np.linalg.norm(p) < 6.5e6:
        raise ValueError("Invalid reference station")
    return p, any(r[-1] == sod for r in matching)


def normal_points(raw, sinex=None):
    lines = [s.lower().split() for s in raw.splitlines() if s.strip()]
    def one(key):
        row, = [r for r in lines if r[0] == key]
        return row
    h2, h3, h4 = map(one, ('h2', 'h3', 'h4'))
    date = datetime(*map(int, h4[2:5]), tzinfo=timezone.utc)
    sat = {"swarma": "39452", "swarmc": "39453"}
    if (one('h1')[1:3] != ['crd', '2'] or h2[5] not in ('3', '4') or sat.get(h3[1]) != h3[4]
            or h4[1] != '1' or h4[2:5] != h4[8:11] or date.year != 2026
            or h4[14:] != "0 0 0 0 1 0 2 0".split() or lines[-1][0] != "h9"):
        raise ValueError("Unexpected station time, satellite or range corrections")
    cfg = one("c0")
    site, sod = (None, None) if sinex is None else station(sinex, h2, date)
    met = np.array([[float(r[1]), float(r[2])] for r in lines if r[0] == "20"])
    data = []
    for r in lines:
        if r[0] == '11':
            t, tof = float(r[1]), float(r[2])
            if (not 0 <= t < 86400 or r[3] != cfg[3] or r[4] != "2" or not 0 < tof < .03
                    or (data and t <= data[-1][0])):
                raise ValueError("Missing or unordered two-way transmit epoch")
            data.append([t, tof])
    if (not data or not met.size or not np.isfinite(met).all() or np.any(np.diff(met[:, 0]) < 0)
            or not np.all((400 < met[:, 1]) & (met[:, 1] < 1100))):
        raise ValueError("Invalid pressure observations or missing ranges")
    t, tof = np.array(data).T
    return dict(date=date, station=h2[2], satellite=h3[4], occupation_match=sod,
                site=site, wavelength_nm=float(cfg[2]), tx=t, tof=tof,
                pressure=np.interp(t, *met.T), pointing_records=sum(r[0] == '30' for r in lines))
