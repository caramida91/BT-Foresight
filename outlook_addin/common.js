/* BT Foresight - cod comun pentru handlerul de Send (commands.js) și panoul lateral (taskpane.js). */
var BT = (function () {
  "use strict";
  var API = location.origin + "/api";
  var TIMEOUT_MS = 45000;

  function call(fn) {
    return new Promise(function (resolve, reject) {
      fn(function (r) {
        if (r.status === Office.AsyncResultStatus.Succeeded) resolve(r.value);
        else reject(new Error(r.error && r.error.message ? r.error.message : "Office.js a eșuat"));
      });
    });
  }

  function recipients(field) {
    return call(function (cb) { field.getAsync(cb); }).then(function (list) {
      return (list || []).map(function (r) { return r.emailAddress; }).filter(Boolean);
    });
  }

  /* Atașamentele: doar cele de tip fișier cu conținut base64 pot fi verificate; restul pleacă fără conținut
     (serverul le raportează ca „necunoscute", nu le ignoră). */
  function attachments(item) {
    if (!item.getAttachmentsAsync) return Promise.resolve([]);
    return call(function (cb) { item.getAttachmentsAsync(cb); }).then(function (list) {
      return Promise.all((list || []).map(function (a) {
        var base = { name: a.name, inline: !!a.isInline, size: a.size };
        if (a.attachmentType !== Office.MailboxEnums.AttachmentType.File || !item.getAttachmentContentAsync) {
          return Promise.resolve(base);
        }
        return call(function (cb) { item.getAttachmentContentAsync(a.id, cb); }).then(function (c) {
          if (c && c.format === Office.MailboxEnums.AttachmentContentFormat.Base64) base.content_b64 = c.content;
          return base;
        }).catch(function () { return base; });
      }));
    });
  }

  /* Identificator anonim al mesajului în curs (UUID), păstrat în proprietățile mesajului. Serverul îl folosește doar ca
     să știe care a fost PRIMA variantă a mesajului (TimeMachine). Dacă nu se poate citi, TimeMachine compară doar varianta curentă. */
  var memSession = null;
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }
  function session() {
    var item = Office.context.mailbox.item;
    if (!item.loadCustomPropertiesAsync) { memSession = memSession || uuid(); return Promise.resolve(memSession); }
    return call(function (cb) { item.loadCustomPropertiesAsync(cb); }).then(function (props) {
      var id = props.get("btSession");
      if (id) return id;
      id = uuid();
      props.set("btSession", id);
      return call(function (cb) { props.saveAsync(cb); }).then(function () { return id; }, function () { return id; });
    }).catch(function () { memSession = memSession || uuid(); return memSession; });
  }

  function collect(useAi) {
    var item = Office.context.mailbox.item;
    return Promise.all([
      recipients(item.to), recipients(item.cc), recipients(item.bcc),
      call(function (cb) { item.subject.getAsync(cb); }),
      call(function (cb) { item.body.getAsync(Office.CoercionType.Text, cb); }),
      attachments(item),
      session()
    ]).then(function (v) {
      return { to: v[0], cc: v[1], bcc: v[2], subject: v[3], body: v[4], attachments: v[5], session: v[6], use_ai: !!useAi,
               from: (Office.context.mailbox.userProfile || {}).emailAddress || "" };
    });
  }

  function token() {
    try { return Office.context.roamingSettings.get("btToken") || ""; } catch (e) { return ""; }
  }

  function post(path, payload) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, TIMEOUT_MS);
    var headers = { "Content-Type": "application/json" };
    if (token()) headers["X-BT-Token"] = token();
    return fetch(API + path, { method: "POST", headers: headers, body: JSON.stringify(payload), signal: ctl.signal })
      .then(function (r) {
        if (r.status === 401) throw new Error("token invalid - setați-l în panoul BT Foresight");
        if (!r.ok) throw new Error("server BT Foresight: HTTP " + r.status);
        return r.json();
      })
      .finally(function () { clearTimeout(timer); });
  }

  function check(payload) { return post("/check", payload); }

  return { collect: collect, check: check, post: post, token: token, api: API };
})();
