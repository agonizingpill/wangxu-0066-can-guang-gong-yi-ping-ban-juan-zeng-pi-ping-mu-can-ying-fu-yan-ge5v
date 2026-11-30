"""Synthetic low-range ratios and donated tablet lots."""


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
        pairs = [(f"PAIR-{i:02}", "METER-04", .015 + i * .008, .008 + .93 * (.015 + i * .008) + ((i%5)-2)*.0004)
                 for i in range(30)]
        cursor.executemany("INSERT INTO calibration_pairs VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING", pairs)
