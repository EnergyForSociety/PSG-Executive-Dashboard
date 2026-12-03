"""ทดสอบข้อมูลผลิต (รายงานฝ่ายผลิต) — รัน: python3 -m unittest tests/test_production.py"""
import glob, sys, os, sys, json, shutil, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_production as BP
HEAD = 'date,on_peak_kwh,off_peak_kwh,holiday_kwh,total_kwh,remark\n'
ROWS = ['2026-11-01,,,100,100,โรงงานปาล์มหยุดผลิต', '2026-11-02,60,40,,100,แคทแก้ไข ZA error code G.2', '2026-11-03,,,,,']  # 1 พ.ย. 69 = อาทิตย์


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
    def tearDown(self): shutil.rmtree(self.d)
    def write(self, rows=ROWS, totals=None, bio=None):
        open(os.path.join(self.d, 'psg_kwh_2026-11.csv'), 'w', encoding='utf-8').write(HEAD + '\n'.join(rows) + '\n')
        json.dump({'report_totals': totals or {'on_peak_kwh': 60, 'off_peak_kwh': 40, 'holiday_kwh': 100, 'total_kwh': 200}, 'target_kwh': {'total': 400},
                   'materials': {'pome_m3': 10, 'mixcake_wastewater_m3': 5, 'wastewater_total_m3': 15}, 'gas_total': 100, 'est_revenue_baht': 600},
                  open(os.path.join(self.d, 'psg_month_2026-11.json'), 'w', encoding='utf-8'))
        if bio: open(os.path.join(self.d, 'psg_biogas_daily.csv'), 'w', encoding='utf-8').write(bio)
    def test_totals_and_kpis(self):
        self.write(); P = BP.build({'prod': [{'pm': '2026-11', 'kwh': None}]}, self.d); m = P['months'][0]
        self.assertEqual((m['kwh'], m['on'], m['off'], m['hol']), (200, 60, 40, 100))
        self.assertEqual(m['pct_target'], 50.0); self.assertEqual(m['est_revenue'], 60000); self.assertEqual(m['kwh_per_gas'], 2.0)
    def test_missing_day_not_zero_and_not_in_average(self):
        self.write(); m = BP.build(None, self.d)['months'][0]
        self.assertEqual(m['no_data_days'], ['2026-11-03']); self.assertEqual(m['days_recorded'], 2); self.assertEqual(m['avg_day'], 100)
    def test_row_sum_mismatch_stops(self):
        self.write(rows=['2026-11-01,,,100,101,']);
        with self.assertRaises(SystemExit): BP.build(None, self.d)
    def test_report_total_mismatch_stops(self):
        self.write(totals={'total_kwh': 999});
        with self.assertRaises(SystemExit): BP.build(None, self.d)
    def test_holiday_weekend_check_and_flags(self):
        self.write(); P = BP.build(None, self.d)
        self.assertTrue(any(c['level'] == 'pass' and 'เสาร์–อาทิตย์' in c['msg'] for c in P['checks']))
        d = {x['date']: x for x in P['daily']}
        self.assertTrue(d['2026-11-01']['palm_stop']); self.assertTrue(d['2026-11-02']['gen_issue'])
    def test_biogas_cross_check(self):
        self.write(bio='date,gen1_kwh,gen2_kwh,total_gen_kwh,use_kwh,source\n2026-11-02,40,60,100,5,x\n')
        P = BP.build(None, self.d); self.assertTrue(any(c['level'] == 'pass' and '2026-11-02' in c['msg'] for c in P['checks']))
    def test_no_bl_comparison_flagged(self):
        self.write(); P = BP.build({'prod': []}, self.d)
        self.assertIsNone(P['months'][0]['kwh_sold_bl']); self.assertTrue(any('ยังไม่มี kWh ขายตาม BL' in c['msg'] for c in P['checks']))

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, 'intake', 'production', 'psg_kwh_2026-11.csv')), 'ไม่มีข้อมูลจริง')
    def test_real_november(self):
        P = BP.build(None); m = next(x for x in P['months'] if x['pm'] == '2026-11')
        self.assertEqual((m['kwh'], m['on'], m['off'], m['hol'], m['target']), (869003, 459169, 223533, 186301, 899000))
        # ไฟล์รายงานผลิต (Excel) ระบุ 29 พ.ย. = หยุดผลิต (0 kWh จริง) ไม่ใช่ไม่มีข้อมูล
        self.assertEqual(m['no_data_days'], []); d29 = next(d for d in P['daily'] if d['date'] == '2026-11-29')
        self.assertEqual((d29['total_kwh'], d29['plant_stop']), (0, True))

    @unittest.skipUnless(glob.glob(os.path.join(ROOT, 'om', 'PSG_production_*.xlsx')), 'ไม่มีไฟล์รายงานผลิต')
    def test_import_xlsx(self):
        import subprocess, tempfile, csv
        xl = sorted(glob.glob(os.path.join(ROOT, 'om', 'PSG_production_*.xlsx')))[-1]
        with tempfile.TemporaryDirectory() as td:
            out = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'import_production_xlsx.py'), xl, '--out', td], capture_output=True, text=True, check=True).stdout
            self.assertIn('เดือนยังไม่จบ', out)                       # เดือนปัจจุบันที่ยังไม่ครบไม่ถูกนำเข้าโดยค่าเริ่มต้น
            P = BP.build(None, prod_dir=td)
            for m in P['months']:                                     # ผลรวมรายวัน = แถว Total (build หยุดถ้าไม่เท่า) และขายไม่เกินผลิต
                self.assertLessEqual(m['sold_report'], m['kwh'])
                self.assertEqual(sum(d['total_kwh'] or 0 for d in P['daily'] if d['pm'] == m['pm']), m['kwh'])
            self.assertTrue(all(d['plant_stop'] for d in P['daily'] if d['total_kwh'] == 0 and d['status'] == 'หยุดผลิต'))

if __name__ == '__main__': unittest.main()
