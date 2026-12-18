async function doLogin() {
  const pw = document.getElementById("pw").value;
  const msg = document.getElementById("msg");
  msg.textContent = "";
  const r = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: pw })
  });
  const j = await r.json();
  if (j.ok) { location.href = "/"; return; }
  msg.textContent = j.message || "密码错误";
}
document.getElementById("pw").addEventListener("keydown", e => { if (e.key === "Enter") doLogin(); });
