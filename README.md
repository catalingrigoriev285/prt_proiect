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
| `psycopg` | legătura cu baza de date Postgres, pentru căutarea semantică |
| `numpy` | proiecția vectorilor în două dimensiuni, pentru pagina „Harta vectorilor” |

Pentru chat este nevoie și de [Ollama](https://ollama.com), cu modelul descărcat: `ollama pull qwen3:1.7b`. Restul aplicației funcționează și fără el.

Pentru căutarea semantică și lista de CV-uri salvate este nevoie de Docker și de modelul `bge-m3`; vezi [Baza de date și căutarea semantică](#baza-de-date-și-căutarea-semantică). Fără ele, restul aplicației funcționează la fel.

Extragerea informațiilor folosește doar modulul standard `re`. HTML-ul este curățat tot cu expresii regulate, fără o bibliotecă de parsare.

## Utilizare

### Interfața grafică

```powershell
python main.py                                  # pornește aplicația
python main.py samples\cv_andrei_popescu.txt    # pornește cu un CV deja deschis
```

1. Apasă **Deschide CV** (sau `Ctrl+O`) ori trage fișierul peste fereastră. Analiza pornește imediat.
2. **Rezultate** arată datele extrase pe carduri: profil și contact, experiență, educație, limbi străine, competențe, certificări. În dreapta este textul citit din fișier, cu fiecare potrivire colorată după tipul ei; legenda de deasupra arată câte potriviri are fiecare tip.
3. **Etape analiză** arată, pas cu pas, cum vede parserul CV-ul: citire → normalizare → secțiuni → expresii → date (vezi [Etapele analizei](#etapele-analizei)). Se trece de la o etapă la alta cu butoanele, cu săgețile de pe tastatură sau automat, cu **Prezentare**; evidențierile fiecărei etape apar de sus în jos, ca și cum parserul ar parcurge textul. Pagina este gândită pentru prezentarea proiectului.
4. **Expresii regulate** listează toate expresiile cu numărul de potriviri din CV-ul curent. La selectarea unui rând se vede **diagrama** expresiei (vezi [Diagramele expresiilor](#diagramele-expresiilor)) sau, cu butonul **Sursă**, textul ei complet; dedesubt sunt doar potrivirile ei în text. Mouse-ul peste un nod al diagramei arată explicația lui și bucata de expresie corespunzătoare; un clic pe un grup cu nume (de exemplu `domain` la E-mail) evidențiază în text doar partea găsită de grup. Diagrama se mărește cu butoanele sau cu `Ctrl` + rotița și se poate salva ca SVG.
5. **Cronologie** așază experiența și studiile pe o axă a timpului (vezi [Cronologia](#cronologia)): experiența totală, pauzele mai lungi de 6 luni și locurile de muncă suprapuse.
6. **Radiografie PDF** desenează pagina originală a PDF-ului și pune un chenar colorat peste fiecare potrivire, în culorile din legendă (vezi [Radiografia PDF](#radiografia-pdf)). Mouse-ul peste un chenar arată expresia care l-a găsit și textul; un clic deschide expresia în **Expresii regulate**. Tipurile de chenare se pot ascunde din legendă; pentru PDF-urile cu mai multe pagini există ◀ ▶.
7. **JSON** arată rezultatul structurat, cu buton de copiere.
8. **Exportă JSON** și **Exportă Markdown** salvează rezultatul într-un fișier.
9. **Chat** răspunde la întrebări despre CV-ul deschis, cu un model care rulează local (vezi [Chat și server MCP](#chat-și-server-mcp)).
10. **Comparare** pune alături între 2 și 6 CV-uri: un tabel cu statistici și recomandarea modelului local (vezi [Compararea CV-urilor](#compararea-cv-urilor)).
11. **Setări** (stânga-jos) schimbă mărimea interfeței, între 90% și 200%, și tema. Mărimea se poate schimba și cu `Ctrl` `+` / `Ctrl` `-` / `Ctrl` `0` (pe Mac `⌘`). Schimbarea se vede imediat, iar fereastra crește dacă textul mai mare nu mai încape, fără să iasă de pe ecran. Alegerile rămân salvate la repornire.
12. Butonul de sub **Setări** comută repede între tema luminoasă și cea întunecată.

Mărimile textului sunt aceleași pe Windows și pe macOS: Qt socotește punctele tipografice la 96 de pixeli pe inch pe Windows și la 72 pe macOS, așa că pe Mac textul ieșea cu un sfert mai mic. Foaia de stil transformă acum punctele în pixeli ([theme.py](cvparser/theme.py)), iar 100% arată la fel pe ambele sisteme.

### Linia de comandă

```powershell
python main.py --cli CV.pdf                       # rezumat text
python main.py --cli CV.pdf --json                # JSON
python main.py --cli CV.docx --markdown -o cv.md  # Markdown, scris în fișier
python main.py --cli CV.html --patterns           # adaugă numărul de potriviri pe expresie
python main.py --cli CV.pdf --timeline            # adaugă cronologia: experiență totală, pauze, suprapuneri
python main.py --cli CV.pdf --chat                # întrebări despre CV, în terminal
python main.py --chat                             # întrebări despre toate CV-urile din baza de date
python main.py --compare CV1.pdf CV2.docx CV3.html   # compară CV-urile: statistici și verdictul modelului
python main.py --compare CV1.pdf CV2.docx --criteria "Programator Python cu Docker"
python main.py --index CV1.pdf CV2.docx           # salvează CV-urile în baza de date
python main.py --search "Programator Python" --limit 3   # caută CV-urile după sens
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
| 20 | `DATE_PARTS` | luna și anul unei date | aceleași trei forme ca `DATE` (`Mar 2021`, `03/2021`, `15.03.2021`, `2021`), dar cu grupuri cu nume; folosită de cronologie; `20XX` este recunoscut ca an necompletat |
| 21 | `TOKEN` | atomii unei expresii regulate | expresia care citește celelalte expresii (vezi [Diagramele expresiilor](#diagramele-expresiilor)): `\1` înaintea lui `\x`, `(?P=nume)` înaintea lui `(`, `]` scăpat în clasă, cuantificatori leneși `{2,5}?` |

### Cum decurge analiza

1. **Citire** ([readers.py](cvparser/readers.py)): fișierul devine text simplu. Tabelele din Word sunt citite în ordinea din document, cu celulele separate prin tab.
2. **Normalizare**: `ş/ţ` cu sedilă devin `ș/ț`, spațiile speciale devin spații obișnuite, rândurile goale repetate dispar.
3. **Secțiuni**: expresia `SECTION` împarte textul; ce se află înaintea primului titlu este antetul.
4. **Extragere** ([extractor.py](cvparser/extractor.py)): contactele se caută în tot textul, numele în antet, iar studiile, experiența, limbile și competențele în secțiunile lor. Fiecare perioadă găsită într-o secțiune începe o intrare nouă; funcția și angajatorul se iau din rândurile de lângă ea.
5. **Fotografia** ([images.py](cvparser/images.py)): din PDF (prima pagină), DOCX și HTML (`<img src>`, inclusiv imagini `data:image/...;base64`) se păstrează doar imaginea care arată a fotografie: cel puțin 100 px, aproape pătrată și cu mii de culori (iconițele și logourile au câteva sute). Apare în locul inițialelor din interfață.
6. **Rezultat**: un obiect `CVData` și lista potrivirilor (expresie, poziție), folosită la evidențierea din interfață.

Pașii 1–4 și 6 se pot urmări în aplicație, pe pagina **Etape analiză** (vezi [Etapele analizei](#etapele-analizei)).

## Diagramele expresiilor

Diagrama din pagina **Expresii regulate** este produsă de un mic translator, scris în proiect, care citește sursa expresiei:

```
sursa expresiei ──> analiza lexicală ──> analiza sintactică ──> simplificare ──> diagramă
  (text)              TOKEN (regex)       parser recursiv       pentru afișare    (QPainter)
                      -> atomi            descendent -> arbore
```

1. **Analiza lexicală** ([regex_ast.py](cvparser/regex_ast.py)): expresia `TOKEN`, tot o expresie regulată, taie sursa în atomi: deschideri de grup (`(`, `(?:`, `(?P<nume>`, `(?<!` …), `)`, `|`, cuantificatori, clase `[...]`, secvențe `\x`, ancore, caractere. Atomii acoperă toată sursa, fără goluri.
2. **Analiza sintactică**: un parser recursiv descendent, după gramatica

   ```
   alternativă := secvență ( "|" secvență )*
   secvență    := ( atom cuantificator? )*
   atom        := grup | clasă | secvență-escape | ancoră | "." | caracter | referință
   grup        := "(" deschidere? alternativă ")"
   ```

   Greșelile sunt raportate cu poziția lor: `„(” fără „)” pereche (poziția 0)`.
3. **Verificare**: funcția `unparse` reconstruiește sursa din arbore. Testele cer ca, pentru fiecare dintre cele 19 expresii, sursa reconstruită să fie identică cu originalul, iar numărul de grupuri să fie cel raportat de modulul `re`.
4. **Simplificare**: caracterele alăturate devin un cuvânt, grupurile `(?:…)` dispar (doar grupează), alternativele imbricate urcă un nivel, iar listele lungi de variante simple (cele 39 de luni, cele 61 de tehnologii) devin un singur nod „una dintre N”.
5. **Diagrama** ([railroad.py](cvparser/railroad.py)): fiecare nod este măsurat (lățime, cât se întinde deasupra și sub linie), așezat, apoi desenat. Textul exact este o căsuță colorată, clasele de caractere căsuțe dreptunghiulare, ancorele pilule; o alternativă pune variantele una sub alta; `?` adaugă o linie care ocolește elementul, `+`, `*`, `{m,n}` o buclă de întoarcere cu eticheta „de m–n ori”; grupurile cu nume și verificările înainte / înapoi (`(?<!…)`, `(?!…)`) sunt chenare punctate, cu eticheta „nu este precedat de”, „urmat de” etc.

## Cronologia

Pagina **Cronologie** și opțiunea `--timeline` folosesc perioadele găsite de `DATE_RANGE` / `SINGLE_DATE` la extragere. Logica este în [timeline.py](cvparser/timeline.py):

- fiecare capăt al perioadei este citit cu `DATE_PARTS`; „prezent”, „Present”, „în curs” înseamnă luna curentă;
- un an fără lună este considerat aproximativ: „2019 – 2021” are 2 ani, iar în grafic capetele lui sunt estompate;
- **experiența totală** este reuniunea perioadelor de lucru, deci lunile în care două posturi se suprapun sunt numărate o singură dată;
- **pauzele** sunt perioadele de peste 6 luni fără nicio activitate, nici lucru, nici studii; la un capăt aproximativ pauza este raportată doar dacă depășește pragul chiar și în varianta cea mai scurtă posibilă;
- **suprapunerile** sunt posturile care au cel puțin 2 luni comune; suprapunerile de sub un an la un capăt aproximativ sunt ignorate, fiindcă pot proveni doar din lipsa lunii;
- un singur an la studii (anul absolvirii) este un romb, nu o bară; perioadele necompletate din șabloane (`20XX`) sunt enumerate la observații.

Aceleași calcule ajung și la chat, prin unealta `get_cv_timeline`, ca modelul local să nu fie nevoit să adune singur lunile.

## Etapele analizei

Pagina **Etape analiză** ([pipeline_page.py](cvparser/pipeline_page.py), calculele în [pipeline.py](cvparser/pipeline.py)) arată ce face fiecare pas, pe CV-ul deschis:

| Etapă | Ce se vede |
|---|---|
| 1. Citire | textul dat de cititor (pypdf, python-docx); la HTML, sursa paginii alături, cu ce elimină expresiile `HTML_*`: comentariile și blocurile `<script>`/`<style>` în roșu, tagurile estompate, adresele păstrate din `href` în albastru |
| 2. Normalizare | textul citit și textul normalizat, unul lângă altul: în stânga, cu roșu, ce s-a eliminat sau înlocuit, în dreapta, cu verde, ce a apărut în loc; deasupra, câte schimbări a făcut fiecare regulă (ș/ț cu sedilă, spații speciale, glife PDF → „•”, rânduri goale repetate …) |
| 3. Secțiuni | blocurile găsite de `SECTION`, colorate alternativ, cu titlurile evidențiate și antetul marcat separat |
| 4. Expresii | toate potrivirile, în culorile tipurilor lor, cu numărul de potriviri pe tip |
| 5. Date | textul cu potrivirile alături de obiectul `CVData` (JSON) |

Comparația dintre textul citit și cel normalizat se face întâi pe rânduri, potrivite după conținut (spațiile nu contează), apoi pe caractere, doar în rândurile diferite; testele verifică pe toate fișierele de exemplu că ce s-a eliminat și ce s-a adăugat explică exact diferența de lungime.

## Radiografia PDF

Pagina **Radiografie PDF** ([xray_page.py](cvparser/xray_page.py), potrivirea textelor în [xray.py](cvparser/xray.py)) desenează pagina cu QtPdf, modulul PDF din PySide6. Textul analizat vine însă din pypdf, iar QtPdf are propriul text, cu poziția fiecărui caracter pe pagină. Cele două diferă prin spații și rânduri noi („Graph ic De sign” față de „Graph ic Design”), așa că sunt comparate **fără spații**:

1. ambele texte sunt aduse la aceeași formă: fără spații, litere mici, fără diacritice, cu cratimele și ghilimelele unificate, fiecare caracter ținând minte poziția lui inițială;
2. fiecare potrivire, adusă la aceeași formă, este căutată în textul paginilor, de la poziția la care ar trebui să fie după potrivirea anterioară (așa un cuvânt repetat ajunge la apariția corectă); dacă nu este găsită acolo, de la început (PDF-urile cu două coloane pot avea altă ordine);
3. poziția găsită devine (pagină, început, lungime) pentru QtPdf, care întoarce dreptunghiurile textului; dreptunghiurile literelor de pe același rând sunt unite într-unul singur.

Pe cele șase PDF-uri de exemplu sunt găsite toate potrivirile, iar testele verifică că textul selectat de QtPdf este chiar textul potrivirii. Titlurile de secțiuni nu primesc chenar. Pentru DOCX, HTML și TXT pagina explică de ce nu are ce desena: aceste formate nu au o așezare fixă în pagină.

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
| `get_cv_timeline()` | experiența totală, durata fiecărui post și a studiilor, pauzele mai lungi de 6 luni, posturile suprapuse |
| `get_cv_text()` | textul citit din fișier (cel mult 6000 de caractere) |

Patru unelte citesc din [baza de date](#baza-de-date-și-căutarea-semantică) cu toate CV-urile salvate:

| Unealtă | Ce întoarce |
|---|---|
| `search_saved_cvs(query, limit)` | căutare semantică (pgvector): CV-urile care se potrivesc, fiecare cu cele mai apropiate 3 fragmente și cu cuvintele din întrebare care apar chiar în CV |
| `list_saved_cvs()` | toate CV-urile salvate: nume, fișier, funcția cea mai recentă |
| `get_saved_cv(name)` | datele unui CV salvat: experiența totală, locuri de muncă, studii, limbi, competențe, certificări |
| `compare_saved_cvs(names, criteria)` | faptele calculate pentru 2–6 CV-uri salvate și la ce este fiecare mai bun sau mai slab decât ceilalți |

Descrierile uneltelor și mesajele lor sunt în engleză, fiindcă le citește modelul.

### Cum răspunde chatul

Logica este în [cvparser/chat.py](cvparser/chat.py):

1. La deschiderea unui CV, aplicația apelează `load_cv`. Modelul primește doar privirea de ansamblu (`get_cv_overview`), nu și conținutul.
2. Întrebarea ajunge la model împreună cu lista de unelte luată de la server. Modelul cere o unealtă, apelul este executat prin MCP, iar rezultatul se întoarce la model. Sunt permise cel mult 5 runde.
3. Dacă modelul răspunde fără să ceară vreo unealtă, răspunsul lui nu este folosit: un al doilea apel, cu răspuns JSON impus de o schemă, alege unealta potrivită. Așa fiecare răspuns despre CV pornește de la date citite din el.
4. Sub fiecare răspuns, pagina arată ce unelte au fost apelate, de exemplu `get_cv_section(education)`.

Modelul se poate schimba cu variabila de mediu `CVPARSER_OLLAMA_MODEL` (trebuie să fie un model cu suport pentru unelte).

### Chat despre toate CV-urile salvate

Deasupra conversației, comutatorul **Acest CV / Toate CV-urile** alege despre ce se discută. În al doilea caz modelul răspunde din baza de date, nu din CV-ul deschis (în terminal: `python main.py --chat`, fără fișier). Pagina Chat se deschide și fără niciun CV deschis, direct în acest mod.

```
întrebare ──> model ──> search_saved_cvs("Python SQL") ──> vectorul întrebării ──> pgvector (<=>)
                 ▲                                                                      │
                 └──────────── fragmentele cele mai apropiate, cu numele CV-urilor ◄────┘
```

- Fiecare mod are instrucțiunile și uneltele lui. Modelul mic alege astfel din trei unelte, nu din nouă, iar chatul despre un singur CV rămâne neschimbat. `list_saved_cvs` nu este printre ele: lista ajunge la model în instrucțiuni, iar ca unealtă fără argumente era aleasă în locul căutării.
- La început modelul primește doar lista numelor. Conținutul îl ia prin unelte, iar dacă nu cere niciuna, pasul cu răspuns JSON impus alege una, ca la chatul despre un CV. Fiecare răspuns pornește deci de la ce s-a găsit în baza de date.
- „Cine știe Python și SQL?” ajunge la căutarea semantică. Apropierea de sens dă doar o ordine (și un CV fără legătură are scorul 0,40–0,48), de aceea unealta păstrează doar CV-urile în care apar toate cuvintele întrebării, pe cele cu o parte din cuvinte aflate la cel mult 0,16 de primul rezultat și pe cele fără niciun cuvânt, dar apropiate ca sens (scor peste 0,50 și la cel mult 0,08 de primul; așa o întrebare în română găsește un CV în engleză). Dacă nu rămâne niciunul, modelul află că nu se potrivește nimeni.
- „Compară-l pe Andrei cu Elena” ajunge la `compare_saved_cvs`. Cifrele sunt calculate în Python, cu aceleași funcții ca pagina Comparare; modelul le primește gata făcute. Fără nume („compară cei mai buni candidați pentru analist de date”), sunt comparate primele trei CV-uri găsite de căutare.
- Numele sunt recunoscute fără majuscule, diacritice și ordine. Un nume care se potrivește cu două CV-uri nu este ghicit: modelul primește variantele.

Răspunsurile sunt ale unui model mic: alege de obicei unealta potrivită, dar poate formula greșit un detaliu sau răspunde în engleză la o întrebare în română. Sub fiecare răspuns se vede unealta apelată, deci se poate verifica de unde vin datele.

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

## Compararea CV-urilor

Pagina **Comparare** (sau `python main.py --compare`) primește între 2 și 6 CV-uri și, opțional, postul sau cerința după care sunt judecate. Fișierele se aleg cu **Adaugă CV-uri** ori se trag peste fereastră. Rezultatul are trei părți:

- **Statistici**, calculate din datele extrase cu expresii regulate, fără model: experiența totală (din cronologie), numărul de locuri de muncă, cel mai înalt nivel de studii, limbile străine, competențele, certificările, pauzele în carieră. Valoarea cea mai bună de pe fiecare rând este evidențiată. O valoare care nu se poate afla din CV apare ca „necunoscută”, nu ca zero.
- **Cuvinte din cerință găsite în CV**, când există o cerință: cuvintele ei (fără cele de legătură) sunt căutate în textul fiecărui CV cu o expresie regulată care cere cuvântul întreg, deci „Java” nu se potrivește în „JavaScript”, nici „C” în „C++”. Căutarea este literală: „distribuite” nu se potrivește cu „distributed”.
- **Verdictul modelului** (Ollama, același model ca la chat): candidatul recomandat, motivarea, clasamentul și, pentru fiecare candidat, puncte forte, puncte slabe și o notă de la 1 la 10.

Modelul nu face calcule. Primește pentru fiecare CV faptele gata calculate și comparația cu ceilalți candidați („are mai puțină experiență decât X”) și răspunde într-un JSON impus de schemă. Fiecare CV este analizat într-o cerere separată: un model mic care vede toate CV-urile deodată atribuie unui candidat competențele altuia. Clasamentul urmează nota dată de model; la note egale decid potrivirea cu cerința și numărul de indicatori la care candidatul este cel mai bun. La sfârșit modelul motivează alegerea primului candidat.

Verdictul este opinia unui model de limbaj mic și poate greși, mai ales în formulări; cifrele din tabel nu depind de el. Un model mai mare dă texte mai bune: `CVPARSER_OLLAMA_MODEL` alege modelul, ca la chat. Dacă Ollama nu rulează, tabelul apare oricum, cu un mesaj de eroare în locul verdictului. O comparație durează câteva secunde pentru fiecare CV.

## Baza de date și căutarea semantică

CV-urile analizate pot fi păstrate într-o bază de date Postgres cu extensia [pgvector](https://github.com/pgvector/pgvector), care rulează în Docker. Căutarea se face după sens, nu după cuvinte: „programator Python” găsește și un CV în care scrie „Lucrez zilnic cu Python, Pandas și SQL”.

```powershell
copy .env.example .env        # apoi schimbați parola din .env (Linux/macOS: cp)
docker compose up -d          # pornește Postgres; la prima pornire creează baza de date „ai” și tabelele
ollama pull bge-m3            # modelul care transformă textul în vectori (1,2 GB)

python main.py --index samples/cv_andrei_popescu.txt samples/cv_elena_rusu.pdf
python main.py --search "analist de date cu SQL"
```

Cum funcționează:

- Extragerea rămâne cea cu expresii regulate. Datele extrase sunt împărțite în fragmente: rezumatul, fiecare loc de muncă, fiecare studiu, competențele, limbile, certificările.
- Modelul `bge-m3` (Ollama) dă fiecărui fragment un vector de 1024 de numere. Modelul este multilingv, deci o întrebare în română găsește și CV-uri în engleză.
- Tabelul `cvs` păstrează fiecare CV cu datele lui ca JSON, iar `cv_chunks` fragmentele cu vectorii, într-o coloană `vector(1024)` cu index HNSW ([db/init/01_schema.sql](db/init/01_schema.sql)).
- La căutare, întrebarea devine și ea vector, iar baza de date întoarce fragmentele cele mai apropiate (distanța cosinus, operatorul `<=>`). Pentru fiecare CV este afișat fragmentul cel mai potrivit, cu un scor între 0 și 1.
- Un CV neschimbat nu este indexat a doua oară; unul modificat își înlocuiește fragmentele.

În interfața grafică, fiecare CV deschis este salvat automat, în fundal; bara de stare spune dacă a reușit. Pagina **CV-uri salvate** arată lista din baza de date (nume, fișier, e-mail, numărul de locuri de muncă și de competențe, data salvării), iar dublu clic pe un rând deschide CV-ul. Dacă baza de date este oprită, analiza funcționează ca de obicei și pagina arată cum se pornește.

Baza de date ascultă doar pe acest calculator, pe portul 5433 (nu 5432, ca să nu se bată cu un Postgres instalat local); portul și parola se schimbă în `.env`. `docker compose down` o oprește și păstrează datele, `docker compose down -v` le șterge. Alt model de vectori se alege cu `CVPARSER_EMBED_MODEL`, dar trebuie să dea tot 1024 de numere.

### Harta vectorilor

Pagina **Harta vectorilor** desenează fragmentele din baza de date ca puncte. Un vector are 1024 de numere, așa că este proiectat pe cele două direcții în care fragmentele diferă cel mai mult (analiza componentelor principale, calculată cu `numpy` în [cvparser/vector_map.py](cvparser/vector_map.py)). Fragmentele cu sens apropiat ajung aproape unul de altul, iar fundalul colorat arată zonele aglomerate. Pe CV-urile de exemplu, fragmentele se grupează după ce descriu (studii, limbi străine, experiență și competențe), nu după persoană.

- O întrebare scrisă în câmpul de sus apare pe hartă ca stea, legată prin săgeți de cele mai apropiate cinci fragmente. Vecinii sunt căutați în spațiul complet, cu 1024 de dimensiuni, deci sunt fragmentele pe care le găsește și căutarea semantică; o săgeată poate trece pe lângă un punct care pe hartă pare mai aproape.
- Mouse-ul peste un punct arată fragmentul în panoul din dreapta; dublu clic deschide CV-ul din care provine.
- Deasupra hărții scrie cât din diferențele dintre fragmente păstrează cele două axe (în jur de 17% pe exemple): distanțele de pe hartă sunt aproximative.
- Harta se recalculează când este salvat un CV nou.

### Vizualizarea vectorilor

Notebook-ul [notebooks/vizualizare_pgvector.ipynb](notebooks/vizualizare_pgvector.ipynb) arată ce este în baza de date: harta fragmentelor (vectorii aduși la două dimensiuni, cu zonele dense și cu o întrebare legată de fragmentele cele mai apropiate), un heatmap cu asemănarea dintre CV-uri, unul cu scorul fiecărui CV pentru câteva întrebări și cele 1024 de numere ale câtorva vectori. Este salvat cu rezultatele rulării pe CV-urile de exemplu, deci graficele se văd și fără a-l rula.

```powershell
pip install -r notebooks/requirements.txt
jupyter notebook notebooks/vizualizare_pgvector.ipynb
```

## Teste

```powershell
pip install pytest
python -m pytest tests
```

Testele din [tests/test_patterns.py](tests/test_patterns.py) verifică fiecare expresie pe cazurile-limită din tabel, atât potriviri corecte, cât și texte care nu trebuie să se potrivească, plus cele patru fișiere de exemplu.

Testele din [tests/test_regex_ast.py](tests/test_regex_ast.py) verifică translatorul de expresii: atomii pentru cazuri dificile, reconstruirea exactă a fiecărei expresii din arbore, erorile cu poziție și diagrama fiecărei expresii. Testele din [tests/test_timeline.py](tests/test_timeline.py) verifică citirea perioadelor, experiența totală, pauzele și suprapunerile, inclusiv cazurile cu ani fără lună. Testele din [tests/test_pipeline.py](tests/test_pipeline.py) verifică regulile de normalizare, comparația textelor și etapele paginii, iar [tests/test_xray.py](tests/test_xray.py) găsirea potrivirilor pe pagină, inclusiv pe PDF-urile de exemplu.

Testele din [tests/test_mcp.py](tests/test_mcp.py) verifică uneltele serverului MCP și bucla de chat. Modelul este înlocuit cu unul fals, deci testele nu au nevoie de Ollama. La fel lucrează [tests/test_compare.py](tests/test_compare.py), care verifică statisticile comparației, căutarea cuvintelor din cerință, ce primește modelul și cum rezultă clasamentul. [tests/test_store.py](tests/test_store.py) verifică fragmentele, indexarea și căutarea cu o bază de date și un model false, deci nu are nevoie de Docker. [tests/test_vector_map.py](tests/test_vector_map.py) verifică proiecția, vecinii și densitatea pe vectori construiți în test.

## Structura proiectului

```
main.py                 punctul de intrare (interfață grafică sau --cli)
cvparser/
  patterns.py           expresiile regulate
  readers.py            PDF / DOCX / HTML / TXT -> text
  extractor.py          text -> date structurate
  export.py             JSON, Markdown, text pentru terminal
  regex_ast.py          expresie regulată -> atomi -> arbore (pentru diagramă)
  railroad.py           diagrama unei expresii (QPainter, export SVG)
  timeline.py           perioade -> intervale: experiență totală, pauze, suprapuneri
  pipeline.py           etapele analizei: reguli de normalizare, comparația textelor, HTML
  xray.py               potrivire -> poziția ei în textul paginii PDF
  mcp_server.py         serverul MCP (uneltele pentru model)
  chat.py               conversația: model Ollama + client MCP
  gui.py                fereastra PySide6
  chat_page.py          pagina Chat din fereastră
  compare.py            compararea CV-urilor: statistici + verdictul modelului
  compare_page.py       pagina Comparare din fereastră
  store.py              baza de date: fragmente, vectori, indexare, căutare semantică
  library_page.py       pagina CV-uri salvate din fereastră
  vector_map.py         vectorii aduși la două dimensiuni: proiecție, vecini, densitate
  map_page.py           pagina Harta vectorilor din fereastră
  settings_page.py      pagina Setări (mărimea interfeței, tema)
  timeline_page.py      pagina Cronologie (grafic Gantt)
  pipeline_page.py      pagina Etape analiză
  xray_page.py          pagina Radiografie PDF (QtPdf)
  theme.py              culori, foaie de stil, pictograme
docker-compose.yml      Postgres cu pgvector
db/init/                schema bazei de date (rulează la prima pornire)
notebooks/              vizualizarea vectorilor din pgvector (Jupyter)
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
