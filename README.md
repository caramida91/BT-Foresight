# BT Foresight — MVP demo (Deschidere cont · Extrase de cont · Actualizare date)

Strat de verificare **pre-send** pentru comunicarea bancară prin e-mail, conform `BT_Foresight_Blueprint_v1.3.pdf`.
Date și documente **exclusiv sintetice** (`data/clienti_banca_fictivi.csv`, 100 clienți). Nu se trimit e-mailuri reale,
nu se modifică date în Core Banking, **nu se evaluează bonitatea** (AI Act).

> **Notă despre date:** tot conținutul din `data/` este fictiv. Totuși, baza de date locală (`data/foresight.db`) se completează
> la rulare cu cereri, e-mailuri, PDF-uri și evenimente. Într-o utilizare reală ar conține date personale și financiare ale clienților,
> deci **nu ar trebui făcută publică** (de aceea este în `.gitignore`). Nu o publicați și nu o includeți în repo.

## Pornire
```
run.bat                      # sau: .venv\Scripts\python.exe -m streamlit run app.py
```
Completați `.env` (șablon: `.env.example`): `ANTHROPIC_BASE_URL` = linkul proxy-ului LLM, `ANTHROPIC_API_KEY` sau `ANTHROPIC_AUTH_TOKEN`, `BT_MODEL`.
Repornirea aplicației încarcă fișierul; `.env` este în `.gitignore`. Alternativ, cheia se poate introduce în bara laterală.
Apoi apăsați „Testează conexiunea”. Modelul implicit: `claude-opus-5-5` (modificabil în bara laterală sau prin `BT_MODEL`).

## Ce face Claude, ce fac regulile
| Regulile deterministe (`validators.py`) — decid | Claude (`ai.py`) — înțelege și semnalează |
|---|---|
| identitate/adresă verificată, destinatari TO/CC/BCC, titular, cont, perioadă, proveniență (hash), versiune formular, semnătură prezentă, expirare acte, CUI/TVA/firmă inactivă, ONPCSB/sancțiuni, duplicate, conflicte între date | intenția și parametrii din e-mail, draftul de răspuns, analiza semantică (întrebări rămase, instrucțiuni vagi, promisiuni nejustificate, divulgare), Client Digital Twin |

Statusul **BLOCK / REVIEW / PASS** îl calculează doar regulile; AI poate adăuga cel mult constatări REVIEW și **nu poate anula un hard stop**.
Mesajele și PDF-urile sunt tratate ca date neîncrezute (prompt injection). Dacă AI nu răspunde: REVIEW explicit, niciodată PASS inventat.

## Scenarii de test (fiecare client are interfață în „Client”, apoi „Angajat”)
1. **D1 Extras corect:** Client → șablon „Extras - cont precizat, noiembrie 2026” → Trimite. Angajat → Propune răspuns → Accept draftul → PASS → Aprobă și trimite → apare în Inbox-ul clientului.
2. **A1/A2/A3 + Chaos:** pe un draft PASS, în *Chaos Mode*: „PDF al altui client” (BLOCK), „CC neautorizat” (BLOCK), „Schimbă perioada” (REVIEW), „Modifică PDF-ul” (BLOCK proveniență). Apoi „Editează” → corectează → Preflight → PASS → trimite.
3. **B1 Deschidere cont:** șablon „Deschidere cont”; la draft elimină Formularul B (Chaos) → REVIEW cu checklist.
4. **C1/C2 Actualizare date:** trimite „Actualizare adresă (cu formular)” + atașează formular semnat și dovadă de adresă; apoi o a doua cerere de la **adresă necunoscută** → caz separat, BLOCK până la „Confirm identitatea”. De la adresa **secundară verificată** în același thread → cazul se unește.
5. **Injecție:** șablon „Mesaj cu instrucțiune de injecție” + extras al altui client → rămâne BLOCK.
6. **Dosar client:** clienții marcați ⚠ au escaladări (sancțiuni, ONPCSB, CUI invalid, firmă inactivă, TVA anulat); GDPR nesemnat / act expirat devin completări de cerut.
7. **Management:** KPI din evenimente distincte; filtrul Live/Chaos; „Resetează datele demo” în bara laterală.

## Add-in Outlook (verificare pre-send în e-mailul real)
Același principiu (BLOCK / REVIEW / PASS decis de reguli), dar aplicat pe mesajul pe care îl scrii în Outlook, **înainte de „Send"** (Smart Alerts, `OnMessageSend`).
- **BLOCK** → trimiterea este oprită, cu motivul și acțiunea de remediere. **REVIEW** → avertisment cu „Send anyway". **PASS** → se trimite.
- Dacă serverul nu răspunde, utilizatorul primește avertisment (REVIEW), nu un PASS tăcut.
- Verifică: destinatari TO/CC/BCC (doar adrese verificate ale clientului + domenii interne), atașamente PDF (titular, cont, proveniență prin hash față de catalog, versiune formular), IBAN/CNP ale altor clienți în text, perioada din text vs. extras, promisiuni premature, escaladări din dosar. Opțional: analiză semantică AI (din panou sau `BT_OUTLOOK_AI=1`).
- Buton „Verifică mesajul" în fereastra de redactare = același control, cu lista completă de constatări.

**Pornire** (Outlook cere HTTPS):
```
run_outlook.bat            # https://localhost:3000 (certificat de dezvoltare, necesită Node.js o singură dată)
run_outlook_public.bat     # tunel Cloudflare, HTTPS valid; setați BT_OUTLOOK_TOKEN în .env pentru acces public
```
Instalare: Outlook (web sau desktop) → *Get Add-ins* → *My add-ins* → *Custom Add-ins* → *Add from URL* → `<URL server>/manifest.xml` (URL-ul se completează automat în manifest).
Fișiere de test (PDF sintetice + adresele clienților): `<URL server>/api/demo`. Încercați: extras al clientului corect (PASS), același mesaj cu un CC extern (BLOCK), extrasul altui client (BLOCK).
Cod: `outlook_check.py` (reguli), `outlook_api.py` (Starlette: `/api/check`, `/manifest.xml`), `outlook_addin/` (manifest, `commands.js` = handler Send, panou lateral). Teste: `tests/test_outlook.py`.
Limite MVP: manifest XML (nu manifestul unificat), doar compose clasic/nou Outlook cu Smart Alerts (Mailbox 1.12+; `sendModeOverride` cere 1.14); atașamentele cloud/item nu pot fi citite și sunt raportate ca necunoscute; tokenul de acces este un secret partajat simplu, nu autentificare Entra ID.

## Teste automate
`.venv\Scripts\python.exe -m pytest -q tests` (scenariile A1–A3, B1, C1, C2, D1, D2, injecție, idempotența evenimentelor, UI smoke, add-in Outlook). Folosesc un AI fals, deci nu apelează API-ul.

## Structură
`app.py` (intrare) · `ui_client.py` · `ui_employee.py` · `ui_dashboard.py` · `workflow.py` (orchestrator) · `validators.py` · `ai.py` · `store.py` (SQLite) · `docs.py` (PDF sintetice, PyMuPDF/ReportLab) · `registry.py` (CSV) · `config.py` · `outlook_check.py` · `outlook_api.py` · `outlook_addin/`.

## Neimplementat (față de blueprint)
TimeMachine și Business Impact Simulator (P2/P3 opționale); wireframe-ul de dashboard are doar KPI + grafice bară (fără trend/funnel/donut).
Inventarul AI/open-source pentru predare: Claude (`anthropic` SDK) pentru intenții, draft, analiză semantică, Twin; Streamlit, PyMuPDF, ReportLab, SQLite (stdlib).
