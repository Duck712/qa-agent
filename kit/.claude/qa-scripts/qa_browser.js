// Mở Chrome / Edge cho script Playwright bằng HỒ SƠ CỐ ĐỊNH, thay cho chromium.launch().
// Vì sao: trên Windows, Chrome / Edge mở lặp lại bằng hồ sơ tạm (kể cả chạy ẩn) có thể ghi mỗi lần một lần đăng nhập
// sai (Security 4625) → dồn đủ ngưỡng thì khoá tài khoản Windows.
//
// Dùng:
//   const qa = require('<dự án>/.claude/qa-scripts/qa_browser.js');
//   const b = await qa.launch({ channel: 'chrome', headless: true });   // thay chromium.launch(...)
//   const c = await b.newContext({ viewport: { width: 1440, height: 900 } });
//   const p = await c.newPage();  ...  await b.close();
//
// Khác chromium.launch():
//   - Mỗi newContext() là một cửa sổ trình duyệt riêng, giữ một ô hồ sơ p0..p5 (cookie tách nhau — dùng được cho 2 vai).
//   - Hết ô → báo lỗi và dừng, KHÔNG quay về hồ sơ tạm. Đóng context / browser để trả ô.
//   - Trước khi dùng một ô: xoá cookie, storage, cache của lượt trước. Không nhận tuỳ chọn storageState.
//   - Ô mới tạo lần đầu vẫn có thể ghi 1 lần đăng nhập sai; tối đa 6 ô nên không tự chạm ngưỡng 10.
// Biến môi trường: QA_PLAYWRIGHT = đường dẫn gói playwright-core; QA_PROFILE_ROOT = nơi để hồ sơ.
'use strict';
const fs = require('fs'), os = require('os'), path = require('path');

const SLOTS = 6;
const KEEP = ['Preferences', 'Secure Preferences'];

function findPlaywright() {
  if (process.env.QA_PLAYWRIGHT) return require(process.env.QA_PLAYWRIGHT);
  for (const name of ['playwright-core', 'playwright']) {
    try { return require(require.resolve(name, { paths: [process.cwd()] })); } catch (e) {}
  }
  const cache = process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'npm-cache') : path.join(os.homedir(), '.npm');
  const root = path.join(cache, '_npx'), found = [];
  for (const d of fs.existsSync(root) ? fs.readdirSync(root) : []) {
    const p = path.join(root, d, 'node_modules', 'playwright-core');
    try { found.push({ p, v: JSON.parse(fs.readFileSync(path.join(p, 'package.json'), 'utf8')).version }); } catch (e) {}
  }
  if (!found.length) throw new Error('qa_browser: không thấy playwright-core (đặt QA_PLAYWRIGHT = đường dẫn gói)');
  found.sort((a, b) => a.v.localeCompare(b.v, 'en', { numeric: true }));
  return require(found[found.length - 1].p);
}

const alive = pid => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };

// Giữ một ô: file slot.lock ghi pid; pid đã chết = khoá bỏ quên.
function takeSlot(channel) {
  const base = process.env.QA_PROFILE_ROOT ||
    path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), '.cache'), 'qa-agent', 'browser-profile');
  const root = path.join(base, channel);
  for (let i = 0; i < SLOTS; i++) {
    const dir = path.join(root, 'p' + i), lock = path.join(dir, 'slot.lock');
    fs.mkdirSync(dir, { recursive: true });
    for (let k = 0; k < 2; k++) {
      try {
        fs.writeFileSync(lock, String(process.pid), { flag: 'wx' });
        return { dir, release: () => fs.rmSync(lock, { force: true }) };
      } catch (e) {
        if (e.code !== 'EEXIST') throw e;
        let old = 0;
        try { old = Number(fs.readFileSync(lock, 'utf8').trim()) || 0; } catch (e2) {}
        if (old && alive(old)) break;
        fs.rmSync(lock, { force: true });
      }
    }
  }
  throw new Error(`qa_browser: cả ${SLOTS} ô hồ sơ trong ${root} đang bận — đóng bớt context / lượt chạy rồi chạy lại`);
}

// Xoá dữ liệu lượt trước; giữ Local State (ở gốc hồ sơ) và Preferences để trình duyệt không kiểm lại tài khoản Windows.
function cleanSlot(dir) {
  const prof = path.join(dir, 'Default');
  if (!fs.existsSync(prof)) return;
  for (const n of fs.readdirSync(prof)) {
    if (!KEEP.includes(n)) fs.rmSync(path.join(prof, n), { recursive: true, force: true, maxRetries: 3 });
  }
}

async function launch(options = {}) {
  const chromium = options.chromium || findPlaywright().chromium;
  const base = Object.assign({}, options);
  delete base.chromium;
  const open = new Set();

  async function newContext(ctxOptions = {}) {
    if (ctxOptions.storageState) throw new Error('qa_browser: không nhận storageState — đăng nhập trong script');
    const slot = takeSlot(base.channel || 'chromium');
    let ctx;
    try {
      cleanSlot(slot.dir);
      ctx = await chromium.launchPersistentContext(slot.dir, Object.assign({}, base, ctxOptions));
    } catch (e) {
      slot.release();
      throw e;
    }
    open.add(ctx);
    ctx.on('close', () => { open.delete(ctx); slot.release(); });
    return ctx;
  }

  return {
    newContext,
    async newPage(ctxOptions) {
      const ctx = await newContext(ctxOptions);
      const page = ctx.pages()[0] || await ctx.newPage();
      page.on('close', () => ctx.close().catch(() => {}));
      return page;
    },
    contexts: () => [...open],
    async close() { await Promise.all([...open].map(c => c.close())); },
  };
}

module.exports = { launch };
