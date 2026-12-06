"""Generate database/02_seed.sql - realistic, internally consistent sample data.

The generator replays a semester of campus events in date order, allocating
physical units with the same rules as sp_auto_allocate (locality, wear-levelling,
condition), recording returns, damage, maintenance and overdue items. The output
is deterministic (fixed random seed) and is committed to the repository, so
running this script is optional:  python database/generate_seed.py
"""
from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

random.seed(20261206)
TODAY = dt.date(2026, 12, 6)
FOREVER = dt.date(2099, 12, 31)
OUT = Path(__file__).with_name("02_seed.sql")

# --------------------------------------------------------------------------
# Master data
# --------------------------------------------------------------------------
DEPARTMENTS = [
    ("CSE", "Computer Science & Engineering", "Block A"),
    ("ECE", "Electronics & Communication Engineering", "Block B"),
    ("ME", "Mechanical Engineering", "Block C"),
    ("CE", "Civil Engineering", "Block C"),
    ("MBA", "School of Management", "Management Block"),
    ("DES", "School of Design", "Design Studio Block"),
    ("SAC", "Student Activities Council", "Student Centre"),
    ("CULT", "Cultural Committee", "Student Centre"),
]

MEMBERS = [  # dept, name, role, phone
    ("CSE", "Dr. Meera Iyer", "COORDINATOR", "9845011201"),
    ("CSE", "Arjun Nair", "ORGANIZER", "9845011202"),
    ("CSE", "Sneha Kulkarni", "ORGANIZER", "9845011203"),
    ("ECE", "Dr. Rajesh Menon", "COORDINATOR", "9845011204"),
    ("ECE", "Kavya Reddy", "ORGANIZER", "9845011205"),
    ("ME", "Prof. Suresh Patil", "COORDINATOR", "9845011206"),
    ("ME", "Rohan Deshmukh", "ORGANIZER", "9845011207"),
    ("CE", "Dr. Anita Joshi", "COORDINATOR", "9845011208"),
    ("CE", "Vikram Singh", "ORGANIZER", "9845011209"),
    ("MBA", "Prof. Nandini Rao", "COORDINATOR", "9845011210"),
    ("MBA", "Aditya Malhotra", "ORGANIZER", "9845011211"),
    ("MBA", "Ishita Bansal", "ORGANIZER", "9845011212"),
    ("DES", "Prof. Farah Khan", "COORDINATOR", "9845011213"),
    ("DES", "Tanvi Shah", "ORGANIZER", "9845011214"),
    ("SAC", "Dr. Prakash Hegde", "ADMIN", "9845011215"),
    ("SAC", "Ramesh Gowda", "STOREKEEPER", "9845011216"),
    ("SAC", "Lakshmi Narayan", "STOREKEEPER", "9845011217"),
    ("SAC", "Neha Sharma", "ORGANIZER", "9845011218"),
    ("CULT", "Dr. Kiran Bhat", "COORDINATOR", "9845011219"),
    ("CULT", "Ananya Das", "ORGANIZER", "9845011220"),
    ("CULT", "Siddharth Rao", "ORGANIZER", None),
]

VENUES = [  # name, building, capacity, outdoor
    ("Main Auditorium", "Admin Block", 800, False),
    ("Seminar Hall A", "Block A", 150, False),
    ("Seminar Hall B", "Block B", 120, False),
    ("Open Air Theatre", "Campus Grounds", 3000, True),
    ("Central Lawn", "Campus Grounds", 2500, True),
    ("Innovation Lab", "Block A", 60, False),
    ("Indoor Sports Complex", "Sports Block", 800, False),
    ("Design Studio Gallery", "Design Studio Block", 200, False),
    ("Student Centre Atrium", "Student Centre", 300, False),
    ("Conference Room", "Admin Block", 40, False),
]

CATEGORIES = [
    ("Furniture", "Chairs and tables shared across events"),
    ("Audio & Visual", "Sound and projection equipment"),
    ("Lighting", "Stage and ambient lighting"),
    ("Decor & Display", "Reusable banners, backdrops and decor that replace single-use flex and thermocol"),
    ("Power & Cabling", "Extension boards and cable drums"),
    ("Hospitality", "Reusable serving ware that replaces disposable cups, plates and bottles"),
    ("Communication", "Radios and reusable badges"),
    ("Staging", "Stage platforms, podiums and carpets"),
]

# category, name, sku, unit_value, single_use_cost, waste_kg_per_use, units, description
RESOURCES = [
    ("Furniture", "Folding Chair", "FUR-CHR", 1150, 30, 0, 40, "Steel-frame padded folding chair"),
    ("Furniture", "Banquet Table 6ft", "FUR-TBL", 4800, 180, 0, 14, "Foldable 6 ft rectangular table"),
    ("Furniture", "Cocktail Table", "FUR-CKT", 3200, 120, 0, 8, "High standing round table"),
    ("Audio & Visual", "Wireless Microphone", "AV-MIC", 8500, 600, 0, 10, "UHF handheld wireless mic"),
    ("Audio & Visual", "PA Speaker 15in", "AV-SPK", 22000, 2500, 0, 6, "Powered 15 inch PA speaker"),
    ("Audio & Visual", "Projector 4000lm", "AV-PRJ", 46000, 3500, 0, 5, "Full-HD 4000 lumen projector"),
    ("Audio & Visual", "Projection Screen 10ft", "AV-SCR", 9500, 900, 0, 4, "Tripod projection screen"),
    ("Lighting", "LED Par Light", "LGT-PAR", 6500, 450, 0, 16, "RGBW LED par can"),
    ("Lighting", "Fairy Light String 20m", "LGT-FRY", 900, 250, 0.300, 20, "Warm-white LED string"),
    ("Decor & Display", "Roll-up Banner Stand", "DEC-RUB", 2800, 950, 2.400, 12, "Aluminium roll-up with swappable fabric print"),
    ("Decor & Display", "Modular Backdrop Frame", "DEC-BDF", 12500, 3800, 14.000, 4, "8x10 ft frame with fabric skin (replaces flex backdrop)"),
    ("Decor & Display", "Potted Plant Large", "DEC-PLT", 850, 180, 0.900, 16, "Live potted areca palm (replaces cut flowers)"),
    ("Decor & Display", "Reusable Tablecloth", "DEC-TCL", 450, 70, 0.350, 24, "Washable polyester tablecloth"),
    ("Power & Cabling", "Extension Board 6-socket", "PWR-EXT", 650, 60, 0, 16, "6-socket surge-protected board"),
    ("Power & Cabling", "Cable Drum 25m", "PWR-DRM", 2400, 200, 0, 6, "25 m heavy-duty cable drum"),
    ("Hospitality", "Steel Water Dispenser 20L", "HSP-DSP", 3600, 320, 3.200, 10, "Replaces ~150 PET bottles per event"),
    ("Hospitality", "Steel Tumbler Set (50)", "HSP-TMB", 2600, 350, 1.600, 8, "Set of 50 steel tumblers"),
    ("Hospitality", "Reusable Plate Set (50)", "HSP-PLT", 4200, 480, 2.400, 8, "Set of 50 melamine plates"),
    ("Communication", "Walkie-Talkie", "COM-WLK", 3900, 220, 0, 12, "Licence-free UHF radio"),
    ("Communication", "Badge Holder & Lanyard Pack (100)", "COM-LAN", 3200, 1900, 1.900, 6, "Pack of 100 reusable badge holders"),
    ("Staging", "Stage Riser Platform", "STG-RSR", 9200, 1300, 0, 8, "4x4 ft aluminium stage deck"),
    ("Staging", "Podium / Lectern", "STG-POD", 7800, 600, 0, 3, "Wooden lectern with mic mount"),
    ("Staging", "Red Carpet Runner 10m", "STG-CRP", 5600, 1600, 6.500, 4, "Washable 10 m runner"),
]

OWNER_WEIGHTS = {"SAC": 5, "CULT": 3, "CSE": 2, "ECE": 2, "ME": 1, "CE": 1, "MBA": 2, "DES": 1}

# title, type, dept, organizer, venue, start, end, attendance, plan
#   plan: DONE (completed), ONGOING, RESERVED (approved + reserved), APPROVED (no
#   allocation yet), PENDING, NONE (no request), CANCELLED
D = dt.date
EVENTS = [
    ("Orientation Day 2026", "SEMINAR", "CSE", "Arjun Nair", "Main Auditorium", D(2026, 7, 27), D(2026, 7, 27), 650, "DONE"),
    ("Circuit Sprint Workshop", "WORKSHOP", "ECE", "Kavya Reddy", "Innovation Lab", D(2026, 8, 6), D(2026, 8, 7), 60, "DONE"),
    ("Independence Day Cultural Evening", "CULTURAL", "CULT", "Ananya Das", "Open Air Theatre", D(2026, 8, 15), D(2026, 8, 15), 900, "DONE"),
    ("Leadership Summit 2026", "CONFERENCE", "MBA", "Aditya Malhotra", "Seminar Hall A", D(2026, 8, 21), D(2026, 8, 22), 140, "DONE"),
    ("AutoExpo Student Showcase", "FEST", "ME", "Rohan Deshmukh", "Central Lawn", D(2026, 9, 4), D(2026, 9, 5), 1200, "DONE"),
    ("Freshers' Night 2026", "CULTURAL", "SAC", "Neha Sharma", "Open Air Theatre", D(2026, 9, 12), D(2026, 9, 12), 1100, "DONE"),
    ("HackLoop 24-Hour Hackathon", "WORKSHOP", "CSE", "Sneha Kulkarni", "Indoor Sports Complex", D(2026, 9, 26), D(2026, 9, 27), 220, "DONE"),
    ("Green Building Seminar", "SEMINAR", "CE", "Vikram Singh", "Seminar Hall B", D(2026, 10, 3), D(2026, 10, 3), 110, "DONE"),
    ("Inter-Department Sports Meet", "SPORTS", "SAC", "Neha Sharma", "Indoor Sports Complex", D(2026, 10, 10), D(2026, 10, 12), 500, "DONE"),
    ("Navratri Garba Night", "CULTURAL", "CULT", "Siddharth Rao", "Central Lawn", D(2026, 10, 17), D(2026, 10, 17), 1500, "DONE"),
    ("Industry Connect Conclave", "CONFERENCE", "MBA", "Ishita Bansal", "Main Auditorium", D(2026, 10, 30), D(2026, 10, 31), 400, "DONE"),
    ("IoT Bootcamp", "WORKSHOP", "ECE", "Kavya Reddy", "Innovation Lab", D(2026, 11, 7), D(2026, 11, 8), 55, "DONE"),
    ("Bridge Design Challenge", "FEST", "CE", "Vikram Singh", "Central Lawn", D(2026, 11, 14), D(2026, 11, 14), 300, "CANCELLED"),
    ("AI Research Symposium", "CONFERENCE", "CSE", "Arjun Nair", "Seminar Hall A", D(2026, 11, 20), D(2026, 11, 21), 150, "DONE"),
    ("Blood Donation Drive", "MEETUP", "SAC", "Vikram Singh", "Student Centre Atrium", D(2026, 11, 25), D(2026, 11, 25), 250, "DONE"),
    ("Design Thinking Expo", "FEST", "DES", "Tanvi Shah", "Design Studio Gallery", D(2026, 12, 4), D(2026, 12, 7), 400, "ONGOING"),
    ("Tech Talk Series #3: Cloud Native", "SEMINAR", "ECE", "Kavya Reddy", "Seminar Hall B", D(2026, 12, 10), D(2026, 12, 10), 100, "RESERVED"),
    ("Alumni Meet 2026", "MEETUP", "CSE", "Sneha Kulkarni", "Central Lawn", D(2026, 12, 12), D(2026, 12, 12), 250, "RESERVED"),
    ("Utsav 2026 - Annual Cultural Fest", "FEST", "CULT", "Ananya Das", "Open Air Theatre", D(2026, 12, 18), D(2026, 12, 20), 2500, "PENDING"),
    ("Robo Wars 2027", "FEST", "ME", "Rohan Deshmukh", "Indoor Sports Complex", D(2027, 1, 9), D(2027, 1, 10), 600, "APPROVED"),
    ("Startup Pitch Day", "MEETUP", "MBA", "Aditya Malhotra", "Seminar Hall A", D(2027, 1, 16), D(2027, 1, 16), 120, "PENDING"),
    ("Republic Day Celebration", "CULTURAL", "SAC", "Siddharth Rao", "Central Lawn", D(2027, 1, 26), D(2027, 1, 26), 1500, "NONE"),
]

DESCRIPTIONS = {
    "FEST": "Large open event with stalls, stage programme and visitors from other colleges.",
    "WORKSHOP": "Hands-on technical session with team tables and power for laptops.",
    "SEMINAR": "Talk-format session with projection and Q&A.",
    "SPORTS": "Multi-day tournament with announcements, hydration points and score desks.",
    "CULTURAL": "Evening stage programme with performances and audience seating.",
    "CONFERENCE": "Formal conference with keynote, panels and delegate registration.",
    "MEETUP": "Networking-style gathering with standing tables and refreshments.",
}

# Demand templates: sku -> (min, max)
TEMPLATES = {
    "FEST": {"FUR-CHR": (25, 40), "FUR-TBL": (8, 14), "AV-SPK": (3, 4), "AV-MIC": (4, 6), "LGT-PAR": (8, 14),
             "LGT-FRY": (10, 20), "DEC-RUB": (6, 10), "DEC-BDF": (2, 3), "DEC-PLT": (6, 10), "HSP-DSP": (5, 8),
             "HSP-TMB": (3, 5), "PWR-EXT": (8, 14), "PWR-DRM": (3, 5), "COM-WLK": (6, 10), "STG-RSR": (4, 8),
             "COM-LAN": (2, 4)},
    "CULTURAL": {"FUR-CHR": (30, 40), "AV-SPK": (3, 4), "AV-MIC": (4, 6), "LGT-PAR": (10, 16), "LGT-FRY": (12, 20),
                 "DEC-BDF": (2, 3), "STG-RSR": (6, 8), "HSP-DSP": (5, 8), "PWR-DRM": (3, 5), "COM-WLK": (6, 10),
                 "STG-CRP": (1, 2), "DEC-PLT": (6, 10)},
    "WORKSHOP": {"FUR-CHR": (20, 40), "FUR-TBL": (6, 12), "AV-PRJ": (1, 2), "AV-SCR": (1, 2), "AV-MIC": (2, 3),
                 "PWR-EXT": (8, 14), "PWR-DRM": (1, 3), "HSP-DSP": (2, 4), "HSP-TMB": (1, 2), "DEC-RUB": (2, 3),
                 "COM-LAN": (1, 1)},
    "SEMINAR": {"FUR-CHR": (25, 40), "AV-PRJ": (1, 2), "AV-SCR": (1, 2), "AV-MIC": (2, 4), "STG-POD": (1, 1),
                "AV-SPK": (2, 2), "DEC-RUB": (2, 4), "DEC-PLT": (4, 6), "HSP-DSP": (2, 3), "HSP-TMB": (1, 2)},
    "CONFERENCE": {"FUR-CHR": (30, 40), "FUR-TBL": (4, 8), "AV-PRJ": (2, 2), "AV-SCR": (2, 2), "AV-MIC": (4, 6),
                   "STG-POD": (1, 2), "AV-SPK": (2, 4), "DEC-RUB": (4, 6), "DEC-BDF": (1, 2), "DEC-PLT": (6, 8),
                   "DEC-TCL": (8, 14), "HSP-DSP": (3, 4), "HSP-TMB": (2, 3), "HSP-PLT": (2, 4), "COM-LAN": (2, 3),
                   "STG-CRP": (1, 1)},
    "SPORTS": {"FUR-CHR": (20, 30), "FUR-TBL": (4, 6), "AV-SPK": (2, 3), "AV-MIC": (2, 3), "COM-WLK": (8, 12),
               "HSP-DSP": (6, 8), "HSP-TMB": (3, 5), "DEC-RUB": (3, 5), "PWR-EXT": (4, 6), "PWR-DRM": (2, 3)},
    "MEETUP": {"FUR-CHR": (15, 30), "FUR-CKT": (5, 8), "DEC-TCL": (10, 16), "DEC-PLT": (5, 8), "AV-MIC": (2, 2),
               "AV-SPK": (2, 2), "HSP-PLT": (3, 5), "HSP-TMB": (2, 4), "HSP-DSP": (2, 4), "DEC-RUB": (2, 3),
               "LGT-FRY": (6, 10)},
}

# Utsav is hand-specified so that the demo shows a predictable shortage.
UTSAV_ITEMS = {"FUR-CHR": 40, "FUR-TBL": 12, "AV-SPK": 6, "AV-MIC": 8, "LGT-PAR": 16, "LGT-FRY": 20,
               "DEC-BDF": 3, "DEC-RUB": 8, "STG-RSR": 8, "HSP-DSP": 8, "HSP-TMB": 6, "HSP-PLT": 6,
               "PWR-EXT": 14, "PWR-DRM": 6, "COM-WLK": 12, "STG-CRP": 2}

EXPO_ITEMS = {"FUR-CHR": 15, "FUR-CKT": 6, "DEC-RUB": 6, "LGT-PAR": 6, "LGT-FRY": 10, "PWR-EXT": 8,
              "DEC-PLT": 8, "HSP-DSP": 2, "AV-MIC": 2, "AV-SPK": 2}

DAMAGE_NOTES = ["Leg hinge bent", "Cracked casing", "Fabric torn at seam", "LED module not lighting",
                "Capsule rattling, intermittent audio", "Water stain and small tear", "Locking pin missing",
                "Frayed cable near plug", "Burn mark on surface", "Wheel broken", "Dented frame"]


def sql(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, dt.datetime):
        return "'" + v.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(v, dt.date):
        return "'" + v.isoformat() + "'"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def insert(table, cols, rows, chunk=200):
    out = []
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        values = ",\n".join("  (" + ", ".join(sql(v) for v in r) + ")" for r in part)
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n{values};\n")
    return "\n".join(out)


def email_for(name):
    clean = name.replace("Dr. ", "").replace("Prof. ", "").lower().replace("'", "")
    parts = clean.split()
    return f"{parts[0]}.{parts[-1]}@reloop.edu"


def at(day, hh, mm=0):
    return dt.datetime.combine(day, dt.time(hh, mm))


def main():
    dept_id = {code: i + 1 for i, (code, _, _) in enumerate(DEPARTMENTS)}
    member_rows, member_id, coordinator = [], {}, {}
    for i, (dcode, name, role, phone) in enumerate(MEMBERS, start=1):
        member_rows.append((i, dept_id[dcode], name, email_for(name), phone, role, True))
        member_id[name] = i
        if role == "COORDINATOR":
            coordinator[dcode] = i
    admin_id = member_id["Dr. Prakash Hegde"]
    venue_id = {v[0]: i + 1 for i, v in enumerate(VENUES)}
    cat_id = {c[0]: i + 1 for i, c in enumerate(CATEGORIES)}

    res_rows, res_by_sku = [], {}
    for i, (cat, name, sku, val, single, waste, n, desc) in enumerate(RESOURCES, start=1):
        res_rows.append((i, cat_id[cat], name, sku, val, single, waste, desc))
        res_by_sku[sku] = {"id": i, "value": val, "count": n, "name": name}

    # ---- physical units -------------------------------------------------
    owners = [c for c, w in OWNER_WEIGHTS.items() for _ in range(w)]
    units, unit_rows = [], []
    uid = 0
    for sku, r in res_by_sku.items():
        for n in range(1, r["count"] + 1):
            uid += 1
            owner = random.choice(owners)
            acquired = D(2023, 1, 1) + dt.timedelta(days=random.randint(0, 1250))
            cond = "NEW" if acquired >= D(2026, 3, 1) else random.choice(["GOOD"] * 6 + ["FAIR"])
            loc = "Central Store" if owner in ("SAC", "CULT") else f"{owner} Store Room"
            # storage location is a fact about the unit, not its owner: some
            # department-owned units live in the Central Store and vice versa
            if uid % 5 == 0 and owner not in ("SAC", "CULT"):
                loc = "Central Store"
            elif uid % 9 == 0 and owner in ("SAC", "CULT"):
                loc = "Student Centre Annex"
            units.append({"id": uid, "resource": r["id"], "sku": sku, "owner": owner, "cond": cond,
                          "blocks": [], "uses": 0,
                          "tag": f"{sku}-{n:03d}", "acq": acquired, "loc": loc})
    unit_by_id = {u["id"]: u for u in units}

    def usable(u, start, end):
        if u["cond"] == "RETIRED":
            return False
        lo, hi = start - dt.timedelta(days=1), end + dt.timedelta(days=1)
        return all(not (b0 <= hi and b1 >= lo) for b0, b1 in u["blocks"])

    # ---- events, requests, allocations ---------------------------------
    event_rows, req_rows, item_rows, alloc_rows, maint_rows, logs = [], [], [], [], [], []
    damage_rows = []
    req_id = alloc_id = maint_id = 0

    def log(ts, etype, eid, action, details):
        if ts <= at(TODAY, 9, 30):
            logs.append((ts, etype, eid, action, details))

    # manual maintenance tickets that pre-date the events processing
    def add_maint(unit, alloc, issue, reported, status, cost, resolved):
        nonlocal maint_id
        maint_id += 1
        maint_rows.append((maint_id, unit["id"], issue, reported, status, cost, resolved))
        if alloc is not None:
            damage_rows.append((alloc, maint_id))
        log(at(reported, 12, 15), "unit", unit["id"], "MAINTENANCE_OPENED", f"{unit['tag']}: {issue}")
        if resolved:
            log(at(resolved, 16, 40), "unit", unit["id"], f"MAINTENANCE_{status}",
                f"{unit['tag']} ticket #{maint_id} -> {status} (cost Rs {cost:.2f})")
        return maint_id

    prj = [u for u in units if u["sku"] == "AV-PRJ"][1]
    add_maint(prj, None, "Lamp hours exceeded - routine lamp replacement", D(2026, 8, 25), "RESOLVED", 4200.0, D(2026, 8, 29))
    prj["blocks"].append((D(2026, 8, 25), D(2026, 8, 29)))
    spk = [u for u in units if u["sku"] == "AV-SPK"][4]
    add_maint(spk, None, "Crackling at high volume - woofer inspection", D(2026, 11, 28), "IN_PROGRESS", 0.0, None)
    spk["blocks"].append((D(2026, 11, 28), FOREVER))

    for eid, (title, etype, dcode, org, venue, start, end, att, plan) in enumerate(EVENTS, start=1):
        if plan == "CANCELLED":
            status = "CANCELLED"
        elif end < TODAY:
            status = "COMPLETED"
        elif start <= TODAY <= end:
            status = "ONGOING"
        else:
            status = "PLANNED"
        event_rows.append((eid, title, etype, dept_id[dcode], member_id[org], venue_id[venue], start, end, att,
                           status, DESCRIPTIONS[etype], at(start - dt.timedelta(days=random.randint(30, 50)), 11)))
        if plan == "NONE":
            continue

        # ---- request header
        req_id += 1
        rid = req_id
        request_date = start - dt.timedelta(days=random.randint(12, 22))
        if request_date > TODAY:
            request_date = TODAY - dt.timedelta(days=random.randint(1, 4))
        reviewer = coordinator.get(dcode, admin_id)
        reviewed_on = min(request_date + dt.timedelta(days=random.randint(1, 3)), TODAY)
        req_status = {"DONE": "FULFILLED", "ONGOING": "APPROVED", "RESERVED": "APPROVED", "APPROVED": "APPROVED",
                      "PENDING": "PENDING", "CANCELLED": "CANCELLED"}[plan]
        note = {"FULFILLED": "Approved - collect from Central Store a day before.",
                "APPROVED": "Approved. Please return everything within 24 hours of the event.",
                "CANCELLED": "Event called off by the department.",
                "PENDING": None}[req_status]
        is_reviewed = req_status != "PENDING"
        priority = "HIGH" if etype == "FEST" else random.choice(["NORMAL", "NORMAL", "LOW", "HIGH"])
        req_rows.append([rid, eid, member_id[org], request_date, priority, req_status,
                         reviewer if is_reviewed else None, reviewed_on if is_reviewed else None, note])
        log(at(request_date, 10, random.randint(0, 59)), "request", rid, "REQUEST_PENDING",
            f"Request #{rid} submitted for {title}")
        if is_reviewed:
            log(at(reviewed_on, 15, random.randint(0, 59)), "request", rid, "REQUEST_APPROVED",
                f"Request #{rid} PENDING -> APPROVED")

        # ---- request lines
        if title.startswith("Utsav"):
            demand = dict(UTSAV_ITEMS)
        elif title.startswith("Design Thinking"):
            demand = dict(EXPO_ITEMS)
        else:
            tmpl = TEMPLATES[etype]
            keys = list(tmpl)
            chosen = keys[:3] + random.sample(keys[3:], k=min(len(keys) - 3, random.randint(3, 6)))
            demand = {}
            for sku in chosen:
                lo, hi = tmpl[sku]
                demand[sku] = min(random.randint(lo, hi), res_by_sku[sku]["count"])
        for sku, qty in demand.items():
            item_rows.append((rid, res_by_sku[sku]["id"], qty, None))

        if plan in ("PENDING", "APPROVED"):
            continue

        # ---- allocate units (same ranking as sp_auto_allocate)
        allocated_on = at(reviewed_on, 16, random.randint(0, 59))
        checkout_ts = at(start - dt.timedelta(days=1), 16, 30)
        return_ts = at(end + dt.timedelta(days=1), 11, random.randint(0, 50))
        outdoor = VENUES[venue_id[venue] - 1][3]
        damage_p = 0.045 if outdoor else (0.012 if etype in ("WORKSHOP", "SEMINAR") else 0.025)
        total = damaged = 0
        overdue_left = 2 if title == "Inter-Department Sports Meet" else 0
        for sku, qty in demand.items():
            pool = [u for u in units if u["sku"] == sku and usable(u, start, end)]
            order = {"NEW": 0, "GOOD": 1, "FAIR": 2}
            pool.sort(key=lambda u: (u["owner"] != dcode, u["uses"], order.get(u["cond"], 9), u["id"]))
            for u in pool[:qty]:
                alloc_id += 1
                total += 1
                if plan == "CANCELLED":
                    alloc_rows.append((alloc_id, rid, u["id"], "CANCELLED", allocated_on,
                                       None, None, None, None))
                    continue
                if plan == "RESERVED":
                    alloc_rows.append((alloc_id, rid, u["id"], "RESERVED", allocated_on,
                                       None, None, None, None))
                    u["blocks"].append((start - dt.timedelta(days=1), end + dt.timedelta(days=1)))
                    continue
                if plan == "ONGOING" or (sku == "COM-WLK" and overdue_left > 0):
                    if plan != "ONGOING":
                        overdue_left -= 1
                    alloc_rows.append((alloc_id, rid, u["id"], "CHECKED_OUT", allocated_on,
                                       checkout_ts, None, None, None))
                    # overdue radios are blocked indefinitely; ongoing-event units until the day after it ends
                    u["blocks"].append((start - dt.timedelta(days=1),
                                        end + dt.timedelta(days=1) if plan == "ONGOING" else FOREVER))
                    continue
                # completed: returned with an inspected condition
                u["uses"] += 1
                r = random.random()
                notes = None
                if r < damage_p:
                    new_cond = "DAMAGED"
                    notes = random.choice(DAMAGE_NOTES)
                elif u["cond"] == "NEW":
                    new_cond = "GOOD" if random.random() < 0.6 else "NEW"
                elif u["cond"] == "GOOD":
                    new_cond = "FAIR" if random.random() < 0.06 else "GOOD"
                else:
                    new_cond = u["cond"]
                alloc_rows.append((alloc_id, rid, u["id"], "RETURNED", allocated_on,
                                   checkout_ts, return_ts, new_cond, notes))
                u["blocks"].append((start - dt.timedelta(days=1), end + dt.timedelta(days=1)))
                if new_cond == "DAMAGED":
                    damaged += 1
                    rep = return_ts.date()
                    fix_days = random.randint(4, 18)
                    value = res_by_sku[sku]["value"]
                    if rep + dt.timedelta(days=fix_days) < TODAY:
                        if random.random() < 0.12:
                            add_maint(u, alloc_id, f"Returned damaged: {notes}", rep, "WRITTEN_OFF", 0.0,
                                      rep + dt.timedelta(days=fix_days))
                            u["cond"] = "RETIRED"
                        else:
                            cost = float(round(value * random.uniform(0.05, 0.22), -1))
                            add_maint(u, alloc_id, f"Returned damaged: {notes}", rep, "RESOLVED", cost,
                                      rep + dt.timedelta(days=fix_days))
                            u["cond"] = "GOOD"
                            u["blocks"].append((rep, rep + dt.timedelta(days=fix_days)))
                    else:
                        add_maint(u, alloc_id, f"Returned damaged: {notes}", rep,
                                  random.choice(["OPEN", "IN_PROGRESS"]), 0.0, None)
                        u["cond"] = "DAMAGED"
                        u["blocks"].append((rep, FOREVER))
                else:
                    u["cond"] = new_cond

        if title == "Inter-Department Sports Meet":
            req_rows[-1][5] = "APPROVED"   # two radios never came back -> request still open
            req_rows[-1][8] = "Approved. 2 walkie-talkies still outstanding - follow up with organiser."
        log(allocated_on, "request", rid, "AUTO_ALLOCATED",
            f"sp_auto_allocate reserved {total} unit(s) for request #{rid}")
        if plan == "CANCELLED":
            log(at(start - dt.timedelta(days=4), 9, 10), "event", eid, "EVENT_CANCELLED",
                f"{title}: PLANNED -> CANCELLED")
            log(at(start - dt.timedelta(days=4), 9, 10), "request", rid, "REQUEST_CANCELLED",
                f"Request #{rid} APPROVED -> CANCELLED ({total} reservations released)")
        if plan in ("DONE", "ONGOING"):
            log(checkout_ts, "request", rid, "CHECKED_OUT", f"{total} unit(s) issued for {title}")
        if plan == "DONE":
            log(return_ts, "request", rid, "RETURNED",
                f"{title}: units returned and inspected, {damaged} damaged")

    # a second, over-ambitious request for the Leadership Summit that was rejected
    req_id += 1
    req_rows.append([req_id, 4, member_id["Aditya Malhotra"], D(2026, 8, 10), "LOW", "REJECTED",
                     coordinator["MBA"], D(2026, 8, 11),
                     "Rejected - projectors and screens already covered by request #4; book the Main Auditorium AV instead."])
    item_rows.append((req_id, res_by_sku["AV-PRJ"]["id"], 3, "Breakout rooms"))
    item_rows.append((req_id, res_by_sku["AV-SCR"]["id"], 3, "Breakout rooms"))
    log(at(D(2026, 8, 11), 11, 5), "request", req_id, "REQUEST_REJECTED", f"Request #{req_id} PENDING -> REJECTED")

    # final unit condition rows
    for u in units:
        unit_rows.append((u["id"], u["resource"], dept_id[u["owner"]], u["tag"], u["cond"], u["acq"], u["loc"], None))
    retired = [u for u in units if u["cond"] == "RETIRED"]

    logs.sort(key=lambda x: x[0])
    log_rows = [(i + 1, l[1], l[2], l[3], l[4], l[0]) for i, l in enumerate(logs)]

    parts = [
        "-- =====================================================================\n"
        "--  ReLoop - File 02: Sample data (GENERATED by database/generate_seed.py)\n"
        f"--  Reference date: {TODAY.isoformat()}. Loaded BEFORE triggers are created.\n"
        "-- =====================================================================\n",
        insert("departments", ["dept_id", "dept_code", "dept_name", "building"],
               [(i + 1, *d) for i, d in enumerate(DEPARTMENTS)]),
        insert("members", ["member_id", "dept_id", "full_name", "email", "phone", "role", "is_active"], member_rows),
        insert("venues", ["venue_id", "venue_name", "building", "capacity", "is_outdoor"],
               [(i + 1, *v) for i, v in enumerate(VENUES)]),
        insert("events", ["event_id", "title", "event_type", "dept_id", "organizer_id", "venue_id", "start_date",
                          "end_date", "expected_attendance", "status", "description", "created_at"], event_rows),
        insert("categories", ["category_id", "category_name", "description"],
               [(i + 1, *c) for i, c in enumerate(CATEGORIES)]),
        insert("resources", ["resource_id", "category_id", "resource_name", "sku", "unit_value", "single_use_cost",
                             "waste_per_use_kg", "description"], res_rows),
        insert("resource_units", ["unit_id", "resource_id", "owner_dept_id", "asset_tag", "condition_state",
                                  "acquired_on", "storage_location", "notes"], unit_rows),
        insert("requests", ["request_id", "event_id", "requested_by", "request_date", "priority", "status",
                            "reviewed_by", "reviewed_on", "review_note"], [tuple(r) for r in req_rows]),
        insert("request_items", ["request_id", "resource_id", "qty_requested", "purpose"], item_rows),
        insert("allocations", ["allocation_id", "request_id", "unit_id", "status", "allocated_on",
                               "checked_out_on", "returned_on", "return_condition", "return_notes"], alloc_rows),
        insert("maintenance", ["maintenance_id", "unit_id", "issue", "reported_on", "status",
                               "repair_cost", "resolved_on"], maint_rows),
        insert("damage_reports", ["allocation_id", "maintenance_id"], damage_rows),
        insert("activity_log", ["log_id", "entity_type", "entity_id", "action", "details", "logged_at"], log_rows),
    ]
    OUT.write_text("\n".join(parts), encoding="utf-8")
    statuses = {}
    for a in alloc_rows:
        statuses[a[3]] = statuses.get(a[3], 0) + 1
    print(f"wrote {OUT.name}: {len(event_rows)} events, {len(units)} units, {len(req_rows)} requests, "
          f"{len(item_rows)} lines, {len(alloc_rows)} allocations {statuses}, {len(maint_rows)} maintenance "
          f"({sum(1 for m in maint_rows if m[4] in ('OPEN', 'IN_PROGRESS'))} open), {len(retired)} retired, {len(damage_rows)} damage reports, "
          f"{len(log_rows)} log rows")


if __name__ == "__main__":
    main()
