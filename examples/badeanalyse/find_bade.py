#!/usr/bin/env python3
"""Finder bade i fjernvarmemålerens aflæsninger.

Læser ESPMeters readings.csv (tid,rå cifre,confidence,status) eller en
historik-CSV fra Home Assistant (entity_id,state,last_changed) og skriver en
tabel med bade: start, varighed, energi og pris.

Kun standardbiblioteket - kan køres direkte på Home Assistant (fx fra
"Advanced SSH & Web Terminal"):

    python3 find_bade.py /share/espmeter/readings.csv --pris 0.85
    python3 find_bade.py history.csv --pris 0.85 --csv bade.csv

Metode:
  1. Kun OK-aflæsninger. Måleren har 1 kWh opløsning, så vi ser på *trin*:
     tidspunkter hvor værdien ændrer sig, og effekten = stigning / tid siden
     forrige trin. Basis (gulvvarme) giver ~1 kWh pr. 25 min (~2,4 kW), et bad
     1-2 kWh pr. aflæsning (25-35 kW). Huller giver lav effekt over hullet og
     tolkes derfor ikke som bad.
  2. Basis = tidsvægtet median af trin-effekten over +-3 timer. Bade fylder
     kun få minutter, så de trækker ikke basis op.
  3. Trin over --taerskel kW er varmt vand. Trin tættere end --flet min
     slås sammen til ét bad (afstand regnet fra trinnets begyndelse, så et
     stort trin efter afviste aflæsninger hænger sammen med resten). Det første trin før gruppen tages med, hvis det
     er større end basis kan forklare (badet startede midt i intervallet).
  4. Energi = målerstigning over badet - basis x tid.
     Varighed: "Vindue" = tiden fra første til sidste hurtige trin (+-3 min),
     "Min" = energi / unittens effekt (typisk tættere på, da måleren runder ned).
"""
import argparse
import csv
import sys
from datetime import datetime, timedelta

SKIFT_TIL_SEGMENTER = '2026-12-14T15:25:00'
KORT = timedelta(minutes=5)   # ca. ét aflæsningsinterval


def laes(sti, fra):
    """Returnerer [(tid, værdi)] for gyldige aflæsninger, sorteret."""
    with open(sti, newline='') as f:
        rows = list(csv.reader(f))
    data = []
    if rows and rows[0] and rows[0][0] == 'entity_id':           # HA-historik
        for r in rows[1:]:
            try:
                v = float(r[1])
            except (ValueError, IndexError):
                continue                                          # unavailable o.l.
            t = datetime.fromisoformat(r[2].replace('Z', '+00:00'))
            if t.tzinfo:
                t = t.astimezone().replace(tzinfo=None)           # til lokal tid
            data.append((t, v))
    else:                                                         # readings.csv
        for r in rows:
            if len(r) < 4 or r[3].strip() != 'OK':
                continue
            try:
                data.append((datetime.fromisoformat(r[0]), float(int(r[1]))))
            except ValueError:
                continue
    data.sort()
    return [(t, v) for t, v in data if t >= fra]


def trin(data, max_spring):
    """Tider hvor værdien ændrer sig: [(tid, værdi, stigning, timer, aflæsning_før)].

    aflæsning_før er tidspunktet for aflæsningen lige før trinnet (også selvom
    den havde samme værdi), så vi ved hvornår vandet tidligst kan være startet.
    """
    ud = []
    sidst_t, sidst_v = data[0]
    forrige_aflaesning = data[0][0]
    for t, v in data[1:]:
        d = v - sidst_v
        if d < 0:
            # Fald kan ikke ske på en rigtig måler - aflæsningen springes over
            forrige_aflaesning = t
            continue
        if d > max_spring:
            # "Clear" i web-UI'et eller lignende: start forfra fra den nye værdi
            sidst_t, sidst_v, forrige_aflaesning = t, v, t
            continue
        if d > 0:
            timer = (t - sidst_t).total_seconds() / 3600
            ud.append((t, v, d, timer, forrige_aflaesning))
            sidst_t, sidst_v = t, v
        forrige_aflaesning = t
    return ud


def midt(a, b):
    return a + (b - a) / 2


def vaegtet_median(par):
    """Median af (værdi, vægt)."""
    par = sorted(par)
    total = sum(w for _, w in par)
    acc = 0
    for v, w in par:
        acc += w
        if acc >= total / 2:
            return v
    return 0.0


def basis(trinliste, i, vindue=timedelta(hours=3), max_kw=6.0):
    t0 = trinliste[i][0]
    par = [(d / h, h) for t, _, d, h, _ in trinliste
           if abs(t - t0) <= vindue and h > 0]
    # Uden højeffekt-trin (bade) - de har alligevel lille vægt
    rolige = [(kw, h) for kw, h in par if kw < max_kw]
    return vaegtet_median(rolige or par) if par else 0.0


def find_bade(trinliste, taerskel, flet_min, unit_kw, min_kwh):
    hurtig = [i for i, (_, _, d, h, _) in enumerate(trinliste)
              if h > 0 and d / max(h, 0.03) >= taerskel]
    grupper = []
    for i in hurtig:
        # Et trin dækker tiden siden forrige trin. Efter afviste aflæsninger kan
        # det være langt, så vi måler afstanden fra trinnets begyndelse.
        trin_start = trinliste[i][0] - timedelta(hours=trinliste[i][3])
        if grupper and trin_start - trinliste[grupper[-1][-1]][0] <= timedelta(minutes=flet_min):
            grupper[-1].append(i)
        else:
            grupper.append([i])

    bade = []
    for g in grupper:
        a, b = g[0], g[-1]
        kw_basis = basis(trinliste, a)
        # Trinnet før gruppen: hvis stigningen er større end basis kan forklare,
        # startede badet i det interval
        if a > 0:
            _, _, d, h, _ = trinliste[a - 1]
            if d - kw_basis * h >= 1:
                a -= 1
        t_slut, v_slut = trinliste[b][0], trinliste[b][1]
        # Værdien lige før badet og hvornår den blev nået
        if a > 0:
            t_foer, v_foer = trinliste[a - 1][0], trinliste[a - 1][1]
        else:
            t_foer = trinliste[a][0] - timedelta(hours=trinliste[a][3])
            v_foer = trinliste[a][1] - trinliste[a][2]
        timer = (t_slut - t_foer).total_seconds() / 3600
        energi = (v_slut - v_foer) - kw_basis * timer
        if energi < min_kwh:
            continue
        # Vandet startede mellem aflæsningen før første trin og selve trinnet, og
        # stoppede mellem aflæsningen før sidste trin og trinnet: brug midten.
        # Måleren runder ned, så sidste trin kan være "rest" efter badet -
        # varighed ud fra energi er derfor ofte mere præcis.
        # Er intervallet langt (afviste aflæsninger), holdes ydergrænsen.
        fa, ta = trinliste[a][4], trinliste[a][0]
        fb = trinliste[b][4]
        start = midt(fa, ta) if ta - fa <= KORT else fa
        slut = midt(fb, t_slut) if t_slut - fb <= KORT else t_slut
        varighed = (slut - start).total_seconds() / 60
        bade.append({
            'start': start,
            'slut': slut,
            'varighed_min': round(varighed),
            'varighed_energi_min': round(energi / unit_kw * 60),
            'energi_kwh': round(energi, 1),
            'basis_kw': round(kw_basis, 2),
            'trin': len(g),
        })
    return bade


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('fil', help='readings.csv fra ESPMeter eller HA-historik (CSV)')
    p.add_argument('--pris', type=float, default=0.0, help='kr pr. kWh (default: 0 = ingen pris)')
    p.add_argument('--fra', default=SKIFT_TIL_SEGMENTER,
                   help=f'brug kun data fra dette tidspunkt (default: {SKIFT_TIL_SEGMENTER})')
    p.add_argument('--taerskel', type=float, default=8.0, help='kW der tolkes som varmt vand (8)')
    p.add_argument('--flet', type=float, default=10.0, help='slå trin sammen inden for N min (10)')
    p.add_argument('--min-kwh', type=float, default=2.0, help='mindste energi for et bad (2)')
    p.add_argument('--unit-kw', type=float, default=30.0, help='gennemstrømsunittens effekt (30)')
    p.add_argument('--max-spring', type=float, default=25.0,
                   help='større spring er "Clear" o.l. og ignoreres (25)')
    p.add_argument('--csv', help='skriv også badene til denne CSV-fil')
    a = p.parse_args()

    data = laes(a.fil, datetime.fromisoformat(a.fra))
    if len(data) < 3:
        sys.exit(f'For få gyldige aflæsninger efter {a.fra}')
    trinliste = trin(data, a.max_spring)
    bade = find_bade(trinliste, a.taerskel, a.flet, a.unit_kw, a.min_kwh)
    for b in bade:
        b['pris_kr'] = round(b['energi_kwh'] * a.pris, 2)

    timer = (data[-1][0] - data[0][0]).total_seconds() / 3600
    print(f'{len(data)} aflæsninger, {data[0][0]:%d/%m %H:%M} - {data[-1][0]:%d/%m %H:%M} '
          f'({timer:.0f} t), {data[-1][1] - data[0][1]:.0f} kWh i alt\n')
    print(f'{"Start":<12} {"Min":>4} {"Vindue":>7} {"kWh":>6} {"Kr":>7} {"Basis kW":>9}')
    for b in bade:
        print(f'{b["start"]:%d/%m %H:%M}  {b["varighed_energi_min"]:>4} {b["varighed_min"]:>7} '
              f'{b["energi_kwh"]:>6.1f} {b["pris_kr"]:>7.2f} {b["basis_kw"]:>9.2f}')
    if bade:
        print(f'\n{len(bade)} bade, {sum(b["energi_kwh"] for b in bade):.1f} kWh, '
              f'{sum(b["pris_kr"] for b in bade):.2f} kr')
    else:
        print('Ingen bade fundet')

    if a.csv:
        with open(a.csv, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(bade[0]) if bade else ['start'])
            w.writeheader()
            for b in bade:
                w.writerow({**b, 'start': b['start'].isoformat(timespec='minutes'),
                            'slut': b['slut'].isoformat(timespec='minutes')})


if __name__ == '__main__':
    main()
