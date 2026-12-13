"""Teste pentru expresiile regulate, cu accent pe cazurile-limită.

Rulare:  python -m pytest tests
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cvparser import parse_file, parse_text  # noqa: E402
from cvparser import patterns as P  # noqa: E402
from cvparser.extractor import split_skills  # noqa: E402
from cvparser.readers import ReaderError, html_to_text, read_file  # noqa: E402

SAMPLES = ROOT / "samples"


def found(regex, text):
    return [m.group() for m in regex.finditer(text)]


# ------------------------------------------------------------------ e-mail
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Scrie-mi la ion.popescu@usv.ro.", ["ion.popescu@usv.ro"]),            # punctul final rămâne afară
        ("ana+cv@mail.example.co.uk, tel", ["ana+cv@mail.example.co.uk"]),      # plus și subdomenii
        ("<a_b-c@x-y.io>", ["a_b-c@x-y.io"]),
        ("ion [at] example [dot] com", ["ion [at] example [dot] com"]),         # formă ascunsă
        ("ion(at)example.com", ["ion(at)example.com"]),
        ("fără adresă: ion@ sau @usv.ro sau ion@usv", []),
        ("preț 5@10 lei", []),
    ],
)
def test_email(text, expected):
    assert found(P.EMAIL, text) == expected


def test_email_obfuscated_is_normalised():
    data = parse_text("Ion Popescu\nion.popescu [at] example [dot] com").data
    assert data.emails == ["ion.popescu@example.com"]


# ------------------------------------------------------------------ telefon
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Tel: +40 745 123 456", ["+40 745 123 456"]),
        ("0040745123456", ["0040745123456"]),
        ("0745.123.456 / 0745-123-456", ["0745.123.456", "0745-123-456"]),
        ("(0230) 520 081", ["(0230) 520 081"]),
        ("0745 12 34 56", ["0745 12 34 56"]),
        ("+373 69 123 456", ["+373 69 123 456"]),          # Moldova
        ("069 123 456", ["069 123 456"]),
        ("+44 (0) 7700 900123", ["+44 (0) 7700 900123"]),
        ("2019 - 2023", []),                               # interval de ani
        ("01.02.1999", []),                                # dată
        ("03/2020 - 12/2021", []),
        ("cod poștal 720229", []),
        ("linkedin.com/in/ion-0745123456", []),            # parte dintr-un link
    ],
)
def test_phone(text, expected):
    assert found(P.PHONE, text) == expected


def test_phone_does_not_swallow_next_line():
    assert found(P.PHONE, "+40 745 123 456\n2020 - 2023") == ["+40 745 123 456"]


def test_company_phone_is_not_the_candidates():
    text = "Ion Popescu\n0745 123 456\n\nExperiență\nProgramator, Firma SRL\n2020 - 2022\n- Contact: 0230 520 081\n"
    assert parse_text(text).data.phones == ["0745 123 456"]


# ------------------------------------------------------------------ linkuri
@pytest.mark.parametrize(
    "text, expected",
    [
        ("https://github.com/ion.", ["https://github.com/ion"]),                 # fără punctul final
        ("(www.site.ro/cv)", ["www.site.ro/cv"]),                                # fără paranteză
        ("linkedin.com/in/ion-popescu-123", ["linkedin.com/in/ion-popescu-123"]),
        ("ro.linkedin.com/in/ion", ["ro.linkedin.com/in/ion"]),
        ("site: ionpopescu.dev, alt text", ["ionpopescu.dev"]),
        ("ion@gmail.com", []),                                                    # domeniul unui e-mail
        ("maria.ro@gmail.com", []),
        ("ASP.NET și Node.js", []),                                              # tehnologii, nu domenii
    ],
)
def test_url(text, expected):
    assert [m.group("url") for m in P.URL.finditer(text)] == expected


def test_link_kinds():
    data = parse_text("Ion Popescu\ngithub.com/ion\nhttps://www.linkedin.com/in/ion/\nion.dev").data
    assert [(l.kind, l.url) for l in data.links] == [
        ("github", "github.com/ion"),
        ("linkedin", "https://www.linkedin.com/in/ion"),
        ("web", "ion.dev"),
    ]


# ------------------------------------------------------------------ perioade
@pytest.mark.parametrize(
    "text",
    [
        "2019 - 2023",
        "2019-2023",
        "2019 – 2023",          # en dash
        "2019 — 2023",          # em dash
        "03/2020 – prezent",
        "03.2020 - 12.2021",
        "01/10/2019 - 15/07/2023",
        "Ian. 2021 - Mar 2022",
        "iunie 2019 - septembrie 2019",
        "Sept 2018 to Present",
        "2020 până în 2022",
        "2021 - în curs",
    ],
)
def test_date_range_matches_whole(text):
    assert found(P.DATE_RANGE, f"x {text} y") == [text]


@pytest.mark.parametrize("text", ["tel 0745-123-456", "pagina 12 - 14", "3019 - 3023", "marketing 2020", "v2019-2023x"])
def test_date_range_rejects(text):
    assert found(P.DATE_RANGE, text) == []


# ------------------------------------------------------------------ secțiuni
@pytest.mark.parametrize(
    "line, kind",
    [
        ("EXPERIENȚĂ PROFESIONALĂ", "experience"),
        ("Experienta profesionala:", "experience"),      # fără diacritice, cu „:”
        ("Experienţa profesională", "experience"),        # ţ cu sedilă
        ("Work Experience", "experience"),
        ("Educație și formare", "education"),
        ("  Studii  ", "education"),
        ("Competențe lingvistice", "languages"),          # nu „skills”
        ("Limbi străine cunoscute", "languages"),
        ("Competențe tehnice", "skills"),
        ("2. Technical Skills", "skills"),
        ("Despre mine", "summary"),
        ("Hobby-uri", "other"),
    ],
)
def test_section(line, kind):
    m = P.SECTION.search(line)
    assert m and m.lastgroup == kind


@pytest.mark.parametrize("line", ["Am experiență profesională vastă", "Experience with Python", "Studii de caz realizate"])
def test_section_needs_whole_line(line):
    assert P.SECTION.search(line) is None


# ------------------------------------------------------------------ nume
@pytest.mark.parametrize(
    "text, name",
    [
        ("Andrei Popescu\nProgramator", "Andrei Popescu"),
        ("CURRICULUM VITAE\n\nPOPESCU Ion\n", "Popescu Ion"),               # titlul documentului este sărit
        ("Ana-Maria Ștefănescu-Ionescu\n", "Ana-Maria Ștefănescu-Ionescu"),
        ("John A. Smith\nEngineer", "John A. Smith"),
        ("Sean O'Brien\n", "Sean O'Brien"),
        ("Nume / Prenume: IONESCU Maria\n", "Ionescu Maria"),
        ("Nume / Prenume\tIONESCU Maria\n", "Ionescu Maria"),               # celulă de tabel
        ("Name: Jane Doe\n", "Jane Doe"),
        ("Software Developer\nIon Popescu\nion.popescu@example.com", "Ion Popescu"),
    ],
)
def test_name(text, name):
    assert parse_text(text).data.name == name


def test_name_prefers_line_matching_email():
    text = "Green Valley\nMaria Ionescu\nmaria.ionescu@example.com"
    assert parse_text(text).data.name == "Maria Ionescu"


# ------------------------------------------------------------------ data nașterii
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Data nașterii: 15.03.1999", "15.03.1999"),
        ("Data nasterii\t5/3/1999", "05.03.1999"),
        ("Date of birth: 1999-03-15", "15.03.1999"),
        ("Născut pe 15 martie 1999", "15.03.1999"),
        ("Born on March 4, 1992", "04.03.1992"),
        ("Date of birth: 4th Mar 1992", "04.03.1992"),
        ("Data nașterii: 31.02.1999", ""),                 # dată imposibilă
        ("Absolvit la 15.03.2021", ""),                    # fără etichetă
    ],
)
def test_birth_date(text, expected):
    assert parse_text("Ion Popescu\n" + text).data.birth_date == expected


# ------------------------------------------------------------------ studii
@pytest.mark.parametrize(
    "text, level",
    [
        ("Licență în Calculatoare", "bachelor"),
        ("Licenta", "bachelor"),
        ("Studii de masterat", "master"),
        ("M.Sc. in Computer Science", "master"),
        ("MSc Data Science", "master"),
        ("PhD in Physics", "phd"),
        ("Ph.D.", "phd"),
        ("Doctorat în Matematică", "phd"),
        ("Diplomă de bacalaureat", "highschool"),
    ],
)
def test_degree(text, level):
    m = P.DEGREE.search(text)
    assert m and m.lastgroup == level


@pytest.mark.parametrize("text", ["mastering Python", "Webmaster", "licențiere software"])
def test_degree_rejects_partial_words(text):
    assert P.DEGREE.search(text) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Universitatea „Ștefan cel Mare” din Suceava, Facultatea X", "Universitatea „Ștefan cel Mare” din Suceava"),
        ("Universitatea Tehnică a Moldovei - FCIM", "Universitatea Tehnică a Moldovei"),
        ("Universitatea din București 2019 - 2023", "Universitatea din București"),
        ("M.Sc., Technical University of Munich", "Technical University of Munich"),
        ("BSc, University of Edinburgh (2012)", "University of Edinburgh"),
        ("Licență, USV", "USV"),
    ],
)
def test_institution(text, expected):
    m = P.INSTITUTION.search(text)
    assert m and m.group("inst") == expected


# ------------------------------------------------------------------ limbi
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Engleză - C1", [("Engleză", "C1")]),
        ("English (B2)", [("English", "B2")]),
        ("German - B2/C1", [("German", "B2/C1")]),
        ("Franceză: nivel avansat", [("Franceză", "Avansat")]),
        ("English (native)", [("English", "Native")]),
        ("Limba maternă: Română", [("Română", "Nativ")]),
        ("Engleza", [("Engleza", "")]),                           # fără diacritice, fără nivel
        ("Română, Engleză B2", [("Română", ""), ("Engleză", "B2")]),
        ("Am lucrat în Germany", []),                             # „German” din „Germany”
    ],
)
def test_languages(text, expected):
    data = parse_text("Ion Popescu\n\nLimbi străine\n" + text).data
    assert [(l.language, l.level) for l in data.languages] == expected


def test_language_outside_section_needs_level():
    data = parse_text("Ion Popescu\nDocumentație scrisă în English.\nEnglish - C1").data
    assert [(l.language, l.level) for l in data.languages] == [("English", "C1")]


# ------------------------------------------------------------------ competențe
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Python, C++, C#, .NET, Node.js", ["Python", "C++", "C#", ".NET", "Node.js"]),
        ("Python (Django, Flask), SQL", ["Python (Django, Flask)", "SQL"]),     # virgula din paranteze
        ("Git | Docker | Linux", ["Git", "Docker", "Linux"]),
        ("MySQL; PostgreSQL;Redis", ["MySQL", "PostgreSQL", "Redis"]),
        ("• HTML • CSS", ["HTML", "CSS"]),
        ("- Java", ["Java"]),
        ("C, R, Go", ["C", "R", "Go"]),                                         # o singură literă
        ("Lucru în echipă.", ["Lucru în echipă"]),
        ("2020, 2021", []),                                                     # doar cifre
    ],
)
def test_split_skills(text, expected):
    assert [value for _, _, value in split_skills(text)] == expected


def test_split_skills_spans_point_at_the_text():
    text = "  Python (Django, Flask),  C++"
    assert [text[a:b] for a, b, _ in split_skills(text)] == ["Python (Django, Flask)", "C++"]


def test_skill_label_is_dropped():
    data = parse_text("Ion Popescu\n\nCompetențe\nLimbaje de programare: Python, C++\nBaze de date\tMySQL").data
    assert data.skills == ["Python", "C++", "MySQL"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Java și JavaScript", ["Java", "JavaScript"]),
        ("C++ și C#", ["C++", "C#"]),
        ("ASP.NET, .NET", ["ASP.NET", ".NET"]),
        ("Golang, Django", ["Golang", "Django"]),
        ("Javanese, Gopher, Gitlab", []),
    ],
)
def test_tech(text, expected):
    assert found(P.TECH, text) == expected


# ------------------------------------------------------------------ HTML
def test_html_to_text():
    source = """<html><head><style>p{color:red} /* a@b.ro */</style><script>var x = "c@d.ro";</script></head>
    <body><!-- e@f.ro --><h1>Ion   Popescu</h1><p>Tel:&nbsp;0745 123 456 &amp; e-mail</p>
    <a href="mailto:ion@example.com?subject=CV">Scrie-mi</a>
    <a href='https://github.com/ion'>github.com/ion</a>
    <table><tr><td>2019 &ndash; 2023</td><td>Programator</td></tr></table></body></html>"""
    text = html_to_text(source)
    assert "a@b.ro" not in text and "c@d.ro" not in text and "e@f.ro" not in text
    assert "Ion Popescu" in text
    assert "Tel: 0745 123 456 & e-mail" in text
    assert "Scrie-mi (ion@example.com)" in text            # adresa era doar în href
    assert text.count("github.com/ion") == 1               # nu este dublată
    assert "2019 – 2023\tProgramator" in text


# ------------------------------------------------------------------ fișierele de exemplu
def test_sample_txt():
    data = parse_file(SAMPLES / "cv_andrei_popescu.txt").data
    assert data.name == "Andrei Popescu-Munteanu"
    assert data.emails == ["andrei.popescu+cv@example.com"]
    assert data.phones == ["+40 745 123 456"]
    assert data.birth_date == "15.03.1999"
    assert [(e.period, e.title, e.organisation) for e in data.experience] == [
        ("03/2022 – prezent", "Programator Backend", "Soft Expert S.R.L."),
        ("Iul. 2020 – Feb. 2022", "Programator Junior", "Digital Nord SA"),
        ("iunie 2019 – septembrie 2019", "Stagiar", "ASSIST Software SRL"),
    ]
    assert [e.level for e in data.education] == ["Master", "Licență", "Liceu"]
    assert "Python (Django, Flask)" in data.skills and "C++" in data.skills and ".NET" in data.skills
    assert [(l.language, l.level) for l in data.languages] == [
        ("Română", "Nativ"), ("Engleză", "C1"), ("Franceză", "B1"), ("Germană", "Începător"),
    ]


def test_sample_html():
    data = parse_file(SAMPLES / "cv_john_smith.html").data
    assert data.name == "John A. Smith"
    assert data.emails == ["john.smith@example.org"]          # nu și adresele din <style>/<script>
    assert data.phones == ["+44 (0) 7700 900123"]             # nu și numărul din comentariu
    assert {l.kind for l in data.links} == {"linkedin", "github", "web"}
    assert [e.organisation for e in data.experience] == ["Northwind Systems Ltd.", "Contoso GmbH", "Fabrikam Inc."]
    assert [e.institution for e in data.education] == ["Technical University of Munich", "University of Edinburgh"]


def test_sample_docx_europass():
    data = parse_file(SAMPLES / "cv_europass_maria_ionescu.docx").data
    assert data.name == "Ionescu Maria-Alexandra"
    assert data.birth_date == "07.09.2001"
    assert data.phones == ["(0745) 987-654"]
    assert [(e.title, e.organisation.split(",")[0]) for e in data.experience] == [
        ("Inginer testare software", "Bucovina Tech S.R.L."),
        ("Practicant", "Primăria Municipiului Suceava"),
    ]
    assert data.skills == ["Python", "Java", "SQL", "C#", "Selenium", "Postman", "JMeter", "Git", "Jira", "Linux"]


def test_sample_pdf():
    data = parse_file(SAMPLES / "cv_elena_rusu.pdf").data
    assert data.name == "Elena Rusu"
    assert data.emails == ["elena.rusu@example.md"]
    assert data.phones == ["069 123 456"]
    assert [e.institution for e in data.education] == ["Universitatea Tehnică a Moldovei", "USM"]
    assert "Python" in data.skills and "PostgreSQL" in data.skills   # din dicționar: CV-ul nu are secțiune


# ------------------------------------------------------------------ formate întâlnite în CV-uri reale
@pytest.mark.parametrize("text", ["(212) 256-1414", "212-256-1414", "212.256.1414"])
def test_phone_north_american(text):
    assert found(P.PHONE, f"Phone: {text}") == [text]


@pytest.mark.parametrize("text", ["20XX – Present", "MAR 20XX - FEB 20XX", "20XX - 20XX"])
def test_date_range_template_years(text):
    assert found(P.DATE_RANGE, text) == [text]


def test_letter_spaced_headings():
    text = "Ana Pop\n\n Pr o fe s s io n a l Ex pe r i e n ce\n\n2019 - 2021 Designer, Studio SRL\n\nEdu ca t io n\n\n2015 - 2019 BA in Design, University of Leeds"
    result = parse_text(text)
    assert [s.kind for s in result.sections] == ["experience", "education"]
    assert result.data.experience[0].title == "Designer"
    assert result.data.education[0].institution == "University of Leeds"


def test_job_title_decides_order():
    # angajatorul este scris primul și nu are formă juridică
    text = "Ana Pop\n\nWork Experience\n\nAMERICAN EAGLE City, State\nSales Associate July 2009 - present\n• Sold things\n"
    entry = parse_text(text).data.experience[0]
    assert (entry.title, entry.organisation) == ("Sales Associate", "AMERICAN EAGLE City")


def test_period_split_over_two_lines():
    text = (
        "Ana Pop\n\nExperience\n\nMay 2019 Senior Designer\nPresent\n\nExperion, New York, NY\n\n"
        "Aug 2017 Designer\nApr 2019\n\nStepping Stone, Boston, MA\n"
    )
    entries = parse_text(text).data.experience
    assert [(e.period, e.title, e.organisation) for e in entries] == [
        ("May 2019 – Present", "Senior Designer", "Experion"),
        ("Aug 2017 – Apr 2019", "Designer", "Stepping Stone"),
    ]


def test_description_lines_are_not_headings():
    text = (
        "Ana Pop\n\nWork Experience\nSenior Designer\nFreeform Studio | 03/2021 - present\n"
        " Developed identity systems for more than twelve clients across food and retail\n"
        "Designer\nHalo Creative Co. | 06/2018 - 02/2021\n"
    )
    entries = parse_text(text).data.experience
    assert [(e.title, e.organisation) for e in entries] == [
        ("Senior Designer", "Freeform Studio"),
        ("Designer", "Halo Creative Co."),
    ]


def test_institution_shared_by_several_degrees():
    text = (
        "Ana Pop\n\nEducation\n\nUniversity of Arkansas at Little Rock, Little Rock, AR\n\n"
        "• BS in Early Childhood Development (1999)\n• BA in Elementary Education (1998)\n"
    )
    entries = parse_text(text).data.education
    assert [(e.period, e.title, e.institution, e.level) for e in entries] == [
        ("1999", "BS in Early Childhood Development", "University of Arkansas at Little Rock", "Licență"),
        ("1998", "BA in Elementary Education", "University of Arkansas at Little Rock", "Licență"),
    ]


def test_degree_wrapped_on_two_lines():
    text = "Ana Pop\n\nEducation\n\nBachelor of Business\nAdministration\nUniversity of Washington\nSeattle, WA\n2015 – 2019\n"
    entry = parse_text(text).data.education[0]
    assert (entry.title, entry.institution) == ("Bachelor of Business Administration", "University of Washington")


@pytest.mark.parametrize("text", ["Boston, MA", "Jackson, MS", "Embassy staff"])
def test_degree_ignores_state_codes(text):
    assert P.DEGREE.search(text) is None


def test_skills_separated_by_spaces_and_trailing_prose():
    text = (
        "Ana Pop\n\nSkills\n\nLr Ps Figma HTML CSS Blender\n§ Project management\nBranding\n\n"
        "Dear Job Seeker,\n\nOur resume template is perfect for highlighting your relevant qualifications.\n· Free Resume Builder\n"
    )
    assert parse_text(text).data.skills == ["Lr", "Ps", "Figma", "HTML", "CSS", "Blender", "Project management", "Branding"]


def test_name_and_title_on_one_line():
    assert parse_text("JORDAN LEE OPERATIONS ANALYST\nPROFILE\nText.").data.name == "Jordan Lee"


def test_name_found_after_first_heading_by_email():
    text = "alex.morgan@example.com\nSKILLS\nFigma EXPERT\nTypography EXPERT\nAlex Morgan\nBRAND DESIGNER\n"
    assert parse_text(text).data.name == "Alex Morgan"


def test_wrapped_certifications_are_joined():
    text = "Ana Pop\n\nCertifications\n\nProject Management\nProfessional Program\n2020\n\nLean Six Sigma Yellow Belt\nSep 2021\n"
    assert parse_text(text).data.certifications == [
        "Project Management Professional Program 2020",
        "Lean Six Sigma Yellow Belt Sep 2021",
    ]


# ------------------------------------------------------------------ erori
def test_unsupported_and_missing_files(tmp_path):
    bad = tmp_path / "cv.xyz"
    bad.write_text("x")
    with pytest.raises(ReaderError):
        read_file(bad)
    with pytest.raises(ReaderError):
        read_file(tmp_path / "lipsa.pdf")
    empty = tmp_path / "gol.txt"
    empty.write_text("   \n")
    with pytest.raises(ReaderError):
        read_file(empty)
    broken = tmp_path / "stricat.pdf"
    broken.write_bytes(b"nu este un pdf")
    with pytest.raises(ReaderError):
        read_file(broken)


def test_spans_stay_inside_text():
    for sample in SAMPLES.iterdir():
        if sample.suffix.lower() not in (".txt", ".html", ".docx", ".pdf"):
            continue
        result = parse_file(sample)
        assert result.spans, sample.name
        assert all(0 <= s.start < s.end <= len(result.text) for s in result.spans)


# ------------------------------------------------------------------ fotografia
from cvparser.images import find_photo  # noqa: E402


def make_png(width, height, photo=True):
    """O imagine de test: „fotografie” = pixeli cu multe culori, „iconiță” = o singură culoare."""
    import io
    import os

    from PIL import Image

    if photo:
        image = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    else:
        image = Image.new("RGB", (width, height), (200, 80, 60))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def image_size(data):
    import io

    from PIL import Image

    return Image.open(io.BytesIO(data)).size


@pytest.mark.parametrize(
    "tag, src",
    [
        ('<img src="poza.jpg">', "poza.jpg"),
        ("<IMG class='avatar' alt=\"Ion\" src='img/ion.png' />", "img/ion.png"),
        ('<img\n  width="100"\n  src="data:image/png;base64,AAAA">', "data:image/png;base64,AAAA"),
    ],
)
def test_html_img(tag, src):
    assert P.HTML_IMG.search(tag).group("src") == src


def test_html_img_needs_src():
    assert P.HTML_IMG.search('<img alt="fără sursă"><p src="x">') is None


@pytest.mark.parametrize(
    "src, matches",
    [
        ("data:image/png;base64,iVBORw0KGgo=", True),
        ("data:image/jpeg;base64,/9j/4AAQ", True),
        ("data:text/html;base64,PGgxPg==", False),   # nu este imagine
        ("poza.png", False),
    ],
)
def test_data_uri(src, matches):
    assert bool(P.DATA_URI.match(src)) == matches


def test_photo_from_pdf():
    photo = parse_file(SAMPLES / "resume_05.pdf").photo
    assert photo and image_size(photo) == (188, 188)


def test_pdf_photo_is_not_an_icon():
    # resume_04 are iconițe de 272 px și o fotografie mai mică, de 150 px
    photo = find_photo(SAMPLES / "resume_04.pdf")
    assert photo and image_size(photo) == (150, 150)


@pytest.mark.parametrize("name", ["resume_03.pdf", "cv_andrei_popescu.txt", "cv_elena_rusu.pdf", "cv_john_smith.html"])
def test_no_photo(name):
    assert find_photo(SAMPLES / name) is None


def test_photo_from_html(tmp_path):
    import base64

    big = base64.b64encode(make_png(150, 150)).decode()
    (tmp_path / "icon.png").write_bytes(make_png(32, 32))
    (tmp_path / "logo.png").write_bytes(make_png(300, 300, photo=False))   # mare, dar o singură culoare
    page = tmp_path / "cv.html"
    page.write_text(
        f'<img src="icon.png"><img src="logo.png"><img src="https://example.com/x.jpg">'
        f'<img alt="Ion" src="data:image/png;base64,{big}"><p>Ion Popescu</p>',
        encoding="utf-8",
    )
    photo = parse_file(page).photo
    assert photo and image_size(photo) == (150, 150)


def test_photo_from_docx(tmp_path):
    import io

    import docx

    document = docx.Document()
    document.add_paragraph("Ion Popescu")
    document.add_picture(io.BytesIO(make_png(200, 200)))
    document.save(tmp_path / "cu_poza.docx")
    photo = parse_file(tmp_path / "cu_poza.docx").photo
    assert photo and image_size(photo) == (200, 200)

    document = docx.Document()
    document.add_paragraph("Ion Popescu")
    document.add_picture(io.BytesIO(make_png(40, 40)))                     # prea mică
    document.save(tmp_path / "iconita.docx")
    assert parse_file(tmp_path / "iconita.docx").photo is None
