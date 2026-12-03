// ทดสอบหน้าปฏิบัติการ > การผลิต (รายงานฝ่ายผลิต) — รัน: node scripts/serve.js 8091 & แล้ว node tests/ui_production.js
const { chromium } = require('playwright'), assert = require('assert'), fs = require('fs'), path = require('path');
const URL = process.env.PSG_URL || 'http://127.0.0.1:8091/web/';
const S = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'snapshot.json'), 'utf8')), PR = S.production;
(async () => {
  assert.ok(PR && PR.months.length, 'snapshot ต้องมี production'); const Mo = PR.months[PR.months.length - 1];
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true }); const errs = []; let ok = 0;
  p.on('pageerror', e => errs.push(e.message));
  for (const theme of ['psg', 'dark', 'light']) {
    await p.goto(URL); await p.evaluate(t => { localStorage.setItem('psg-theme', t); sessionStorage.clear(); }, theme);
    await p.goto(URL + '#/ops'); await p.reload(); await p.waitForSelector('[data-table] table'); await p.waitForTimeout(1300);
    const vals = await p.$$eval('.kpi', a => a.map(x => [x.querySelector('.lab').textContent, x.querySelector('.val').getAttribute('aria-label')]));
    const kw = vals.find(v => v[0].startsWith('kWh ผลิต')); assert.ok(kw && kw[1].includes(Mo.kwh.toLocaleString('en-US')), 'KPI kWh ผลิต ' + theme);
    assert.ok(vals.some(v => v[0] === 'kWh ขาย (ตาม BL)'), 'ยังแสดง kWh ขายแยก'); assert.ok(!vals.some(v => /Availability/.test(v[0])), 'ไม่แสดงการ์ดที่ไม่มีข้อมูล');
    const chips = await p.$$eval('#status .chip', a => a.map(x => x.textContent)); assert.ok(chips.some(c => c.startsWith('ข้อมูลผลิต ถึง')) && chips.some(c => c.startsWith('TRCLOUD ณ')), 'ป้ายเวลาแยก'); ok++;
  }
  const n = +(await p.$eval('[data-table] .tools .note', e => e.textContent)).replace(/\D/g, ''); assert.strictEqual(n, Mo.days); ok++;
  const nd = await p.$$eval('[data-table] tbody tr', a => a.filter(r => r.textContent.includes('ไม่มีข้อมูล')).length); assert.strictEqual(nd, Mo.no_data_days.length, 'วันไม่มีข้อมูลไม่ถูกแสดงเป็นศูนย์'); ok++;
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('[data-table] button[data-x=csv]')]);
  const csv = fs.readFileSync(await dl.path(), 'utf8').trim().split(/\r\n/); assert.strictEqual(csv.length - 1, Mo.days); ok++;
  await p.click('.seg2 button:has-text("ซ่อมบำรุง")'); await p.waitForTimeout(200);
  const chips2 = await p.$$eval('#status .chip', a => a.map(x => x.textContent)); assert.ok(!chips2.some(c => c.startsWith('ข้อมูลผลิต')), 'ป้ายผลิตเฉพาะแท็บการผลิต'); ok++;
  // ตัวเลือกเดือน (ข้อมูลจริง ≥ 9 เดือน → dropdown): ครบทุกเดือน ค่าเริ่มต้นเดือนล่าสุด เปลี่ยนแล้ว KPI เปลี่ยนตาม
  const PMs = S.production.months.map(m => m.pm).sort();
  await p.click('.seg2 button:has-text("การผลิต")'); await p.waitForTimeout(600);
  if (PMs.length > 8) {
    const opts = await p.$$eval('#f-ppm option', a => a.map(o => [o.value, o.selected]));
    assert.strictEqual(opts.length, PMs.length, 'ทุกเดือนที่มีรายงาน'); assert.deepStrictEqual(opts[0], [PMs[PMs.length - 1], true], 'ค่าเริ่มต้นคือเดือนล่าสุด'); ok++;
    const m1 = S.production.months.find(m => m.pm === PMs[0]); await p.selectOption('#f-ppm', m1.pm); await p.waitForTimeout(400);
    const k1 = await p.$$eval('.kpi', a => a.map(x => [x.querySelector('.lab').textContent, x.querySelector('.val').getAttribute('aria-label')]).find(v => v[0].startsWith('kWh ผลิต')));
    assert.ok(k1[1].includes(m1.kwh.toLocaleString('en-US')), 'เปลี่ยนเดือนแล้ว KPI เปลี่ยนตาม'); ok++;
    // ภาพรวมรายเดือน: ครบทุกเดือน และผลิต ≥ ขาย
    const rows = await p.$$eval('section.card', a => { const s = a.find(x => x.textContent.includes('ภาพรวมการผลิตรายเดือน')); return s ? [...s.querySelectorAll('tbody tr')].length : -1; });
    assert.strictEqual(rows, Math.min(12, PMs.length), 'ตารางภาพรวมรายเดือน'); ok++;
  }
  // โหมดปุ่ม (≤ 8 เดือน): fixture ในหน่วยความจำ 2 เดือนล่าสุด — ไม่บันทึกลง snapshot จริง
  const F = JSON.parse(JSON.stringify(S)), keep = PMs.slice(-2); F.production.months = F.production.months.filter(m => keep.includes(m.pm)); F.production.daily = F.production.daily.filter(d => keep.includes(d.pm));
  await p.route('**/data/snapshot.json', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify(F) }));
  await p.reload(); await p.waitForSelector('[data-table] table'); await p.waitForTimeout(500);
  const tabs = await p.$$eval('.seg2[aria-label="เลือกเดือนข้อมูลผลิต"] button', a => a.map(x => [x.textContent, x.getAttribute('aria-selected')]));
  assert.strictEqual(tabs.length, 2, 'แสดงเดือนตามข้อมูลที่มี'); assert.strictEqual(tabs[1][1], 'true', 'ค่าเริ่มต้นคือเดือนล่าสุด'); ok++;
  const sub = await p.$eval('.kpi .full', e => e.textContent); assert.ok(/จาก/.test(sub), 'เทียบเดือนก่อนหน้า'); ok++;
  await p.click('.seg2[aria-label="เลือกเดือนข้อมูลผลิต"] button >> nth=0'); await p.waitForTimeout(300);
  const kw2 = await p.$$eval('.kpi', a => a.map(x => [x.querySelector('.lab').textContent, x.querySelector('.val').getAttribute('aria-label')]).find(v => v[0].startsWith('kWh ผลิต')));
  assert.ok(kw2[1].includes(F.production.months.find(m => m.pm === keep[0]).kwh.toLocaleString('en-US')), 'เปลี่ยนเดือนแล้ว KPI เปลี่ยนตาม'); ok++;
  await p.unroute('**/data/snapshot.json');
  assert.deepStrictEqual(errs, []); console.log('UI การผลิต ผ่าน', ok, 'ข้อ'); await b.close();
})().catch(e => { console.error('ไม่ผ่าน:', e.message); process.exit(1); });
