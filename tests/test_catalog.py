import copy
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
import catalog  # noqa: E402


def entry(version, digit, language="PL"):
    return {"version": version, "language": language, "package": None,
            "files": [{"role": "map", "required": True, "name": "Arena.h5m", "size": 1, "sha256": digit * 64},
                      {"role": "exe", "required": True, "name": "Arena3.exe", "size": 1, "sha256": "f" * 64}]}


def empty():
    return {"schemaVersion": 1, "updated": "2026-12-23", "projects": []}


class CatalogTests(unittest.TestCase):
    def test_published_catalog_is_valid(self):
        catalog.validate(catalog.load())

    def test_versions_may_share_an_exe_and_are_sorted_newest_first(self):
        data = empty()
        for version, digit in (("3.2.6", "a"), ("3.2.10", "b"), ("3.2.7-dev", "c"), ("3.2.7", "d")):
            catalog.add(data, "arena", "Arena", entry(version, digit))
        self.assertEqual(["3.2.10", "3.2.7", "3.2.7-dev", "3.2.6"], [v["version"] for v in data["projects"][0]["versions"]])

    def test_identical_required_files_are_rejected(self):
        data = empty()
        catalog.add(data, "arena", "Arena", entry("3.2.6", "a"))
        with self.assertRaises(catalog.CatalogError):
            catalog.add(data, "arena", None, entry("3.2.7", "a"))

    def test_existing_version_needs_replace(self):
        data = empty()
        catalog.add(data, "arena", "Arena", entry("3.2.6", "a"))
        with self.assertRaises(catalog.CatalogError):
            catalog.add(copy.deepcopy(data), "arena", None, entry("3.2.6", "b"))
        catalog.add(data, "arena", None, entry("3.2.6", "b"), replace=True)
        self.assertEqual("b" * 64, data["projects"][0]["versions"][0]["files"][0]["sha256"])

    def test_bad_data_is_rejected(self):
        for change in ({"sha256": "A" * 64}, {"name": "../x.h5m"}, {"size": 0}, {"role": "dll"}, {"required": 1}):
            data = empty()
            bad = entry("3.2.6", "a")
            bad["files"][0].update(change)
            with self.subTest(change), self.assertRaises(catalog.CatalogError):
                catalog.add(data, "arena", "Arena", bad)

    def test_required_changelog_is_rejected(self):
        for required in (False, True):
            data, item = empty(), entry("3.3", "a")
            item["files"].append({"role": "changelog", "required": required, "name": "Changelog.html", "size": 1, "sha256": "b" * 64})
            if required:
                with self.assertRaises(catalog.CatalogError):
                    catalog.add(data, "arena", "Arena", item)
            else:
                catalog.add(data, "arena", "Arena", item)

    def test_inventory_assigns_roles(self):
        with tempfile.TemporaryDirectory() as folder:
            work = pathlib.Path(folder)
            package = work / "package"
            with zipfile.ZipFile(package, "w") as archive:
                for name in ("Maps/Arena.h5m", "bin/Arena3.exe", "Skillwheel_Arena.exe", "Changelog_3.3.html", "readme.txt"):
                    archive.writestr(name, name)
            files = catalog.inventory(package, "Arena.zip", work)
        self.assertEqual([("map", True, "Arena.h5m"), ("exe", True, "Arena3.exe"), ("tool", False, "Skillwheel_Arena.exe"),
                          ("changelog", False, "Changelog_3.3.html")],
                         [(f["role"], f["required"], f["name"]) for f in files])


if __name__ == "__main__":
    unittest.main()
