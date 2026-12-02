"""PSG Executive Dashboard — ข้อมูลผลิตจากฝ่ายผลิต (OM) → snapshot['production']
ใช้:  python3 scripts/build_production.py   (อ่าน data/snapshot.json แล้วเขียนกลับพร้อมส่วน production)
      หรือถูกเรียกอัตโนมัติจาก build_snapshot.py เมื่อมี intake/production/
แหล่ง (อยู่ใน intake/production/ — ไม่ขึ้น Git)
- psg_kwh_YYYY-MM.csv     หน่วยรายวันแยก On-Peak / Off-Peak / Holiday + หมายเหตุ
- psg_month_YYYY-MM.json  ยอดรวมตามรายงาน เป้า ประมาณการรายได้ ปริมาณน้ำเสีย/เค้ก/ก๊าซ
- psg_biogas_daily.csv    รายงานก๊าซชีวภาพรายวัน (แยกเครื่อง 1/2, ใช้ภายใน) — มีเท่าที่ส่งมา
หลักการ
- เป็นหน่วยตามรายงานฝ่ายผลิต ยังไม่ยืนยันกับมิเตอร์/บิล กฟภ. · แยกจาก kWh ขายตาม BL เสมอ ไม่รวมหรือแทนกัน
- ยอดรวมรายวันต้องเท่ายอดรวมที่รายงานระบุ ไม่เท่า → หยุด (ป้องกันถอดตัวเลขผิด)
- วันที่ไม่มีหน่วย = ไม่มีข้อมูล (ไม่เดาเป็นศูนย์หรือค่าเฉลี่ย) และแจ้งในข้อสังเกต
- ไม่คำนวณ Availability / ชั่วโมงเดินเครื่อง / ต้นทุนต่อหน่วยวัตถุดิบ จากข้อมูลชุดนี้"""
import csv, json, os, re, glob, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROD = os.path.join(ROOT, 'intake', 'production')
DATA = os.path.join(ROOT, 'data')
TOU = ('on_peak_kwh', 'off_peak_kwh', 'holiday_kwh')


def num(x):
    x = (x or '').strip().replace(',', '')
    if x in ('', '-', '–'): return None
    return float(x) if '.' in x else int(x)


def load_month(path):
    pm = re.search(r'psg_kwh_(\d{4}-\d{2})\.csv$', path).group(1)
    with open(path, encoding='utf-8') as f: rows = list(csv.DictReader(f))
    days, issues = [], []
    for r in rows:
        d = {'date': r['date'], 'remark': (r.get('remark') or '').strip()}
        for k in TOU + ('total_kwh',): d[k] = num(r.get(k))
        parts = [d[k] for k in TOU if d[k] is not None]
        if d['total_kwh'] is not None and parts and sum(parts) != d['total_kwh']:
            raise SystemExit(f'{r["date"]}: On+Off+Holiday ({sum(parts)}) ≠ Total ({d["total_kwh"]}) — ตรวจการถอดตัวเลข')
        wd = datetime.date.fromisoformat(r['date']).weekday()
        d['weekend'] = wd >= 5
        d['no_data'] = d['total_kwh'] is None
        d['palm_stop'] = 'หยุดผลิต' in d['remark']
        d['gen_issue'] = bool(re.search(r'error|ZA|ล้ม|ติด', d['remark'], re.I))
        days.append(d)
    if [d['date'] for d in days] != sorted(d['date'] for d in days): raise SystemExit(pm + ': วันที่ไม่เรียงหรือซ้ำ')
    y, m = map(int, pm.split('-')); n_days = (datetime.date(y + m // 12, m % 12 + 1, 1) - datetime.timedelta(days=1)).day
    if len(days) != n_days: issues.append(('warn', f'{pm}: มี {len(days)} วัน (เดือนนี้มี {n_days} วัน)'))
    return pm, days, issues


def build(snap=None, prod_dir=PROD):
    checks, months, daily = [], [], []
    for path in sorted(glob.glob(os.path.join(prod_dir, 'psg_kwh_*.csv'))):
        pm, days, issues = load_month(path); checks += issues
        mj = os.path.join(prod_dir, f'psg_month_{pm}.json')
        meta = json.load(open(mj, encoding='utf-8')) if os.path.exists(mj) else {}
        tot = {k: sum(d[k] or 0 for d in days) for k in TOU + ('total_kwh',)}
        rt = meta.get('report_totals') or {}
        for k, v in rt.items():
            if tot.get(k) != v: raise SystemExit(f'{pm}: ผลรวมรายวัน {k} = {tot.get(k)} ไม่เท่ายอดในรายงาน {v} — ตรวจการถอดตัวเลข')
        if rt: checks.append(('pass', f'{pm}: ผลรวมรายวันเท่ายอดรวมในรายงานทุกช่วงเวลา (รวม {tot["total_kwh"]:,} kWh)'))
        bad_hol = [d['date'] for d in days if not d['no_data'] and (d['holiday_kwh'] is not None) != d['weekend']]
        checks.append(('warn' if bad_hol else 'pass', f'{pm}: หน่วย Holiday ตรงกับวันเสาร์–อาทิตย์' if not bad_hol else f'{pm}: หน่วย Holiday ไม่ตรงวันหยุดสุดสัปดาห์ {bad_hol} (อาจเป็นวันหยุดราชการ — ตรวจ)'))
        nod = [d['date'] for d in days if d['no_data']]
        if nod: checks.append(('warn', f'{pm}: ไม่มีหน่วยผลิต {len(nod)} วัน ({", ".join(nod)}) — ไม่แทนด้วยศูนย์หรือค่าเฉลี่ย'))
        rec = [d for d in days if not d['no_data']]
        tg = meta.get('target_kwh') or {}
        mat = meta.get('materials') or {}
        months.append({'pm': pm, 'source': meta.get('source'), 'days': len(days), 'days_recorded': len(rec), 'no_data_days': nod,
                       'kwh': tot['total_kwh'], 'on': tot['on_peak_kwh'], 'off': tot['off_peak_kwh'], 'hol': tot['holiday_kwh'],
                       'target': tg.get('total'), 'target_on': tg.get('on_peak'), 'target_off': tg.get('off_peak'), 'target_hol': tg.get('holiday'),
                       'target_status': meta.get('target_status'),
                       'pct_target': tot['total_kwh'] / tg['total'] * 100 if tg.get('total') else None,
                       'avg_day': tot['total_kwh'] / len(rec) if rec else None,
                       'max_day': max(rec, key=lambda d: d['total_kwh'])['date'] if rec else None, 'min_day': min(rec, key=lambda d: d['total_kwh'])['date'] if rec else None,
                       'palm_stop_days': sum(1 for d in days if d['palm_stop']), 'gen_issue_days': sum(1 for d in days if d['gen_issue']),
                       'est_revenue': int(round(meta['est_revenue_baht'] * 100)) if meta.get('est_revenue_baht') is not None else None,
                       'est_rev_per_kwh': meta['est_revenue_baht'] / tot['total_kwh'] if meta.get('est_revenue_baht') and tot['total_kwh'] else None,
                       'pome_m3': mat.get('pome_m3'), 'mixcake_ww_m3': mat.get('mixcake_wastewater_m3'), 'ww_total_m3': mat.get('wastewater_total_m3'), 'cake_ton': mat.get('cake_ton'),
                       'gas': meta.get('gas_total'), 'gas_unit': meta.get('gas_unit'),
                       'kwh_per_gas': tot['total_kwh'] / meta['gas_total'] if meta.get('gas_total') else None, 'tou': meta.get('tou_windows')})
        if mat.get('pome_m3') is not None and mat.get('mixcake_wastewater_m3') is not None and mat.get('wastewater_total_m3') is not None:
            ok = abs(mat['pome_m3'] + mat['mixcake_wastewater_m3'] - mat['wastewater_total_m3']) < 0.01
            checks.append(('pass' if ok else 'warn', f'{pm}: น้ำเสีย POME + Mix Cake = น้ำเสียทั้งหมด' + ('' if ok else ' — ไม่เท่ากัน ตรวจรายงาน')))
        for d in days: daily.append(dict(d, pm=pm))
    bio = []
    bp = os.path.join(prod_dir, 'psg_biogas_daily.csv')
    if os.path.exists(bp):
        with open(bp, encoding='utf-8') as f:
            for r in csv.DictReader(f):
                b = {k: (num(v) if k not in ('date', 'source') else v) for k, v in r.items()}
                g = [b.get('gen1_kwh'), b.get('gen2_kwh')]
                if None not in g and b.get('total_gen_kwh') is not None and sum(g) != b['total_gen_kwh']:
                    checks.append(('warn', f'{b["date"]}: เครื่อง 1+2 ไม่เท่ายอดรวมในรายงานก๊าซ'))
                dd = next((d for d in daily if d['date'] == b['date']), None)
                if dd and dd['total_kwh'] is not None and b.get('total_gen_kwh') is not None:
                    same = dd['total_kwh'] == b['total_gen_kwh']
                    checks.append(('pass' if same else 'warn', f'{b["date"]}: Total power generator ในรายงานก๊าซ ({b["total_gen_kwh"]:,}) ' + ('= หน่วยรวมของวันในตารางรายเดือน → ชี้ว่าตารางรายเดือนเป็นหน่วยผลิตจากเครื่องก่อนหักใช้ภายใน (เทียบได้ 1 วัน — ต้องยืนยันกับฝ่ายผลิต)' if same else f'≠ ตารางรายเดือน ({dd["total_kwh"]:,})')))
                bio.append(b)
    if snap is not None:                              # เทียบกับ kWh ขายตาม BL ของเดือนเดียวกัน (ถ้ามี) — แสดงคู่กัน ไม่แทนกัน
        sold = {p['pm']: p.get('kwh') for p in snap.get('prod', [])}
        for m in months:
            m['kwh_sold_bl'] = sold.get(m['pm'])
            if m['kwh_sold_bl'] is None: checks.append(('warn', f'{m["pm"]}: ยังไม่มี kWh ขายตาม BL ของเดือนนี้ → ยังเทียบหน่วยผลิตกับหน่วยขายไม่ได้'))
    return {'meta': {'source': 'รายงานฝ่ายผลิต (OM) — ถอดจากภาพ/ไฟล์ที่ส่ง', 'status': 'ตามรายงานฝ่ายผลิต — ยังไม่ยืนยันกับมิเตอร์/บิล กฟภ.',
                     'built': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).isoformat(timespec='seconds')},
            'months': months, 'daily': daily, 'biogas': bio, 'checks': [{'level': a, 'msg': b} for a, b in checks]}


if __name__ == '__main__':
    p = os.path.join(DATA, 'snapshot.json')
    snap = json.load(open(p, encoding='utf-8'))
    snap['production'] = build(snap)
    json.dump(snap, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    for m in snap['production']['months']: print(m['pm'], f'{m["kwh"]:,} kWh', f'{m["pct_target"]:.1f}% ของเป้า' if m['pct_target'] else '')
    for c in snap['production']['checks']: print(' ', c['level'].upper(), c['msg'])
