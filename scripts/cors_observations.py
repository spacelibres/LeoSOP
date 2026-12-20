"""Restricted readers for the pinned January 2025 GPS short-baseline experiments."""
import gzip
import re

import numpy as np

C = 299792458.
L1 = C/1575420000.
L2 = C/1227600000.
OMEGA = 7.292115e-5


def seconds(fields, year, day=1):
    if type(day) is not int or not 1 <= day <= 31 or list(map(int, fields[:3])) != [year, 1, day]:
        raise ValueError("Unexpected observation day")
    h, m, s = map(float, fields[3:6])
    t = 3600*h + 60*m + s
    if not 0 <= t < 86400 or t % 30:
        raise ValueError("Off-grid GPS epoch")
    return int(t)


def break_arc(lli):
    """RINEX 2.11 bit 2 alone marks anti-spoofing, not a cycle slip."""
    if lli not in tuple(" 01234567"):
        raise ValueError("Malformed RINEX lock indicator")
    return lli not in " 04"


def read_site(path, station, *, day=1, allow_gaps=False, rinex211=False):
    """Read only GPS C1, L1, optional L2 and lock flags. Ignore header coordinates."""
    types, data, offsets = [], {}, {}
    name = antenna = system = None
    with gzip.open(path, "rt", encoding="ascii") as f:
        for line in f:
            tag = line[60:].strip()
            if tag == "RINEX VERSION / TYPE" and rinex211 and line[:9].strip() != "2.11":
                raise ValueError("Require RINEX 2.11")
            if tag == "MARKER NAME":
                name = line[:60].strip()
            elif tag == "ANT # / TYPE":
                antenna = line[20:40].strip()
            elif tag == "# / TYPES OF OBSERV":
                types.extend(line[6:60].split())
            elif tag == "TIME OF FIRST OBS":
                system = line[48:51].strip()
            elif tag == "RCV CLOCK OFFS APPL" and int(line[:6]):
                raise ValueError("Pre-adjusted receiver epochs unsupported")
            elif tag == "END OF HEADER":
                break
        if name != station or system != "GPS" or not antenna:
            raise ValueError("Site, antenna or GPS time mismatch")
        code, phase, second = (16*types.index(k) for k in ("C1", "L1", "L2"))
        split = False
        for line in f:
            if rinex211 and line[28:29] == "4":
                split = splice(f, line, day)
                continue
            t = seconds(line[:26].split(), 25, day)
            flag, n = int(line[28]), int(line[29:32])
            if flag not in (0, 1) or t in data:
                raise ValueError("Unsupported RINEX event or duplicate epoch")
            if line[68:].strip():
                offsets[t] = float(line[68:])
            ids = line[32:68].rstrip().ljust(36)
            for _ in range((n-1)//12):
                ids += next(f)[32:68].rstrip().ljust(36)
            rows = data[t] = {}
            for i in range(n):
                sv = ids[i*3:i*3+3]
                fields = "".join(next(f).rstrip("\r\n").ljust(80) for _ in range((len(types)+4)//5))
                if not sv.startswith("G"):
                    continue
                a, b, c = (fields[j:j+14].strip() for j in (code, phase, second))
                if not a or not b:
                    continue
                if sv in rows or not 1e7 < float(a) < 4e7:
                    raise ValueError("Repeated GPS observation or implausible range")
                marks = [fields[j+14] for j in (phase, second)]
                interrupted = any(map(break_arc, marks)) if rinex211 else any(c not in " 0" for c in marks)
                lock = split or flag or interrupted
                rows[sv] = (float(a), float(b)*L1, float(c)*L2 if c else None, bool(lock))
            split = False
        if split:
            raise ValueError("Splice without following observation")
    if not data or (not allow_gaps and sorted(data) != list(range(0, 86400, 30))):
        raise ValueError("Incomplete day of station epochs")
    return antenna, data, offsets


def splice(stream, line, day):
    """Only known NOAA concatenation comments may precede a fresh ambiguity arc."""
    if line[:26].strip():
        seconds(line[:26].split(), 25, day)
    comment = next(stream, "")
    if (line[28:].strip() != "4  1" or comment[60:].strip() != "COMMENT"
            or comment[:60].strip() not in ("other post-header comments skipped",
                                            "RINEX FILE SPLICE; other post-header comments skipped")):
        raise ValueError("Unexpected mid-file RINEX metadata")
    return True


def l1_reference(path, *, day=1):
    """Read ITRF2020 GPS L1 phase center, advancing at the published ARP velocity."""
    text = path.read_text(encoding="ascii")
    if "***ITRF2020***" not in text:
        raise ValueError("Unexpected station frame")
    arp, pc = text.split("L1 Phase Center", 1)
    antenna = re.search(r"Antenna Code = ([^)]+)\)", pc).group(1).strip()
    p = pc.split("ITRF2020 POSITION (EPOCH 2020.0)")[1].split("NAD_83")[0]
    v = arp.split("ITRF2020 VELOCITY")[1].split("NAD_83")[0]
    def xyz(section, prefix):
        return np.array([float(re.search(r"\|\s+"+prefix+k+r"\s*=\s*([-0-9.]+)", section).group(1))
                         for k in "XYZ"])
    return antenna, xyz(p, "") + (5+(day-1)/365.)*xyz(v, "V")


def read_sp3(path, *, day=1):
    """Fixed 15-minute GPS orbit grid. No SP3 clock estimates are assumed."""
    grid = {}
    stamps = []
    with gzip.open(path, "rt", encoding="ascii") as f:
        system = False
        for line in f:
            if line.startswith("%c G "):
                system = "GPS" in line.split()
            if line.startswith("* "):
                stamps.append(seconds(line[1:].split(), 2025, day))
            elif line.startswith("PG"):
                xyz = np.array(line.split()[1:4], dtype=float)*1000
                if not 2e7 < np.linalg.norm(xyz) < 3e7:
                    raise ValueError("Invalid GPS state")
                grid.setdefault(line[1:4], []).append(xyz)
    if not system or stamps != list(range(0, 86400, 900)) or any(len(v) != 96 for v in grid.values()):
        raise ValueError("Incomplete orbit grid")
    return {sv: np.asarray(states) for sv, states in grid.items()}


def transmit_position(states, times):
    """Nine-node local Lagrange interpolation in GPS seconds. No extrapolation."""
    t = np.asarray(times)/900
    if not (np.isfinite(t).all() and np.all((0 <= t) & (t <= len(states)-1))):
        raise ValueError("Outside SP3 coverage")
    center = np.clip(np.rint(t).astype(int), 4, len(states)-5)
    nodes = np.arange(-4, 5)
    weights = np.ones((len(t), len(nodes)))
    for j in nodes:
        use = nodes != j
        weights[:, use] *= (t-center-j)[:, None]/(nodes[use]-j)
    return np.einsum("ij,ijk->ik", weights, states[center[:, None]+nodes])


def light_geometry(positions, site):
    """Rotate the satellite during flight and recompute ranges at the trial site."""
    dist = np.linalg.norm(positions-site, axis=1)
    for _ in range(3):
        a = OMEGA*dist/C
        c, s = np.cos(a), np.sin(a)
        x, y, z = positions.T
        diff = np.column_stack((c*x+s*y, -s*x+c*y, z))-site
        dist = np.linalg.norm(diff, axis=1)
    return dist, diff/dist[:, None]
