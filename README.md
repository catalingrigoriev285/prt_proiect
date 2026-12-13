# CV Parser

Proiect pentru disciplina **Programarea translatoarelor**, tema 5: *parsarea unui CV (pdf, word sau html) pentru a extrage automat informații despre autor*.

Aplicația citește un CV în format **PDF, DOCX, HTML sau TXT** și extrage, cu ajutorul expresiilor regulate (modulul `re` din Python), numele, datele de contact, data nașterii, adresa, experiența, studiile, limbile străine, competențele și certificările. Rezultatul se vede într-o interfață grafică (PySide6) și poate fi exportat ca JSON sau Markdown. Există și un mod pentru linia de comandă.

Cerința proiectului este în [specs/Proiect_PrT.md](specs/Proiect_PrT.md).

## Instalare

Este nevoie de Python 3.10 sau mai nou.

```powershell
# în folderul proiectului
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Pe Linux/macOS: `python3 -m venv .venv`, apoi `source .venv/bin/activate`.

| Bibliotecă | La ce este folosită |
|---|---|
| `PySide6` | interfața grafică |
| `pypdf` | transformă PDF-ul în text |
| `Pillow` | citește imaginile, pentru fotografia din CV |
| `python-docx` | transformă documentul Word în text |
| `mcp` | serverul MCP și clientul folosit de chat |
| `ollama` | legătura cu modelul local, pentru chat |

Pentru chat este nevoie și de [Ollama](https://ollama.com), cu modelul descărcat: `ollama pull qwen3:1.7b`. Restul aplicației funcționează și fără el.

Extragerea informațiilor folosește doar modulul standard `re`. HTML-ul este curățat tot cu expresii regulate, fără o bibliotecă de parsare.

## Utilizare

### Interfața grafică

```powershell
python main.py                                  # pornește aplicația
python main.py samples\cv_andrei_popescu.txt    # pornește cu un CV deja deschis
```

1. Apasă **Deschide CV** (sau `Ctrl+O`) ori trage fișierul peste fereastră. Analiza pornește imediat.
2. **Rezultate** arată datele extrase pe carduri: profil și contact, experiență, educație, limbi străine, competențe, certificări. În dreapta este textul citit din fișier, cu fiecare potrivire colorată după tipul ei; legenda de deasupra arată câte potriviri are fiecare tip.
3. **Expresii regulate** listează toate expresiile cu numărul de potriviri din CV-ul curent. La selectarea unui rând se văd expresia completă (cu comentarii) și doar potrivirile ei în text.
4. **JSON** arată rezultatul structurat, cu buton de copiere.
5. **Exportă JSON** și **Exportă Markdown** salvează rezultatul într-un fișier.
6. **Chat** răspunde la întrebări despre CV-ul deschis, cu un model care rulează local (vezi [Chat și server MCP](#chat-și-server-mcp)).
7. **Setări** (stânga-jos) schimbă mărimea interfeței, între 90% și 200%, și tema. Mărimea se poate schimba și cu `Ctrl` `+` / `Ctrl` `-` / `Ctrl` `0` (pe Mac `⌘`). Schimbarea se vede imediat, iar fereastra crește dacă textul mai mare nu mai încape, fără să iasă de pe ecran. Alegerile rămân salvate la repornire.
8. Butonul de sub **Setări** comută repede între tema luminoasă și cea întunecată.

Mărimile textului sunt aceleași pe Windows și pe macOS: Qt socotește punctele tipografice la 96 de pixeli pe inch pe Windows și la 72 pe macOS, așa că pe Mac textul ieșea cu un sfert mai mic. Foaia de stil transformă acum punctele în pixeli ([theme.py](cvparser/theme.py)), iar 100% arată la fel pe ambele sisteme.

### Linia de comandă

```powershell
python main.py --cli CV.pdf                       # rezumat text
python main.py --cli CV.pdf --json                # JSON
python main.py --cli CV.docx --markdown -o cv.md  # Markdown, scris în fișier
python main.py --cli CV.html --patterns           # adaugă numărul de potriviri pe expresie
python main.py --cli CV.pdf --chat                # întrebări despre CV, în terminal
python main.py --mcp                              # server MCP pe stdin/stdout
```

### Fișiere de exemplu

Folderul [samples/](samples/) conține patru CV-uri fictive, câte unul pentru fiecare format, și cinci șabloane de CV în PDF (`resume_01.pdf` … `resume_05.pdf`) cu aranjări diferite:

| Fișier | Ce arată |
|---|---|
| `resume_01.pdf` | angajatorul scris înaintea funcției, fără formă juridică; diploma pe un rând de listă |
| `resume_02.pdf` | intrări pe un singur rând (`1999-2002 Funcție, Angajator, Oraș`); o instituție pentru două diplome |
| `resume_03.pdf` | două coloane: titluri cu litere spațiate (`Edu ca t io n`), perioade rupte pe două rânduri, o scrisoare pe pagina a doua |
| `resume_04.pdf` | numele apare după primele secțiuni; ani necompletați (`20XX`) |
| `resume_05.pdf` | numele și funcția pe același rând; marcatori `§`; certificări scrise pe mai multe rânduri |
| `cv_andrei_popescu.txt` | CV în română; e-mail ascuns cu `[at]`/`[dot]`, titlul deasupra perioadei, telefonul unei firme în descrierea postului |
| `cv_john_smith.html` | CV în engleză; adrese în `<style>`, `<script>` și comentarii care trebuie ignorate, linkuri aflate doar în `href` |
| `cv_europass_maria_ionescu.docx` | format Europass, cu tot conținutul în tabele „etichetă – valoare” |
| `cv_elena_rusu.pdf` | PDF fără secțiune de competențe (se folosește dicționarul de tehnologii), telefon din Republica Moldova |

## Expresiile regulate

Toate sunt în [cvparser/patterns.py](cvparser/patterns.py). Fiecare expresie este construită din bucăți mici, cu un comentariu la fiecare bucată; listele lungi de cuvinte (luni, limbi, tehnologii, titluri de secțiuni) sunt liste Python obișnuite, unite cu `|`.

| # | Expresie | Ce extrage | Cazuri-limită tratate |
|---|---|---|---|
| 1 | `EMAIL` | adrese de e-mail | `nume+tag@`, subdomenii, forma ascunsă `nume [at] domeniu [dot] ro`; punctul de la sfârșit de propoziție nu intră în adresă |
| 2 | `PHONE` | telefoane | `+40`, `0040`, `(0230) 520 081`, `0745.123.456`, `+373`, `+44 (0) 7700…`, format nord-american `(212) 256-1414`; nu confundă intervalele de ani, datele sau codurile poștale cu un telefon |
| 3 | `URL` + `PROFILE` | linkuri și tipul lor | cu sau fără `https://` și `www.`; fără punctuația de la final; domeniul unui e-mail nu este link; `ASP.NET` și `Node.js` nu sunt domenii |
| 4 | `DATE_RANGE` | perioade | `2019-2023`, `03/2020 – prezent`, `Ian. 2021 - Mar 2022`, `Sept 2018 to Present`, cratimă / en dash / em dash, luni în română și engleză, ani necompletați în șabloane (`20XX`) |
| 5 | `SINGLE_DATE` | o singură dată | folosită doar dacă secțiunea nu are intervale; un an din mijlocul unei propoziții nu începe o intrare nouă |
| 6 | `SECTION` | titlurile secțiunilor | română și engleză, cu sau fără diacritice, `ț` cu virgulă sau cu sedilă, majuscule, numerotare, `:` la final; se potrivește doar dacă titlul ocupă tot rândul; varianta `SECTION_SPACED` recunoaște titlurile cu litere spațiate din unele PDF-uri (`Edu ca t io n`) |
| 7 | `NAME_LABEL` | numele, cu etichetă | `Nume / Prenume: POPESCU Ion`, `Name: …`, celule de tabel Europass |
| 8 | `NAME_LINE` | numele, fără etichetă | 2-4 cuvinte cu majusculă; `Popescu-Munteanu`, `O'Brien`, `John A. Smith`; sare peste „Curriculum Vitae” și titluri de post; preferă rândul care seamănă cu adresa de e-mail, chiar dacă apare mai jos în document |
| 9 | `BIRTH_DATE` | data nașterii | `15.03.1999`, `1999-03-15`, `15 martie 1999`, `March 4, 1992`; datele imposibile (31.02) sunt respinse |
| 10 | `ADDRESS` | adresa | cu etichetă (`Adresa:`, `Address:`) sau rând care începe cu `Str.`, `Bd.`, `Aleea` |
| 11 | `DEGREE` | nivelul diplomei | Licență, Master, Doctorat, `BSc`, `M.Sc.`, `PhD`, Bacalaureat; `BA`, `BS`, `BFA` doar cu majuscule; nu se potrivește în „Webmaster”, „mastering” sau în codul de stat din „Boston, MA” |
| 12 | `INSTITUTION` | instituția | „Universitatea … din …”, „Technical University of Munich”, acronime (USV, UTM, UPB); se oprește la virgulă, paranteză, an sau „ - ” |
| 13 | `COMPANY` | forma juridică | `SRL`, `S.R.L.`, `SA`, `Ltd.`, `GmbH`, `Inc.`: arată care parte a rândului este angajatorul și care este funcția |
| 14 | `JOB_TITLE` | funcția | cuvinte ca Developer, Analist, Manager, Associate: când angajatorul este scris primul și nu are formă juridică, arată care parte este postul |
| 15 | `EUROPASS_FIELD` | rânduri Europass | „Funcția sau postul ocupat”, „Numele și adresa angajatorului”, „Calificarea / diploma obținută” |
| 16 | `LANGUAGE` | limbi și nivel | `Engleză - C1`, `English (B2)`, `B2/C1`, `nativ`, „Limba maternă: Română”; „German” nu se potrivește în „Germany” |
| 17 | `SKILL_SPLIT` | lista de competențe | separă după `, ; | •` fără a rupe `C++`, `C#`, `.NET`, `Node.js`; virgula din paranteze nu separă: `Python (Django, Flask)`; un rând de proză încheie lista |
| 18 | `TECH` | tehnologii cunoscute | folosită când CV-ul nu are secțiune de competențe; `Java` nu se potrivește în `JavaScript`, nici `C` în `C++` |
| 19 | `HTML_*` | curățarea HTML-ului | elimină `<script>`/`<style>` (cu referință inversă `\1` la tagul de închidere) și comentariile, păstrează adresele din `href` |

### Cum decurge analiza

1. **Citire** ([readers.py](cvparser/readers.py)): fișierul devine text simplu. Tabelele din Word sunt citite în ordinea din document, cu celulele separate prin tab.
2. **Normalizare**: `ş/ţ` cu sedilă devin `ș/ț`, spațiile speciale devin spații obișnuite, rândurile goale repetate dispar.
3. **Secțiuni**: expresia `SECTION` împarte textul; ce se află înaintea primului titlu este antetul.
4. **Extragere** ([extractor.py](cvparser/extractor.py)): contactele se caută în tot textul, numele în antet, iar studiile, experiența, limbile și competențele în secțiunile lor. Fiecare perioadă găsită într-o secțiune începe o intrare nouă; funcția și angajatorul se iau din rândurile de lângă ea.
5. **Fotografia** ([images.py](cvparser/images.py)): din PDF (prima pagină), DOCX și HTML (`<img src>`, inclusiv imagini `data:image/...;base64`) se păstrează doar imaginea care arată a fotografie: cel puțin 100 px, aproape pătrată și cu mii de culori (iconițele și logourile au câteva sute). Apare în locul inițialelor din interfață.
6. **Rezultat**: un obiect `CVData` și lista potrivirilor (expresie, poziție), folosită la evidențierea din interfață.

## Chat și server MCP

Aplicația are un server [MCP](https://modelcontextprotocol.io) (Model Context Protocol) care oferă parserul ca unelte pentru un model de limbaj, și un chat care le folosește.

```
pagina Chat ──> ChatSession ──> Ollama (qwen3:1.7b, local)
                     │
                     └── client MCP ──stdio──> python -m cvparser.mcp_server ──> parse_file()
```

Nimic nu părăsește calculatorul: modelul rulează în Ollama, iar serverul MCP este un subproces al aplicației.

### Uneltele serverului

Sunt definite în [cvparser/mcp_server.py](cvparser/mcp_server.py). Serverul ține în memorie un singur CV, cel încărcat cu `load_cv`.

| Unealtă | Ce întoarce |
|---|---|
| `load_cv(path)` | analizează fișierul și întoarce un rezumat al datelor extrase |
| `get_cv_overview()` | numele, contactul și numărul de intrări din fiecare secțiune |
| `get_cv_section(section)` | o secțiune în format JSON: `contact`, `summary`, `experience`, `education`, `languages`, `skills`, `certifications` |
| `search_cv_text(query)` | rândurile din textul CV-ului care conțin cuvântul căutat, fără a ține cont de majuscule și diacritice |
| `get_cv_text()` | textul citit din fișier (cel mult 6000 de caractere) |

Descrierile uneltelor și mesajele lor sunt în engleză, fiindcă le citește modelul.

### Cum răspunde chatul

Logica este în [cvparser/chat.py](cvparser/chat.py):

1. La deschiderea unui CV, aplicația apelează `load_cv`. Modelul primește doar privirea de ansamblu (`get_cv_overview`), nu și conținutul.
2. Întrebarea ajunge la model împreună cu lista de unelte luată de la server. Modelul cere o unealtă, apelul este executat prin MCP, iar rezultatul se întoarce la model. Sunt permise cel mult 5 runde.
3. Dacă modelul răspunde fără să ceară vreo unealtă, răspunsul lui nu este folosit: un al doilea apel, cu răspuns JSON impus de o schemă, alege unealta potrivită. Așa fiecare răspuns despre CV pornește de la date citite din el.
4. Sub fiecare răspuns, pagina arată ce unelte au fost apelate, de exemplu `get_cv_section(education)`.

Modelul se poate schimba cu variabila de mediu `CVPARSER_OLLAMA_MODEL` (trebuie să fie un model cu suport pentru unelte).

### Serverul în alți clienți MCP

Serverul poate fi folosit și din alte aplicații care înțeleg MCP (Claude Code, Claude Desktop). Exemplu de configurare:

```json
{
  "mcpServers": {
    "cvparser": {
      "command": "/calea/catre/proiect/.venv/bin/python",
      "args": ["/calea/catre/proiect/main.py", "--mcp"]
    }
  }
}
```

## Teste

```powershell
pip install pytest
python -m pytest tests
```

Testele din [tests/test_patterns.py](tests/test_patterns.py) verifică fiecare expresie pe cazurile-limită din tabel, atât potriviri corecte, cât și texte care nu trebuie să se potrivească, plus cele patru fișiere de exemplu.

Testele din [tests/test_mcp.py](tests/test_mcp.py) verifică uneltele serverului MCP și bucla de chat. Modelul este înlocuit cu unul fals, deci testele nu au nevoie de Ollama.

## Structura proiectului

```
main.py                 punctul de intrare (interfață grafică sau --cli)
cvparser/
  patterns.py           expresiile regulate
  readers.py            PDF / DOCX / HTML / TXT -> text
  extractor.py          text -> date structurate
  export.py             JSON, Markdown, text pentru terminal
  mcp_server.py         serverul MCP (uneltele pentru model)
  chat.py               conversația: model Ollama + client MCP
  gui.py                fereastra PySide6
  chat_page.py          pagina Chat din fereastră
  settings_page.py      pagina Setări (mărimea interfeței, tema)
  theme.py              culori, foaie de stil, pictograme
samples/                CV-uri de exemplu
tests/                  teste pytest
```

## Limitări

- PDF-urile scanate (imagini) nu conțin text; aplicația afișează un mesaj și cere OCR în prealabil.
- În PDF-urile cu mai multe coloane, ordinea textului extras poate fi amestecată, iar secțiunile pot fi atribuite greșit.
- Formatul vechi `.doc` nu este suportat; documentul trebuie salvat ca `.docx` sau `.pdf`.
- Titlurile de secțiuni, lunile și limbile sunt recunoscute în română și engleză.
- Funcția și angajatorul sunt deduse din poziția lor față de perioadă; la formate neobișnuite pot fi inversate.
- Când numele și funcția sunt pe același rând („JORDAN LEE OPERATIONS ANALYST”) și nu există altă sursă, se iau primele două cuvinte ca nume.
- Dacă PDF-ul amestecă ordinea coloanelor, unele rânduri pot ajunge în altă secțiune (de exemplu numele unei firme la competențe).
- Chatul răspunde pe baza datelor extrase de parser, deci moștenește greșelile lui. Modelul `qwen3:1.7b` este mic: uneori alege altă secțiune decât cea potrivită, răspunde incomplet sau scrie stângaci în română. Uneltele apelate sunt afișate sub fiecare răspuns, ca răspunsul să poată fi verificat.
