"""นำเข้ารายงานการเงินที่ฝ่ายบัญชีนำเสนอ CEO (Excel ชีท PL) → intake/mgmt_report.json

ใช้:  python3 scripts/import_mgmt_report.py <ไฟล์ .xlsx> [--year 2026]

สิ่งที่นำไปใช้ใน Dashboard (ตามที่ผู้ใช้กำหนด 2 ธ.ค. 2569 — ยึดรายงานบัญชีที่นำเสนอ CEO):
- ภาษีเงินได้นิติบุคคล (แถว "Corporate Tax") — ใน TRCLOUD บัญชี 6001000 ไม่มีรายการ (บัญชีบันทึกจากโปรแกรม Express)
สิ่งที่เก็บไว้เทียบเท่านั้น (ไม่แทนตัวเลข Ledger): Sales, Total Income, EBITDA, EBT, Net Income
→ build_snapshot.py รายงานผลเทียบเป็น PASS/WARN ในหน้าสถานะข้อมูล

ไฟล์ปลายทางอยู่ใน intake/ (ไม่ขึ้น Git) · เก็บชื่อไฟล์ ชีท เซลล์ และ sha256 เพื่อสอบย้อนได้
"""
import sys, os, json, hashlib, argparse, datetime
import openpyxl

MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
USE = {'Corporate Tax': 'tax'}
COMPARE = {'Sales': 'rev_sales', 'Other Income': 'rev_other', 'EBITDA': 'ebitda', 'Depreciation': 'dep',
           'Interest Expenses': 'int', 'EBT': 'ebt', 'Net Income': 'np'}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('xlsx'); ap.add_argument('--year', default='2026')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(__file__), '..', 'intake', 'mgmt_report.json'))
    a = ap.parse_args()
    wb = openpyxl.load_workbook(a.xlsx, data_only=True); ws = wb['PL']
    hdr = None
    for row in ws.iter_rows(min_row=1, max_row=15):
        cols = {c.value: c.column for c in row if c.value in MON}
        if len(cols) == 12: hdr = (row[0].row, cols); break
    if not hdr: sys.exit('ไม่พบแถวหัวตาราง Jan–Dec ในชีท PL')
    hrow, cols = hdr
    out = {'source': {'file': os.path.basename(a.xlsx), 'sha256': hashlib.sha256(open(a.xlsx, 'rb').read()).hexdigest(),
                      'sheet': 'PL', 'imported_at': datetime.datetime.now().isoformat(timespec='seconds'),
                      'note': 'รายงานฝ่ายบัญชีนำเสนอ CEO (ข้อมูลจาก TRCLOUD + โปรแกรม Express + Adj for Management)'},
           'use': {}, 'compare': {}}
    found = set()
    for row in ws.iter_rows(min_row=hrow + 1):
        lab = next((c for c in row[:3] if isinstance(c.value, str) and c.value.strip()), None)
        if not lab: continue
        name = lab.value.strip()
        tgt = ('use', USE[name]) if name in USE else ('compare', COMPARE[name]) if name in COMPARE else None
        if not tgt or name in found: continue
        found.add(name); vals = {}
        for i, m in enumerate(MON):
            c = ws.cell(row=lab.row, column=cols[m]); v = c.value
            if isinstance(v, (int, float)): vals[f'{a.year}-{i + 1:02d}'] = {'baht': round(float(v), 2), 'cell': c.coordinate}
        out[tgt[0]][tgt[1]] = {'label': name, 'months': vals}
    miss = [k for k in list(USE) + list(COMPARE) if k not in found]
    if 'Corporate Tax' in miss: sys.exit('ไม่พบแถว Corporate Tax ในชีท PL')
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    t = out['use']['tax']['months']
    print('บันทึก', os.path.abspath(a.out))
    print('ภาษีเงินได้ตามรายงานบัญชี:', {m: v['baht'] for m, v in t.items() if v['baht']}, '· ไม่พบแถว:', miss or '-')


if __name__ == '__main__':
    main()
