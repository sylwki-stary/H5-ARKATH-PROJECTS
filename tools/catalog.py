#!/usr/bin/env python3
"""Katalog projektów ARKATH: dodawanie wersji z paczki i sprawdzanie projects.json.

  python tools/catalog.py check
  python tools/catalog.py add --project arena --version 3.2.6 --language PL --url https://.../Arena_3.2.6_PL.7z
  python tools/catalog.py add --project arena --version 3.2.6 --language PL --file D:\\paczki\\Arena_3.2.6_PL.7z

Paczki: ZIP, 7z (wymaga `pip install py7zr`) albo pojedynczy plik H5M/H5U/PAK. Pliki gry nie trafiają do repozytorium.
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

CATALOG = pathlib.Path(__file__).resolve().parent.parent / "projects.json"
SCHEMA_VERSION = 1
MAX_CATALOG_BYTES = 4 * 1024 * 1024
ROLES = ("map", "mod", "exe", "tool", "changelog")
EXTRAS = ("tool", "changelog")  # Dodatki do wyboru: nie decydują o rozpoznaniu wersji.
LANGUAGES = ("PL", "ENG", "MULTI")
SHA = re.compile(r"[0-9a-f]{64}")
PROJECT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
VERSION = re.compile(r"[0-9]{1,5}(\.[0-9]{1,5}){1,2}(-[a-z0-9]{1,16})?")
# Ta sama lista co ProjectPackageInstaller.IsUtilityExecutable w ARKATH.
TOOL_NAMES = ("skillwheel", "setup", "uninstall", "updater", "patcher", "launcher", "installer", "editor",
              "configurator", "crashreport")


class CatalogError(Exception):
    pass


def role_of(name):
    """Rola pliku po rozszerzeniu; None = plik nieinstalowany (np. readme)."""
    stem, _, ext = name.lower().rpartition(".")
    if ext == "h5m":
        return "map"
    if ext in ("h5u", "pak"):
        return "mod"
    if ext == "exe":
        return "tool" if any(word in stem for word in TOOL_NAMES) else "exe"
    # Ta sama zasada co ProjectPackageInspector.IsChangelog w ARKATH.
    if ext in ("html", "htm", "pdf", "txt") and "changelog" in stem:
        return "changelog"
    return None


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def is_text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value == value.strip() and value.isprintable()


def expect(condition, message):
    if not condition:
        raise CatalogError(message)


def expect_keys(item, keys, where):
    expect(isinstance(item, dict) and set(item) == set(keys), f"{where}: oczekiwane pola: {', '.join(keys)}")


def validate(data):
    expect_keys(data, ("schemaVersion", "updated", "projects"), "katalog")
    expect(data["schemaVersion"] == SCHEMA_VERSION, "nieobsługiwany schemaVersion")
    try:
        datetime.date.fromisoformat(data["updated"])
    except (TypeError, ValueError):
        raise CatalogError("updated: oczekiwana data RRRR-MM-DD") from None
    expect(isinstance(data["projects"], list), "projects: oczekiwana lista")
    project_ids = set()
    content = {}
    for project in data["projects"]:
        expect_keys(project, ("id", "name", "versions"), "projekt")
        pid = project["id"]
        expect(isinstance(pid, str) and PROJECT_ID.fullmatch(pid), f"niepoprawne id projektu: {pid!r}")
        expect(pid not in project_ids, f"powtórzony projekt: {pid}")
        project_ids.add(pid)
        expect(is_text(project["name"], 128), f"{pid}: niepoprawna nazwa")
        expect(isinstance(project["versions"], list), f"{pid}: versions: oczekiwana lista")
        seen = set()
        for entry in project["versions"]:
            expect_keys(entry, ("version", "language", "package", "files"), f"{pid}: wersja")
            where = f"{pid} {entry['version']} {entry['language']}"
            expect(isinstance(entry["version"], str) and VERSION.fullmatch(entry["version"]), f"{where}: niepoprawna wersja")
            expect(entry["language"] in LANGUAGES, f"{where}: język musi być jednym z {', '.join(LANGUAGES)}")
            key = (entry["version"], entry["language"])
            expect(key not in seen, f"powtórzona wersja: {where}")
            seen.add(key)
            validate_package(entry["package"], where)
            required = validate_files(entry["files"], where)
            # Wersję rozpoznaje komplet wymaganych plików, więc dwie wersje nie mogą mieć identycznego.
            expect(required not in content, f"{where}: te same wymagane pliki co {content.get(required)}")
            content[required] = where


def validate_package(package, where):
    if package is None:  # wersja bez paczki do pobrania; nadal można ją rozpoznać
        return
    expect_keys(package, ("name", "size", "sha256", "url"), f"{where}: package")
    expect(is_text(package["name"], 255), f"{where}: niepoprawna nazwa paczki")
    validate_hash(package, f"{where}: package")
    if package["url"] is not None:
        expect(is_text(package["url"], 1024) and urllib.parse.urlsplit(package["url"]).scheme == "https",
               f"{where}: adres paczki musi zaczynać się od https://")


def validate_hash(item, where):
    expect(type(item["size"]) is int and item["size"] > 0, f"{where}: niepoprawny rozmiar")
    expect(isinstance(item["sha256"], str) and SHA.fullmatch(item["sha256"]), f"{where}: niepoprawne sha256")


def validate_files(files, where):
    expect(isinstance(files, list) and files, f"{where}: brak plików")
    names, hashes, required = set(), set(), set()
    for item in files:
        expect_keys(item, ("role", "required", "name", "size", "sha256"), f"{where}: plik")
        name = item["name"]
        expect(is_text(name, 180) and not re.search(r'[\\/:*?"<>|]', name), f"{where}: niepoprawna nazwa pliku {name!r}")
        expect(item["role"] in ROLES, f"{where}: {name}: nieznana rola")
        expect(type(item["required"]) is bool, f"{where}: {name}: required musi być true albo false")
        # ARKATH 0.6.3 pomija nieznaną rolę tylko przy pliku niewymaganym; wymagany changelog odrzuciłby mu cały katalog.
        expect(item["role"] != "changelog" or not item["required"], f"{where}: {name}: changelog nie może być wymagany")
        validate_hash(item, f"{where}: {name}")
        expect(name.lower() not in names and item["sha256"] not in hashes, f"{where}: powtórzony plik {name}")
        names.add(name.lower())
        hashes.add(item["sha256"])
        if item["required"]:
            required.add(item["sha256"])
    expect(required, f"{where}: brak wymaganych plików")
    return frozenset(required)


def inventory(package, name, work):
    """Lista plików instalowanych z paczki. `name` = publiczna nazwa paczki, bo plik na dysku może mieć inną."""
    ext = name.lower().rpartition(".")[2]
    if ext in ("h5m", "h5u", "pak"):
        paths = [(name, package)]
    elif ext in ("zip", "7z"):
        target = work / "content"
        target.mkdir()
        if ext == "zip":
            with zipfile.ZipFile(package) as archive:
                archive.extractall(target)
        else:
            import py7zr
            with py7zr.SevenZipFile(package) as archive:
                archive.extractall(target)
        paths = [(p.name, p) for p in sorted(target.rglob("*")) if p.is_file() and not p.is_symlink()]
    else:
        raise CatalogError(f"nieobsługiwany format paczki: {name}")
    files = []
    for file_name, path in paths:
        role = role_of(file_name)
        if role is None:
            print(f"pominięty: {file_name}")
            continue
        files.append({"role": role, "required": role not in EXTRAS, "name": file_name, "size": path.stat().st_size,
                      "sha256": sha256(path)})
    executables = [f["name"] for f in files if f["role"] == "exe"]
    expect(len(executables) <= 1, "więcej niż jeden EXE gry, popraw role ręcznie: " + ", ".join(executables))
    return sorted(files, key=lambda f: (ROLES.index(f["role"]), f["name"].lower()))


def load(path=None):
    path = path or CATALOG
    expect(path.stat().st_size <= MAX_CATALOG_BYTES, "katalog jest za duży")
    return json.loads(path.read_text(encoding="utf-8"))


def save(data, path=None):
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (path or CATALOG).write_text(text, encoding="utf-8", newline="\n")


def version_key(entry):
    number, _, suffix = entry["version"].partition("-")
    parts = [int(x) for x in number.split(".")]
    return parts + [0] * (3 - len(parts)), suffix == "", suffix, entry["language"]


def add(data, project_id, project_name, entry, replace=False):
    project = next((p for p in data["projects"] if p["id"] == project_id), None)
    if project is None:
        expect(project_name, f"nowy projekt {project_id}: podaj nazwę (--name)")
        project = {"id": project_id, "name": project_name, "versions": []}
        data["projects"].append(project)
    same = [v for v in project["versions"] if (v["version"], v["language"]) == (entry["version"], entry["language"])]
    expect(not same or replace, "ta wersja już jest w katalogu; użyj --replace, żeby ją zastąpić")
    project["versions"] = [v for v in project["versions"] if v not in same] + [entry]
    project["versions"].sort(key=version_key, reverse=True)
    data["updated"] = datetime.date.today().isoformat()
    validate(data)


def main():
    parser = argparse.ArgumentParser(description="Katalog projektów ARKATH")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="sprawdź projects.json")
    new = commands.add_parser("add", help="dodaj wersję projektu z paczki")
    new.add_argument("--project", required=True, help="id projektu, np. arena")
    new.add_argument("--name", help="nazwa projektu; tylko przy nowym projekcie")
    new.add_argument("--version", required=True, help="np. 3.2.6")
    new.add_argument("--language", required=True, choices=LANGUAGES)
    new.add_argument("--url", help="bezpośredni adres paczki (https)")
    new.add_argument("--file", type=pathlib.Path, help="paczka na dysku, zamiast pobierania")
    new.add_argument("--replace", action="store_true", help="zastąp istniejący wpis")
    args = parser.parse_args()

    data = load()
    validate(data)
    if args.command == "check":
        print("OK:", sum(len(p["versions"]) for p in data["projects"]), "wersji w katalogu")
        return
    expect(args.url or args.file, "podaj --url albo --file")
    expect(not args.url or urllib.parse.urlsplit(args.url).scheme == "https", "adres musi zaczynać się od https://")
    with tempfile.TemporaryDirectory() as folder:
        work = pathlib.Path(folder)
        name = (pathlib.PurePosixPath(urllib.parse.unquote(urllib.parse.urlsplit(args.url).path)).name
                if args.url else args.file.name)
        package = args.file
        if package is None:
            package = work / "package"
            with urllib.request.urlopen(args.url, timeout=60) as response, open(package, "wb") as output:
                shutil.copyfileobj(response, output)
        entry = {
            "version": args.version, "language": args.language,
            "package": {"name": name, "size": package.stat().st_size, "sha256": sha256(package), "url": args.url},
            "files": inventory(package, name, work),
        }
    add(data, args.project, args.name, entry, args.replace)
    save(data)
    print(json.dumps(entry, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, OSError, ValueError, zipfile.BadZipFile) as error:
        sys.exit(f"BŁĄD: {error}")
