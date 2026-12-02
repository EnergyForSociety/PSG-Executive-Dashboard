// ทดสอบหน้ากลยุทธ์ — รัน: node scripts/serve.js 8091 & แล้ว node tests/ui_strategy.js
const { chromium } = require('playwright'), assert = require('assert'), fs = require('fs'), path = require('path');
const URL = process.env.PSG_URL || 'http://127.0.0.1:8091/web/';
const S = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'snapshot.json'), 'utf8')), L = S.pnl.lines, ms = S.meta.pnl_months;
(async () => {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1440, height: 1000 } }); const errs = []; let ok = 0;
  p.on('pageerror', e => errs.push(e.message));
  await p.goto(URL); await p.evaluate(() => sessionStorage.clear()); await p.goto(URL + '#/strat'); await p.reload(); await p.waitForTimeout(1200);
  const K = await p.$$eval('.kpi', a => a.map(x => [x.querySelector('.lab').textContent, x.querySelector('.val').textContent.trim(), (x.querySelector('.full') || {}).textContent || '']));
  assert.ok(!K.some(k => /Lifetime/.test(k[0])), 'เอาการ์ด CLV ออก'); ok++;
  const km = ms.filter(m => L.rm[m] && (S.prod.find(x => x.pm === m) || {}).kwh), kwh = km.reduce((t, m) => t + S.prod.find(x => x.pm === m).kwh, 0);
  const exp = (km.reduce((t, m) => t + L.rm[m], 0) / 100 / kwh).toFixed(2), rk = K.find(k => k[0] === 'ค่าซ่อมบำรุงต่อ kWh ขาย');
  assert.ok(rk && rk[1].startsWith(exp), 'ค่าซ่อมต่อ kWh = ' + exp + ' ได้ ' + (rk && rk[1])); ok++;
  if (S.mgmt) { const py = String(+ms[0].slice(0, 4) - 1), a = ms.reduce((t, m) => t + L.rev_sales[m] + L.rev_other[m], 0), bb = ms.reduce((t, m) => t + S.mgmt.pl.income[py + m.slice(4)], 0);
    const y = K.find(k => /YoY/.test(k[0])); assert.ok(y && y[1].includes(((a - bb) / Math.abs(bb) * 100).toFixed(1)), 'YoY รายได้รวม'); assert.ok(y[2].includes('ไฟล์บัญชี'), 'ระบุแหล่งปีก่อน'); ok++; }
  const units = await p.$$eval('.bar-row .num', a => a.map(x => x.textContent)); assert.ok(units.every(u => /ล้านบาท$/.test(u)), 'ทุกแถวหน่วยล้านบาท ' + units); ok++;
  // ต้นทุนวัตถุดิบต่อ kWh: ผลรวมหมวด (น้ำเสีย/เค้ก/ขนส่ง) ÷ kWh เดือนล่าสุดที่มี kWh
  const by = {}; S.mat_lines.forEach(x => { by[x.cat + x.ym] = (by[x.cat + x.ym] || 0) + x.net / 100; });
  const last = km[km.length - 1], feed = ['wastewater', 'cake', 'transport'].reduce((t, c) => t + (by[c + last] || 0), 0) / S.prod.find(x => x.pm === last).kwh;
  const tips = await p.$$eval('section.card', a => { const sec = a.find(x => x.textContent.includes('ต้นทุนวัตถุดิบต่อ kWh ขาย')); return sec ? [...sec.querySelectorAll('[data-tip]')].map(x => x.dataset.tip) : []; });
  assert.strictEqual(tips.length, km.length, 'กราฟหนึ่งแท่งต่อเดือนที่มี kWh'); assert.ok(tips[tips.length - 1].includes(feed.toFixed(3)), 'ต้นทุนวัตถุดิบต่อ kWh ล่าสุด ' + feed.toFixed(3)); ok++;
  const ins = await p.$$eval('.insight h3', a => a.map(x => x.textContent)); assert.ok(ins.some(t => t.startsWith('น้ำเสีย')) && ins.some(t => t.startsWith('ค่าขนส่ง')) && ins.some(t => /O&M/.test(t)), 'มีข้อสังเกตน้ำเสีย/ขนส่ง/O&M'); ok++;
  if (S.production) { const rows = await p.$$eval('section.card', a => { const sec = a.find(x => x.textContent.includes('ประสิทธิภาพการผลิตจากวัตถุดิบ')); return sec ? sec.querySelectorAll('tbody tr').length : -1; });
    assert.strictEqual(rows, S.production.months.length, 'ตารางประสิทธิภาพครบทุกเดือนที่มีรายงานผลิต'); ok++; }
  assert.deepStrictEqual(errs, []); console.log('UI กลยุทธ์ ผ่าน', ok, 'ข้อ'); await b.close();
})().catch(e => { console.error('ไม่ผ่าน:', e.message); process.exit(1); });
