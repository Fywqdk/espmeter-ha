#!/usr/bin/env python3
"""Kører blueprintets logik på historik, så tærskler kan prøves af uden at vente på bade.

Samme regler som badeanalyse_blueprint.yaml (med "Sidste aflæsning" sat).

    python3 tjek_bade.py history.csv /share/espmeter/readings.csv --pris 0.85
    python3 tjek_bade.py history.csv readings.csv --stig 8 --basis 3

history.csv: HA's "Historik -> Download data" for fugtsensoren og evt. climate-entiteten
(entity_id,state,last_changed,current_temperature,...). Tider i UTC.
readings.csv: ESPMeters log. Tider i lokal tid (dansk vintertid, UTC+1).
"""
import argparse
from pathlib import Path
import csv, sys
from datetime import datetime, timedelta, timezone
LOC = timezone(timedelta(hours=1))
def tu(s): return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def tl(s): return datetime.fromisoformat(s).replace(tzinfo=LOC).timestamp()
def fmt(ts): return datetime.fromtimestamp(ts, LOC).strftime('%d/%m %H:%M')
P = dict(stig=10, fald=3, tfald=1.0, varme_kw=8, pause=8, unit=18, min_kwh=1.0, max_min=180, basis=2.5, pris=0.85, aflaesning=True)

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def run(histfiler, readings, fra, til, p=P, ignorer_maaler_huller=False):
    ev = []
    for hf in histfiler:
        for r in list(csv.reader(open(hf)))[1:]:
            if not r: continue
            if r[0].startswith('sensor'): ev.append((tu(r[2]), 'H', r[1]))
            elif r[0].startswith('climate'): ev.append((tu(r[2]), 'C', r[3] if len(r) > 3 and r[3] else None))
    for r in csv.reader(open(readings)):
        if len(r) > 3 and r[3] == 'OK': ev.append((tl(r[0]), 'M', int(r[1])))
    ev = sorted(set(e for e in ev if fra <= e[0] < til), key=lambda e: e[0])
    st = {'H': (None, 0), 'C': (None, 0), 'M': (None, 0), 'R': 0}   # (value, last_changed), R = sidste OK-aflæsning
    res, run_ = [], None
    def kw_of(f, t, ft, tt):
        d = t - f
        return d, d / max(tt - ft, 108) * 3600
    def finish(now):
        r = run_
        v, lc = st['M']
        m1 = v + min(p['basis'] * (now - lc) / 3600, 0.95)
        timer = (now - r['t0']) / 3600
        brutto = round(m1 - r['m0'], 1)
        energi = round(max(brutto - p['basis'] * timer, 0), 1)
        vand = round((r['sidst_varm'] - r['start']) / 60) if r['sidst_varm'] > 0 else 0
        ve = round(energi / p['unit'] * 60)
        var = vand if vand >= 5 else ve
        tid = round(((r['fald_ts'] or now) - r['start']) / 60)
        ok = energi >= p['min_kwh'] and brutto <= 40
        # Godkendte aflæsninger under badet i forhold til forventet (én pr. 3,4 min).
        # Under halvdelen: måleren havde huller, så energien kan ikke måles.
        forventet = max((now - r['start']) / 204, 1)
        uden_data = not ok and r.get('aflaest', 0) / forventet < 0.5
        res.append(dict(ts=r['start'], slut_ts=now, top_ts=r.get('top_ts', r['start']), start=fmt(r['start']), varighed=var, vand=vand, tid=tid, energi=energi, pris=round(energi * p['pris'], 2),
                        brutto=brutto, af=r['af'], talt=ok, uden_data=uden_data, top=r['top']))
    i, now = 0, fra
    while i < len(ev) or run_:
        # næste hændelse eller tick (60 s) mens et bad følges
        nxt = ev[i][0] if i < len(ev) else None
        if run_ and run_.get('venter') is None and (nxt is None or nxt > run_['wake'] + 60):
            now = run_['wake'] + 60; trig = None
        elif nxt is None: break
        else:
            now, k, x = ev[i]; i += 1
            old_v, old_t = st[k]
            nv = num(x) if k != 'M' else x
            raw_changed = (x != (old_v if k != 'H' else st['H'][0]))
            if k == 'C':
                st['C'] = (nv, now); trig = None
                if not run_: continue
            else:
                if k == 'H':
                    if x == st.get('Hraw'): continue
                    st['Hraw'] = x
                if k == 'M':
                    st['R'] = now
                    if run_: run_['aflaest'] = run_.get('aflaest', 0) + 1
                    if x == old_v:
                        if run_ and not run_.get('venter'): trig = None; run_['wake'] = now - 60 + 0.001
                        continue
                fra_state = (old_v, old_t)
                st[k] = (nv, now)
                trig = (k, fra_state, (nv, now))
        if not run_:
            # Uden en målerstand (før første aflæsning i readings.csv) kan intet bad måles
            if trig is None or st['M'][0] is None: continue
            k, (fv, ft), (tv, tt) = trig
            if fv is None or tv is None: continue
            if k == 'H' and tv - fv >= p['stig']:
                v, lc = st['M']
                m0 = v - (1 if now - lc < 300 else 0)
                run_ = dict(start=now, af='fugt', m0=m0, t0=lc, venter=None)
            elif k == 'M':
                d, kw = kw_of(fv, tv, ft, tt)
                if 0 < d <= 25 and kw >= p['varme_kw']:
                    run_ = dict(start=now, af='maaler', m0=fv, t0=ft, venter=now + 600, fugt0=st['H'][0] or 0)
            if run_:
                run_.update(top=st['H'][0] or 0, ttop=st['C'][0] if st['C'][0] is not None else -99,
                            sidst_varm=now if run_['af'] == 'maaler' else 0, fald_ts=0, wake=now)
                if run_['venter'] and (st['H'][0] or 0) >= run_['fugt0'] + p['stig']: run_['venter'] = None
            continue
        r = run_
        if r.get('venter') is not None:   # måler-start: vent på fugt
            if (st['H'][0] or 0) >= r['fugt0'] + p['stig']: r['venter'] = None; r['wake'] = now
            elif now >= r['venter']: run_ = None
            continue
        if trig and trig[0] == 'C': continue   # temperatur vækker ikke løkken
        r['wake'] = now
        fugt, temp = st['H'][0], st['C'][0]
        varm = False
        if trig and trig[0] == 'M':
            (fv, ft), (tv, tt) = trig[1], trig[2]
            d, kw = kw_of(fv, tv, ft, tt)
            varm = 0 < d <= 25 and kw >= p['varme_kw']
        if fugt is not None and fugt > r['top']: r['top'], r['top_ts'] = fugt, now
        if temp is not None: r['ttop'] = max(r['ttop'], temp)
        if varm: r['sidst_varm'] = now
        faldet = (fugt is not None and fugt <= r['top'] - p['fald']) or (temp is not None and r['ttop'] > -99 and temp <= r['ttop'] - p['tfald'])
        if faldet and not r['fald_ts']: r['fald_ts'] = now
        aflaest = st['R'] if p['aflaesning'] else now
        if (faldet and aflaest - max(r['sidst_varm'], r['start']) >= p['pause'] * 60) or now - r['start'] >= p['max_min'] * 60:
            finish(now); run_ = None
    return res

def fordel_samtidige(res, p):
    """Bade i hver sit rum på samme tid deler én måler: hver automation får hele
    stigningen. Tæl energien én gang og fordel den efter, hvor længe fugten steg i
    hvert rum (start til fugt-top) - det bedste bud på, hvor længe vandet løb."""
    grupper = []
    for b in res:
        if grupper and b['ts'] < max(x['slut_ts'] for x in grupper[-1]) and b['rum'] not in {x['rum'] for x in grupper[-1]}:
            grupper[-1].append(b)
        else:
            grupper.append([b])
    for g in grupper:
        if len(g) < 2:
            continue
        samlet = max(b['energi'] for b in g)   # vinduerne dækker begge bade
        vaegt = {id(b): max(b['top_ts'] - b['ts'], 60) for b in g}
        total = sum(vaegt.values())
        for b in g:
            b['energi'] = round(samlet * vaegt[id(b)] / total, 1)
            b['pris'] = round(b['energi'] * p['pris'], 2)
            b['varighed'] = round(vaegt[id(b)] / 60)   # målerens trin er fælles - brug fugten
            b['talt'] = b['energi'] >= p['min_kwh']
            b['uden_data'] = b['uden_data'] and not b['talt']
            b['samtidig'] = True


def main():
    a = argparse.ArgumentParser(description='Finder bade med blueprintets regler')
    a.add_argument('historik', nargs='+', help='én historik-CSV fra HA pr. badeværelse, og til sidst readings.csv')
    a.add_argument('--fra', default='2000-01-01T00:00', help='lokal tid, fx 2026-12-01T00:00')
    a.add_argument('--til', default='2100-01-01T00:00')
    for k, v in P.items():
        if k != 'aflaesning': a.add_argument('--' + k, type=float, default=v, help=f'default {v}')
    x = a.parse_args()
    p = {k: getattr(x, k) for k in P if k != 'aflaesning'} | {'aflaesning': True}
    *hist, readings = x.historik
    res = []
    for h in hist:   # hvert badeværelse for sig, ligesom én automation pr. rum
        rum = Path(h).stem   # filnavnet er rummets navn, fx lille.csv -> "lille"
        res += [b | {'rum': rum} for b in run([h], readings, tl(x.fra), tl(x.til), p)]
    res.sort(key=lambda b: b['ts'])
    fordel_samtidige(res, p)
    flere = len(hist) > 1
    print(f'{"Start":<12} {"":5} {"Vand":>5} {"På badet":>9} {"kWh":>6} {"Kr":>7}' + ('  Rum' if flere else ''))
    for b in res:
        mrk = ('' if b['talt'] else '(?)' if b['uden_data'] else '(*)') + (' (2)' if b.get('samtidig') else '')
        print(f"{b['start']}  {mrk:5} {b['varighed']:>4}m {b['tid']:>8}m {b['energi']:>6} {b['pris']:>7}"
              + (f"  {b['rum']}" if flere else ''))
    if any(b.get('samtidig') for b in res):
        print('(2) samtidigt med et bad i et andet rum - energien er delt mellem dem')
    if any(b['uden_data'] for b in res):
        print('(?) ikke talt: fundet ud fra fugten, men måleren havde huller - ingen varmedata')
    if any(not b['talt'] and not b['uden_data'] for b in res):
        print('(*) ikke talt: måleren virkede, men under mindste energi - fugt uden (meget) varmt vand')

    # Samlet pr. badeværelse (kun talte bade)
    def tid(m):
        return f'{m // 60}t {m % 60:02d}m' if m >= 60 else f'{m}m'
    def linje(navn, alle):
        bade = [b for b in alle if b['talt']]
        n = len(bade)
        vand, paa = sum(b['varighed'] for b in bade), sum(b['tid'] for b in bade)
        kwh, kr = sum(b['energi'] for b in bade), sum(b['pris'] for b in bade)
        snit = f'{kr / n:>8.2f}' if n else f'{"-":>8}'
        ud = [b for b in alle if b['uden_data']]
        print(f'{navn:<12} {n:>5} {tid(vand):>9} {tid(paa):>9} {kwh:>7.1f} {kr:>8.2f} {snit}   '
              f'{len(ud):>5} {tid(sum(b["tid"] for b in ud)):>9}')
    print(f'\n{"Samlet":<12} {"Bade":>5} {"Vand":>9} {"På badet":>9} {"kWh":>7} {"Kr":>8} {"Kr/bad":>8}   '
          f'{"Uden varmedata (?)":>15}')
    print(f'{"":<64}{"Bade":>5} {"På badet":>9}')
    for rum in dict.fromkeys(b['rum'] for b in res):
        linje(rum, [b for b in res if b['rum'] == rum])
    if flere:
        linje('I alt', res)


if __name__ == '__main__':
    main()
