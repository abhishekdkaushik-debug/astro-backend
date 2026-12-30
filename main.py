import datetime
from zoneinfo import ZoneInfo
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import swisseph as swe
from timezonefinder import TimezoneFinder

app = FastAPI(title="Jyotish Precision Engine API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SIGNS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"
]

SIGN_DIRECTIONS = {
    0: "East", 4: "East", 8: "East",
    1: "South", 5: "South", 9: "South",
    2: "West", 6: "West", 10: "West",
    3: "North", 7: "North", 11: "North"
}

SIGN_ELEMENTS = {
    0: "Fire (Hilly/Dry/Urban)", 4: "Fire (Hilly/Dry/Urban)", 8: "Fire (Hilly/Dry/Urban)",
    1: "Earth (Plains/Commercial)", 5: "Earth (Plains/Commercial)", 9: "Earth (Plains/Commercial)",
    2: "Air (Elevated/Open/Windy)", 6: "Air (Elevated/Open/Windy)", 10: "Air (Elevated/Open/Windy)",
    3: "Water (Rivers/Rain/Lush)", 7: "Water (Rivers/Rain/Lush)", 11: "Water (Rivers/Rain/Lush)"
}

PLANET_DIRECTIONS = {
    "Sun": "East", "Moon": "North-West", "Mars": "South",
    "Mercury": "North", "Jupiter": "North-East", "Venus": "South-East",
    "Saturn": "West", "Rahu (True)": "South-West", "Ketu (True)": "North-East"
}

SIGN_LORDS = {
    0: "Mars", 1: "Venus", 2: "Mercury", 3: "Moon",
    4: "Sun", 5: "Mercury", 6: "Venus", 7: "Mars",
    8: "Jupiter", 9: "Saturn", 10: "Saturn", 11: "Jupiter"
}

NAKSHATRAS = [
    ("Ashwini", "Ketu"), ("Bharani", "Venus"), ("Krittika", "Sun"),
    ("Rohini", "Moon"), ("Mrigashira", "Mars"), ("Ardra", "Rahu"),
    ("Punarvasu", "Jupiter"), ("Pushya", "Saturn"), ("Ashlesha", "Mercury"),
    ("Magha", "Ketu"), ("Purva Phalguni", "Venus"), ("Uttara Phalguni", "Sun"),
    ("Hasta", "Moon"), ("Chitra", "Mars"), ("Swati", "Rahu"),
    ("Vishakha", "Jupiter"), ("Anuradha", "Saturn"), ("Jyeshtha", "Mercury"),
    ("Mula", "Ketu"), ("Purva Ashadha", "Venus"), ("Uttara Ashadha", "Sun"),
    ("Shravana", "Moon"), ("Dhanishta", "Mars"), ("Shatabhisha", "Rahu"),
    ("Purva Bhadrapada", "Jupiter"), ("Uttara Bhadrapada", "Saturn"), ("Revati", "Mercury")
]

DASHA_ORDER = [
    ("Ketu", 7), ("Venus", 20), ("Sun", 6), ("Moon", 10), ("Mars", 7),
    ("Rahu", 18), ("Jupiter", 16), ("Saturn", 19), ("Mercury", 17)
]

PLANETS = {
    "Sun": swe.SUN, "Moon": swe.MOON, "Mars": swe.MARS,
    "Mercury": swe.MERCURY, "Jupiter": swe.JUPITER,
    "Venus": swe.VENUS, "Saturn": swe.SATURN, "Rahu (True)": swe.TRUE_NODE
}

tf = TimezoneFinder()

class ForecastRequest(BaseModel):
    birth_dt: str
    lat: float
    lon: float
    target_dt: str

def to_julian_ut(dt_local: datetime.datetime, lat: float, lon: float) -> float:
    tz_name = tf.timezone_at(lat=lat, lng=lon) or "Asia/Kolkata"
    localized = dt_local.replace(tzinfo=ZoneInfo(tz_name))
    utc_dt = localized.astimezone(ZoneInfo("UTC"))
    dec_hour = utc_dt.hour + utc_dt.minute / 60.0 + utc_dt.second / 3600.0
    return swe.julday(utc_dt.year, utc_dt.month, utc_dt.day, dec_hour)

def get_d1_positions(jd_ut: float, lat: float, lon: float) -> dict:
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
    _, ascmc = swe.houses_ex(jd_ut, lat, lon, b'P', swe.FLG_SIDEREAL)

    chart = {"Ascendant": {"deg": ascmc[0], "retro": False}}
    for name, pid in PLANETS.items():
        res, _ = swe.calc_ut(jd_ut, pid, flags)
        chart[name] = {"deg": res[0], "retro": res[3] < 0}

    chart["Ketu (True)"] = {
        "deg": (chart["Rahu (True)"]["deg"] + 180.0) % 360.0,
        "retro": True
    }
    return chart

def calc_d4_sign(deg: float) -> int:
    sign_idx = int(deg // 30)
    part = int((deg % 30) // 7.5)
    return (sign_idx + (part * 3)) % 12

def calc_d10_sign(deg: float) -> int:
    sign_idx = int(deg // 30)
    part = int((deg % 30) // 3.0)
    if sign_idx % 2 == 0:
        return (sign_idx + part) % 12
    return (sign_idx + 8 + part) % 12

def build_varga_chart(d1_chart: dict, varga_func) -> dict:
    varga = {}
    asc_sign = varga_func(d1_chart["Ascendant"]["deg"])
    for body, data in d1_chart.items():
        s_idx = varga_func(data["deg"])
        house = ((s_idx - asc_sign) % 12) + 1
        varga[body] = {"sign_idx": s_idx, "sign": SIGNS[s_idx], "house": house}
    return varga

def get_dasha_periods(birth_dt: datetime.datetime, moon_deg: float, target_dt: datetime.datetime) -> dict:
    nak_span = 360.0 / 27.0
    nak_idx = int(moon_deg // nak_span)
    nak_name, start_lord = NAKSHATRAS[nak_idx]
    rem_fraction = 1.0 - ((moon_deg % nak_span) / nak_span)
    start_idx = next(i for i, (l, _) in enumerate(DASHA_ORDER) if l == start_lord)

    curr = birth_dt
    for i in range(18):
        md_lord, md_years = DASHA_ORDER[(start_idx + i) % 9]
        md_full_days = md_years * 365.2425
        md_dur = md_full_days * (rem_fraction if i == 0 else 1.0)
        md_end = curr + datetime.timedelta(days=md_dur)

        if curr <= target_dt <= md_end:
            ad_start = md_end - datetime.timedelta(days=md_full_days)
            ad_idx = next(idx for idx, (l, _) in enumerate(DASHA_ORDER) if l == md_lord)
            for j in range(9):
                ad_lord, ad_years = DASHA_ORDER[(ad_idx + j) % 9]
                ad_days = md_full_days * (ad_years / 120.0)
                ad_end = ad_start + datetime.timedelta(days=ad_days)

                if ad_start <= target_dt <= ad_end:
                    pd_start = ad_start
                    pd_idx = next(idx for idx, (l, _) in enumerate(DASHA_ORDER) if l == ad_lord)
                    for k in range(9):
                        pd_lord, pd_years = DASHA_ORDER[(pd_idx + k) % 9]
                        pd_days = ad_days * (pd_years / 120.0)
                        pd_end = pd_start + datetime.timedelta(days=pd_days)
                        if pd_start <= target_dt <= pd_end:
                            return {
                                "nakshatra": nak_name,
                                "mahadasha": {"lord": md_lord, "start": str(curr.date()), "end": str(md_end.date())},
                                "antardasha": {"lord": ad_lord, "start": str(ad_start.date()), "end": str(ad_end.date())},
                                "pratyantardasha": {"lord": pd_lord, "start": str(pd_start.date()), "end": str(pd_end.date())}
                            }
                        pd_start = pd_end
                ad_start = ad_end
        curr = md_end
    return {}

@app.post("/forecast")
def generate_forecast(req: ForecastRequest):
    try:
        birth_dt = datetime.datetime.strptime(req.birth_dt, "%Y-%m-%d %H:%M:%S")
        target_dt = datetime.datetime.strptime(req.target_dt, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise HTTPException(status_code=400, detail="Use format YYYY-MM-DD HH:MM:SS")

    b_jd = to_julian_ut(birth_dt, req.lat, req.lon)
    t_jd = to_julian_ut(target_dt, req.lat, req.lon)

    d1 = get_d1_positions(b_jd, req.lat, req.lon)
    transit = get_d1_positions(t_jd, req.lat, req.lon)
    d4 = build_varga_chart(d1, calc_d4_sign)
    d10 = build_varga_chart(d1, calc_d10_sign)
    dasha = get_dasha_periods(birth_dt, d1["Moon"]["deg"], target_dt)

    d1_asc_sign = int(d1["Ascendant"]["deg"] // 30)
    d1_moon_sign = int(d1["Moon"]["deg"] // 30)
    d1_4th_sign = (d1_asc_sign + 3) % 12
    d1_9th_sign = (d1_asc_sign + 8) % 12

    d4_asc_sign = d4["Ascendant"]["sign_idx"]
    d4_4th_lord = SIGN_LORDS[(d4_asc_sign + 3) % 12]

    jup_sign = int(transit["Jupiter"]["deg"] // 30)
    sat_sign = int(transit["Saturn"]["deg"] // 30)
    jup_house = ((jup_sign - d1_asc_sign) % 12) + 1
    sat_house = ((sat_sign - d1_asc_sign) % 12) + 1
    sat_from_moon = ((sat_sign - d1_moon_sign) % 12) + 1

    relocation_active = (jup_house in) and (sat_house in [4, 9, 12] or sat_from_moon == 4)

    natal_planets = []
    for body, data in d1.items():
        s_idx = int(data["deg"] // 30)
        house = ((s_idx - d1_asc_sign) % 12) + 1
        natal_planets.append({
            "planet": body,
            "sign": SIGNS[s_idx],
            "degree": round(data["deg"] % 30, 2),
            "house": house,
            "retro": data["retro"],
            "d4_sign": d4[body]["sign"],
            "d4_house": d4[body]["house"],
            "d10_sign": d10[body]["sign"],
            "d10_house": d10[body]["house"],
        })

    ad_lord = dasha["antardasha"]["lord"]
    pd_lord = dasha["pratyantardasha"]["lord"]

    return {
        "meta": {
            "ayanamsa": round(swe.get_ayanamsa_ut(b_jd), 4),
            "lagna": SIGNS[d1_asc_sign],
            "rashi": SIGNS[d1_moon_sign],
            "nakshatra": dasha["nakshatra"]
        },
        "dasha": dasha,
        "relocation": {
            "status": "HIGH-PROBABILITY RELOCATION WINDOW" if relocation_active else "MODERATE / SECONDARY WINDOW",
            "is_high_probability": relocation_active,
            "jupiter_transit": f"{SIGNS[jup_sign]} (House {jup_house})",
            "saturn_transit": f"{SIGNS[sat_sign]} (House {sat_house} from Lagna, H{sat_from_moon} from Moon)",
            "directions": [
                {"factor": "D1 4th House (Home)", "value": SIGNS[d1_4th_sign], "direction": SIGN_DIRECTIONS[d1_4th_sign], "terrain": SIGN_ELEMENTS[d1_4th_sign]},
                {"factor": "D1 9th House (Long Travel)", "value": SIGNS[d1_9th_sign], "direction": SIGN_DIRECTIONS[d1_9th_sign], "terrain": SIGN_ELEMENTS[d1_9th_sign]},
                {"factor": "D4 Ascendant (Residence)", "value": SIGNS[d4_asc_sign], "direction": SIGN_DIRECTIONS[d4_asc_sign], "terrain": SIGN_ELEMENTS[d4_asc_sign]},
                {"factor": "D4 4th Lord (" + d4_4th_lord + ")", "value": d4[d4_4th_lord]["sign"], "direction": SIGN_DIRECTIONS[d4[d4_4th_lord]["sign_idx"]], "terrain": SIGN_ELEMENTS[d4[d4_4th_lord]["sign_idx"]]},
{"factor": "Antardasha Driver (" + ad_lord + ")", "value": ad_lord, "direction": PLANET_DIRECTIONS[ad_lord], "terrain": "Primary Period Lord"},
{"factor": "Pratyantar Trigger (" + pd_lord + ")", "value": pd_lord, "direction": PLANET_DIRECTIONS[pd_lord], "terrain": "Immediate Trigger"},
]
},
"planets": natal_planets
}