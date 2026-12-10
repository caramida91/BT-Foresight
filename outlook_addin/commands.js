/* BT Foresight - handler Smart Alerts (OnMessageSend). Nu rulează reguli în browser: trimite mesajul la server.
   Principiu: nimic nu trece „în tăcere". Dacă serverul nu răspunde, utilizatorul primește avertisment (REVIEW), nu PASS. */
/* global Office, BT */
(function () {
  "use strict";

  function promptUser() {
    var m = Office.MailboxEnums && Office.MailboxEnums.SendModeOverride;
    return m ? m.PromptUser : "promptUser";
  }

  function onMessageSendHandler(event) {
    BT.collect(false)
      .then(BT.check)
      .then(function (res) {
        if (res.status === "PASS") {
          event.completed({ allowEvent: true });
        } else if (res.status === "BLOCK") {
          event.completed({ allowEvent: false, errorMessage: res.message });
        } else { // REVIEW: utilizatorul poate alege „Send anyway" după ce a citit constatările
          event.completed({ allowEvent: false, errorMessage: res.message, sendModeOverride: promptUser() });
        }
      })
      .catch(function (err) {
        event.completed({
          allowEvent: false,
          errorMessage: "BT Foresight nu a putut verifica mesajul (" + (err && err.message ? err.message : "eroare") +
                        "). Verificați manual destinatarii și atașamentele înainte de trimitere.",
          sendModeOverride: promptUser()
        });
      });
  }

  Office.onReady(function () {
    Office.actions.associate("onMessageSendHandler", onMessageSendHandler);
  });
  // necesar pentru Outlook clasic (fără Office.onReady în runtime JS-only)
  if (typeof globalThis !== "undefined") globalThis.onMessageSendHandler = onMessageSendHandler;
})();
