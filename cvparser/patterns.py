"""Toate expresiile regulate ale proiectului.

Fiecare expresie este construită din bucăți mici, cu un comentariu la fiecare
bucată. Listele lungi de cuvinte (luni, limbi, tehnologii etc.) sunt liste
Python obișnuite, unite cu „|” de funcția ``any_of``.

Lista ``PATTERNS`` de la final descrie expresiile pentru interfața grafică.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


def any_of(words: list[str]) -> str:
    """Transformă o listă de variante în „(?:a|b|c)”: se potrivește oricare dintre ele."""
    return "(?:" + "|".join(words) + ")"


# Litere mari / mici, inclusiv diacritice (ș și ț în ambele forme: cu virgulă și cu sedilă).
UP = "A-ZÀ-ÖØ-ÞĂÂÎȘȚŞŢ"
LOW = "a-zß-öø-ÿăâîșțşţ"

# Separator între o etichetă și valoare: „Nume: Ion”, „Nume<TAB>Ion” sau „Nume - Ion”.
SEP = r"[ \t]*(?::|\t| - )[ \t]*"


# --------------------------------------------------------------------------- #
# 1. E-mail
# --------------------------------------------------------------------------- #
AT = r"(?:@| ?[\[(]at[\])] ?)"     # @ sau forma ascunsă [at] / (at)
DOT = r"(?:\.| ?[\[(]dot[\])] ?)"  # . sau forma ascunsă [dot] / (dot)

EMAIL = re.compile(
    r"(?<![\w.+-])"                                   # nu începe în mijlocul unui cuvânt
    r"(?P<local>[a-z0-9][a-z0-9._%+-]*)"              # ion.popescu+cv
    + AT +
    r"(?P<domain>(?:[a-z0-9-]+" + DOT + r")+[a-z]{2,})"  # usv.ro, mail.example.co.uk
    r"(?![a-z0-9-])",                                 # punctul de la final de propoziție rămâne afară
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# 2. Telefon
# --------------------------------------------------------------------------- #
PHONE = re.compile(
    r"(?<![\w/+.-])"                              # nu în mijlocul unei date sau al unui link
    r"(?:"
    r"(?P<intl>(?:\+|00)[1-9]\d{0,2})"            # prefix internațional: +40, 0040, +373, +44
    r"(?:[ .-]?\(?\d{1,4}\)?){2,5}"               # apoi grupuri de cifre: 745 123 456, (0) 7700
    r"|\(?0\d{2,3}\)?(?:[ .-]?\d{3}){2}"          # 0745 123 456, (0230) 520 081, 069 123 456
    r"|0\d{3}(?:[ .-]?\d{2}){3}"                  # 0745 12 34 56
    r"|\(?[2-9]\d{2}\)?[ .-]\d{3}[ .-]\d{4}"      # SUA: (212) 256-1414
    r")"
    r"(?![\w/]|[.-]\d)"                           # nu continuă cu alte cifre
)

# --------------------------------------------------------------------------- #
# 3. Linkuri
# --------------------------------------------------------------------------- #
# Fără IGNORECASE: domeniile se scriu cu litere mici, deci „ASP.NET” nu este link.
TLDS = ["ro", "md", "com", "net", "org", "eu", "io", "dev", "me", "app", "tech", "info"]

URL = re.compile(
    r"(?<![@\w./-])"                                       # nu domeniul unei adrese de e-mail
    r"(?P<url>"
    r"(?:https?://|www\.)[^\s<>\"']+"                      # link complet: https://… sau www.…
    r"|[a-z0-9-]+(?:\.[a-z0-9-]+)*\." + any_of(TLDS) +     # fără http: github.com, ion.dev
    r"(?:/[^\s<>\"']*)?"                                   # cu calea opțională: /in/ion
    r")"
    r"(?<![.,;:!?)\]}'\"])"                                # fără punctuația de la final
    r"(?![\w@])"                                           # „maria.ro@gmail.com” nu este link
)

# Tipul profilului, după domeniu.
PROFILE = re.compile(
    r"(?P<linkedin>linkedin\.com/)"
    r"|(?P<github>github\.com/)"
    r"|(?P<gitlab>gitlab\.com/)"
    r"|(?P<social>facebook\.com/|instagram\.com/|t\.me/)",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# 4. Date și perioade
# --------------------------------------------------------------------------- #
MONTHS = [
    "ianuarie", "january", "ian", "jan",
    "februarie", "february", "feb",
    "martie", "march", "mar",
    "aprilie", "april", "apr",
    "mai", "may",
    "iunie", "june", "iun", "jun",
    "iulie", "july", "iul", "jul",
    "august", "aug",
    "septembrie", "september", "sept", "sep",
    "octombrie", "october", "oct",
    "noiembrie", "november", "noi", "nov",
    "decembrie", "december", "dec",
]
MONTH = any_of(MONTHS) + r"\.?"                # „Mar”, „Mar.”, „martie”
YEAR = r"(?:19|20)(?:\d\d|XX)"                 # 1999, 2023 sau „20XX” (an necompletat în șabloane)
DAY = r"(?:0?[1-9]|[12]\d|3[01])"              # 1-31
MON = r"(?:0?[1-9]|1[0-2])"                    # 1-12

# O dată poate fi: „Mar 2021”, „03/2021”, „15.03.2021” sau doar „2021”.
DATE = any_of([
    MONTH + " +" + YEAR,                       # Mar 2021
    "(?:" + DAY + "[/.])?" + MON + "[/.]" + YEAR,  # 03/2021, 15.03.2021
    YEAR,                                      # 2021
])

NOW = any_of([
    "prezent", "present", "[îi]n curs", "currently", "current", "now",
    "actual", "azi", "today", "ongoing", "acum",
])

# Între cele două date: cratimă, en dash, em dash, „to”, „până în”, „până la”.
DASH = any_of(["[-–—−]+", "to", "p[âa]n[ăa] [îi]n", "p[âa]n[ăa] la"])

DATE_RANGE = re.compile(
    r"(?<![\w/.])"                             # nu în mijlocul unui cuvânt sau număr
    r"(?P<start>" + DATE + ")"
    r"[ \t]*" + DASH + r"[ \t]*"
    r"(?P<end>" + DATE + "|" + NOW + ")"
    r"(?![\w/])",
    re.IGNORECASE,
)

# O singură dată; folosită când secțiunea nu are intervale („2021  Licență ...”).
SINGLE_DATE = re.compile(r"(?<![\w/.])(?P<start>" + DATE + r")(?![\w/])", re.IGNORECASE)

# Sfârșitul unei perioade rupte pe două rânduri („May 2019 Designer” / „Present”).
PERIOD_END = re.compile(DATE + "|" + NOW, re.IGNORECASE)

# Părțile unei date găsite de DATE, pentru cronologie: aceleași trei forme, dar cu grupuri cu nume.
DATE_PARTS = re.compile(
    r"^(?:"
    r"(?P<month_name>" + any_of(MONTHS) + r")\.? +(?P<year1>" + YEAR + ")"     # Mar 2021, Ian. 2021
    r"|(?:(?P<day>" + DAY + r")[/.])?(?P<month>" + MON + r")[/.](?P<year2>" + YEAR + ")"  # 03/2021, 15.03.2021
    r"|(?P<year3>" + YEAR + ")"                                                # 2021
    r")$",
    re.IGNORECASE,
)
NOW_WORD = re.compile(r"^" + NOW + r"$", re.IGNORECASE)   # „prezent”, „Present”, „în curs”

# --------------------------------------------------------------------------- #
# 5. Titluri de secțiuni (română și engleză, cu sau fără diacritice)
# --------------------------------------------------------------------------- #
# Ordinea contează: „Competențe lingvistice” trebuie găsit la limbi, înainte de competențe.
SECTION_TITLES = {
    "experience": [
        "experien[țţt][ăa](?: +profesional[ăa]| +de +munc[ăa])?",
        "(?:work|professional) +experience",
        "experience",
        "employment(?: +history)?",
        "activitate +profesional[ăa]",
        "locuri +de +munc[ăa]",
    ],
    "education": [
        "educa[țţt]ie(?: +[șşs]i +formare)?",
        "studii",
        "formare(?: +profesional[ăa])?",
        "education(?: +and +training)?",
        "academic +background",
        "qualifications",
    ],
    "languages": [
        "limbi(?: +str[ăa]ine)?(?: +cunoscute)?",
        "competen[țţt]e +lingvistice",
        "languages?",
        "language +skills",
    ],
    "skills": [
        "competen[țţt]e(?: +(?:personale|tehnice|digitale|profesionale|it))?",
        "abilit[ăa][țţt]i(?: +tehnice)?",
        r"aptitudini(?: +[șşs]i +competen[țţt]e(?: +\w+)?)?",
        "(?:(?:technical|digital|key|hard|soft|core|it) +)?skills",
        "tehnologii",
        "technologies",
    ],
    "projects": [
        "proiecte(?: +personale)?",
        "(?:(?:personal|selected) +)?projects",
    ],
    "summary": [
        "profil(?: +profesional)?", "despre +mine", "rezumat", "summary", "profile",
        "about(?: +me)?", "obiectiv(?: +profesional)?", "objective",
        "(?:career|professional) +summary",
    ],
    "certifications": [
        "certific[ăa]ri", "certificate", "certifications?",
        "cursuri(?: +[șşs]i +certific[ăa]ri)?", "courses", "training",
    ],
    "personal": [
        "(?:date|informa[țţt]ii) +personale",
        "date +de +contact",
        "personal +(?:information|details|data)",
        "contact(?: +details)?",
    ],
    "other": [
        "hobby(?:-uri|uri|s)?", "interese", "interests", "referin[țţt]e", "references",
        "voluntariat", "volunteer(?:ing)?(?: +experience)?", "premii", "awards",
        "publica[țţt]ii", "publications", "recognition", "achievements",
        "realiz[ăa]ri", "distinc[țţt]ii",
    ],
}

# Fiecare tip de secțiune devine un grup cu nume: (?P<experience>...)|(?P<education>...)|...
# După potrivire, m.lastgroup spune ce secțiune a fost găsită.
SECTION_GROUPS = "|".join(
    "(?P<" + kind + ">" + "|".join(titles) + ")" for kind, titles in SECTION_TITLES.items()
)

SECTION = re.compile(
    r"^[ \t]*"
    r"(?:\d+[.)] *|[•▪■#*-]+ *)?"          # numerotare sau marcator opțional: „2.”, „•”
    r"(?:" + SECTION_GROUPS + ")"
    r"[ \t]*:?[ \t]*$",                    # titlul ocupă tot rândul; „:” la final e opțional
    re.IGNORECASE | re.MULTILINE,
)

# Aceeași expresie, dar fără spații obligatorii între cuvinte. Folosită pentru titlurile
# cu litere spațiate din unele PDF-uri („Pr o fe s s io n a l  Ex pe r i e n ce”),
# după ce spațiile sunt eliminate.
SECTION_SPACED = re.compile(SECTION.pattern.replace(" +", " *"), re.IGNORECASE | re.MULTILINE)

# --------------------------------------------------------------------------- #
# 6. Nume
# --------------------------------------------------------------------------- #
# a) Cu etichetă: „Nume / Prenume: POPESCU Ion”, „Name: John Smith”.
NAME_LABELS = [
    "nume(?:le)? *(?:/|,|[șş]i) *prenume(?:le)?",   # Nume / Prenume
    "prenume(?:le)? *(?:/|,|[șş]i) *nume(?:le)?",   # Prenume și nume
    "nume(?:le)?", "nume +complet", "full +name", "name",
]

NAME_LABEL = re.compile(
    r"^[ \t]*" + any_of(NAME_LABELS) + SEP +
    r"(?P<name>[^\n\t\d@]+?)"                       # numele: fără cifre și fără @
    r"[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# b) Fără etichetă: un rând format doar din 2-4 cuvinte scrise cu majusculă.
WORD = "(?:[" + UP + "][" + LOW + "]+|[" + UP + "]{2,})"   # Popescu sau POPESCU
NAME_WORD = (
    "(?:[" + UP + "]['’])?"     # O'Brien, D'Angelo
    + WORD +
    "(?:[-'’]" + WORD + ")*"    # Popescu-Munteanu
)
INITIAL = "[" + UP + r"]\."     # „A.” din „John A. Smith”

NAME_LINE = re.compile(
    r"^[ \t]*"
    r"(?P<name>" + NAME_WORD + "(?: +(?:" + NAME_WORD + "|" + INITIAL + ")){1,3})"
    r"[ \t]*$",
    re.MULTILINE,  # fără IGNORECASE: majusculele contează aici
)

# Cuvinte care apar în rânduri ce arată a nume, dar nu sunt (titlul documentului, postul).
NOT_A_NAME_WORDS = [
    "curriculum", "vitae", "cv", "resume", "europass", "developer", "engineer", "inginer",
    "programator", "student", "manager", "designer", "analyst", "analist", "consultant",
    "specialist", "intern", "junior", "senior", "software", "web", "data", "full", "stack",
    "frontend", "backend", "profil", "contact", "date", "personale", "universitatea",
    "university", "facultatea", "str", "strada",
]
NOT_A_NAME = re.compile(r"\b" + any_of(NOT_A_NAME_WORDS) + r"\b", re.IGNORECASE)

# --------------------------------------------------------------------------- #
# 7. Data nașterii
# --------------------------------------------------------------------------- #
BIRTH_LABELS = [
    "data na[șşs]terii",
    "n[ăa]scut[ăa]?(?: (?:la|pe|[îi]n))?",   # născut pe, născută la
    "date of birth", "birth ?date", "born(?: on)?", r"d\.o\.b\.?",
]
ORD = "(?:st|nd|rd|th)?"   # 4th, 1st

BIRTH_DATE = re.compile(
    any_of(BIRTH_LABELS) + r"[ \t]*[:\t-]?[ \t]*"
    r"(?:"
    r"(?P<d>" + DAY + ")[./-](?P<m>" + MON + ")[./-](?P<y>" + YEAR + ")"                 # 15.03.1999
    r"|(?P<y2>" + YEAR + ")-(?P<m2>" + MON + ")-(?P<d2>" + DAY + ")"                     # 1999-03-15
    r"|(?P<d3>" + DAY + ")" + ORD + " (?P<mon3>" + MONTH + "),? (?P<y3>" + YEAR + ")"    # 15 martie 1999
    r"|(?P<mon4>" + MONTH + ") (?P<d4>" + DAY + ")" + ORD + ",? (?P<y4>" + YEAR + ")"    # March 15, 1999
    r")"
    r"(?!\d)",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# 8. Adresă
# --------------------------------------------------------------------------- #
ADDRESS_LABELS = [
    "adres[ăa]", "address", "domiciliu", "loca[țţt]ie", "location", "localitate",
    "ora[șşs]", "city",
]
STREETS = [
    r"str(?:ada|\.)", "b-?dul", r"bd\.", "bulevardul", "aleea", "calea",
    r"[șşs]os(?:eaua|\.)", "pia[țţt]a",
]

ADDRESS = re.compile(
    r"^[ \t]*(?:"
    + any_of(ADDRESS_LABELS) + SEP + r"(?P<labelled>[^\n\t]+?)"   # Adresa: Str. Mihai Eminescu 1
    r"|(?P<street>" + any_of(STREETS) + r" [^\n\t]+?)"            # Str. Mihai Eminescu 1
    r")[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# --------------------------------------------------------------------------- #
# 9. Studii: diplomă și instituție
# --------------------------------------------------------------------------- #
# „(?-i:...)” = în bucata asta contează majusculele, ca „BA” să nu se găsească în „Embassy”.
DEGREE = re.compile(
    r"(?<![\w.])"
    r"(?:"
    r"(?P<phd>doctorat|doctor [îi]n|doctoral|doctorate|ph\.? ?d\.?)"
    r"|(?P<master>master(?:at|and|['’]?s)?|m\.?sc\.?|m\.?eng\.?|mba|(?-i:MFA|M\.F\.A\.|M\.A\.|M\.S\.))"
    r"|(?P<bachelor>licen[țţt][ăa]|licen[țţt]iat[ăa]?|bachelor(?:['’]?s)?|b\.?sc\.?|b\.?eng\.?"
    r"|inginer|ing\.|(?-i:B\.?F\.?A\.?|B\.?A\.?|B\.?S\.?))"
    r"|(?P<highschool>bacalaureat|liceul?|colegiul?|high school)"
    r")"
    r"(?!\w)",
    re.IGNORECASE,
)
DEGREE_LEVELS = {
    "phd": "Doctorat",
    "master": "Master",
    "bachelor": "Licență",
    "highschool": "Liceu",
}

SCHOOL_WORDS = [
    "universitatea", "academia", "colegiul", "liceul", "[șşs]coala", "institutul",
    "facultatea", "university", "college", "institute", "academy", "faculty",
]
ACRONYMS = ["USV", "UPB", "UBB", "UAIC", "UTM", "USM", "ASE", "ASEM", "UTCN", "UPT", "UVT", "USARB", "ULIM", "MIT"]
# Un cuvânt din numele instituției: nu începe cu cifră sau cratimă și nu conține , ; | ( ).
# Așa numele se oprește la virgulă, paranteză, an sau „ - ”.
INST_WORD = r"[^\s,;|()\d–—-][^\s,;|()]*"

INSTITUTION = re.compile(
    r"(?<!\w)"
    r"(?P<inst>"
    + any_of(SCHOOL_WORDS) + "(?: +" + INST_WORD + "){1,9}"                  # Universitatea din București
    + r"|(?-i:(?:[A-Z][\w.&'’-]* +){1,4}(?:University|College|Institute|Academy|School))"  # Technical University
    + "(?: +of(?: +" + INST_WORD + "){1,5})?"                                # ... of Munich
    + r"|(?-i:\b" + any_of(ACRONYMS) + r"\b)"                               # USV, UTM
    + ")",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# 10. Companie și funcție
# --------------------------------------------------------------------------- #
# Forma juridică arată care parte a rândului este angajatorul: „Soft Expert S.R.L.”.
LEGAL_FORMS = [
    r"S\.? ?R\.? ?L\.?", r"S\.?A\.?", r"S\.?C\.?", r"P\.?F\.?A\.?", r"Ltd\.?", r"Inc\.?",
    "LLC", "GmbH", r"Corp\.?", "PLC", r"B\.?V\.?",
]
COMPANY = re.compile(r"(?<![\w.])" + any_of(LEGAL_FORMS) + r"(?!\w)")

# Cuvinte care arată că o parte a rândului este postul, nu angajatorul.
JOB_WORDS = [
    "programator", "dezvoltator", "inginer[ăa]?", "analist[ăa]?", "tester", "stagiar[ăa]?",
    "practicant[ăa]?", "intern", "consultant", "specialist", "manager", "director",
    "coordonator", "coordinator", "administrator", "asistent[ăa]?", "assistant", "associate",
    "representative", "reprezentant", "supervisor", "developer", "engineer", "designer",
    "architect", "arhitect", "analyst", "lead", "officer", "teacher", "profesor", "contabil",
    "accountant", "technician", "tehnician", "operator", "agent", "ambassador", "researcher",
    "cercet[ăa]tor", "lector", "trainer", "editor", "writer", "scientist", "recruiter",
    "advisor", "consilier", "freelancer", "founder", "fondator", "owner", "head", "chief",
    "ceo", "cto",
]
JOB_TITLE = re.compile(r"(?<![\w-])" + any_of(JOB_WORDS) + r"(?![\w-])", re.IGNORECASE)

# --------------------------------------------------------------------------- #
# 11. Câmpuri Europass („Funcția sau postul ocupat<TAB>Programator”)
# --------------------------------------------------------------------------- #
EUROPASS_LABELS = {
    "period": ["perioada", "period", "dates?"],
    "title": [
        "func[țţt]ia(?: +sau +postul +ocupat)?", "postul(?: +ocupat)?", "pozi[țţt]ia",
        "position", "job +title", "occupation(?: +or +position +held)?",
    ],
    "org": [
        "numele(?: +[șşs]i +adresa)? +angajatorului", "angajator", "companie", "company",
        "employer", "name +(?:and +address +)?of +employer",
    ],
    "degree": [
        "calificarea(?: */ *diploma)?(?: +ob[țţt]inut[ăa])?", "diploma(?: +ob[țţt]inut[ăa])?",
        "specializarea", "title +of +qualification(?: +awarded)?", "qualification",
    ],
    "inst": [
        r"numele +[șşs]i +tipul +institu[țţt]iei[^\n\t:]*",
        "institu[țţt]ia(?: +de +[îi]nv[ăa][țţt][ăa]m[âa]nt)?",
        "institution",
        r"name +and +type +of +organisation[^\n\t:]*",
    ],
}

EUROPASS_FIELD = re.compile(
    r"^[ \t]*"
    r"(?:" + "|".join("(?P<" + k + ">" + "|".join(v) + ")" for k, v in EUROPASS_LABELS.items()) + ")"
    + SEP +
    r"(?P<value>[^\n]+?)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# --------------------------------------------------------------------------- #
# 12. Limbi străine și nivel
# --------------------------------------------------------------------------- #
LANGUAGES = [
    "rom[âa]n[ăa]", "romanian", "englez[ăa]", "english", "francez[ăa]", "french",
    "german[ăa]?", "spaniol[ăa]", "spanish", "italian[ăa]?", "rus[ăa]", "russian",
    "ucrainean[ăa]", "ukrainian", "maghiar[ăa]", "hungarian", "portughez[ăa]", "portuguese",
    "chinez[ăa]", "chinese", "japonez[ăa]", "japanese", "turc[ăa]", "turkish", "bulgar[ăa]",
    "bulgarian", "polonez[ăa]", "polish", "olandez[ăa]", "dutch", "greac[ăa]", "greek",
    "arab[ăa]", "arabic", "coreean[ăa]", "korean",
]
LEVELS = [
    r"[ABC][12](?: ?/ ?[ABC][12])?(?![\w+])",   # nivel CEFR: B2, B2/C1
    "native(?: +speaker)?", "nativ[ăa]?", "(?:limb[ăa] +)?matern[ăa]", "mother +tongue",
    "fluent[ăa]?", "avansat[ăa]?", "advanced", "proficient", "mediu", "medie",
    "intermedia(?:r|te)", "[îi]ncep[ăa]tor", "beginner", "basic", "elementar",
    "conversa[țţt]ional", "conversational",
]
LANG = any_of(LANGUAGES) + r"(?!\w)"   # (?!\w): „German” nu se potrivește în „Germany”
LEVEL = any_of(LEVELS) + r"(?!\w)"

LANGUAGE = re.compile(
    r"(?<!\w)(?:"
    # „Limba maternă: Română”
    r"(?:limb[ăa] +matern[ăa]|mother +tongue(?:\(s\))?|native +language)[ \t]*[:\t-]?[ \t]*"
    r"(?P<native_lang>" + LANG + ")"
    # „Engleză - C1”, „English (B2)”, „Franceză: nivel avansat”
    r"|(?P<lang>" + LANG + ")"
    r"(?:[ \t:(,–—-]{0,6}(?:nivel(?:ul)? +|level +)?(?P<level>" + LEVEL + "))?"
    r")",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# 13. Competențe
# --------------------------------------------------------------------------- #
# Separatorul dintr-o listă de competențe: , ; | • tab, „ - ” sau 3+ spații.
# Nu se separă după „.”, „+” sau „#”, deci „C++”, „C#”, „.NET”, „Node.js” rămân întregi.
SKILL_SPLIT = re.compile(
    r"[ \t]*"
    r"(?:"
    r"[;|•▪●■◦·§\n\t]"        # separatori simpli
    r"|,(?![^()\n]*\))"       # virgulă, dar nu una din paranteze: „Python (Django, Flask)”
    r"| [-–—] "               # „ - ”
    r"| {3,}"                 # trei sau mai multe spații
    r")"
    r"[ \t]*"
)

# Eticheta de la începutul rândului: „Limbaje de programare: Python, C++”
# (în tabele, eticheta este prima celulă, deci e urmată de tab).
SKILL_LABEL = re.compile(r"^[ \t]*(?:[-•▪●■◦·§*–][ \t]+)?(?P<label>[^:\t\n(,;|]{2,40})(?::|\t)[ \t]*")

# Tehnologii cunoscute, căutate în tot textul când CV-ul nu are secțiune de competențe.
TECH_WORDS = [
    "C++", "C#", ".NET", "ASP.NET", "Node.js", "React.js", "React", "Vue.js", "Vue", "Angular",
    "TypeScript", "JavaScript", "Java", "Python", "PHP", "Laravel", "Django", "Flask",
    "FastAPI", "Spring Boot", "Spring", "Kotlin", "Swift", "Flutter", "Dart", "Golang", "Go",
    "Rust", "Ruby", "SQL", "MySQL", "PostgreSQL", "SQLite", "MongoDB", "Redis", "Docker",
    "Kubernetes", "Git", "Linux", "HTML5", "HTML", "CSS3", "CSS", "SASS", "Tailwind",
    "Bootstrap", "AWS", "Azure", "TensorFlow", "PyTorch", "Pandas", "NumPy", "Qt", "PySide6",
    "PySide", "Unity", "Ansible", "Figma", "Excel", "Photoshop", "MATLAB",
]
TECH = re.compile(
    r"(?<![\w+#.-])"
    + any_of([re.escape(w) for w in TECH_WORDS]) +   # re.escape: „+”, „#”, „.” sunt caractere obișnuite
    r"(?![\w+#]|\.\w)"                              # „Java” nu în „JavaScript”, „C” nu în „C++”
)

# --------------------------------------------------------------------------- #
# 14. Curățarea HTML-ului (folosite în readers.py)
# --------------------------------------------------------------------------- #
# Blocuri al căror text nu se vede. \1 cere la închidere același tag ca la deschidere.
HTML_HIDDEN = re.compile(
    r"<(script|style|head|noscript|template)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# <a href="...">text</a>: adresa poate fi doar în atribut.
HTML_LINK = re.compile(
    r"""<a\b[^>]*?\bhref\s*=\s*(["'])(?P<href>.*?)\1[^>]*>(?P<text>.*?)</a\s*>""",
    re.IGNORECASE | re.DOTALL,
)
HTML_CELL = re.compile(r"</t[dh]\s*>", re.IGNORECASE)   # sfârșit de celulă -> tab
HTML_BLOCK = re.compile(                                 # taguri de bloc -> rând nou
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|table|section|article|header|footer|aside|main|dl|dt|dd|hr)\b[^>]*>",
    re.IGNORECASE,
)
HTML_TAG = re.compile(r"<[^>]+>")                        # orice alt tag

# Imagini din HTML (folosite în images.py, pentru fotografia din CV).
# <img ... src="poza.jpg">: \1 cere același fel de ghilimele la final.
HTML_IMG = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*(["'])(?P<src>.*?)\1""", re.IGNORECASE | re.DOTALL)
# Imagine pusă direct în pagină: „data:image/png;base64,iVBORw0...”.
DATA_URI = re.compile(r"^data:image/(?P<type>png|jpe?g|gif|webp|bmp);base64,(?P<data>[A-Za-z0-9+/=\s]+)$", re.IGNORECASE)

# Marcator de listă la început de rând: „- ”, „• ”, „1. ”.
BULLET = re.compile(r"^[ \t]*(?:[-•▪●■◦·§*–—][ \t]+|\d{1,2}[.)][ \t]+)")


# --------------------------------------------------------------------------- #
# Lista afișată în interfață
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PatternInfo:
    key: str
    title: str
    description: str
    regex: re.Pattern
    field: str  # grupa de culoare folosită la evidențiere

    @property
    def source(self) -> str:
        return self.regex.pattern


PATTERNS: list[PatternInfo] = [
    PatternInfo("email", "E-mail", "Adrese de e-mail, inclusiv forma ascunsă „nume [at] domeniu [dot] ro”.", EMAIL, "contact"),
    PatternInfo("phone", "Telefon", "Numere RO/MD și internaționale, cu spații, puncte, cratime sau paranteze.", PHONE, "contact"),
    PatternInfo("url", "Linkuri", "LinkedIn, GitHub, site personal; cu sau fără http:// și www.", URL, "contact"),
    PatternInfo("date_range", "Perioade", "Intervale: „2019 - 2023”, „03/2020 – prezent”, „Ian. 2021 - Mar 2022”.", DATE_RANGE, "date"),
    PatternInfo("single_date", "Dată simplă", "Un an sau lună + an, când secțiunea nu are intervale.", SINGLE_DATE, "date"),
    PatternInfo("section", "Titluri de secțiuni", "Experiență, Educație, Competențe, Limbi etc., în română și engleză.", SECTION, "section"),
    PatternInfo("name_label", "Nume (cu etichetă)", "„Nume / Prenume: …”, „Name: …” (format Europass).", NAME_LABEL, "name"),
    PatternInfo("name_line", "Nume (rând liber)", "Rând din 2-4 cuvinte cu majusculă; acceptă cratimă, apostrof, inițială.", NAME_LINE, "name"),
    PatternInfo("birth_date", "Data nașterii", "„15.03.1999”, „1999-03-15”, „15 martie 1999”, „March 15, 1999”.", BIRTH_DATE, "personal"),
    PatternInfo("address", "Adresă", "Cu etichetă („Adresa: …”) sau rând care începe cu Str., Bd., Aleea.", ADDRESS, "personal"),
    PatternInfo("degree", "Diplomă", "Licență, Master, Doctorat, BSc, MSc, PhD, Bacalaureat.", DEGREE, "education"),
    PatternInfo("institution", "Instituție", "Universități, facultăți, licee și acronime (USV, UTM, UPB).", INSTITUTION, "education"),
    PatternInfo("company", "Companie", "Forma juridică (SRL, SA, Ltd, GmbH) arată care parte este angajatorul.", COMPANY, "experience"),
    PatternInfo("job_title", "Funcție", "Cuvinte ca Developer, Analist, Manager: arată care parte a rândului este postul.", JOB_TITLE, "experience"),
    PatternInfo("europass", "Câmpuri Europass", "Rânduri „etichetă – valoare” din tabelele Europass.", EUROPASS_FIELD, "experience"),
    PatternInfo("language", "Limbi străine", "Limba și nivelul: CEFR (A1–C2), nativ, avansat, mediu.", LANGUAGE, "language"),
    PatternInfo("skill_split", "Listă de competențe", "Separă lista fără a rupe „C++”, „C#”, „.NET” sau „Python (Django, Flask)”.", SKILL_SPLIT, "skill"),
    PatternInfo("tech", "Tehnologii cunoscute", "Dicționar de tehnologii, folosit când lipsește secțiunea de competențe.", TECH, "skill"),
    PatternInfo("html", "Curățare HTML", "Elimină <script>/<style>, păstrează adresele din href, transformă tagurile în rânduri.", HTML_HIDDEN, "section"),
]

PATTERN_BY_KEY = {p.key: p for p in PATTERNS}
