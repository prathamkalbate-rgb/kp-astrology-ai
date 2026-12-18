# KP ASTROLOGY AI - backend (Python + Flask)
# Does 3 jobs: (1) makes the Kundli, (2) talks to the AI, (3) serves the app screen.
# The AI key is read from a secret setting on the server (never put it in the app).

import os
import datetime
from zoneinfo import ZoneInfo

import requests
import swisseph as swe
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder="static")

# ---------- Settings ----------
AI_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
AI_MODEL = os.environ.get("AI_MODEL", "claude-sonnet-5-5")

swe.set_sid_mode(swe.SIDM_KRISHNAMURTI)  # KP ayanamsa
PLANET_IDS = {
    "Sun": swe.SUN, "Moon": swe.MOON, "Mars": swe.MARS, "Mercury": swe.MERCURY,
    "Jupiter": swe.JUPITER, "Venus": swe.VENUS, "Saturn": swe.SATURN,
    "Rahu": swe.MEAN_NODE,
}

SIGNS_EN = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra",
            "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
SIGNS_HI = ["मेष", "वृषभ", "मिथुन", "कर्क", "सिंह", "कन्या", "तुला",
            "वृश्चिक", "धनु", "मकर", "कुंभ", "मीन"]
NAK_EN = ["Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
          "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
          "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
          "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana",
          "Dhanishta", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada",
          "Revati"]
NAK_HI = ["अश्विनी", "भरणी", "कृत्तिका", "रोहिणी", "मृगशिरा", "आर्द्रा",
          "पुनर्वसु", "पुष्य", "आश्लेषा", "मघा", "पूर्वा फाल्गुनी",
          "उत्तरा फाल्गुनी", "हस्त", "चित्रा", "स्वाति", "विशाखा", "अनुराधा",
          "ज्येष्ठा", "मूल", "पूर्वाषाढ़ा", "उत्तराषाढ़ा", "श्रवण",
          "धनिष्ठा", "शतभिषा", "पूर्वाभाद्रपद", "उत्तराभाद्रपद", "रेवती"]
PLANET_HI = {"Sun": "सूर्य", "Moon": "चंद्र", "Mars": "मंगल", "Mercury": "बुध",
             "Jupiter": "गुरु", "Venus": "शुक्र", "Saturn": "शनि",
             "Rahu": "राहु", "Ketu": "केतु"}

# Vimshottari Dasha: order and years (total 120)
DASHA_ORDER = ["Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury"]
DASHA_YEARS = {"Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7,
               "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17}
NAK_SIZE = 360 / 27  # 13 deg 20 min
DAYS_PER_YEAR = 365.25


# ---------- Helpers ----------
def sign_of(lon):
    return int(lon // 30)


def nakshatra_info(lon):
    """Return nakshatra number, pada, star lord and KP sub lord."""
    nak = int(lon // NAK_SIZE)
    pada = int((lon % NAK_SIZE) // (NAK_SIZE / 4)) + 1
    star_lord = DASHA_ORDER[nak % 9]
    # KP sub lord: split the nakshatra in 9 parts, in Dasha order from star lord
    pos = lon % NAK_SIZE
    start = DASHA_ORDER.index(star_lord)
    walked = 0.0
    sub_lord = star_lord
    for i in range(9):
        lord = DASHA_ORDER[(start + i) % 9]
        part = NAK_SIZE * DASHA_YEARS[lord] / 120
        if pos < walked + part:
            sub_lord = lord
            break
        walked += part
    return nak, pada, star_lord, sub_lord


def describe_point(name, lon, lagna_sign):
    nak, pada, star, sub = nakshatra_info(lon)
    sign = sign_of(lon)
    return {
        "name": name,
        "name_hi": PLANET_HI.get(name, name),
        "longitude": round(lon, 4),
        "degree": round(lon % 30, 2),
        "sign": SIGNS_EN[sign],
        "sign_hi": SIGNS_HI[sign],
        "house": (sign - lagna_sign) % 12 + 1,  # whole-sign house
        "nakshatra": NAK_EN[nak],
        "nakshatra_hi": NAK_HI[nak],
        "pada": pada,
        "star_lord": star,
        "sub_lord": sub,
    }


def add_years(date, years):
    return date + datetime.timedelta(days=years * DAYS_PER_YEAR)


def build_dasha(moon_lon, birth_utc):
    nak = int(moon_lon // NAK_SIZE)
    lord = DASHA_ORDER[nak % 9]
    elapsed_fraction = (moon_lon % NAK_SIZE) / NAK_SIZE
    first_years = DASHA_YEARS[lord]
    # dasha began before birth by the part already passed
    start = add_years(birth_utc, -first_years * elapsed_fraction)
    now = datetime.datetime.now(datetime.timezone.utc)
    result = []
    idx = DASHA_ORDER.index(lord)
    for i in range(9):
        md = DASHA_ORDER[(idx + i) % 9]
        md_years = DASHA_YEARS[md]
        end = add_years(start, md_years)
        item = {"lord": md, "lord_hi": PLANET_HI[md],
                "start": start.date().isoformat(), "end": end.date().isoformat(),
                "current": start <= now < end, "antardasha": []}
        a_start = start
        a_idx = DASHA_ORDER.index(md)
        for j in range(9):
            ad = DASHA_ORDER[(a_idx + j) % 9]
            a_end = add_years(a_start, md_years * DASHA_YEARS[ad] / 120)
            item["antardasha"].append({
                "lord": ad, "lord_hi": PLANET_HI[ad],
                "start": a_start.date().isoformat(), "end": a_end.date().isoformat(),
                "current": a_start <= now < a_end})
            a_start = a_end
        result.append(item)
        start = end
    return result


def find_place(place):
    """Turn a place name into latitude, longitude and timezone (free, no key)."""
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                     params={"name": place, "count": 1, "language": "en"}, timeout=20)
    results = r.json().get("results")
    if not results:
        return None
    p = results[0]
    return {"name": f'{p["name"]}, {p.get("admin1", "")}, {p.get("country", "")}',
            "lat": p["latitude"], "lon": p["longitude"], "tz": p["timezone"]}


def make_kundli(date_str, time_str, place):
    loc = find_place(place)
    if not loc:
        raise ValueError("Place not found. Try 'City, State'.")
    local = datetime.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    local = local.replace(tzinfo=ZoneInfo(loc["tz"]))
    utc = local.astimezone(datetime.timezone.utc)
    jd = swe.julday(utc.year, utc.month, utc.day, utc.hour + utc.minute / 60)

    flags = swe.FLG_MOSEPH | swe.FLG_SIDEREAL
    cusps, ascmc = swe.houses_ex(jd, loc["lat"], loc["lon"], b"P", swe.FLG_SIDEREAL)
    lagna_lon = ascmc[0] % 360
    lagna_sign = sign_of(lagna_lon)

    planets = []
    for name, pid in PLANET_IDS.items():
        lon = swe.calc_ut(jd, pid, flags)[0][0] % 360
        planets.append(describe_point(name, lon, lagna_sign))
        if name == "Rahu":
            planets.append(describe_point("Ketu", (lon + 180) % 360, lagna_sign))

    moon = next(p for p in planets if p["name"] == "Moon")
    return {
        "place": loc["name"], "timezone": loc["tz"],
        "lagna": describe_point("Lagna", lagna_lon, lagna_sign),
        "rashi": {"en": moon["sign"], "hi": moon["sign_hi"]},
        "nakshatra": {"en": moon["nakshatra"], "hi": moon["nakshatra_hi"], "pada": moon["pada"]},
        "planets": planets,
        "dasha": build_dasha(moon["longitude"], utc),
    }


def chart_summary(k):
    """Short text of the chart, given to the AI so it uses real data."""
    lines = [f'Lagna: {k["lagna"]["sign"]}', f'Moon sign (Rashi): {k["rashi"]["en"]}',
             f'Nakshatra: {k["nakshatra"]["en"]} pada {k["nakshatra"]["pada"]}']
    for p in k["planets"]:
        lines.append(f'{p["name"]}: {p["sign"]} {p["degree"]}deg, house {p["house"]}, '
                     f'star lord {p["star_lord"]}, sub lord {p["sub_lord"]}')
    for d in k["dasha"]:
        if d["current"]:
            lines.append(f'Current Mahadasha: {d["lord"]} ({d["start"]} to {d["end"]})')
            for a in d["antardasha"]:
                if a["current"]:
                    lines.append(f'Current Antardasha: {a["lord"]} ({a["start"]} to {a["end"]})')
    return "\n".join(lines)


# ---------- AI ----------
def ask_ai(system, messages):
    if not AI_KEY:
        return "AI key is not set on the server yet. Add ANTHROPIC_API_KEY in Render settings."
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": AI_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": AI_MODEL, "max_tokens": 900, "system": system, "messages": messages},
            timeout=90)
        data = r.json()
        if "content" not in data:
            return "AI error: " + str(data.get("error", {}).get("message", data))
        return "".join(b.get("text", "") for b in data["content"])
    except Exception as e:
        return f"AI error: {e}"


def system_prompt(kundli, lang):
    language = "Hindi (Devanagari)" if lang == "hi" else "English"
    return (
        "You are a warm, wise KP (Krishnamurti Paddhati) Vedic astrologer. "
        "Use ONLY the chart data below; never invent planet positions. "
        "Mention star lords and sub lords where useful. Be kind, balanced and practical. "
        "Do not predict death, illness or accidents, and do not give medical, legal or "
        "financial instructions. End with one short line that this is guidance for "
        "entertainment, not a guarantee. "
        f"Reply in {language}. Keep answers under 200 words.\n\nCHART:\n" + chart_summary(kundli))


REPORTS = {
    "love": "Give a love and marriage reading: 7th house, Venus, Jupiter, current dasha, and a good time window.",
    "career": "Give a career and money reading: 10th and 2nd houses, Saturn, Sun, Mercury, current dasha.",
    "daily": "Give today's horoscope ({today}) based on the Moon sign, current Antardasha and transits in general terms.",
    "yearly": "Give a horoscope for the year {year}: main themes by quarter, based on Dasha and Antardasha.",
}


# ---------- Routes ----------
@app.route("/")
def home():
    return send_from_directory("static", "index.html")


@app.route("/api/kundli", methods=["POST"])
def api_kundli():
    d = request.get_json(force=True)
    try:
        return jsonify(make_kundli(d["date"], d["time"], d["place"]))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/chat", methods=["POST"])
def api_chat():
    d = request.get_json(force=True)
    msgs = [m for m in d.get("messages", [])][-10:]  # keep last 10 only
    return jsonify({"reply": ask_ai(system_prompt(d["kundli"], d.get("lang", "en")), msgs)})


@app.route("/api/report", methods=["POST"])
def api_report():
    d = request.get_json(force=True)
    kind = d.get("type", "daily")
    today = datetime.date.today()
    prompt = REPORTS.get(kind, REPORTS["daily"]).format(today=today.isoformat(), year=today.year)
    reply = ask_ai(system_prompt(d["kundli"], d.get("lang", "en")),
                   [{"role": "user", "content": prompt}])
    return jsonify({"reply": reply})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
