"""Synthetic low-range ratios and donated tablet lots."""
from random import Random


def _pairs(prefix, probe, slope, intercept, seed):
    """Thirty paired readings from one meter, comparable to a real bench curve."""
    noise = Random(seed)
    return [
        (f"{prefix}{i:02}", probe, .012 + i * .008,
         round(intercept + slope * (.012 + i * .008) + noise.gauss(0, .0025), 6))
        for i in range(30)
    ]


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO donor_lots VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING", [
            ("LOT-SCHOOL", "DO-N21", "REC-783", "classroom_and_audio"),
            ("LOT-READING", "DO-N22", "REC-794", "audio_only"),
        ])
        cursor.executemany("INSERT INTO tablets(code,lot,serial,category) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING", [
            ("TAB-A01", "LOT-SCHOOL", "SN-XA01", "large"), ("TAB-A02", "LOT-SCHOOL", "SN-XA02", "small"),
            ("TAB-B01", "LOT-READING", "SN-XB01", "small"),
        ])
        cursor.execute("INSERT INTO probes VALUES('METER-04','Reflectance desk 4',1.2) ON CONFLICT DO NOTHING")
        cursor.execute("INSERT INTO probes VALUES('METER-07','Reflectance desk 7',1.15) ON CONFLICT DO NOTHING")
        cursor.executemany(
            "INSERT INTO calibration_pairs VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            _pairs("PAIR-", "METER-04", .93, .008, 4401)
            + _pairs("PAIR-R", "METER-07", .935, .009, 4407),
        )

