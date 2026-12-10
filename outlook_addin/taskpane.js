/* BT Foresight - panou lateral: rulează aceeași verificare ca la Send, dar cu detalii și opțiunea AI. */
/* global Office, BT */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var LABEL = { PASS: "PASS - se poate trimite", REVIEW: "REVIEW - verificați înainte de trimitere", BLOCK: "BLOCK - trimiterea este blocată" };

  function render(res) {
    var st = $("status");
    st.className = "status " + res.status;
    st.textContent = LABEL[res.status] || res.status;
    $("customer").textContent = res.customer ? "Client identificat: " + res.customer.name + " (" + res.customer.id + ")" : "Niciun client identificat în acest mesaj.";
    var ul = $("issues");
    ul.textContent = "";
    res.issues.forEach(function (i) {
      var li = document.createElement("li");
      li.className = i.severity;
      var b = document.createElement("b"); b.textContent = i.severity + " · " + i.code;
      var e = document.createElement("span"); e.textContent = i.evidence;
      var a = document.createElement("small"); a.textContent = "Acțiune: " + i.suggested_action;
      li.append(b, e, a);
      ul.appendChild(li);
    });
    if (res.ai_ok === false) $("customer").textContent += " · analiza AI indisponibilă";
  }

  function run() {
    var btn = $("run");
    btn.disabled = true;
    var st = $("status");
    st.className = "status idle";
    st.textContent = "Se verifică...";
    BT.collect($("useAi").checked).then(BT.check).then(render).catch(function (e) {
      st.className = "status REVIEW";
      st.textContent = "Verificarea nu a putut rula: " + e.message;
      $("issues").textContent = "";
    }).finally(function () { btn.disabled = false; });
  }

  Office.onReady(function () {
    $("run").addEventListener("click", run);
    $("token").value = BT.token();
    $("saveToken").addEventListener("click", function () {
      Office.context.roamingSettings.set("btToken", $("token").value);
      Office.context.roamingSettings.saveAsync(function () { $("health").textContent = "Token salvat."; });
    });
    fetch(BT.api + "/health").then(function (r) { return r.json(); }).then(function (h) {
      $("health").textContent = "Server OK · AI " + (h.ai_configured ? "configurat" : "neconfigurat") + (h.token_required ? " · token necesar" : "");
      if (!h.ai_configured) $("useAi").disabled = true;
    }).catch(function () { $("health").textContent = "Serverul nu răspunde."; });
  });
})();
