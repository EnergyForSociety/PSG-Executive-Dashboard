// ทดสอบ Financial Summary (หน้าการเงิน มุมมอง CEO) — รัน: node scripts/serve.js 8091 & แล้ว node tests/ui_finsummary.js
const { chromium } = require('playwright'), assert = require('assert'), fs = require('fs'), path = require('path');
const URL = process.env.PSG_URL || 'http://127.0.0.1:8091/web/';
const S = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'snapshot.json'), 'utf8')), G = S.mgmt;
const mb = x => x < 0 ? `(${(-x / 1e6).toFixed(2)})` : (x / 1e6).toFixed(2);
(async () => {
  // ปีปัจจุบันต้องมาจาก TRCLOUD (Ledger) เท่านั้น · ไฟล์บัญชีใช้เฉพาะปีก่อน
  const LM = S.meta.pnl_months, L = S.pnl.lines, MS = LM, m = MS[MS.length - 1];
  const v = (k, x) => ({ income: L.rev_sales[x] + L.rev_other[x], ebitda: L.ebitda[x], np: L.np[x] }[k]) / 100;
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1440, height: 1200 } }); const errs = []; let ok = 0;
  p.on('pageerror', e => errs.push(e.message));
  for (const theme of ['psg', 'dark', 'light']) {
    await p.goto(URL); await p.evaluate(t => { localStorage.setItem('psg-theme', t); sessionStorage.clear(); }, theme);
    await p.goto(URL + '#/fin'); await p.reload(); await p.waitForSelector('.fs-hero'); await p.waitForTimeout(1400);   // รอ count-up จบ
    const cards = await p.$$eval('.fs-hero .kpi .v', a => a.map(x => x.textContent));
    const kw = (S.prod.find(x => x.pm === m) || {}).kwh, sales = L.rev_sales[m] / 100;
    assert.deepStrictEqual(cards, [mb(v('income', m)), mb(v('ebitda', m)), mb(v('np', m)), kw ? kw.toLocaleString('en-US') : 'N/A', mb(sales)], '5 การ์ด (รวมปริมาณขาย/ยอดขาย) ตรง TRCLOUD ' + theme); ok++;
  }
  assert.strictEqual(await p.$$eval('.fs-t', a => a.length), 3, 'มี 3 ตาราง YoY/MoM/YTD'); ok++;
  // animation: ตัวเลขการ์ดนับขึ้น (count-up) เหมือนหน้าอื่น และการ์ดมี animation เข้า
  await p.reload(); await p.waitForSelector('.fs-hero .kpi .v'); await p.waitForTimeout(150);
  const mid = await p.$$eval('.fs-hero .kpi .v', a => a.map(x => x.textContent)); await p.waitForTimeout(1300);
  const fin = await p.$$eval('.fs-hero .kpi .v', a => a.map(x => x.textContent));
  assert.ok(mid.some((x, i) => x !== fin[i]), 'ตัวเลขการ์ดต้องนับขึ้น'); assert.strictEqual(await p.$$eval('.fs-hero [data-cu]', a => a.length) >= 5, true);
  assert.notStrictEqual(await p.$eval('.fs-hero .grid > .card:nth-child(5)', e => getComputedStyle(e).animationName), 'none', 'การ์ดมี animation เข้า'); ok++;
  const ytdNp = MS.filter(x => x <= m).reduce((s, x) => s + v('np', x), 0);
  const t3 = await p.$$eval('.fs-t:nth-of-type(3) tbody tr', a => a.map(r => [...r.cells].map(c => c.textContent)));
  assert.strictEqual(t3.find(r => r[0] === 'Net Income')[1], mb(ytdNp), 'YTD Net Income = ผลรวมรายเดือนจากรายงาน'); ok++;
  const opts = await p.$$eval('#f-fsm option', a => a.map(o => o.value)); assert.strictEqual(opts.length, MS.length, 'เลือกได้ทุกเดือนที่มีรายงาน'); ok++;
  const m2 = MS[MS.length - 2]; await p.selectOption('#f-fsm', m2); await p.waitForTimeout(1400);
  assert.strictEqual(await p.$eval('.fs-hero .kpi .v', e => e.textContent), mb(v('income', m2)), 'เปลี่ยนเดือนแล้วตัวเลขเปลี่ยน'); ok++;
  const hero = await p.$eval('.fs-hero', e => e.textContent); assert.ok(hero.includes('TRCLOUD'), 'ระบุแหล่งข้อมูล'); ok++;
  if (G) { const py = String(+m2.slice(0, 4) - 1) + m2.slice(4), t1 = await p.$$eval('.fs-t:nth-of-type(1) tbody tr', a => a.map(r => [...r.cells].map(c => c.textContent)));
    const exp = G.pl.income[py] / 100, cell = t1.find(r => r[0] === 'Income')[2], f = x => (x / 1e6).toFixed(2);
    assert.strictEqual(cell, f(exp), 'ปีก่อนใช้ไฟล์บัญชี'); assert.ok(hero.includes('*'), 'ทำเครื่องหมายปีที่มาจากไฟล์บัญชี'); ok++; }
  // สีไฮไลต์: + เขียว / − แดง ทุกบรรทัด (รวมต้นทุน)
  // ต้นทุน (COGS, SG&A, ค่าซ่อม) ที่เพิ่มขึ้น = ส้ม
  const rowsC = await p.$$eval('.fs-t tbody tr', a => a.map(r => [r.cells[0].textContent, r.cells[r.cells.length - 1].textContent.trim(), r.cells[r.cells.length - 1].className]));
  for (const [lab, t, c] of rowsC) { const cost = lab === 'COGS' || lab === 'SG&A';
    if (/\+/.test(t)) assert.ok(cost ? /fs-warn/.test(c) : /fs-up/.test(c), (cost ? 'ต้นทุนเพิ่มต้องส้ม: ' : 'บวกต้องเขียว: ') + lab + ' ' + t);
    else if (/\d/.test(t)) assert.ok(/fs-dn/.test(c), 'ลบต้องแดง: ' + lab + ' ' + t); }
  const pills = await p.$$eval('.fs-ex', a => a.map(x => [x.querySelector('b').textContent, x.querySelector('.fs-pill').textContent, x.querySelector('.fs-pill').className]));
  for (const [lab, t, c] of pills) { const cost = /ต้นทุน|ค่าใช้จ่าย|ค่าซ่อม/.test(lab);
    if (/\+/.test(t)) assert.ok(cost ? /warn/.test(c) : /ok/.test(c), lab + ' ' + t); else if (/\d/.test(t)) assert.ok(/bad/.test(c), lab + ' ' + t); }
  ok++;
  // แท็บ YTD งวดบัญชี: คอลัมน์ทุกเดือน ม.ค. → เดือนล่าสุด + YTD
  await p.goto(URL + '#/fin'); await p.waitForTimeout(300); await p.click('#ptabs [role=tab]:has-text("YTD งวดบัญชี")'); await p.waitForTimeout(500);
  const Y = MS[MS.length - 1].slice(0, 4), YM = MS.filter(x => x.startsWith(Y));
  const hd = await p.$$eval('.ytd-t:not(.ytd-acc) thead th', a => a.map(x => x.textContent)); assert.strictEqual(hd.length, YM.length + 2, 'คอลัมน์ทุกเดือน + YTD'); assert.strictEqual(hd[hd.length - 1], 'YTD');
  const incRow = await p.$$eval('.ytd-t:not(.ytd-acc) tbody tr', a => a.map(r => [...r.cells].map(c => c.textContent)).find(r => r[0].startsWith('Income')));
  const incY = YM.reduce((t, x) => t + L.rev_sales[x] + L.rev_other[x], 0) / 100; assert.strictEqual(incRow[incRow.length - 1], Math.round(incY).toLocaleString('en-US'), 'Income YTD = ผลรวมรายเดือน'); ok++;
  const ah = await p.$$eval('.ytd-acc thead th', a => a.map(x => x.textContent.replace(/[▲▼]/g, '').trim())); assert.ok(YM.every((x, i) => ah[2 + i]) && ah.includes('YTD'), 'ตารางบัญชีมีคอลัมน์รายเดือน');
  assert.ok(await p.$eval('.filterbar', e => e.hidden), 'แท็บ YTD ไม่ใช้ตัวเลือกงวด'); ok++;
  await p.click('#ptabs [role=tab]:has-text("Financial Summary")'); await p.waitForTimeout(300);
  // แท็บ Financial Summary / Management P&L
  const tabs = await p.$$eval('#ptabs [role=tab]', a => a.map(x => [x.textContent, x.getAttribute('aria-selected')]));
  assert.deepStrictEqual(tabs, [['Financial Summary', 'true'], ['Management P&L', 'false'], ['YTD งวดบัญชี', 'false']], 'มี 3 แท็บ');
  assert.ok(await p.$eval('.filterbar', e => e.hidden), 'แท็บ Summary ไม่แสดงตัวเลือกงวดบัญชี (มีตัวเลือกเดือนของตัวเอง)'); ok++;
  await p.click('#ptabs [role=tab]:has-text("Management P&L")'); await p.waitForTimeout(400);
  assert.strictEqual(await p.$$eval('.fs-hero', a => a.length), 0); assert.ok(!(await p.$eval('.filterbar', e => e.hidden)), 'แท็บ P&L มีตัวเลือกงวดบัญชี');
  assert.ok((await p.$eval('#main', e => e.textContent)).includes('Management P&L จาก Ledger'), 'แสดง P&L'); ok++;
  await p.reload(); await p.waitForTimeout(800);
  assert.strictEqual(await p.$eval('#ptabs [aria-selected=true]', e => e.textContent), 'Management P&L', 'จำแท็บไว้ใน session'); ok++;
  await p.goto(URL + '#/ops'); await p.waitForTimeout(400); assert.strictEqual(await p.$eval('#ptabs', e => e.innerHTML), '', 'แท็บการเงินไม่โผล่หน้าอื่น'); ok++;
  assert.deepStrictEqual(errs, []); console.log('UI Financial Summary ผ่าน', ok, 'ข้อ'); await b.close();
})().catch(e => { console.error('ไม่ผ่าน:', e.message); process.exit(1); });
