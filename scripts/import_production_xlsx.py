"""นำเข้ารายงานการผลิตรายเดือนของฝ่ายผลิต (Excel หนึ่งชีทต่อเดือน: '1'..'12') → intake/production/

ใช้:  python3 scripts/import_production_xlsx.py <ไฟล์ .xlsx>

ผลที่ได้ (ต่อเดือนที่มีข้อมูล)
- psg_kwh_YYYY-MM.csv    รายวัน: หน่วยผลิต/หน่วยขายแยก On/Off/Holiday, รายได้ประมาณการ, POME, Mix cake, ก๊าซ, ชั่วโมงเครื่อง, สถานะ/หมายเหตุ
- psg_month_YYYY-MM.json ยอดรวมตามแถว Total, เป้า (แถว Target), อัตราค่าไฟที่ระบุท้ายชีท

หลักการ
- ผลรวมรายวันทุกคอลัมน์ต้องเท่าแถว Total ของชีท ไม่เท่า → หยุด ไม่เขียนไฟล์ใด ๆ
- วันที่ผลิต 0 kWh เป็นศูนย์จริง (สถานะ 'หยุดผลิต') ไม่ใช่ไม่มีข้อมูล · ชีทที่ยังไม่มีหน่วย (เดือนอนาคต) ข้าม
- ค่าที่ไม่มีในไฟล์นี้ (เช่น ขี้เค้กเป็นตัน) คงค่าจาก psg_month_*.json เดิมไว้ ไม่ลบ
- รายได้ในไฟล์เป็นประมาณการของฝ่ายผลิต (ยังไม่หักหน่วยที่ขายเกิน) ไม่ใช่รายได้บัญชี
"""
import sys, os, re, csv, json, hashlib, datetime, argparse
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'intake', 'production')
TH_MON = {'ม.ค.': 1, 'ก.พ.': 2, 'มี.ค.': 3, 'เม.ย.': 4, 'พ.ค.': 5, 'มิ.ย.': 6, 'ก.ค.': 7, 'ส.ค.': 8, 'ก.ย.': 9, 'ต.ค.': 10, 'พ.ย.': 11, 'ธ.ค.': 12}
# คอลัมน์ตามหัวตาราง (แถว 3) — ตรวจชื่อหัวก่อนอ่าน
COLS = [('B', 'on_peak_kwh', 'On peak'), ('C', 'off_peak_kwh', 'Off peak'), ('D', 'holiday_kwh', 'Holiday'), ('E', 'total_kwh', 'Total'),
        ('F', 'sold_on_kwh', 'On peak'), ('G', 'sold_off_kwh', 'Off peak'), ('H', 'sold_hol_kwh', 'Holiday'), ('I', 'sold_total_kwh', 'Total'),
        ('J', 'income_thb', 'Income'), ('K', 'pome_m3', 'POME'), ('L', 'mixcake_m3', 'Mix cake'), ('M', 'gas_gen_m3', 'Gas to Gen'),
        ('N', 'gas_mixcake_m3', 'Gas mixcake'), ('O', 'gen1_hr', 'Gen.1'), ('P', 'gen2_hr', 'Gen.2')]
INT_KEYS = {'on_peak_kwh', 'off_peak_kwh', 'holiday_kwh', 'total_kwh'}


def r2(x): return round(float(x), 2)


def sheet_month(ws):
    t = str(ws['A1'].value or '')
    m = re.search(r'(ม\.ค\.|ก\.พ\.|มี\.ค\.|เม\.ย\.|พ\.ค\.|มิ\.ย\.|ก\.ค\.|ส\.ค\.|ก\.ย\.|ต\.ค\.|พ\.ย\.|ธ\.ค\.)\s*(\d{4})', t)
    if not m: return None
    return f'{int(m.group(2)) - 543}-{TH_MON[m.group(1)]:02d}'


def read_sheet(ws):
    pm = sheet_month(ws)
    if not pm: return None, 'ไม่พบเดือน/ปีในหัวชีท'
    hdr = {c: str(ws[f'{c}3'].value or '').strip() for c, _, _ in COLS}
    for c, k, h in COLS:
        if not hdr[c].lower().startswith(h.lower().rstrip('.')): raise SystemExit(f'ชีท {ws.title}: คอลัมน์ {c} หัวตาราง "{hdr[c]}" ไม่ใช่ "{h}" — รูปแบบไฟล์เปลี่ยน ตรวจก่อนนำเข้า')
    y, mo = map(int, pm.split('-')); nd = (datetime.date(y + mo // 12, mo % 12 + 1, 1) - datetime.timedelta(days=1)).day
    days, tot_row, tgt_row, notes = [], None, None, []
    for r in range(5, ws.max_row + 1):
        a = ws[f'A{r}'].value
        if isinstance(a, (int, float)) and 1 <= int(a) <= 31 and int(a) == a:
            d = {'date': f'{pm}-{int(a):02d}'}
            for c, k, _ in COLS:
                v = ws[f'{c}{r}'].value
                d[k] = (int(round(v)) if k in INT_KEYS else r2(v)) if isinstance(v, (int, float)) else None
            st, rm = [str(ws[f'{c}{r}'].value or '').strip() for c in ('Q', 'R')]
            if st and re.fullmatch(r'[\d.]+', st): st = ''     # บางชีทคอลัมน์ Q เป็นตัวเลขหลงมา — ไม่ใช่สถานะ
            d['status'], d['remark'] = st, rm
            if int(a) <= nd: days.append(d)
        elif str(a or '').strip().lower() == 'total': tot_row = r
        elif str(a or '').strip().lower() == 'target': tgt_row = r
        for c in 'FGHIJKLMNOPQRSTU':
            v = ws[f'{c}{r}'].value
            if isinstance(v, str) and v.strip().startswith('*'): notes.append(v.strip())
    if not any(d['total_kwh'] for d in days): return pm, 'ยังไม่มีหน่วยผลิต (ข้าม)'
    if tot_row is None: raise SystemExit(f'ชีท {ws.title} ({pm}): ไม่พบแถว Total')
    tot = {}
    for c, k, _ in COLS:
        v = ws[f'{c}{tot_row}'].value
        if isinstance(v, (int, float)):
            s = sum(d[k] or 0 for d in days)
            if abs(s - v) > (0.5 if k in INT_KEYS else 0.05 * max(1, len(days))):
                raise SystemExit(f'ชีท {ws.title} ({pm}): ผลรวมรายวัน {k} = {s:,.2f} ไม่เท่าแถว Total {v:,.2f} — ไม่นำเข้า')
            tot[k] = int(round(v)) if k in INT_KEYS else r2(v)
        else: tot[k] = r2(sum(d[k] or 0 for d in days)) if k not in INT_KEYS else sum(d[k] or 0 for d in days)
    tgt = {}
    if tgt_row:
        for c, k in (('B', 'on_peak'), ('C', 'off_peak'), ('D', 'holiday'), ('E', 'total'), ('J', 'income_thb')):
            v = ws[f'{c}{tgt_row}'].value
            if isinstance(v, (int, float)): tgt[k] = r2(v) if k == 'income_thb' else int(round(v))
    tariff = {}
    for n in notes:
        for k, pat in (('peak', r'(?<!Off )Peak\s*=\s*([\d.]+)'), ('off_peak', r'Off\s*Peak\s*=\s*([\d.]+)'), ('holiday', r'Holiday\s*=\s*([\d.]+)'), ('adder', r'Adder\s*=\s*([\d.]+)'), ('ft', r'Ft\s*=\s*([\d.-]+)')):
            mm = re.search(pat, n)
            if mm and k not in tariff: tariff[k] = float(mm.group(1))
    return pm, {'days': days, 'tot': tot, 'tgt': tgt, 'tariff': tariff, 'notes': notes}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('xlsx'); ap.add_argument('--out', default=OUT)
    ap.add_argument('--include-partial', action='store_true', help='นำเข้าเดือนที่ยังไม่จบ (มีข้อมูลไม่ครบทุกวัน และเป็นเดือนปัจจุบัน) ด้วย')
    a = ap.parse_args(); today = datetime.date.today()
    wb = openpyxl.load_workbook(a.xlsx, data_only=True); sha = hashlib.sha256(open(a.xlsx, 'rb').read()).hexdigest()
    res = []
    for ws in wb.worksheets:
        pm, r = read_sheet(ws)
        if isinstance(r, str): print(f'ชีท {ws.title}: {pm or ""} {r}'); continue
        y, mo = map(int, pm.split('-')); n_rec = sum(1 for d in r['days'] if d['total_kwh'] is not None)
        if (y, mo) >= (today.year, today.month) and n_rec < len(r['days']) and not a.include_partial:
            print(f'ชีท {ws.title}: {pm} เดือนยังไม่จบ (มีข้อมูล {n_rec}/{len(r["days"])} วัน) — ข้าม (ใช้ --include-partial ถ้าต้องการ)'); continue
        res.append((ws.title, pm, r))
    if not res: sys.exit('ไม่พบเดือนที่มีข้อมูล')
    os.makedirs(a.out, exist_ok=True)
    for title, pm, r in res:          # ตรวจผ่านทุกชีทแล้วจึงเขียน
        keys = ['date', 'on_peak_kwh', 'off_peak_kwh', 'holiday_kwh', 'total_kwh', 'remark', 'status'] + [k for _, k, _ in COLS[4:]]
        with open(os.path.join(a.out, f'psg_kwh_{pm}.csv'), 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=keys); w.writeheader()
            for d in r['days']:
                row = dict(d)
                for k in ('on_peak_kwh', 'off_peak_kwh', 'holiday_kwh'):   # ช่วงเวลาที่ไม่มีหน่วย = ว่าง (ตามรูปแบบเดิม) · Total 0 = หยุดผลิตจริง
                    if not row[k]: row[k] = ''
                row['remark'] = ' · '.join(x for x in (d['remark'], d['status'] if d['status'] and d['status'] != 'ผลิต' else '') if x)
                w.writerow({k: ('' if row.get(k) is None else row.get(k)) for k in keys})
        jp = os.path.join(a.out, f'psg_month_{pm}.json'); old = json.load(open(jp, encoding='utf-8')) if os.path.exists(jp) else {}
        t = r['tot']; mat = dict(old.get('materials') or {})
        mat.update({'pome_m3': t['pome_m3'], 'mixcake_wastewater_m3': t['mixcake_m3'], 'wastewater_total_m3': r2(t['pome_m3'] + t['mixcake_m3'])})
        j = {'_note': f'นำเข้าจากไฟล์รายงานการผลิตของฝ่ายผลิต ชีท {title} โดย scripts/import_production_xlsx.py — ค่าตามรายงานฝ่ายผลิต ยังไม่ยืนยันกับมิเตอร์/บิล กฟภ.',
             'month': pm, 'source': f'{os.path.basename(a.xlsx)} ชีท {title} (sha256 {sha[:12]})',
             'tou_windows': old.get('tou_windows') or {'on_peak': '09:00-22:00 จ.–ศ.', 'off_peak': '22:00-09:00 และ ส.–อา.', 'holiday': 'ส.–อา. และวันหยุดราชการ'},
             'report_totals': {k: t[k] for k in ('on_peak_kwh', 'off_peak_kwh', 'holiday_kwh', 'total_kwh')},
             'sold_totals': {'on_peak_kwh': t['sold_on_kwh'], 'off_peak_kwh': t['sold_off_kwh'], 'holiday_kwh': t['sold_hol_kwh'], 'total_kwh': t['sold_total_kwh']},
             'target_kwh': {k: r['tgt'][k] for k in ('on_peak', 'off_peak', 'holiday', 'total') if k in r['tgt']},
             'target_status': 'ตามรายงานฝ่ายผลิต — ยังไม่ยืนยันว่าเป็นเป้าที่อนุมัติ',
             'est_revenue_baht': t['income_thb'], 'target_revenue_baht': r['tgt'].get('income_thb'),
             'est_revenue_note': 'ประมาณการของฝ่ายผลิตจากหน่วยขาย × อัตราค่าไฟ (ยังไม่หักหน่วยที่ขายเกิน) — ไม่ใช่รายได้บัญชี',
             'tariff': r['tariff'], 'materials': mat, 'gas_total': t['gas_gen_m3'], 'gas_mixcake': t['gas_mixcake_m3'], 'gas_unit': 'm3 (ตามหัวตารางรายงาน)',
             'gen_hours': {'gen1': t['gen1_hr'], 'gen2': t['gen2_hr']}, 'plant_stop_days': sum(1 for d in r['days'] if d['status'] == 'หยุดผลิต'),
             'report_notes': r['notes']}
        json.dump(j, open(jp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f'{pm}: ผลิต {t["total_kwh"]:,} kWh · ขาย(รายงาน) {t["sold_total_kwh"]:,.0f} kWh · เป้า {r["tgt"].get("total", 0):,} · POME {t["pome_m3"]:,.1f} m³ · Mix cake {t["mixcake_m3"]:,.0f} m³ · ก๊าซ {t["gas_gen_m3"]:,.0f} m³ · Gen1/2 {t["gen1_hr"]:,.0f}/{t["gen2_hr"]:,.0f} ชม. · ค่าไฟ {r["tariff"]}')


if __name__ == '__main__':
    main()
