let allKeys = {}, allRecords = [], allUsers = {}, allFiles = [];

async function loadAll() {
  const r = await fetch("/api/dashboard");
  if (r.status === 401) { location.href = "/login"; return; }
  const j = await r.json();
  allKeys = j.keys || {};
  allRecords = j.records || [];
  allUsers = j.users || {};
  allFiles = j.files || [];
  renderKeys();
  renderRecords(allRecords);
  renderUsers(allUsers);
  renderFiles(allFiles);
}

function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function fmt(ts) { if (!ts) return "永久"; const d = new Date(ts * 1000); return d.toLocaleString(); }
function fmtTime(ts) { if (!ts) return "-"; return new Date(ts * 1000).toLocaleString(); }
function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : (n > 1024 ? (n / 1024).toFixed(1) + " KB" : n + " B"); }

function renderKeys() {
  const tb = document.getElementById("keysTb");
  tb.innerHTML = "";
  const ks = Object.entries(allKeys).sort((a, b) => (b[1].created || 0) - (a[1].created || 0));
  for (const [k, v] of ks) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(k)}</td><td>${fmtTime(v.created)}</td><td>${fmt(v.expire)}</td>
      <td><button class="gray" onclick="editKey('${esc(k)}')">改内容/时间</button>
      <button class="red" onclick="delKey('${esc(k)}')">删除</button></td>`;
    tb.appendChild(tr);
  }
}

function renderRecords(list) {
  const tb = document.getElementById("recTb");
  tb.innerHTML = "";
  for (const rec of list.slice().reverse()) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(rec.client_id)}</td><td>${esc(rec.app)}</td><td>${esc(rec.key)}</td><td>${esc(rec.device)}</td><td>${fmtTime(rec.time)}</td>`;
    tb.appendChild(tr);
  }
}

function renderUsers(users) {
  const tb = document.getElementById("userTb");
  tb.innerHTML = "";
  for (const [cid, u] of Object.entries(users)) {
    const tr = document.createElement("tr");
    const adminBtn = u.admin
      ? `<button class="gray" onclick="setAdmin('${esc(cid)}', false)">取消管理员</button>`
      : `<button onclick="setAdmin('${esc(cid)}', true)">设为管理员</button>`;
    tr.innerHTML = `<td>${esc(cid)}</td><td>${esc(u.app)}</td><td>${esc(u.key)}</td><td>${esc(u.device)}</td>
      <td>${u.admin ? "是" : "否"}</td><td>${u.banned ? "已解除" : "正常"}</td>
      <td>${adminBtn} <button class="red" onclick="removeUser('${esc(cid)}')">解除</button></td>`;
    tb.appendChild(tr);
  }
}

function renderFiles(files) {
  const tb = document.getElementById("fileTb");
  tb.innerHTML = "";
  for (const f of files) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(f.name)}</td><td>${fmtSize(f.size)}</td><td>${fmtTime(f.time)}</td>
      <td><a href="/api/files/download?name=${encodeURIComponent(f.name)}"><button>下载</button></a>
      <button class="red" onclick="delFile('${esc(f.name)}')">删除</button></td>`;
    tb.appendChild(tr);
  }
}

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  return r.json();
}

async function genKeys() {
  const count = +document.getElementById("cnt").value || 1;
  const seg_len = +document.getElementById("seglen").value || 6;
  const value = +document.getElementById("val").value || 0;
  const unit = document.getElementById("unit").value;
  const j = await post("/api/keys/generate", { count, seg_len, value, unit });
  if (!j.ok) { alert(j.message || "失败"); return; }
  document.getElementById("genOut").textContent = "已生成 " + j.keys.length + " 个：\n" + j.keys.join("\n");
  loadAll();
}

async function addKey() {
  const k = document.getElementById("newkey").value.trim();
  const value = +document.getElementById("val").value || 0;
  const unit = document.getElementById("unit").value;
  const j = await post("/api/keys/add", { key: k, value, unit });
  if (!j.ok) { alert(j.message || "失败"); return; }
  document.getElementById("newkey").value = "";
  loadAll();
}

async function delKey(k) {
  if (!confirm("删除卡密 " + k + " ?")) return;
  await post("/api/keys/delete", { key: k });
  loadAll();
}

async function editKey(k) {
  const nk = prompt("新卡密内容（不改就留空，格式 Xxx-Xxx-Xxx）：\n当前：" + k, "");
  if (nk === null) return;
  const v = prompt("有效期数值（0=永久）：", "30");
  if (v === null) return;
  const u = prompt("单位：s秒 / m分 / h时 / d天 / mo月 / y年", "d");
  if (u === null) return;
  const body = { key: k, value: +v, unit: u };
  if (nk.trim()) body.new_key = nk.trim();
  const j = await post("/api/keys/update", body);
  if (!j.ok) { alert(j.message || "失败"); return; }
  loadAll();
}

async function setAdmin(cid, admin) { await post("/api/users/admin", { client_id: cid, admin }); loadAll(); }
async function removeUser(cid) {
  if (!confirm("解除用户 " + cid + " ? 该用户将无法再使用并删除其记录")) return;
  await post("/api/users/remove", { client_id: cid });
  loadAll();
}

async function uploadFile() {
  const inp = document.getElementById("fileIn");
  if (!inp.files.length) { alert("先选文件"); return; }
  const f = inp.files[0];
  const r = await fetch("/api/files/upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f });
  const j = await r.json();
  if (!j.ok) { alert(j.message || "上传失败"); return; }
  inp.value = "";
  loadAll();
}

async function delFile(name) {
  if (!confirm("删除文件 " + name + " ?")) return;
  await post("/api/files/delete", { name });
  loadAll();
}

async function doSearch() {
  const q = document.getElementById("q").value.trim();
  if (!q) { renderRecords(allRecords); renderUsers(allUsers); return; }
  const r = await fetch("/api/search?q=" + encodeURIComponent(q));
  const j = await r.json();
  renderRecords(j.records || []);
  renderUsers(j.users || {});
}

async function logout() { await post("/api/logout", {}); location.href = "/login"; }

loadAll();
