"""นำเข้ารายงานการเงินที่ฝ่ายบัญชีนำเสนอ CEO (Excel ชีท PL) → intake/mgmt_report.json

ใช้:  python3 scripts/import_mgmt_report.py <ไฟล์ .xlsx> [--year 2026]

ผลที่ได้
- pl: ทุกบรรทัดของ PL รายเดือน ทั้งปีปัจจุบันและปีก่อน (คอลัมน์เดือนที่หัวเป็น Jan..Dec = ปี --year, หัวเป็นวันที่ = ปีตามวันที่)
      → หน้า การเงิน > Financial Summary (มุมมอง CEO) ใช้ชุดนี้โดยตรง
- use.tax: ภาษีเงินได้ (ใน TRCLOUD บัญชี 6001000 ไม่มีรายการ — บันทึกในโปรแกรม Express) → เติมเข้า P&L จาก Ledger
- compare: บรรทัดหลักไว้เทียบกับ P&L จาก Ledger ในหน้าสถานะข้อมูล
- notes: หมายเหตุอธิบายผลการดำเนินงานท้ายชีท

ไฟล์ปลายทางอยู่ใน intake/ (ไม่ขึ้น Git) · เก็บชื่อไฟล์ ชีท เซลล์ และ sha256 เพื่อสอบย้อนได้
"""
import sys, os, json, hashlib, argparse, datetime
import openpyxl

MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
# บรรทัดในชีท PL → คีย์ภายใน (ชื่อแถวตามไฟล์บัญชี)
LINES = {'Sales': 'sales', 'Other Income': 'other', 'Total Income': 'income', 'Cost of Goods Sold': 'cogs', 'Gross Margin': 'gm',
         'Selling Expenses': 'sell', 'Salary and Employee Benefits': 'salary', 'Rental': 'rental', 'Repair and Maintenance': 'rm',
         'Utilities': 'util', 'Professional Fee': 'prof', 'Insurance': 'ins', 'Taxes and Dues': 'taxdues', 'Others': 'others',
         'Selling and Admin Exp.': 'sga', 'EBITDA': 'ebitda', 'Provision for Expenses': 'prov', 'Depreciation': 'dep', 'EBIT': 'ebit',
         'Interest Expenses': 'int', 'EBT': 'ebt', 'Corporate Tax': 'tax', 'Net Income': 'np', 'หน่วยขายไฟ': 'kwh'}
COMPARE = {'sales': 'rev_sales', 'other': 'rev_other', 'ebitda': 'ebitda', 'dep': 'dep', 'int': 'int', 'ebt': 'ebt', 'np': 'np'}
REQUIRED = ['Total Income', 'Cost of Goods Sold', 'Selling and Admin Exp.', 'EBITDA', 'EBT', 'Net Income', 'Corporate Tax']


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('xlsx'); ap.add_argument('--year', default='2026')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(__file__), '..', 'intake', 'mgmt_report.json'))
    a = ap.parse_args()
    wb = openpyxl.load_workbook(a.xlsx, data_only=True); ws = wb['PL']
    hrow, cols = None, {}
    for row in ws.iter_rows(min_row=1, max_row=15):
        c = {}
        for x in row:
            if x.value in MON: c[x.column] = f'{a.year}-{MON.index(x.value) + 1:02d}'
            elif isinstance(x.value, datetime.datetime): c[x.column] = x.value.strftime('%Y-%m')
        if sum(1 for v in c.values() if v.startswith(a.year)) == 12: hrow, cols = row[0].row, c; break
    if not hrow: sys.exit('ไม่พบแถวหัวตาราง Jan–Dec ในชีท PL')
    pl, cells, found, notes = {}, {}, set(), []
    for row in ws.iter_rows(min_row=hrow + 1):
        lab = next((x for x in row[:3] if isinstance(x.value, str) and x.value.strip()), None)
        if not lab: continue
        name = lab.value.strip()
        nums = [x for x in row if x.column in cols and isinstance(x.value, (int, float))]
        if name in LINES and name not in found:
            found.add(name); k = LINES[name]; pl[k] = {}; cells[k] = {'label': name, 'row': lab.row}
            for x in nums: pl[k][cols[x.column]] = round(float(x.value), 2)
        elif not nums and len(name) > 25 and name not in LINES:   # หมายเหตุอธิบายท้ายชีท
            notes.append({'text': name, 'cell': lab.coordinate})
    miss = [k for k in REQUIRED if k not in found]
    if miss: sys.exit('ไม่พบแถวที่จำเป็นในชีท PL: ' + ', '.join(miss))
    # เดือนที่มีรายงานแล้ว = เดือนที่รายได้รวมไม่เป็นศูนย์
    months = sorted(m for m, v in pl['income'].items() if v)
    for m in months:   # ตรวจสมการของรายงานเอง — ไม่แก้ตัวเลข เพียงแจ้ง
        gm = pl['income'][m] - pl['cogs'].get(m, 0)
        if abs(gm - pl['gm'].get(m, 0)) > 1: print(f'เตือน {m}: Gross Margin ในไฟล์ไม่เท่ารายได้รวม − ต้นทุนขาย')
    out = {'source': {'file': os.path.basename(a.xlsx), 'sha256': hashlib.sha256(open(a.xlsx, 'rb').read()).hexdigest(), 'sheet': 'PL',
                      'imported_at': datetime.datetime.now().isoformat(timespec='seconds'),
                      'note': 'รายงานฝ่ายบัญชีนำเสนอ CEO (ข้อมูลจาก TRCLOUD + โปรแกรม Express + Adj for Management)'},
           'year': a.year, 'months': months, 'pl': pl, 'rows': cells, 'notes': notes,
           'use': {'tax': {'label': 'Corporate Tax', 'months': {m: {'baht': v} for m, v in pl['tax'].items() if m.startswith(a.year)}}},
           'compare': {COMPARE[k]: {'label': cells[k]['label'], 'months': {m: {'baht': v} for m, v in pl[k].items() if m.startswith(a.year)}}
                       for k in COMPARE if k in pl}}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('บันทึก', os.path.abspath(a.out))
    print('เดือนที่มีรายงาน:', months[0], '–', months[-1], f'({len(months)} เดือน)', '· บรรทัด', len(pl), '· หมายเหตุ', len(notes))
    print('ภาษีเงินได้ตามรายงานบัญชี:', {m: v for m, v in pl['tax'].items() if v and m.startswith(a.year)})


if __name__ == '__main__':
    main()
