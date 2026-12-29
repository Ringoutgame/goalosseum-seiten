"""Builds the start page and the two public pages "Impressum" and "Datenschutz" out of the templates and ONE file of personal details.

    python -I -B seiten.py              the real pages: angaben.txt -> fertig/  (stops while anything is open)
    python -I -B seiten.py entwurf      every detail as a marked placeholder   -> entwurf/  (never opens angaben.txt)
    python -I -B seiten.py beispiel     made-up details                        -> beispiel/ (never opens angaben.txt)

angaben.txt and the three folders are ignored by Git. No value is ever printed, only the names of the fields: the output may land in a public log.
Exit codes: 0 done, 1 unexpected error, 2 something is open or wrong (nothing is left in fertig/), 3 the details could reach Git.
"""
import datetime
import html
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
# template -> page: answers under /, /impressum and /datenschutz
PAGES = {"start": "index.html", "impressum": "impressum/index.html", "datenschutz": "datenschutz/index.html"}
NONE = "entfällt"

# field -> what stands in the draft while it is open
FIELDS = {
    "ANBIETER_NAME": "Vor- und Nachname",
    "ANBIETER_CO": "Unternehmen, nur bei einer c/o-Anschrift",
    "ANBIETER_STRASSE": "Straße und Hausnummer",
    "ANBIETER_ORT": "Postleitzahl und Ort",
    "ANBIETER_LAND": "Land",
    "KONTAKT_EMAIL": "E-Mail-Adresse",
    "TELEFON": "Telefonnummer, falls nötig",
    "UST_ID": "Nummer, falls vorhanden",
    "REGISTER": "Register und Nummer, falls vorhanden",
    "STORE_KONTO_NAME": "Name des Google-Play-Kontos",
    "STAND": "Datum",
    "MINDESTALTER": "Alter",
    "SERVER_STANDORT": "Ort und Land des Servers",
    "INTERNETSEITE": "github oder netcup",
    "MAIL_ANBIETER": "E-Mail-Anbieter",
    "PROTOKOLL_TAGE": "Zahl der Tage",
}
CHOICES = {"INTERNETSEITE": ("github", "netcup")}   # (each has its own wording in the template)
OPTIONAL = {"ANBIETER_CO", "TELEFON", "UST_ID", "REGISTER", "STORE_KONTO_NAME", "PROTOKOLL_TAGE"}
CONFIRMED = ("BESTAETIGT_RECHTLICH_GEPRUEFT", "BESTAETIGT_CO_VOLLMACHT", "BESTAETIGT_KONTOINHABER_EINVERSTANDEN", "BESTAETIGT_VERTRAG_NETCUP",
             "BESTAETIGT_VERSCHLUESSELT", "BESTAETIGT_LOESCHUNG_LAEUFT")
# asked for only while this field names somebody else
ONLY_WITH = {"BESTAETIGT_CO_VOLLMACHT": "ANBIETER_CO", "BESTAETIGT_KONTOINHABER_EINVERSTANDEN": "STORE_KONTO_NAME"}
CARE_OF = re.compile(r"(\bc\s*/\s*o\b[\s.:]*|℅\s*)+", re.I)   # (the template writes it)
# what gives away a placeholder or a made-up value
OPEN = re.compile(r"[\[\]{}<>…]|\.\.\.|todo|folgt|muster|beispiel|example|platzhalter|\bxx", re.I)
ENGLISH = {"Deutschland": "Germany", "Österreich": "Austria", "Schweiz": "Switzerland", "Nürnberg": "Nuremberg", "Wien": "Vienna"}
MONTHS = "January February March April May June July August September October November December".split()


def read(path):
    """The details as a dictionary, and what is wrong with the form of the file."""
    values, wrong = {}, []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sign, value = line.partition("=")
        key = key.strip()
        if not sign or key not in FIELDS and key not in CONFIRMED:
            wrong.append(f"Zeile {number}: kein bekanntes Feld")
        elif key in values:
            wrong.append(f"{key}: steht doppelt da")
        else:
            value = value.strip()
            start = CARE_OF.match(value) if key == "ANBIETER_CO" else None
            values[key] = value[start.end():] if start else value
    return values, wrong


def date(value):
    try:
        return datetime.datetime.strptime(value, "%d.%m.%Y").date()
    except ValueError:
        return None


def problems(values, made_up=False):
    """What is still open or cannot be right. Names the field, never its value."""
    found = []
    for key in FIELDS:
        value = values.get(key, "")
        if not value:
            found.append(f"{key}: noch offen")
        elif value.lower() == NONE:
            if key not in OPTIONAL:
                found.append(f"{key}: „{NONE}“ geht hier nicht")
        elif key in CHOICES and value not in CHOICES[key]:
            found.append(f"{key}: nur {' oder '.join(CHOICES[key])}")
        elif not made_up and OPEN.search(value):
            found.append(f"{key}: sieht nach einem Platzhalter oder Beispielwert aus")
        elif key.startswith("ANBIETER_") and CARE_OF.search(value):
            found.append(f"{key}: „c/o“ gehört nicht hierher, nur der Name des Unternehmens in ANBIETER_CO")
        elif key == "KONTAKT_EMAIL" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@.]{2,}", value):
            found.append(f"{key}: keine vollständige E-Mail-Adresse")
        elif key == "TELEFON" and not re.fullmatch(r"\+?[\d ()/-]{6,}", value):
            found.append(f"{key}: nur Ziffern, zum Beispiel mit +49 am Anfang")
        elif key == "STAND" and not date(value):
            found.append(f"{key}: Datum bitte als TT.MM.JJJJ")
        elif key == "MINDESTALTER" and not re.fullmatch(r"\d{1,2}", value):
            found.append(f"{key}: nur eine Zahl")
        elif key == "PROTOKOLL_TAGE" and not re.fullmatch(r"\d{1,3}", value):
            found.append(f"{key}: nur eine Zahl oder „{NONE}“")
    for key in CONFIRMED:
        if key in ONLY_WITH and values.get(ONLY_WITH[key], "").lower() in ("", NONE):
            continue
        if values.get(key, "").lower() != "ja":
            found.append(f"{key}: noch nicht bestätigt")
    return found


def shown(key, value, english):
    if key == "STAND" and english:
        day = date(value)
        return f"{day.day} {MONTHS[day.month - 1]} {day.year}"
    if english:
        value = re.sub(r"\w+", lambda m: ENGLISH.get(m[0], m[0]), value)
    text = html.escape(value)
    if key == "KONTAKT_EMAIL":
        return f'<a href="mailto:{text}">{text}</a>'
    if key == "TELEFON":
        return f'<a href="tel:{re.sub(r"[^+0-9]", "", value)}">{text}</a>'
    return text


def build(page, values, band=""):
    """One page. A missing value becomes a marked placeholder; only the draft gets that far."""
    text = (HERE / "vorlage" / f"{page}.html").read_text(encoding="utf-8")
    gone = {k for k in OPTIONAL if values.get(k, "").lower() == NONE}
    text = re.sub(r"\{\{\?(\w+)\}\}(.*?)\{\{/\1\}\}", lambda m: "" if m[1] in gone else m[2], text, flags=re.S)
    text = re.sub(r"\{\{!(\w+)\}\}(.*?)\{\{/\1\}\}", lambda m: m[2] if m[1] in gone else "", text, flags=re.S)

    def choose(m):
        if m[1] not in values:
            return f"<p><mark>[Fassung {m[2]}]</mark></p>\n{m[3]}"
        return m[3] if values[m[1]] == m[2] else ""
    text = re.sub(r"\{\{=(\w+):(\w+)\}\}(.*?)\{\{/\1:\2\}\}", choose, text, flags=re.S)

    def put(m):
        key = m[1]
        if key not in values:
            return f"<mark>[{html.escape(FIELDS[key])}]</mark>"
        return shown(key, values[key], bool(m[2]))
    text = re.sub(r"\{\{(\w+)(\|en)?\}\}", put, text)
    text = text.replace("{{>band}}\n", f'<p class="band">{band}</p>\n' if band else "")
    style = "{{>stil.css}}"
    if text.count("{{") != 1 or text.count("}}") != 1 or style not in text:
        raise SystemExit(f"{page}: unbekannter Platzhalter in der Vorlage")
    return text.replace(style, (HERE / "vorlage" / "stil.css").read_text(encoding="utf-8").strip())


def write(folder, values, band=""):
    pages = {page: build(page, values, band) for page in PAGES}
    for page, text in pages.items():
        (folder / PAGES[page]).parent.mkdir(parents=True, exist_ok=True)
        (folder / PAGES[page]).write_text(text, encoding="utf-8", newline="\n")
        print(f"geschrieben: {folder.name}/{PAGES[page]} ({len(text.encode('utf-8')) / 1024:.0f} KB)")


def safe_from_git(name):
    """The file is ignored and not tracked. Outside a repository there is nothing to fear."""
    git = lambda *a: subprocess.run(["git", "-C", str(HERE), *a], capture_output=True).returncode
    if git("rev-parse", "--is-inside-work-tree"):
        return True
    return git("check-ignore", "-q", "--no-index", name) == 0 and git("ls-files", "--error-unmatch", name) != 0


def main(args):
    mode = args[0] if args else "fertig"
    if len(args) > 1 or mode not in ("fertig", "entwurf", "beispiel"):
        print(__doc__)
        return 2
    if mode == "entwurf":
        write(HERE / "entwurf", {"PROTOKOLL_TAGE": NONE}, "ENTWURF – nicht veröffentlichen")
        return 0
    if mode == "beispiel":
        values, wrong = read(HERE / "beispielwerte.txt")
        wrong += problems(values, made_up=True)
        if not wrong:
            write(HERE / "beispiel", values, "BEISPIEL – alle Angaben sind erfunden")
        print(*wrong, sep="\n", end="\n" if wrong else "")
        return 2 if wrong else 0

    done, details = HERE / "fertig", HERE / "angaben.txt"
    shutil.rmtree(done, ignore_errors=True)   # (never an older page beside an open question)
    if not details.exists():
        print("angaben.txt fehlt.")
        return 2
    if not all(safe_from_git(name) for name in ("angaben.txt", *(f"fertig/{path}" for path in PAGES.values()))):
        print("ABBRUCH: angaben.txt oder fertig/ könnte in Git landen (.gitignore prüfen).")
        return 3
    values, wrong = read(details)
    wrong += problems(values)
    if wrong:
        print("Es entsteht keine Seite, solange etwas offen ist:")
        print(*(f"  - {w}" for w in wrong), sep="\n")
        return 2
    write(done, values)
    print("Fertig. Bitte Impressum und Datenschutz ansehen, bevor sie jemand veröffentlicht.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        code = main(sys.argv[1:])
    except Exception as error:   # (Python's own message may quote a value)
        print(f"ABBRUCH: unerwarteter Fehler ({type(error).__name__}, Zeile {traceback.extract_tb(error.__traceback__)[-1].lineno})")
        code = 1
    sys.exit(code)
