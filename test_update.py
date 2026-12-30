"""python -m unittest (no network)"""
import contextlib
import io
import json
import os
import re
import sqlite3
import tempfile
import unittest
import urllib.parse

import update

P, EFFECT, NORMAL = update.PENDULUM, 0x20, 0x10
COLUMNS = "id, ot, alias, setcode, type, atk, def, level, race, attribute, category"


def data(code, kind, atk=2700, level=7, scale=0, alias=0):
    return code, 3, alias, 0, kind, atk, 1700, scale << 24 | scale << 16 | level, 2, 32, 0


def texts(code, name, desc="x", *strings):
    return (code, name, desc, *strings, *[""] * (16 - len(strings)))


def table(name, ja, text, effect="", ja_effect="", **more):
    """a card's table at Yugipedia"""
    its = {"ja_name": ja, "level": 7, "atk": 2700, "def": 1700, "text": text, "database_id": 1, **more}
    if effect:
        its["pendulum_effect"] = effect
    if ja_effect:
        its["ja_pendulum_effect"] = ja_effect
    return name, "{{CardTable2\n" + "\n".join(f"| {k:<16} = {v}" for k, v in its.items()) + "\n}}"


def page(name, text, effect=None, ruby=""):
    """a card's page at Konami"""
    def box(x):
        return f'<div class="text_linebreak">{x}</div>' if x else ""
    return (f'<div class="cardname">\n<div>\n<h1>\n{ruby and f"<span class=ruby_>{ruby}</span>".replace("ruby_", chr(34) + "ruby" + chr(34))}\n'
            f"{name}\n</h1></div></div>\n"
            + (f'<div class="frame pen_effect">\n<div class="item_box_text">\n{box(effect)}\n</div></div>' if effect is not None else "")
            + f'<div class="item_box_text">\n<div class="text_title">\nCard Text\n</div>\n{box(text)}\n</div>')


NOT_THERE = "<p>Card information not found.</p>"


class Run(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.locales = folder.name
        self.wiki, self.codes, self.konami = {}, {}, {}
        for x in ("zh-CN", *update.LOCALES):
            os.mkdir(os.path.join(self.locales, x))
            self.put(x)

    def path(self, locale):
        return os.path.join(self.locales, locale, "cards.cdb")

    def put(self, locale, *cards):
        db = sqlite3.connect(self.path(locale))     # cdb-write: a temporary folder's
        with db:
            db.execute(f"create table if not exists datas ({COLUMNS.replace('id', 'id integer primary key', 1)})")
            db.execute(f"create table if not exists texts (id integer primary key, name, desc, {', '.join(f'str{i}' for i in range(1, 17))})")
            for d, t in cards:
                db.execute(f"insert into datas values ({','.join('?' * len(d))})", d)
                db.execute(f"insert into texts values ({','.join('?' * len(t))})", t)
        db.close()

    def source(self, code, card, ja=None, en=NOT_THERE, cid=1):
        self.wiki[card[0]] = card[1].replace("| database_id      = 1", f"| database_id      = {cid}")
        if code:
            self.codes[code] = card[0]
        self.konami["ja", str(cid)], self.konami["en", str(cid)] = ja, en

    def fetch(self, url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if url.startswith(update.KONAMI):
            return self.konami[q["request_locale"], q["cid"]]
        if q["action"] == "ask":
            prop, values = re.match(r"\[\[(.*?)::(.*?)\]\]", q["query"]).groups()
            out = {}
            for v in values.split("||"):
                for title, wikitext in self.wiki.items():
                    if prop == "Password" and self.codes.get(int(v)) == title or prop != "Password" and f"database_id      = {v}\n" in wikitext:
                        out[title] = {"fulltext": title, "printouts": {prop: [v]}}
            return json.dumps({"query": {"results": out or []}})
        return json.dumps({"query": {"pages": [{"title": t, "revisions": [{"slots": {"main": {"content": self.wiki[t]}}}]}
                                               for t in q["titles"].split("|")]}})

    def run_it(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = update.main(["--locales", self.locales, *arguments], self.fetch)
        return status, out.getvalue()

    def row(self, locale, code):
        return update.read(self.path(locale))[1].get(code)

    def lord(self, **more):
        """54331123, as it was when its Pendulum Effect was forgotten: not released in English"""
        self.put("zh-CN", (data(54331123, 1 | EFFECT | P, scale=9), texts(54331123, "恩底弥翁", "x", "破坏")))
        self.put("en-US", (data(5, 1), texts(5, "Old", "x", "Destroy")))
        self.put("ja-JP", (data(5, 1), texts(5, "古", "x", "破壊")))
        self.put("zh-CN", (data(5, 1), texts(5, "旧", "x", "破坏")))
        its = {"effect": "Each time a [[Spell Card]] is [[activate]]d: Draw.", "ja_effect": "①：引く。", "pendulum_scale": 9} | more
        self.source(54331123, table("Lord", "{{Ruby|聖|せい}}王", "Cannot be [[Normal Summon]]ed.", **its),
                    ja=page("聖王", "このカードは通常召喚できない。①：引く。", "①：１度引く。②：3枚引く。", "せいおう"))

    def test_pendulum(self):
        self.lord()
        self.assertEqual(self.run_it()[0], 0)
        self.assertEqual(self.row("en-US", 54331123)[1:4], (
            "Lord", "Pendulum Scale = 9\r\n[ Pendulum Effect ]\r\nEach time a Spell Card is activated: Draw.\r\n" + "-" * 40
            + "\r\n[ Monster Effect ]\r\nCannot be Normal Summoned.", "Destroy"))
        self.assertEqual(self.row("ja-JP", 54331123)[1:4], (
            "聖王", "【Ｐスケール：青９／赤９】\r\n①：１度引く。\r\n②：３枚引く。\r\n【モンスター効果】\r\n"
            "このカードは通常召喚できない。\r\n①：引く。", "破壊"))

    def test_no_pendulum_effect(self):
        self.lord(effect="", ja_effect="")
        self.konami["ja", "1"] = page("聖王", "騎士。", "")
        self.run_it()
        self.assertEqual(self.row("en-US", 54331123)[2],
                         "Pendulum Scale = 9\r\n" + "-" * 40 + "\r\n[ Monster Effect ]\r\nCannot be Normal Summoned.")
        self.assertEqual(self.row("ja-JP", 54331123)[2], "【Ｐスケール：青９／赤９】\r\n\r\n【モンスター効果】\r\n騎士。")

    def test_a_pendulum_effect_that_one_source_lacks(self):
        self.lord(effect="")
        out = self.run_it()[1]
        self.assertIn("en-US left out: 54331123", out)
        self.assertIsNone(self.row("en-US", 54331123))
        self.konami["en", "1"] = page("Lord", "Text.", "")
        self.wiki["Lord"] = table("Lord", "聖王", "Text.", "Draw.", "引く。", pendulum_scale=9)[1]
        self.assertIn("a Pendulum Effect only at Yugipedia", self.run_it()[1])

    def test_official_english_first(self):
        self.lord()
        self.konami["en", "1"] = page("Lord", "Official &quot;text&quot;.", "Official effect.&lt;br&gt;●Draw.")
        self.run_it()
        self.assertEqual(self.row("en-US", 54331123)[2], "Pendulum Scale = 9\r\n[ Pendulum Effect ]\r\nOfficial effect.\r\n● Draw.\r\n"
                         + "-" * 40 + '\r\n[ Monster Effect ]\r\nOfficial "text".')

    def test_rewrite_keeps_figures_and_prompts(self):
        self.lord()
        was = data(54331123, 1 | EFFECT | P, scale=9)[:-1] + (77,)
        self.put("en-US", (was, texts(54331123, "Lord", "Cannot be Normal Summoned.", "My prompt")))
        status, out = self.run_it("--locale", "en-US")      # there, but not the text of a Pendulum Monster
        self.assertEqual((status, "NOT WRITTEN" in out), (1, True))
        self.assertEqual(self.run_it("--locale", "en-US", "--rewrite", "54331123")[0], 0)
        self.assertIn("[ Pendulum Effect ]", self.row("en-US", 54331123)[2])
        self.assertEqual(self.row("en-US", 54331123)[3], "My prompt")
        self.assertEqual(update.read(self.path("en-US"))[0][54331123], was)
        self.assertIsNone(self.row("ja-JP", 54331123))

    def test_nothing_is_written_beside_a_bad_text(self):
        self.lord()
        for bad in ("No scale.", f"Pendulum Scale = 3\r\n{'-' * 40}\r\n[ Monster Effect ]\r\nAnother scale."):
            with self.subTest(bad):
                self.put("en-US", (data(len(bad), 1 | P, scale=4), texts(len(bad), "Bad", bad)))
                status, out = self.run_it("--locale", "en-US")
                self.assertEqual(status, 1)
                self.assertIn(str(len(bad)), out)
                self.assertIsNone(self.row("en-US", 54331123))

    def test_dry_run(self):
        self.lord()
        self.assertIn("[ Pendulum Effect ]", self.run_it("--dry-run")[1])
        self.assertIsNone(self.row("en-US", 54331123))

    def test_other_figures(self):
        for name, value in (("atk", 2600), ("def", "?"), ("level", 8), ("pendulum_scale", 1)):
            with self.subTest(name):
                self.setUp()
                self.lord(**{name: value})
                self.assertIn(f"{name} is", self.run_it()[1])
                self.assertIsNone(self.row("en-US", 54331123))
                self.assertIsNone(self.row("ja-JP", 54331123))

    def test_another_name(self):
        self.lord()
        self.konami["ja", "1"] = page("別人", "x。", "x。")
        self.assertIn("別人 at Konami, 聖王 at Yugipedia", self.run_it()[1])

    def test_no_wording(self):
        self.lord()
        self.put("zh-CN", (data(9, 2), texts(9, "新", "x", "没见过的提示")))
        self.source(9, table("New", "新", "Draw."), ja=page("新", "引く。"), cid=2)
        self.assertIn("no wording for the prompt 没见过的提示", self.run_it()[1])
        self.assertIsNone(self.row("en-US", 9))
        self.assertIsNotNone(self.row("en-US", 54331123))

    def test_by_konamis_number(self):
        self.put("zh-CN", (data(9, 2), texts(9, "新")))
        self.source(None, table("New", "新", "Draw 2 cards."), ja=page("新", "引く。"), cid=24191)
        self.assertIn("give Konami’s number", self.run_it()[1])
        self.run_it("--cid", "9=24191")
        self.assertEqual(self.row("en-US", 9)[1:3], ("New", "Draw 2 cards."))

    def test_another_artwork(self):
        """10000026: the name and text of 10000020, which is there; nothing is fetched"""
        for x in ("zh-CN", *update.LOCALES):
            self.put(x, (data(10000020, 1), texts(10000020, x, "text of " + x)))
        self.put("zh-CN", (data(10000026, 1, alias=10000020), texts(10000026, "zh-CN")))
        self.fetch = None
        self.assertEqual(self.run_it()[0], 0)
        self.assertEqual(self.row("en-US", 10000026)[1:3], ("en-US", "text of en-US"))
        self.assertEqual(update.read(self.path("en-US"))[0][10000026][2], 10000020)

    def test_new_artwork(self):
        """33781156 has one already, 33781157: the next is 33781158, in every locale, as the card is there"""
        for x in ("zh-CN", *update.LOCALES):
            self.put(x, (data(33781156, 1), texts(33781156, x, "text of " + x, "prompt")))
            self.put(x, (data(33781157, 1, alias=33781156), texts(33781157, x, "text of " + x, "prompt")))
        self.fetch = None
        self.run_it("--artwork", "33781156", "--dry-run")
        self.assertIsNone(self.row("zh-CN", 33781158))
        self.assertEqual(self.run_it("--artwork", "33781156")[0], 0)
        for x in ("zh-CN", *update.LOCALES):
            with self.subTest(x):
                self.assertEqual(self.row(x, 33781158), texts(33781158, x, "text of " + x, "prompt"))
                self.assertEqual(update.read(self.path(x))[0][33781158], data(33781158, 1, alias=33781156))
        for wrong in ("33781157", "4"):
            with self.subTest(wrong), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.run_it("--artwork", wrong)

    def test_materials(self):
        self.put("zh-CN", (data(9, 1 | update.XYZ), texts(9, "超")))
        self.source(9, table("Xyz", "超", "2 monsters<br />Draw.<br />● Draw.", rank=7), ja=page("超", "モンスター×2&lt;br&gt;引く。"))
        self.run_it()
        self.assertEqual(self.row("en-US", 9)[2], "2 monsters\t\r\nDraw.\r\n● Draw.")
        self.assertEqual(self.row("ja-JP", 9)[2], "モンスター×２\t\r\n引く。")

    def test_unknown_markup(self):
        self.put("zh-CN", (data(9, 2), texts(9, "新")))
        self.source(9, table("New", "新", "Draw {{Some|template}}."), ja=page("新", "引く&lt;table&gt;。"))
        self.assertEqual(self.run_it()[1].count("markup that is not known"), 2)


class Repository(unittest.TestCase):
    def test_every_pendulum_monster(self):
        """the texts of all Pendulum Monsters of the checkout"""
        for x in update.LOCALES:
            with self.subTest(x):
                its = update.read(os.path.join(update.HERE, "locales", x, "cards.cdb"))
                self.assertEqual(update.malformed(x, *its), [])


if __name__ == "__main__":
    unittest.main()
