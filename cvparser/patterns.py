"""Toate expresiile regulate ale proiectului.

Fiecare expresie este compilată cu ``re.VERBOSE`` ca să poată fi comentată
rând cu rând și folosește grupuri denumite. Lista ``PATTERNS`` de la final
descrie expresiile pentru interfața grafică și pentru documentație.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass

VX = re.VERBOSE
VXI = re.VERBOSE | re.IGNORECASE
VXM = re.VERBOSE | re.MULTILINE
VXIM = re.VERBOSE | re.IGNORECASE | re.MULTILINE

# Litere mari / mici, inclusiv diacritice românești (ambele variante de ș și ț).
UP = "A-ZÀ-ÖØ-ÞĂÂÎȘȚŞŢ"
LOW = "a-zß-öø-ÿăâîșțşţ"

# Separator între o etichetă și valoarea ei: „:”, tab (celulă de tabel) sau „ - ”.
SEP = r"[ \t]*(?::|\t|[ ]-[ ])[ \t]*"


# --------------------------------------------------------------------------- #
# 1. E-mail
# --------------------------------------------------------------------------- #
EMAIL = re.compile(
    r"""
    (?<![\w.+-])                              # nu începe în mijlocul altui cuvânt
    (?P<local>[a-z0-9][a-z0-9._%+-]*)         # ion.popescu+cv
    (?P<at>@|[ ]?[\[({][ ]?at[ ]?[\])}][ ]?)  # @ sau forma ascunsă [at] / (at)
    (?P<domain>
        (?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?    # etichetă: fără cratimă la capete
           (?:\.|[ ]?[\[({][ ]?dot[ ]?[\])}][ ]?)   # . sau [dot]
        )+
        [a-z]{2,24}                           # TLD
    )
    (?![a-z0-9-])                             # punctul de la final de propoziție rămâne afară
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 2. Telefon
# --------------------------------------------------------------------------- #
PHONE = re.compile(
    r"""
    (?<![\w/+.-])                             # nu în interiorul unei date sau al unui URL
    (?:
        (?P<intl>(?:\+|00)[1-9]\d{0,2})       # +40, 0040, +373, +1
        (?:[ .-]?\(?\d{1,4}\)?){2,5}          # grupuri de cifre, opțional în paranteze: (0) 745
      |
        \(?0\d{2,3}\)?                        # prefix național: 0745, (0230), 069
        (?:[ .-]?\d{3}){2}                    # 123 456
      |
        0\d{3}(?:[ .-]?\d{2}){3}              # 0745 12 34 56
      |
        \(?[2-9]\d{2}\)?[ .-]\d{3}[ .-]\d{4}  # format nord-american: (212) 256-1414
    )
    (?![\w/]|[.-]\d)                          # nu continuă cu alte cifre
    """,
    VX,
)

# --------------------------------------------------------------------------- #
# 3. Linkuri (cu sau fără http://, www.)
# --------------------------------------------------------------------------- #
URL = re.compile(
    r"""
    (?<![@\w./-])                             # nu domeniul unei adrese de e-mail
    (?P<url>
        (?:https?://|www\.)[^\s<>"'`]+        # link complet
      |
        (?:[a-z0-9-]+\.)*                     # subdomeniu opțional: ro.linkedin.com
        (?P<host>linkedin\.com|github\.com|gitlab\.com|bitbucket\.org|behance\.net
            |dribbble\.com|stackoverflow\.com|kaggle\.com|medium\.com|orcid\.org
            |researchgate\.net|facebook\.com|instagram\.com|t\.me)
        (?:/[^\s<>"'`]*)?
      |
        (?-i:[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*  # domeniu simplu, doar litere mici,
            \.(?:ro|md|com|net|org|eu|io|dev|me|app|tech|info))   # ca „ASP.NET” să nu fie link
        (?:/[^\s<>"'`]*)?
    )
    (?<![.,;:!?)\]}'"])                       # fără punctuația de la final
    (?![\w@])                                 # „maria.ro@gmail.com” nu este link
    """,
    VXI,
)

# Tipul profilului, dedus din link.
PROFILE = re.compile(
    r"""
    (?P<linkedin>linkedin\.com/[\w%./-]+)
  | (?P<github>github\.com/[\w-]+)
  | (?P<gitlab>gitlab\.com/[\w.-]+)
  | (?P<social>(?:facebook|instagram)\.com/|t\.me/)
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 4. Perioade (interval de date)
# --------------------------------------------------------------------------- #
MONTH = r"""(?:
        ian(?:uarie)?|jan(?:uary)?|feb(?:ruarie|ruary)?|mar(?:tie|ch)?|apr(?:ilie|il)?
       |mai|may|iun(?:ie)?|jun(?:e)?|iul(?:ie)?|jul(?:y)?|aug(?:ust)?
       |sep(?:t(?:embrie|ember)?)?|oct(?:ombrie|ober)?|no[iv](?:embrie|ember)?|dec(?:embrie|ember)?
    )\.?"""
YEAR = r"(?:19|20)(?:\d{2}|XX)"       # „20XX”: an necompletat într-un șablon
DAY = r"(?:0?[1-9]|[12]\d|3[01])"
MON = r"(?:0?[1-9]|1[0-2])"
# O dată: „2021”, „03/2021”, „15.03.2021”, „Mar. 2021”, „martie 2021”.
DATE = (
    r"(?:(?:" + MONTH + r"[ ]+|(?:" + DAY + r"[/.])?" + MON + r"[/.])?" + YEAR + r")"
)
NOW = r"prezent|present|[îi]n[ ]curs|current(?:ly)?|now|actual|azi|today|ongoing|acum"
# Sfârșitul unei perioade rupte pe două rânduri: „May 2019 Designer” / „Present”.
PERIOD_END = re.compile("(?:" + DATE + "|" + NOW + ")", VXI)

DATE_RANGE = re.compile(
    r"""
    (?<![\w/.])
    (?P<start>""" + DATE + r""")
    [ \t]*(?:[-–—−]+|\bto\b|p[âa]n[ăa][ ](?:[îi]n|la))[ \t]*   # cratimă, en/em dash, „până în”
    (?P<end>""" + DATE + "|" + NOW + r""")
    (?![\w/])
    """,
    VXI,
)

# O singură dată; folosită când secțiunea nu are intervale („2021  Licență ...”).
SINGLE_DATE = re.compile(r"(?<![\w/.])(?P<start>" + DATE + r")(?![\w/])", VXI)

# --------------------------------------------------------------------------- #
# 5. Titluri de secțiuni (română și engleză, cu sau fără diacritice)
# --------------------------------------------------------------------------- #
SECTION = re.compile(
    r"""
    ^[ \t]*
    (?:\d+[.)][ ]*|[•▪■\#*-]+[ ]*)?           # numerotare sau marcator opțional
    (?:
        (?P<experience>experien[țţt][ăa](?:[ ]+(?:profesional[ăa]|de[ ]+munc[ăa]))?
            |(?:work|professional)[ ]+experience|experience|employment(?:[ ]+history)?
            |activitate[ ]+profesional[ăa]|locuri[ ]+de[ ]+munc[ăa])
      | (?P<education>educa[țţt]ie(?:[ ]+[șşs]i[ ]+formare)?|studii|formare(?:[ ]+profesional[ăa])?
            |education(?:[ ]+and[ ]+training)?|academic[ ]+background|qualifications)
      | (?P<languages>limbi(?:[ ]+str[ăa]ine)?(?:[ ]+cunoscute)?|competen[țţt]e[ ]+lingvistice
            |languages?|language[ ]+skills)
      | (?P<skills>competen[țţt]e(?:[ ]+(?:personale|tehnice|digitale|profesionale|it))?
            |abilit[ăa][țţt]i(?:[ ]+tehnice)?|aptitudini(?:[ ]+[șşs]i[ ]+competen[țţt]e(?:[ ]+\w+)?)?
            |(?:technical[ ]+|digital[ ]+|key[ ]+|hard[ ]+|soft[ ]+|core[ ]+|it[ ]+)?skills|tehnologii|technologies)
      | (?P<projects>proiecte(?:[ ]+personale)?|(?:personal[ ]+|selected[ ]+)?projects)
      | (?P<summary>profil(?:[ ]+profesional)?|despre[ ]+mine|rezumat|summary|profile
            |about(?:[ ]+me)?|obiectiv(?:[ ]+profesional)?|objective|(?:career|professional)[ ]+summary)
      | (?P<certifications>certific[ăa]ri|certificate|certifications?|cursuri(?:[ ]+[șşs]i[ ]+certific[ăa]ri)?
            |courses|training)
      | (?P<personal>(?:date|informa[țţt]ii)[ ]+personale|date[ ]+de[ ]+contact
            |personal[ ]+(?:information|details|data)|contact(?:[ ]+details)?)
      | (?P<other>hobby(?:-uri|uri|s)?|interese|interests|referin[țţt]e|references|voluntariat
            |volunteer(?:ing)?(?:[ ]+experience)?|premii|awards|publica[țţt]ii|publications
            |recognition|achievements|realiz[ăa]ri|distinc[țţt]ii)
    )
    [ \t]*:?[ \t]*$                           # tot rândul este titlul; „:” opțional
    """,
    VXIM,
)

# Aceeași expresie, cu spațiile opționale: recunoaște titlurile cu litere spațiate
# din unele PDF-uri („Pr o fe s s io n a l  Ex pe r i e n ce”), după eliminarea spațiilor.
SECTION_SPACED = re.compile(SECTION.pattern.replace("[ ]+", "[ ]*"), VXIM)

# --------------------------------------------------------------------------- #
# 6. Nume
# --------------------------------------------------------------------------- #
# a) cu etichetă: „Nume / Prenume: POPESCU Ion”, „Name: John Smith”
NAME_LABEL = re.compile(
    r"""
    ^[ \t]*
    (?:nume(?:le)?(?:[ ]*(?:/|,|[șş]i)[ ]*prenume(?:le)?)?
      |prenume(?:le)?[ ]*(?:/|,|[șş]i)[ ]*nume(?:le)?
      |nume[ ]+complet|(?:full[ ]+)?name)
    """ + SEP + r"""
    (?P<name>[^\n\t\d@]+?)
    [ \t]*$
    """,
    VXIM,
)

# b) fără etichetă: un rând format doar din 2-4 cuvinte scrise cu majusculă.
_NAME_PART = (
    r"(?:[" + UP + r"]['’])?"                                          # O'Brien, D'Angelo
    r"(?:[" + UP + r"][" + LOW + r"]+|[" + UP + r"]{2,})"
    r"(?:[-'’](?:[" + UP + r"][" + LOW + r"]+|[" + UP + r"]{2,}))*"   # Popescu-Munteanu, O'Brien
)
NAME_LINE = re.compile(
    r"""
    ^[ \t]*
    (?P<name>
        """ + _NAME_PART + r"""
        (?:[ ]+(?:""" + _NAME_PART + r"""|[""" + UP + r"""]\.)){1,3}    # inițială: „John A. Smith”
    )
    [ \t]*$
    """,
    VXM,  # sensibil la majuscule, intenționat
)

# Rânduri care arată a nume, dar nu sunt (titluri de document sau de post).
NOT_A_NAME = re.compile(
    r"""
    \b(?:curriculum|vitae|cv|resume|europass|developer|engineer|inginer|programator
       |student|manager|designer|analyst|analist|consultant|specialist|intern|junior|senior
       |software|web|data|full|stack|frontend|backend|profil|contact|date|personale
       |universitatea|university|facultatea|str|strada)\b
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 7. Data nașterii
# --------------------------------------------------------------------------- #
BIRTH_DATE = re.compile(
    r"""
    (?:data[ ]+na[șşs]terii|n[ăa]scut[ăa]?(?:[ ]+(?:la|pe|[îi]n))?
      |date[ ]+of[ ]+birth|birth[ ]?date|born(?:[ ]+on)?|d\.o\.b\.?)
    [ \t]*(?::|\t|-)?[ \t]*
    (?:
        (?P<d>""" + DAY + r""")[./-](?P<m>""" + MON + r""")[./-](?P<y>""" + YEAR + r""")       # 15.03.1999
      | (?P<y2>""" + YEAR + r""")-(?P<m2>0[1-9]|1[0-2])-(?P<d2>0[1-9]|[12]\d|3[01])            # 1999-03-15
      | (?P<d3>""" + DAY + r""")(?:st|nd|rd|th)?[ ]+(?P<mon3>""" + MONTH + r"""),?[ ]+(?P<y3>""" + YEAR + r""")   # 15 martie 1999
      | (?P<mon4>""" + MONTH + r""")[ ]+(?P<d4>""" + DAY + r""")(?:st|nd|rd|th)?,?[ ]+(?P<y4>""" + YEAR + r""")   # March 15, 1999
    )
    (?!\d)
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 8. Adresă
# --------------------------------------------------------------------------- #
ADDRESS = re.compile(
    r"""
    ^[ \t]*
    (?:
        (?:adres[ăa]|address|domiciliu|loca[țţt]ie|location|localitate|ora[șşs]|city)
        """ + SEP + r"""
        (?P<labelled>[^\n\t]+?)
      |
        (?P<street>
            (?:str(?:ada|\.)|b-?dul|bd\.|bulevardul|aleea|calea|[șşs]os(?:eaua|\.)|pia[țţt]a)[ ]
            [^\n\t]+?
        )
    )
    [ \t]*$
    """,
    VXIM,
)

# --------------------------------------------------------------------------- #
# 9. Studii: diplomă și instituție
# --------------------------------------------------------------------------- #
DEGREE = re.compile(
    r"""
    (?<![\w.])
    (?:
        (?P<phd>doctorat|doctor[ ]+[îi]n|doctoral|doctorate|ph\.?[ ]?d\.?)
      | (?P<master>master(?:at|and|['’]?s)?|m\.?sc\.?|m\.?eng\.?|mba|(?-i:MFA|M\.F\.A\.|M\.A\.|M\.S\.))
      | (?P<bachelor>licen[țţt][ăa]|licen[țţt]iat[ăa]?|bachelor(?:['’]?s)?|b\.?sc\.?|b\.?eng\.?
            |inginer|ing\.|(?-i:B\.?F\.?A\.?|B\.?A\.?|B\.?S\.?))   # „BA”, „BS”: doar cu majuscule
      | (?P<highschool>bacalaureat|liceul?|colegiul?|high[ ]school)
    )
    (?!\w)
    """,
    VXI,
)
DEGREE_LEVELS = {
    "phd": "Doctorat",
    "master": "Master",
    "bachelor": "Licență",
    "highschool": "Liceu",
}

INSTITUTION = re.compile(
    r"""
    (?<!\w)
    (?P<inst>
        (?:universitatea|academia|colegiul|liceul|[șşs]coala|institutul|facultatea
          |university|college|institute|academy|faculty)
        (?:[ ]+(?!\d)[^\s,;|()–—-][^\s,;|()]*){1,9}       # până la virgulă, paranteză, an sau „ - ”
      |
        (?-i:(?:[A-Z][\w.&'’-]*[ ]+){1,4}                 # „Technical University of Munich”
             (?:University|College|Institute|Academy|School))
        (?:[ ]+of(?:[ ]+(?!\d)[^\s,;|()–—-][^\s,;|()]*){1,5})?
      |
        (?-i:\b(?:USV|UPB|UBB|UAIC|UTM|USM|ASE|ASEM|UTCN|UPT|UVT|USARB|ULIM|MIT)\b)   # acronime
    )
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 10. Companie (după forma juridică) – deosebește angajatorul de funcție
# --------------------------------------------------------------------------- #
COMPANY = re.compile(
    r"""
    (?<![\w.])
    (?:S\.?[ ]?R\.?[ ]?L\.?|S\.?A\.?|S\.?C\.?|P\.?F\.?A\.?|Ltd\.?|Inc\.?|LLC|GmbH|Corp\.?|PLC|B\.?V\.?)
    (?![\w])
    """,
    VX,
)

# Funcția: cuvinte care arată că o parte a rândului este postul, nu angajatorul.
JOB_TITLE = re.compile(
    r"""
    (?<![\w-])
    (?:programator|dezvoltator|inginer[ăa]?|analist[ăa]?|tester|stagiar[ăa]?|practicant[ăa]?|intern
      |consultant|specialist|manager|director|coordonator|coordinator|administrator|asistent[ăa]?
      |assistant|associate|representative|reprezentant|supervisor|developer|engineer|designer
      |architect|arhitect|analyst|lead|officer|teacher|profesor|contabil|accountant|technician
      |tehnician|operator|agent|ambassador|researcher|cercet[ăa]tor|lector|trainer|editor|writer
      |scientist|recruiter|advisor|consilier|freelancer|founder|fondator|owner|head|chief|ceo|cto)
    (?![\w-])
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 11. Câmpuri Europass („Funcția sau postul ocupat<TAB>Programator”)
# --------------------------------------------------------------------------- #
EUROPASS_FIELD = re.compile(
    r"""
    ^[ \t]*
    (?:
        (?P<period>perioada|period|dates?)
      | (?P<title>func[țţt]ia(?:[ ]+sau[ ]+postul[ ]+ocupat)?|postul(?:[ ]+ocupat)?|pozi[țţt]ia
            |position|job[ ]+title|occupation(?:[ ]+or[ ]+position[ ]+held)?)
      | (?P<org>numele(?:[ ]+[șşs]i[ ]+adresa)?[ ]+angajatorului|angajator|companie|company
            |employer|name[ ]+(?:and[ ]+address[ ]+)?of[ ]+employer)
      | (?P<degree>calificarea(?:[ ]*/[ ]*diploma)?(?:[ ]+ob[țţt]inut[ăa])?|diploma(?:[ ]+ob[țţt]inut[ăa])?
            |specializarea|title[ ]+of[ ]+qualification(?:[ ]+awarded)?|qualification)
      | (?P<inst>numele[ ]+[șşs]i[ ]+tipul[ ]+institu[țţt]iei[^\n\t:]*|institu[țţt]ia(?:[ ]+de[ ]+[îi]nv[ăa][țţt][ăa]m[âa]nt)?
            |institution|name[ ]+and[ ]+type[ ]+of[ ]+organisation[^\n\t:]*)
    )
    """ + SEP + r"""
    (?P<value>[^\n]+?)
    [ \t]*$
    """,
    VXIM,
)

# --------------------------------------------------------------------------- #
# 12. Limbi străine și nivel
# --------------------------------------------------------------------------- #
_LANG = r"""(?:
        rom[âa]n[ăa]|romanian|englez[ăa]|english|francez[ăa]|french|german[ăa]?|spaniol[ăa]|spanish
       |italian[ăa]?|rus[ăa]|russian|ucrainean[ăa]|ukrainian|maghiar[ăa]|hungarian|portughez[ăa]
       |portuguese|chinez[ăa]|chinese|japonez[ăa]|japanese|turc[ăa]|turkish|bulgar[ăa]|bulgarian
       |polonez[ăa]|polish|olandez[ăa]|dutch|greac[ăa]|greek|arab[ăa]|arabic|coreean[ăa]|korean
    )"""
_LEVEL = r"""(?:
        [ABC][12](?:[ ]?/[ ]?[ABC][12])?(?![\w+])            # CEFR: B2, B2/C1
       |native(?:[ ]+speaker)?|nativ[ăa]?|(?:limb[ăa][ ]+)?matern[ăa]|mother[ ]+tongue
       |fluent[ăa]?|avansat[ăa]?|advanced|proficient|mediu|medie|intermedia(?:r|te)
       |[îi]ncep[ăa]tor|beginner|basic|elementar|conversa[țţt]ional|conversational
    )(?!\w)"""

LANGUAGE = re.compile(
    r"""
    (?<!\w)
    (?:
        (?P<native_label>limb[ăa][ ]+matern[ăa]|mother[ ]+tongue(?:\(s\))?|native[ ]+language)
        [ \t]*[:\t-]?[ \t]*
        (?P<native_lang>""" + _LANG + r""")(?!\w)            # „Limba maternă: Română”
      |
        (?P<lang>""" + _LANG + r""")(?!\w)                   # „German”, dar nu „Germany”
        (?:
            [ \t:(,–—-]{0,6}                                 # „ - ”, „: ”, „ (”
            (?:nivel(?:ul)?[ ]+|level[ ]+)?
            (?P<level>""" + _LEVEL + r""")
        )?
    )
    """,
    VXI,
)

# --------------------------------------------------------------------------- #
# 13. Competențe: separarea unei liste
# --------------------------------------------------------------------------- #
# Separă după , ; | și marcatori, dar nu după „.”, „+” sau „#”, deci „C++”,
# „C#”, „.NET” și „Node.js” rămân întregi. Virgula din paranteze nu separă:
# „Python (Django, Flask)” este un singur element.
SKILL_SPLIT = re.compile(
    r"""
    [ \t]*
    (?:
        [;|•▪●■◦·§\n\t]
      | ,(?![^()\n]*\))               # virgulă care NU este urmată de „)” fără „(” înainte
      | [ ][-–—][ ]
      | [ ]{3,}
    )
    [ \t]*
    """,
    VX,
)

# Eticheta de la începutul rândului: „Limbaje de programare: Python, C++”
# (în tabele, eticheta este prima celulă, deci urmată de tab).
SKILL_LABEL = re.compile(r"^[ \t]*(?:[-•▪●■◦·§*–][ \t]+)?(?P<label>[^:\t\n(,;|]{2,40})(?::|\t)[ \t]*", VX)

# Tehnologii cunoscute, căutate în tot textul când CV-ul nu are secțiune de competențe.
TECH = re.compile(
    r"""
    (?<![\w+\#.-])
    (?:C\+\+|C\#|\.NET|ASP\.NET|Node\.js|React(?:\.js)?|Vue(?:\.js)?|Angular|TypeScript|JavaScript
      |Java|Python|PHP|Laravel|Django|Flask|FastAPI|Spring(?:[ ]Boot)?|Kotlin|Swift|Flutter|Dart
      |Go(?:lang)?|Rust|Ruby|SQL|MySQL|PostgreSQL|SQLite|MongoDB|Redis|Docker|Kubernetes|Git
      |Linux|HTML5?|CSS3?|SASS|Tailwind|Bootstrap|AWS|Azure|TensorFlow|PyTorch|Pandas|NumPy
      |Qt|PySide6?|Unity|Ansible|Figma|Excel|Photoshop|MATLAB)
    (?![\w+\#]|\.\w)                  # „Java” nu se potrivește în „JavaScript”, „C” nu în „C++”
    """,
    VX,
)

# --------------------------------------------------------------------------- #
# 14. Curățarea HTML-ului (folosite în readers.py)
# --------------------------------------------------------------------------- #
HTML_HIDDEN = re.compile(  # blocuri al căror text nu se vede; \1 cere același tag la închidere
    r"<(script|style|head|noscript|template)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HTML_LINK = re.compile(  # <a href="...">text</a>: adresa poate fi doar în atribut
    r"""<a\b[^>]*?\bhref\s*=\s*(["'])(?P<href>.*?)\1[^>]*>(?P<text>.*?)</a\s*>""",
    re.IGNORECASE | re.DOTALL,
)
HTML_CELL = re.compile(r"</t[dh]\s*>", re.IGNORECASE)
HTML_BLOCK = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|table|section|article|header|footer|aside|main|dl|dt|dd|hr)\b[^>]*>",
    re.IGNORECASE,
)
HTML_TAG = re.compile(r"<[^>]+>")

# Marcator de listă la început de rând.
BULLET = re.compile(r"^[ \t]*(?:[-•▪●■◦·§*–—][ \t]+|\d{1,2}[.)][ \t]+)")


# --------------------------------------------------------------------------- #
# Registrul afișat în interfață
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
        return textwrap.dedent(self.regex.pattern).strip("\n")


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
