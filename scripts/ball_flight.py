"""Ball flight in SI. See docs/ball_flight.md for the Nathan workbook and assumptions."""
import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path

FT = 0.3048
MPH = 0.44704
COORS_M = 5190 * FT
RADIUS = 9.125 * 0.0254 / math.tau
MASS = 5.125 * 0.028349523125
FPS = 60


@dataclass(frozen=True)
class Air:
    elevation_m: float = 0
    temp_c: float = 21
    humidity_pct: float = 50
    sea_pressure_hpa: float = 1013.25
    wind_x: float = 0  # m/s towards right field
    wind_y: float = 0  # m/s towards center field

    def density(self):
        """Nathan June 2026 BattedBallTrajectory-1 D2, D5, D20. Pressure at sea level."""
        if not all(map(math.isfinite, asdict(self).values())):
            raise ValueError("non-finite weather")
        t = self.temp_c
        if not (0 <= self.humidity_pct <= 100 and -80 <= t <= 60):
            raise ValueError("check humidity (%) and temperature (C)")
        p = self.sea_pressure_hpa * 760 / 1013.25 * math.exp(-0.0001217 * self.elevation_m)
        vapor = self.humidity_pct / 100 * 4.5841 * math.exp((18.687 - t / 234.5) * t / (257.14 + t))
        if p <= vapor:
            raise ValueError("invalid pressure")
        return 1.2929 * 273 / (273 + t) * (p - 0.3783 * vapor) / 760


@dataclass(frozen=True)
class Hit:
    kmh: float = 158
    angle_deg: float = 28
    back_rpm: float = 2200
    side_rpm: float = 0  # positive curves left
    spray_deg: float = 0  # positive towards right field
    height_m: float = 1
    forward_m: float = 0


def fly(hit=Hit(), air=Air()):
    """Return timed [seconds, right, forward, up] samples through ground contact."""
    if not all(map(math.isfinite, asdict(hit).values())) or hit.kmh <= 0 or hit.height_m <= 0:
        raise ValueError("check launch conditions")
    a, b = map(math.radians, (hit.angle_deg, hit.spray_deg))
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    v = hit.kmh / 3.6
    state = (0., hit.forward_m, hit.height_m, v * ca * sb, v * ca * cb, v * sa)
    # Orthogonal spin axes in the launch frame. No gyrospin or spin decay.
    back, side = hit.back_rpm, hit.side_rpm
    spin = math.hypot(back, side)
    wx = (back * cb - side * sa * sb) / (spin or 1)
    wy = (-back * sb - side * sa * cb) / (spin or 1)
    wz = side * ca / (spin or 1)
    surface_speed = RADIUS * spin * math.tau / 60
    k = air.density() * math.pi * RADIUS**2 / (2 * MASS)
    cd = 0.3008 + 0.0292 * spin / 1000

    def rate(s):
        vx, vy, vz = s[3:]
        u, w = vx - air.wind_x, vy - air.wind_y
        speed = math.hypot(u, w, vz)
        # Cl = 1.12*S/(0.583+2.333*S), S = surface_speed / speed.
        cl = 1.12 * surface_speed / (0.583 * speed + 2.333 * surface_speed) if spin else 0
        scale = k * speed
        return (vx, vy, vz,
                scale * (-cd * u + cl * (wy * vz - wz * w)),
                scale * (-cd * w + cl * (wz * u - wx * vz)),
                scale * (-cd * vz + cl * (wx * w - wy * u)) - 9.80665)

    dt = 1 / FPS
    points = [[0., *state[:3]]]
    for frame in range(1, 30 * FPS + 1):
        # Fourth-order Runge-Kutta on position and velocity together.
        k1 = rate(state)
        k2 = rate(tuple(x + dt * d / 2 for x, d in zip(state, k1)))
        k3 = rate(tuple(x + dt * d / 2 for x, d in zip(state, k2)))
        k4 = rate(tuple(x + dt * d for x, d in zip(state, k3)))
        nxt = tuple(x + dt * (d1 + 2*d2 + 2*d3 + d4) / 6
                    for x, d1, d2, d3, d4 in zip(state, k1, k2, k3, k4))
        if nxt[2] <= 0:
            part = state[2] / (state[2] - nxt[2])
            t = (frame - 1 + part) / FPS
            x, y = (state[i] + part * (nxt[i] - state[i]) for i in (0, 1))
            points.append([t, x, y, 0.])
            return dict(points=points, d=math.hypot(x, y), t=t, top=max(q[3] for q in points))
        points.append([frame / FPS, *nxt[:3]])
        state = nxt
    raise ValueError("no landing within 30 seconds")


def legacy(track):
    return dict(p=[[round(math.hypot(x, y), 3), round(z, 3)] for _, x, y, z in track["points"]],
                **{k: track[k] for k in ("d", "t", "top")})


def export_pair(out, hit=Hit(), air=Air()):
    """Keep both weather inputs explicit and avoid touching the existing prototype."""
    out = Path(out)
    if out.resolve() == (Path(__file__).resolve().parents[1] / "build/proto3d").resolve():
        raise ValueError("choose a separate output folder")
    out.mkdir(parents=True, exist_ok=True)
    tracks = {}
    for key, h in (("sea", 0), ("coors", COORS_M)):
        conditions = Air(**{**asdict(air), "elevation_m": h})
        tracks[key] = dict(air=asdict(conditions), rho=conditions.density(), **fly(hit, conditions))
    data = dict(columns=["t_s", "x_m", "y_m", "z_m"], fps=FPS, hit=asdict(hit), tracks=tracks)
    for name, obj in (("trajectory", data), ("path", {k: legacy(v) for k, v in tracks.items()})):
        (out / (name + ".json")).write_text(json.dumps(obj, allow_nan=False), encoding="utf-8")
    return tracks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare sea level and Coors at equal weather")
    parser.add_argument("--out", type=Path, default=Path("build/ball_flight"))
    for defaults in (Hit(), Air()):
        for name, value in asdict(defaults).items():
            if name != "elevation_m":
                parser.add_argument("--" + name.replace("_", "-"), type=float, default=value)
    args = vars(parser.parse_args())
    pair = export_pair(args.pop("out"), Hit(**{k: args.pop(k) for k in asdict(Hit())}), Air(**args))
    for key, track in pair.items():
        print(key, {k: round(track[k], 4) for k in ("rho", "d", "t", "top")})
