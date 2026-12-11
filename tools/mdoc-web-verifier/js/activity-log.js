/*
  Copyright (c) 2026 Stelau
  Author: Nicolas Chalanset

  Activity Log module
  Provides a global log() function used across the app
*/

(function () {
  function log(msg) {
    const el = document.getElementById("log");
    if (!el) return;
    const t = new Date().toLocaleTimeString();
    const row = document.createElement("div");
    row.textContent = `[${t}] ${msg}`;
    el.appendChild(row);
    while (el.children.length > 2000) el.firstChild.remove();
    el.scrollTop = el.scrollHeight;
  }
  // Expose globally
  window.log = log;
})();
