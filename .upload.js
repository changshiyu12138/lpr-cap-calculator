// 通过 GitHub Contents API 上传文件，绕开 git push（github.com 域名在本机超时）
const { execSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const OWNER = 'changshiyu12138';
const REPO = 'lpr-cap-calculator';
const ROOT = __dirname;

const token = execSync('gh auth token', { encoding: 'utf8' }).trim();
if (!token) { console.error('no token'); process.exit(1); }

const API = 'https://api.github.com';

async function api(method, p, body) {
  const res = await fetch(`${API}${p}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'lpr-uploader',
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let json = null;
  try { json = JSON.parse(text); } catch { }
  return { status: res.status, json, text };
}

function walk(dir, base = '') {
  const out = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === '.git' || e.name === '__pycache__' || e.name === '.gitignore') continue;
    const rel = base ? `${base}/${e.name}` : e.name;
    const full = path.join(dir, e.name);
    if (e.isDirectory()) out.push(...walk(full, rel));
    else out.push({ rel, full });
  }
  return out;
}

(async () => {
  // 1) 确认仓库与默认分支
  const repo = await api('GET', `/repos/${OWNER}/${REPO}`);
  if (repo.status !== 200) { console.error('repo error', repo.status, repo.text.slice(0, 200)); process.exit(1); }
  const branch = repo.json.default_branch || 'main';
  console.log('repo:', repo.json.full_name, '| private:', repo.json.private, '| branch:', branch);

  // 2) 取现有 HEAD（可能为空仓库）
  let headSha = null;
  const ref = await api('GET', `/repos/${OWNER}/${REPO}/git/ref/heads/${branch}`);
  if (ref.status === 200) headSha = ref.json.object.sha;
  console.log('head:', headSha || '(empty)');

  const files = walk(ROOT);
  console.log('files to upload:', files.length);

  // 3) 逐个上传
  let ok = 0, fail = 0;
  for (const f of files) {
    const content = fs.readFileSync(f.full).toString('base64');
    const body = { message: `add ${f.rel}`, content, branch };
    if (headSha) body.sha = undefined; // 覆盖式新增，由 API 自行判断
    // 先查文件是否已存在（拿 sha）
    const exist = await api('GET', `/repos/${OWNER}/${REPO}/contents/${encodeURIComponent(f.rel).replace(/%2F/g, '/')}?ref=${branch}`);
    if (exist.status === 200 && exist.json.sha) body.sha = exist.json.sha;

    const r = await api('PUT', `/repos/${OWNER}/${REPO}/contents/${encodeURIComponent(f.rel).replace(/%2F/g, '/')}`, body);
    if (r.status === 200 || r.status === 201) { ok++; process.stdout.write('.'); }
    else { fail++; console.log(`\nFAIL ${f.rel}: ${r.status} ${(r.json && r.json.message) || r.text.slice(0, 120)}`); }
  }
  console.log(`\n\nuploaded: ${ok} ok, ${fail} fail`);
  console.log(`repo url: https://github.com/${OWNER}/${REPO}`);
})();
