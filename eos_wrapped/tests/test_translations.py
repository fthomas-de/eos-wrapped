import gettext
import pathlib
import re

from django.test import tag

import eos_wrapped
from eos_wrapped.tests.test_views import ReviewTestCase, add_stat

LOCALE_ROOT = pathlib.Path(eos_wrapped.__file__).parent / "locale"
LOCALES = {"de", "es", "fr_FR", "it_IT", "ko_KR", "ru", "zh_Hans"}
PO_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def read_po(path):
    """(msgid, msgstr) of every singular entry; plural entries are left out."""
    entries, key, parts, section = [], None, [], None
    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        if line.startswith("msgid "):
            section, parts = "msgid", PO_STRING.findall(line)
        elif line.startswith("msgstr "):
            key, section, parts = "".join(parts), "msgstr", PO_STRING.findall(line)
        elif line.startswith('"') and section:
            parts += PO_STRING.findall(line)
        else:
            if section == "msgstr" and key:
                entries.append((key.replace('\\"', '"'), "".join(parts).replace('\\"', '"')))
            key, parts, section = None, [], None
    return entries


# between commits the catalogues describe the last commit, so the suite leaves these out
@tag("translations")
class CatalogueTest(ReviewTestCase):
    def catalogues(self):
        return {path.parents[1].name: path for path in LOCALE_ROOT.glob("*/LC_MESSAGES/django.po")}

    def test_one_complete_catalogue_per_language(self):
        catalogues = self.catalogues()
        self.assertEqual(set(catalogues), LOCALES)
        for locale, path in catalogues.items():
            with self.subTest(locale):
                self.assertEqual([msgid for msgid, msgstr in read_po(path) if not msgstr], [])

    def test_compiled_catalogue_matches_its_source(self):
        # a .po edited without compilemessages looks exactly like a missing translation
        for locale, path in self.catalogues().items():
            compiled = gettext.translation("django", localedir=str(LOCALE_ROOT), languages=[locale])
            for msgid, msgstr in read_po(path):
                with self.subTest(locale=locale, msgid=msgid[:40]):
                    self.assertEqual(compiled.gettext(msgid), msgstr)

    def test_character_stays_english(self):
        for locale, path in self.catalogues().items():
            catalogue = dict(read_po(path))
            with self.subTest(locale):
                self.assertEqual(catalogue["Character"], "Character")
                self.assertIn("Character", catalogue["Per character"])

    def test_every_language_is_served(self):
        add_stat(self.user, "isk_earned", 100, item_name="bounty_prizes")
        expected = {
            "de": "ISK verdient",
            "es": "ISK ganados",
            "fr-fr": "ISK gagnés",
            "it-it": "ISK guadagnati",
            "ko-kr": "번 ISK",
            "ru": "Заработано ISK",
            "zh-hans": "赚取的 ISK",
            "en": "ISK earned",
        }
        for code, label in expected.items():
            with self.subTest(code):
                response = self.client.get(self.review_url(self.user), headers={"accept-language": code})
                self.assertContains(response, label)
