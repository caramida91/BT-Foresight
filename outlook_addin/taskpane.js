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

  var twinBlockers = [];
  var lastTwin = null;

  function line(parent, text, cls) {
    var d = document.createElement("div");
    d.className = cls || "step";
    d.textContent = text;
    parent.appendChild(d);
    return d;
  }

  function simulate(btn, out, path, extra, draw) {
    btn.disabled = true;
    out.textContent = "Se simulează...";
    BT.collect(false).then(function (p) {
      Object.keys(extra).forEach(function (k) { p[k] = extra[k]; });
      return BT.post(path, p);
    }).then(function (r) {
      out.textContent = "";
      if (!r.ok) { line(out, "Indisponibil: " + r.error + " Nu se inventează rezultate.", "warn"); return; }
      draw(r.data, r);
    }).catch(function (e) {
      out.textContent = "";
      line(out, "Simularea nu a putut rula: " + e.message, "warn");
    }).finally(function () { btn.disabled = false; });
  }

  function drawTwin(d) {
    var out = $("twinOut");
    twinBlockers = [];
    lastTwin = d;
    $("rewriteOut").textContent = "";
    $("rewriteBox").hidden = !(d.steps.some(function (s) { return s.blocked; }) || (d.remaining_questions || []).length);
    d.steps.forEach(function (s) {
      line(out, (s.blocked ? "🚧 " : "✅ ") + s.step + (s.question ? "\n❓ " + s.question : ""), "step" + (s.blocked ? " blocked" : ""));
      if (s.blocked) twinBlockers.push(s.step + (s.question ? " - " + s.question : ""));
    });
    if (d.verdict) line(out, d.verdict, "status idle");
  }

  /* Propunerea de reformulare NU modifică mesajul: utilizatorul o citește și apasă „Inserează în mesaj". */
  function drawRewrite(d) {
    var out = $("rewriteOut");
    line(out, "Propunere de text (verdictul regulilor pe ea: " + d.status + ")", "status " + d.status);
    d.issues.forEach(function (i) { line(out, i.severity + " · " + i.code + ": " + i.evidence, "muted"); });
    var ta = document.createElement("textarea");
    ta.readOnly = true; ta.rows = 10; ta.value = d.body; ta.className = "proposal";
    out.appendChild(ta);
    var ins = document.createElement("button");
    ins.textContent = "Inserează în mesaj";
    ins.addEventListener("click", function () {
      Office.context.mailbox.item.body.setAsync(d.full_body, { coercionType: Office.CoercionType.Text }, function (r) {
        var ok = r.status === Office.AsyncResultStatus.Succeeded;
        line(out, ok ? "Inserat (corp în text simplu, conversația citată păstrată). Apăsați „Verifică mesajul”." : "Nu s-a putut insera: " + (r.error && r.error.message), ok ? "muted" : "warn");
        ins.disabled = ok;
      });
    });
    var no = document.createElement("button");
    no.textContent = "Respinge";
    no.addEventListener("click", function () { out.textContent = ""; });
    out.append(ins, no);
  }

  function drawPath(out, title, t) {
    var box = document.createElement("div");
    box.className = "path";
    var h = document.createElement("h4");
    h.textContent = title + " · schimburi suplimentare simulate: " + t.extra_exchanges;
    box.appendChild(h);
    t.steps.forEach(function (s, i) { line(box, (i + 1) + ". " + s); });
    if (t.summary) line(box, t.summary, "muted");
    out.appendChild(box);
  }

  function drawTm(d, r) {
    var out = $("tmOut");
    if (d.critical) line(out, "Incident critic (BLOCK) în prima variantă.", "warn");
    if (!r.compared_versions) line(out, "Nu există încă o variantă corectată: se simulează doar mesajul curent.", "muted");
    if (d.without_control) drawPath(out, "Fără control (prima variantă)", d.without_control);
    if (d.with_control) drawPath(out, "Cu control (varianta curentă)", d.with_control);
    line(out, "Simulare ilustrativă, nu predicție; fără probabilități sau timpi reali.", "muted");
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
    $("runTwin").addEventListener("click", function () {
      simulate($("runTwin"), $("twinOut"), "/twin", { profile: $("twinProfile").value }, drawTwin);
    });
    $("runRewrite").addEventListener("click", function () {
      simulate($("runRewrite"), $("rewriteOut"), "/rewrite", { twin: lastTwin }, drawRewrite);
    });
    $("runTm").addEventListener("click", function () {
      var extra = { twin_blockers: twinBlockers };
      simulate($("runTm"), $("tmOut"), "/timemachine", extra, drawTm);
    });
    $("token").value = BT.token();
    $("saveToken").addEventListener("click", function () {
      Office.context.roamingSettings.set("btToken", $("token").value);
      Office.context.roamingSettings.saveAsync(function () { $("health").textContent = "Token salvat."; });
    });
    fetch(BT.api + "/health").then(function (r) { return r.json(); }).then(function (h) {
      $("health").textContent = "Server OK · AI " + (h.ai_configured ? "configurat" : "neconfigurat") + (h.token_required ? " · token necesar" : "");
      if (!h.ai_configured) { $("useAi").disabled = true; $("runTwin").disabled = true; $("runTm").disabled = true; $("runRewrite").disabled = true; }
    }).catch(function () { $("health").textContent = "Serverul nu răspunde."; });
  });
})();
