"""Synthetic data for the Quality Tracker Power BI report.

Writes one CSV per import table into ./data, with the same columns the
semantic model expects. Dates end yesterday (or --end), so the report's
"last 6 days / weeks / months" visuals always have data after a refresh.

    python generate_data.py            # 120 production days ending yesterday
    python generate_data.py --days 60 --end 2026-12-15
"""
import argparse
import csv
import datetime as dt
import random
from pathlib import Path

OUT = Path(__file__).parent / "data"
GATE_EOL, GATE_FIN = 1537, 1551          # end-of-line check, final check
SHIFTS = [("MAÑANA", 6), ("TARDE", 14), ("NOCHE", 22)]   # the production day starts at 06:00

FAMILIES = [  # id, label (model + powertrain words drive the DAX classification), weight
    (101, "Alpha TH 1.2", 18), (102, "Alpha MHEV", 14), (103, "eAlpha elec", 10),
    (104, "R20 TH", 12), (105, "eR20 elec", 8), (106, "Orion MHEV", 12),
    (107, "NVX K10 elec", 45), (108, "NVX K05 elec", 8), (109, "PLAT Q1H", 8),
]
LOCS = ["CAPÓ", "PUERTA DEL. IZQ.", "PUERTA DEL. DER.", "PUERTA TRAS. IZQ.", "PUERTA TRAS. DER.",
        "PORTÓN", "PARAGOLPES DEL.", "PARAGOLPES TRAS.", "TECHO", "ALETA DEL. IZQ.", "ALETA TRAS. DER.",
        "SALPICADERO", "CONSOLA CENTRAL", "ASIENTO DEL.", "VOLANTE", "FARO DEL.", "PILOTO TRAS.",
        "LUNA DEL.", "VANO MOTOR", "RUEDA DEL. IZQ.", "MALETERO", "MAZO ELÉCTRICO"]
NATS = [("RAYADO", "ASPECTO"), ("GOLPE", "ASPECTO"), ("SUCIEDAD", "ASPECTO"), ("PINTURA", "ASPECTO"),
        ("DESAJUSTE", "ASPECTO"), ("MAL MONTADO", "FUNCIONAL"), ("FALTA PIEZA", "FUNCIONAL"),
        ("HOLGURA", "FUNCIONAL"), ("RUIDO", "FUNCIONAL"), ("NO FUNCIONA", "FUNCIONAL"),
        ("CONECTOR SUELTO", "FUNCIONAL"), ("FUGA AGUA", "ESTANQUEIDAD"), ("JUNTA MAL COLOCADA", "ESTANQUEIDAD")]
SEVERITY = [(2, "1", "Menor"), (3, "2", "Mayor"), (4, "3", "P"), (5, "4", "S")]
DETECT = [(2, "D1", "Detectable en línea"), (3, "D2", "Detectable en control"), (4, "D3", "Difícil de detectar")]
TEAMS = ["A", "B", "C"]
RESP = [(i + 1, f"PLANTA/{area}/UET-{u:02d}/P-{p:03d}") for i, (area, u, p) in enumerate(
    [(a, u, 100 + 7 * u + k) for a in ("CHAPA", "PINTURA", "MONTAJE", "LOGÍSTICA") for u in (1, 2, 3) for k in (1, 2)])]
WINDOWS = [("W4", "W411", "Cambio de mazo"), ("R7", "R702", "Nueva junta de portón"), ("V8", "V805", "Software v2.3")]
PI_STATES = ["Abierto", "ING - Pdte analisis", "ING - Analizado", "Con BP", "Broken Clean Point", "Incompleto", "Cerrado"]
COMMENTS_DET = ["Detectado en recorrido final", "Visto por operario en puesto", "Aparece con luz rasante",
                "Ruido en prueba de rodaje", "Entrada de agua en prueba de lluvia", "Testigo encendido"]
COMMENTS_ANA = ["Retocado en línea", "Pieza sustituida", "Reapriete según gama", "Limpieza y repaso",
                "Proveedor informado", "Ajuste de holguras", "Sin defecto tras análisis", ""]


def write(name, header, rows):
    OUT.mkdir(exist_ok=True)
    with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return rows


def iso(x):
    return "" if x is None else x.isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--end", type=dt.date.fromisoformat, default=dt.date.today() - dt.timedelta(days=1))
    ap.add_argument("--per-shift", type=int, default=110, help="vehicles per shift")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    days = [a.end - dt.timedelta(days=i) for i in range(a.days)][::-1]
    days = [d for d in days if d.weekday() < 5]                      # no weekend production

    # ---- dimensions --------------------------------------------------------
    write("FAMILY_GROUP", ["SIT", "ID_ATR_FAM", "LIB_GRP_FAM"], [("P1", i, l) for i, l, _ in FAMILIES])
    write("PRESERIE", ["ID_ATR_PRS", "PRS"], [(40, "WITHOUT"), (41, "ONLY")])
    write("COLOR", ["VAL", "LIB_IND"], [(c, n) for c, n in [("WHT", "Blanco"), ("BLK", "Negro"), ("GRY", "Gris"),
                                                             ("RED", "Rojo"), ("BLU", "Azul")]])
    write("CAJA_CAMBIOS", ["VAL", "LIB_IND"], [("MAN", "Manual"), ("AUT", "Automática"), ("EV1", "Reductora EV")])
    write("NIVEL_DE_ACABADO", ["VAL", "LIB_IND"], [("BAS", "Base"), ("MID", "Medio"), ("TOP", "Alto")])
    write("RHD_LHD", ["VAL", "LIB_IND"], [("LHD", "Volante a la izquierda"), ("RHD", "Volante a la derecha")])
    loc_rows = write("LOC", ["ID_LOC", "COD_LOC", "LIB_LOC_ES"], [(i + 1, f"L{i + 1:03d}", l) for i, l in enumerate(LOCS)])
    nat_rows = write("NAT", ["ID_NAT", "COD_NAT", "LIB_NAT_ES", "LIB_FAM_NAT_ES"],
                     [(i + 1, f"N{i + 1:03d}", n, f) for i, (n, f) in enumerate(NATS)])
    write("SEVERITY", ["ID_GRV_DEF", "COD_GRAV", "LIB_GRAV_ES"], SEVERITY)
    write("DETECTABILITY", ["ID_DET_DEF", "COD_DETECT", "LIB_DETECT_ES"], DETECT)
    write("RESPONSBILITY", ["SIT", "ID_RSP_NIV", "ARBO_COD", "NIVEL_1", "NIVEL_2", "NIVEL_3", "NIVEL_4", "NIVEL_5"],
          [("P1", i, c, *c.split("/"), "") for i, c in RESP])
    write("NOMENCLATURA_VENTANAS", ["NOMENCLATURA", "NOMBRE_EVENTO", "ORDEN"],
          [(code, name, k + 1) for k, (_, code, name) in enumerate(WINDOWS)])

    # calendar shifts: one id per production day and shift, teams rotate weekly
    shifts = []
    for d in days:
        for s, (name, hour) in enumerate(SHIFTS):
            shifts.append((len(shifts) + 1, TEAMS[(s + d.isocalendar()[1]) % 3], d, name, hour))
    write("TURNOS", ["ID_CAL_TRN", "COD_EQI"], [(i, t) for i, t, *_ in shifts])

    # ---- vehicles and gate passes -----------------------------------------
    fam_ids, fam_w = [f[0] for f in FAMILIES], [f[2] for f in FAMILIES]
    vehicles, passes, audits = [], [], []
    win_start = len(days) // 3, 2 * len(days) // 3                  # two change windows inside the period
    nof = 500000
    for sid, team, d, shift, hour in shifts:
        for _ in range(rnd.randint(a.per_shift - 10, a.per_shift + 10)):
            nof += 1
            vis = f"V{nof:07d}"
            fam = rnd.choices(fam_ids, fam_w)[0]
            prs = 41 if rnd.random() < 0.03 else 40
            k = days.index(d)
            vent = ["", "", ""]
            if k >= win_start[0]: vent[0] = "XXW412 00"                # past window 1
            if k >= win_start[1]: vent[1] = "XXR703 00"                # past window 2
            vehicles.append((nof, vis, fam, prs, rnd.choice("WHT BLK GRY RED BLU".split()),
                             "EV1" if "elec" in dict((f[0], f[1]) for f in FAMILIES)[fam] else rnd.choice(["MAN", "AUT"]),
                             "RHD" if rnd.random() < 0.08 else "LHD", rnd.choice(["BAS", "MID", "TOP"]),
                             vent[0], vent[1], "", "", "", "", "", ""))
            t_eol = dt.datetime.combine(d, dt.time(hour)) + dt.timedelta(minutes=rnd.randint(0, 479))
            if (t_eol + dt.timedelta(minutes=90)).date() > a.end:     # no gate passes after the data end date
                t_eol = dt.datetime.combine(a.end, dt.time(21, 30))
            t_fin = t_eol + dt.timedelta(minutes=rnd.randint(25, 90))
            for gate, t in ((GATE_EOL, t_eol), (GATE_FIN, t_fin)):
                passes.append([vis, gate, prs, t, 1, d, fam, shift, sid, nof])   # both passes count for the shift's day
            if rnd.random() < 0.02:                                   # sampled for the customer audit
                audits.append([prs, nof, vis, int(rnd.random() < .6), int(rnd.random() < .5),
                               int(rnd.random() < .25), fam, dt.datetime.combine(d, dt.time()), shift, sid])
    write("VEHICULO", ["ID_NOF", "VIS", "ID_ATR_FAM", "ID_ATR_PRS", "COLOR_ID", "GEARBOX_ID", "LHD_RHD", "TRIM_LEVEL",
                       "VENT_W4", "VENT_R7", "VENT_R0", "VENT_R8", "VENT_V7", "VENT_V8", "VENT_V0", "VENT_V9"], vehicles)
    write("pasos_puertas", ["VIS", "ID_PGN", "ID_ATR_PRS", "DAT_PAS", "NUM_PAS_PGN", "FECHA_TURNO", "ID_ATR_FAM", "TURNO",
                            "ID_CAL_TRN_QUA", "ID_NOF"],
          [[p[0], p[1], p[2], iso(p[3]), p[4], p[5].isoformat(), *p[6:]] for p in passes])
    write("AUDITADOS", ["ID_ATR_PRS", "ID_NOF", "VIS", "N_ASPECTO", "N_FUNCIONAL", "N_ESTANQUEIDAD", "ID_ATR_FAM",
                        "FECHA_TURNO", "TURNO", "ID_CAL_TRN_QUA"],
          [[*x[:7], iso(x[7]), *x[8:]] for x in audits])

    # ---- defects ----------------------------------------------------------
    # A few loc|nat pairs dominate (Pareto); a weekly "problem" pair rises and is fixed.
    # each location gets the 4 natures that plausibly happen there, so the Pareto has real leaders
    pairs = [(l, n) for l in range(len(LOCS)) for n in rnd.sample(range(len(NATS)), 4)]
    pair_w = [rnd.paretovariate(0.9) for _ in pairs]
    by_vis = {p[0]: p for p in passes if p[1] == GATE_EOL}
    fin_by_vis = {p[0]: p for p in passes if p[1] == GATE_FIN}
    audited = {x[2]: x for x in audits}
    defects, fid = [], 900000

    def add(vis, kpi, code, aux, gate_pass, ana_shift=0, cir=1):
        nonlocal fid
        fid += 1
        v = by_vis[vis]
        l, n = rnd.choices(pairs, pair_w)[0]
        la, na = (l, n) if rnd.random() < .8 else rnd.choice(pairs)
        det = gate_pass[3] + dt.timedelta(minutes=rnd.randint(1, 20))
        rep = rnd.choice([5, 10, 15, 20, 30, 45, 60, 90, 120])
        solde = det + dt.timedelta(minutes=rep + rnd.randint(0, 240)) if rnd.random() < .93 else None
        defects.append([fid, v[9], v[9], vis, loc_rows[l][0], nat_rows[n][0], loc_rows[la][0], nat_rows[na][0],
                        f"Q{fid}", v[2], v[6], rnd.choices([2, 3, 4, 5], [60, 30, 7, 3])[0],
                        rnd.choice([2, 3, 4]), rnd.choice(RESP)[0], iso(det), iso(gate_pass[3]), iso(solde),
                        rnd.choice(COMMENTS_DET), rnd.choice(COMMENTS_ANA), cir, gate_pass[8], code, kpi,
                        gate_pass[1], rep, gate_pass[5].isoformat(), gate_pass[7],
                        f"{LOCS[l]} | {NATS[n][0]}", f"{LOCS[la]} | {NATS[na][0]}",
                        f"https://tracker.example.com/defect/{fid}", aux, v[6]])

    for vis, p in by_vis.items():
        fam = p[6]
        base = 0.22 + (0.10 if fam in (103, 107, 108) else 0)        # newer EV lines run a bit worse
        if rnd.random() < base:                                        # defect found at end of line
            for _ in range(rnd.choice([1, 1, 1, 2, 2, 3])):
                add(vis, "DPU", "DPUM", "DPU", p)
            add(vis, "RFT", "DPUR", "RFT EOL", p)
        if rnd.random() < 0.09:                                        # defect found at final check
            q = fin_by_vis[vis]
            add(vis, "DPU", "DPUT", "DPU", q)
            if rnd.random() < .5:
                add(vis, "RFT", "DPUR", "RFT FIN", q)
        if rnd.random() < 0.03:                                        # extended scope (circumstances 3 and 4)
            add(vis, "DPU AMP", "DPUT", "DPU AMP", fin_by_vis[vis], cir=rnd.choice([3, 4]))
        if vis in audited:
            x = audited[vis]
            for flag, code in ((x[3], "C-DPUA"), (x[5], "C-DPUE"), (x[4], "C-DPUF")):
                if flag and rnd.random() < .35:
                    add(vis, "AUD", code, "AUD", fin_by_vis[vis])
    write("HISTORICO_DEFECTOS",
          ["ID_FIC_DEF", "ID_VEH", "ID_NOF", "VIS", "ID_LOC_DET", "ID_NAT_DET", "ID_LOC_ANA", "ID_NAT_ANA", "CLE_QUA",
           "ID_ATR_PRS", "ID_ATR_FAM", "ID_GRV_DEF", "ID_DET_DEF", "ID_RSP_NIV", "DAT_DET", "DAT_PAS", "DAT_SOLDE",
           "COMMENT_DET", "COMMENT_ANA", "ID_CIR", "ID_CAL_TRN_DET", "KPI_CODE", "KPI", "ID_PGN", "TPS_TOT_RET",
           "FECHA_TURNO", "TURNO", "LOC_NAT_DET_SQL", "LOC_NAT_ANA_SQL", "URL_TRK_SQL", "KPI_AUX_SQL", "ID_ATR_FAM_SQL"],
          defects)

    # category mapping for every loc|nat key the defects use
    fam_of = {"ASPECTO": ("ACABADO", "5F-1"), "FUNCIONAL": ("MONTAJE", "5F-3"), "ESTANQUEIDAD": ("SELLADO", "5F-4")}
    keys = sorted({d[27] for d in defects} | {d[28] for d in defects})
    mapping = []
    for k in keys:
        loc, nat = k.split(" | ")
        fam = dict(NATS)[nat]
        mapping.append((fam_of[fam][0], f"{fam_of[fam][0]} · {nat.title()}", # flag columns: the report slicers filter on the flag value itself
                        "QAM" if rnd.random() < .4 else "", "5FS" if rnd.random() < .5 else "",
                        "GAR" if rnd.random() < .3 else "", fam.title(), k))
    for name in ("MAPEO_CATEGORIA_ANA", "MAPEO_CATEGORIA_DET"):
        write(name, ["FAMILIA", "SUBFAMILIA", "QAM", "5FS", "GARANTIAS", "categoria", "CLAVE"], mapping)

    # ---- post-its (shop-floor problem cards) -------------------------------
    pis, alerts, nores, boards = [], [], [], []
    top_pairs = sorted(pairs, key=lambda p: -pair_w[pairs.index(p)])[:25]
    for i in range(1, len(days) * 6 + 1):
        d = rnd.choice(days)
        l, n = rnd.choice(top_pairs)
        vis = rnd.choice(vehicles)[1]
        state = rnd.choices(PI_STATES, [5, 3, 3, 2, 1, 1, 4])[0]
        hora = dt.datetime(1899, 12, 30, rnd.randint(0, 23), rnd.randint(0, 59))
        n_alerts = rnd.choice([0, 0, 0, 1, 2, 3])
        pis.append([1000 + i, vis, rnd.choice(["Montaje", "Pintura", "Proveedor"]), rnd.choice(["Sí", "No"]),
                    "Equipo calidad", f"{rnd.randint(1, 30):02d}-{rnd.randint(6, 21):02d}", i, rnd.randint(1, 6),
                    iso(dt.datetime.combine(d, dt.time())), iso(hora), rnd.choice(["Línea", "Control final", "Auditoría"]),
                    rnd.choice(TEAMS), rnd.choice(["Calidad", "Proceso", "Seguridad"]), LOCS[l], NATS[n][0],
                    LOCS[l], NATS[n][0], state, rnd.choice(["Sí", "No"]), f"https://tracker.example.com/postit/{1000 + i}",
                    rnd.choice(["Zona 1", "Zona 2", "Zona 3"]), rnd.choice(COMMENTS_ANA),
                    rnd.choice(["Rojo", "Amarillo", "Verde"]), str(n_alerts), rnd.choice(["Contención en puesto", "-", ""]),
                    "", rnd.choice(["Piloto A", "Piloto B", "-"]), d.isoformat() if state == "Cerrado" else "",
                    rnd.choice(["RFS-1", "RFS-2", ""]), d.isoformat() if state == "Cerrado" else "",
                    "", rnd.choice(["Ajuste de gama", "Formación de operarios", "-"]), d.isoformat()])
        for k in range(n_alerts):
            ad = d + dt.timedelta(days=k + 1)
            if ad.weekday() > 4:                                       # alerts land on working days
                ad += dt.timedelta(days=7 - ad.weekday())
            alerts.append([1000 + i, iso(dt.datetime.combine(ad, dt.time())), i])
        if rnd.random() < .15:
            nores.append([i, 1000 + i, iso(dt.datetime.combine(d, dt.time()))])
        boards.append([str(1000 + i), rnd.choice(["5Fs línea", "5Fs control"]),
                       iso(dt.datetime.combine(d + dt.timedelta(days=7), dt.time())) if state == "Cerrado" else ""])
    write("HISTORICO_PI", ["n_post_it", "VIS", "imputacion", "tomado_en_cta", "emisor", "nore_hora", "ID_POST_IT",
                           "recurrencia", "fecha_deteccion", "hora_deteccion", "deteccion", "turno_emisor", "tipo_post_it",
                           "localizacion_detectado", "naturaleza_detectado", "localizacion_real", "naturaleza_real",
                           "estado_PI", "veh garant", "url_postit", "Zona Emisión", "comentarios_analisis", "estadovor",
                           "nalertastotales", "medidas", "nore_hora_eol", "piloto", "fecha", "rfs_real", "fecha cerrado",
                           "ult_fecha_alerta", "acciones_correctoras", "fecha estado"], pis)
    write("ALERTAS_PI_V2", ["n_post_it", "fecha_alerta", "ID_POST_IT"], alerts)
    write("NORES_GARANT_PI", ["id", "n de post-it", "fecha"], nores)
    write("POSTIT_5Fs", ["Nº Postit", "Tablero", "Fecha cierre"], boards)
    print(f"{len(vehicles)} vehicles, {len(passes)} gate passes, {len(defects)} defects, {len(pis)} post-its "
          f"-> {OUT}")


if __name__ == "__main__":
    main()
