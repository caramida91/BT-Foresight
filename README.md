# BT Foresight — MVP demo (Deschidere cont · Extrase de cont · Actualizare date)

Strat de verificare **pre-send** pentru comunicarea bancară prin e-mail, conform `BT_Foresight_Blueprint_v1.3.pdf`.
Date și documente **exclusiv sintetice** (`data/clienti_banca_fictivi.csv`, 100 clienți). Nu se trimit e-mailuri reale,
nu se modifică date în Core Banking, **nu se evaluează bonitatea** (AI Act).

> **Notă despre date:** tot conținutul din `data/` este fictiv. Totuși, baza de date locală (`data/foresight.db`) se completează
> la rulare cu cereri, e-mailuri, PDF-uri și evenimente. Într-o utilizare reală ar conține date personale și financiare ale clienților,
> deci **nu ar trebui făcută publică** (de aceea este în `.gitignore`). Nu o publicați și nu o includeți în repo.

## Instalare pas cu pas (de la zero, pe Windows)
Comenzile se rulează în **PowerShell** (Start → scrie „PowerShell"). Nu trebuie să știi Python; copiezi comenzile pe rând.

**1. Instalează Python 3.12 sau mai nou** de la https://www.python.org/downloads/ . La instalare **bifează „Add python.exe to PATH"**.
Verifică într-un PowerShell nou: `python --version` (trebuie să afișeze o versiune, nu o eroare).

**2. Descarcă proiectul.** Cu Git:
```
git clone https://github.com/caramida91/BT-Foresight.git
cd BT-Foresight
```
(Fără Git: pe GitHub apeși *Code → Download ZIP*, dezarhivezi, apoi `cd` în folderul dezarhivat.)

**3. Creează mediul virtual** (un folder `.venv` cu pachetele proiectului, separat de restul calculatorului):
```
python -m venv .venv
```

**4. Instalează dependențele** în acel mediu:
```
.venv\Scripts\python.exe -m pip install -r requirements.txt
```
Durează 1-3 minute. Nu e nevoie să „activezi" mediul: comenzile de mai jos apelează direct `.venv\Scripts\python.exe`.

**5. Configurează accesul la Claude.** Copiază șablonul și completează-l:
```
copy .env.example .env
notepad .env
```
Completează `ANTHROPIC_API_KEY` (sau `ANTHROPIC_AUTH_TOKEN`) și, dacă folosești un proxy, `ANTHROPIC_BASE_URL`. Salvează și închide. Fișierul `.env` nu ajunge pe GitHub (este în `.gitignore`).
Fără cheie, aplicația pornește, dar analiza AI e indisponibilă și nimic nu primește PASS automat.

**6. Pornește aplicația:**
```
.venv\Scripts\python.exe -m streamlit run app.py
```
Se deschide http://localhost:8501 în browser. În bara laterală apasă **„Testează conexiunea"** (trebuie să apară „Claude răspunde"). Oprire: `Ctrl+C` în PowerShell.
Scurtătură: dublu-click pe `run.bat` face pașii 3, 4 (dacă lipsește `.venv`) și 6.

**7. (Opțional) Rulează testele:**
```
.venv\Scripts\python.exe -m pytest -q tests
```

### Probleme frecvente
| Mesaj | Cauză / soluție |
|---|---|
| `python` nu este recunoscut | Python nu e instalat sau n-ai bifat „Add to PATH". Reinstalează și redeschide PowerShell. |
| `No module named streamlit` / `starlette` / alt pachet | Rulezi cu alt Python decât cel din `.venv`. Folosește exact `.venv\Scripts\python.exe ...` sau repetă pasul 4. |
| `cannot import name '_imaging'` / erori de import din `.venv` | `.venv` a fost creat cu alt Python decât cel care îl rulează. Șterge-l și refă pașii 3-4: `Remove-Item -Recurse -Force .venv`. |
| `running scripts is disabled` | Nu rula `Activate.ps1`; folosește comenzile de mai sus, care nu au nevoie de activare. |
| Portul 8501 ocupat | Alt proces folosește portul. Adaugă `--server.port 8502` la comanda de la pasul 6. |

## Pornire rapidă (după instalare)
```
run.bat                      # sau: .venv\Scripts\python.exe -m streamlit run app.py
```
Completați `.env` (șablon: `.env.example`): `ANTHROPIC_BASE_URL` = linkul proxy-ului LLM, `ANTHROPIC_API_KEY` sau `ANTHROPIC_AUTH_TOKEN`, `BT_MODEL`.
Repornirea aplicației încarcă fișierul; `.env` este în `.gitignore`. Alternativ, cheia se poate introduce în bara laterală.
Apoi apăsați „Testează conexiunea”. Modelul implicit: `claude-opus-5-5` (modificabil în bara laterală sau prin `BT_MODEL`).

## Ce face Claude, ce fac regulile
| Regulile deterministe (`bt_foresight/validators.py`) — decid | Claude (`bt_foresight/ai.py`) — înțelege și semnalează |
|---|---|
| identitate/adresă verificată, destinatari TO/CC/BCC, titular, cont, perioadă, proveniență (hash), versiune formular, semnătură prezentă, expirare acte, CUI/TVA/firmă inactivă, ONPCSB/sancțiuni, duplicate, conflicte între date | intenția și parametrii din e-mail, draftul de răspuns, analiza semantică (întrebări rămase, instrucțiuni vagi, promisiuni nejustificate, divulgare), Client Digital Twin |

Statusul **BLOCK / REVIEW / PASS** îl calculează doar regulile; AI poate adăuga cel mult constatări REVIEW și **nu poate anula un hard stop**.
Mesajele și PDF-urile sunt tratate ca date neîncrezute (prompt injection). Dacă AI nu răspunde: REVIEW explicit, niciodată PASS inventat.

## Interfața (stil Outlook)
Aplicația arată ca Outlook (bară albastră de sus, panou de foldere, listă de mesaje, panou de citire, fereastră de compunere) și are patru module, în panoul din stânga:
- **Mail · Client**: cutia poștală a unui client sintetic (alegi clientul și adresa de la care trimite). **New mail** deschide fereastra de compunere (șabloane rapide pentru demo, atașamente din catalog sau fișier local) și **Send** trimite cererea băncii. *Inbox* = răspunsurile băncii, *Sent Items* = cererile trimise.
- **Mail · Angajat BT**: cutia băncii (`contact@bt-fictiv.ro`): *Inbox* (cazuri nerezolvate, cu filtre), *Sent Items* (răspunsuri livrate), *Archive* (rezolvate). În dreapta apare panoul **BT Foresight**, ca un add-in Outlook: Preflight, Twin, TimeMachine, Chaos Mode.
- **Baza de date**: ce se păstrează efectiv: registrul de clienți (cu fișa și verificările din dosar) și tabelele SQLite (mesaje, cazuri, drafturi, rezultate Preflight, atașamente fără conținut, evenimente, actualizări de bază de date), cu căutare. Doar citire.
- **Management**: KPI din evenimente.
Setările Claude, testul conexiunii, **„Încarcă scenarii demo”** (12 cazuri gata făcute în Inbox-ul angajatului) și „Resetează datele demo” sunt în „⚙ Setări” din panoul de foldere.

### Scenarii demo (`bt_foresight/scenarios.py`)
Lista „Scenariu de test” din fereastra clientului are ~17 mesaje pregătite (cu atașamentele din catalog preselectate; sub listă apare ce demonstrează fiecare). Pentru Twin/TimeMachine: *Deschidere cont - client începător*, *Trei cereri într-un singur mesaj*, *Extras - perioadă lungă și vagă*, *Actualizare adresă (fără documente)*, *Nemulțumire fără cerere clară*. Pentru reguli: *extras pentru contul altei persoane* (BLOCK), *act expirat*, *Formular A incomplet*, *formular nesemnat*, *dovadă cu adresa veche*, *injecție*. „Încarcă scenarii demo” creează 12 dintre ele dintr-un click, la clienți diferiți (inclusiv cu escaladări de conformitate).

## Scenarii de test (fiecare client are cutie poștală în „Mail · Client”, apoi „Mail · Angajat BT”)
1. **D1 Extras corect:** Mail · Client → New mail → șablon „Extras - cont precizat, noiembrie 2026” → Send. Angajat → Propune răspuns → Accept draftul → PASS → Aprobă și trimite → apare în Inbox-ul clientului.
2. **A1/A2/A3 + Chaos:** pe un draft PASS, în *Chaos Mode*: „PDF al altui client” (BLOCK), „CC neautorizat” (BLOCK), „Schimbă perioada” (REVIEW), „Modifică PDF-ul” (BLOCK proveniență). Apoi „Editează” → corectează → Preflight → PASS → trimite.
3. **B1 Deschidere cont:** șablon „Deschidere cont”; la draft elimină Formularul B (Chaos) → REVIEW cu checklist.
4. **C1/C2 Actualizare date:** trimite „Actualizare adresă (cu formular)” + atașează formular semnat și dovadă de adresă; apoi o a doua cerere de la **adresă necunoscută** → caz separat, BLOCK până la „Confirm identitatea”. De la adresa **secundară verificată** în același thread → cazul se unește.
5. **Injecție:** șablon „Mesaj cu instrucțiune de injecție” + extras al altui client → rămâne BLOCK.
6. **Dosar client:** clienții marcați ⚠ au escaladări (sancțiuni, ONPCSB, CUI invalid, firmă inactivă, TVA anulat); GDPR nesemnat / act expirat devin completări de cerut.
7. **Management:** KPI din evenimente distincte; filtrul Live/Chaos; „Resetează datele demo” din „⚙ Setări”.

## Add-in Outlook (verificare pre-send în e-mailul real)
Același principiu (BLOCK / REVIEW / PASS decis de reguli), dar aplicat pe mesajul pe care îl scrii în Outlook, **înainte de „Send"** (Smart Alerts, `OnMessageSend`).
- **BLOCK** → trimiterea este oprită, cu motivul și acțiunea de remediere. **REVIEW** → avertisment cu „Send anyway". **PASS** → se trimite.
- Dacă serverul nu răspunde, utilizatorul primește avertisment (REVIEW), nu un PASS tăcut.
- Verifică: destinatari TO/CC/BCC (doar adrese verificate ale clientului + domenii interne), atașamente PDF (titular, cont, proveniență prin hash față de catalog, versiune formular), IBAN/CNP ale altor clienți în text, perioada din text vs. extras, promisiuni premature, escaladări din dosar. Opțional: analiză semantică AI (din panou sau `BT_OUTLOOK_AI=1`).
- Buton „Verifică mesajul" în fereastra de redactare = același control, cu lista completă de constatări.
- În același panou: **Client Digital Twin** (un client virtual încearcă să execute instrucțiunile din mesaj, pe profilul ales) și **TimeMachine** (două viitoruri simulate: prima variantă a mesajului, fără control, vs. varianta curentă, cu control). Sunt informative, nu schimbă statusul și cer AI configurat; fără AI apar ca „indisponibile", nu se inventează rezultate.
  După Twin, dacă a găsit blocaje, apare **„Propune reformulare"**: Claude rescrie textul ca să răspundă întrebărilor rămase (fără să inventeze telefoane, adrese, comisioane sau termene). Este doar o propunere: în panou o citești, vezi verdictul regulilor pe ea (PASS/REVIEW/BLOCK) și abia apoi apeși „Inserează în mesaj" (corpul devine text simplu, conversația citată se păstrează). Apoi rulezi din nou „Verifică mesajul".
  Pentru TimeMachine, serverul ține în memorie (maximum 24 h, nimic pe disc) prima verificare a mesajului, legată de un UUID anonim salvat în proprietățile mesajului. Text de răspuns vs. conversația citată se separă după „De la:/From:/Original Message".

**Pornire pas cu pas** (presupune că ai făcut „Instalare pas cu pas" de mai sus; Outlook cere HTTPS, de aceea folosim un tunel):
1. Terminalul 1, serverul add-in-ului (rămâne deschis):
   ```
   .venv\Scripts\python.exe -m bt_foresight.outlook
   ```
   Verifică: http://localhost:3000/api/health trebuie să afișeze `"ok":true`.
2. Instalează o singură dată tunelul Cloudflare: `winget install --id Cloudflare.cloudflared` (apoi redeschide PowerShell).
3. Terminalul 2, tunelul (rămâne deschis):
   ```
   cloudflared tunnel --url http://localhost:3000
   ```
   În ieșire apare un link `https://ceva-aleator.trycloudflare.com`. Se schimbă la fiecare pornire.
4. Instalează add-in-ul în Outlook (vezi mai jos), cu manifestul de la `<link>/manifest.xml`.

Scurtături: `run_outlook_public.bat` face pașii 1 și 3 (tunel Cloudflare); `run_outlook.bat` pornește serverul pe `https://localhost:3000` cu certificat de dezvoltare (necesită Node.js o singură dată). Pentru acces public setați `BT_OUTLOOK_TOKEN` în `.env`.

**Instalarea add-in-ului în Outlook:**
1. Deschideți **https://aka.ms/olksideload** în browser, conectat la contul Outlook (sau Outlook web → mesaj nou → **⋯** → *Get Add-ins*).
2. *My add-ins* → *Custom Add-ins* → **+ Add a custom add-in**.
3. **Add from URL**: lipiți `<link>/manifest.xml`. Dacă nu merge, salvați manifestul într-un fișier (deschideți linkul în browser → Ctrl+S) și alegeți **Add from file**.
4. Reîncărcați pagina Outlook (`Ctrl+F5`) și deschideți un **mesaj nou**: apare butonul **BT Foresight → Verifică mesajul**, iar la „Send” rulează verificarea.
Conturile de serviciu/școală pot avea add-in-urile personalizate blocate de administrator; încercați cu un cont personal (outlook.com).

Fișiere de test (PDF sintetice + adresele clienților): `<URL server>/api/demo`. Încercați: extras al clientului corect (PASS), același mesaj cu un CC extern (BLOCK), extrasul altui client (BLOCK).
Cod: `bt_foresight/outlook/` (`check.py` = reguli, `sim.py` = Twin și TimeMachine, `api.py` = Starlette: `/api/check`, `/api/twin`, `/api/rewrite`, `/api/timemachine`, `/manifest.xml`), `outlook_addin/` (manifest, `commands.js` = handler Send, panou lateral). Teste: `tests/test_outlook.py`.
Limite MVP: manifest XML (nu manifestul unificat), doar compose clasic/nou Outlook cu Smart Alerts (Mailbox 1.12+; `sendModeOverride` cere 1.14); atașamentele cloud/item nu pot fi citite și sunt raportate ca necunoscute; tokenul de acces este un secret partajat simplu, nu autentificare Entra ID.

## Teste automate
`.venv\Scripts\python.exe -m pytest -q tests` (scenariile A1–A3, B1, C1, C2, D1, D2, injecție, idempotența evenimentelor, UI smoke, add-in Outlook). Folosesc un AI fals, deci nu apelează API-ul.

## Structură
```
app.py                      intrare Streamlit (streamlit run app.py)
bt_foresight/
  config.py                 configurare, .env, căi
  registry.py               clienți (CSV)          store.py     SQLite (cazuri, drafturi, evenimente)
  docs.py                   PDF sintetice          validators.py  reguli deterministe (decid BLOCK/REVIEW/PASS)
  ai.py                     Claude (SDK anthropic) workflow.py  orchestrator: analiză, draft, Preflight, Twin/TimeMachine
  scenarios.py              mesaje demo de la clienți (șabloane + „Încarcă scenarii demo”)
  ui/                       interfața Streamlit în stil Outlook: outlook.py (temă și componente), client.py, employee.py,
                            database.py, dashboard.py, common.py
  outlook/                  add-in Outlook: check.py (reguli pe e-mailul real), sim.py (Twin/TimeMachine/reformulare),
                            api.py (server Starlette), __main__.py (pornire: python -m bt_foresight.outlook)
outlook_addin/              manifest + JS/HTML ale add-in-ului (servite de server)
data/                       clienți fictivi (CSV) și baza locală SQLite
tests/                      teste automate
run*.bat                    scripturi de pornire (Windows)
```

## Neimplementat (față de blueprint)
Business Impact Simulator (P3 opțional); wireframe-ul de dashboard are doar KPI + grafice bară (fără trend/funnel/donut).
Client Digital Twin (cu „Propune reformulare") și TimeMachine **sunt implementate** (panoul dreapta al angajatului și add-in-ul Outlook); sunt doar informative și cer AI configurat. În aplicația Streamlit, reformularea creează o revizie nouă de draft (origine AI) pe care Preflight o reverifică; nimic nu se trimite automat.
Inventarul AI/open-source pentru predare: Claude (`anthropic` SDK) pentru intenții, draft, analiză semantică, Twin; Streamlit, PyMuPDF, ReportLab, SQLite (stdlib).
