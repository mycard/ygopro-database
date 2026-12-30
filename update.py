"""locales/ja-JP and locales/en-US: adds the cards that zh-CN has and they lack.

  python update.py                                       the cards they lack
  python update.py --locale en-US --rewrite 54331123     the name and text of a card that is there, anew
  python update.py --artwork 33781156                    another artwork of a card, in zh-CN too, with the next free code
  python update.py --dry-run                           shows the rows, writes nothing

Figures are zh-CN's. Texts are those of Konami's card database (www.db.yugioh-card.com); the English one of a card that is not
released in English is Yugipedia's translation. Konami's database has no codes: a card is found at Yugipedia by its code, or,
as long as Yugipedia does not know the code, by Konami's number of it: --cid 60815452=24191. Its ATK, DEF, Level and Pendulum
Scale have to be zh-CN's, its name and whether it has a Pendulum Effect the same at both. Another artwork has the name and
text of the card. A card that is there stays as it is: the Japanese texts of old cards are newer here than Konami's.

A prompt (str1 to str16) is worded as the locale usually words the same prompt of zh-CN, or as PROMPTS says.

A card that cannot be found, or has a prompt without wording, is listed and left out. Nothing is written if a text of a
Pendulum Monster, new or old, does not have the form of one. Python 3.11 or newer, nothing else."""
import argparse
import collections
import html
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
KONAMI = "https://www.db.yugioh-card.com/yugiohdb/card_search.action?"
YUGIPEDIA = "https://yugipedia.com/api.php?"
LOCALES = ("ja-JP", "en-US")
NO_CARD = ("カード情報がありません。", "Card information not found.")
MONSTER, FUSION, RITUAL, SYNCHRO, XYZ, PENDULUM, LINK = 0x1, 0x40, 0x80, 0x2000, 0x800000, 0x1000000, 0x4000000
MATERIALS = FUSION | SYNCHRO | XYZ | LINK
WIDE = {c: c + 0xFEE0 for c in [*range(48, 58), *range(65, 91), *range(97, 123)]}
LINE = "-" * 40
FORM = {    # the text of a Pendulum Monster; the group is its scale
    "ja-JP": re.compile(r"【Ｐスケール：青([０-９]+)[／/]赤\1】\r\n.*\r\n【モンスター効果】\r\n.+", re.S),
    "en-US": re.compile(rf"Pendulum Scale = (\d+)\r\n(?:\[ Pendulum Effect \]\r\n.+\r\n)?{LINE}\r\n\[ Monster Effect \]\r\n.+", re.S),
}
PROMPTS = {     # what the locales do not have yet: zh-CN's prompt: (ja-JP, en-US)
}


class LeftOut(Exception):
    """why a card is left out"""


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as r:
        text = r.read().decode("utf-8")
    time.sleep(1)
    return text


def card_url(locale, cid):
    return KONAMI + urllib.parse.urlencode({"request_locale": locale[:2], "ope": 2, "cid": cid})


def plain(name):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", name))


# Yugipedia

def asked(prop, values, fetch):
    """{value: [titles]} of the pages whose property has one of the values"""
    out = collections.defaultdict(list)
    for at in range(0, len(values), 15):
        query = f"[[{prop}::{'||'.join(map(str, values[at:at + 15]))}]]|?{prop}|limit=500"
        answer = json.loads(fetch(YUGIPEDIA + urllib.parse.urlencode({"format": "json", "action": "ask", "query": query})))
        for page in (answer["query"]["results"] or {}).values():
            for value in page["printouts"][prop]:
                if "#" not in page["fulltext"]:
                    out[int(value)].append(page["fulltext"])
    return out


def fields_of(wikitext):
    return {m[1]: m[2].strip() for m in re.finditer(r"^\| *(\w+) *=[ \t]*(.*?)(?=\n\||\n\}\})", wikitext, re.M | re.S)}


def pages(titles, fetch):
    """{title: fields of its card table}"""
    out = {}
    for at in range(0, len(titles), 50):
        answer = json.loads(fetch(YUGIPEDIA + urllib.parse.urlencode(
            {"format": "json", "formatversion": 2, "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
             "titles": "|".join(titles[at:at + 50])})))
        for page in answer["query"]["pages"]:
            if "revisions" in page:
                out[page["title"]] = fields_of(page["revisions"][0]["slots"]["main"]["content"])
    return out


def yugipedia(codes, cids, fetch):
    """{code: (title, fields)}, {code: why there is none}. cids: Konami's numbers of cards, where they are given"""
    by_code = asked("Password", [f"{c:08}" for c in codes if c not in cids], fetch)
    by_cid = asked("Database ID", sorted(cids.values()), fetch)
    titles = {c: by_cid[cids[c]] if c in cids else by_code[c] for c in codes}
    its = pages(sorted({t for ts in titles.values() for t in ts}), fetch)
    found, why = {}, {}
    for code, ts in titles.items():
        ts = [t for t in ts if its.get(t, {}).get("database_id")]
        if len(ts) == 1:
            found[code] = ts[0], its[ts[0]]
        else:
            why[code] = f"{len(ts)} cards at Yugipedia with this {'number' if code in cids else 'code; give Konami’s number with --cid'}"
    return found, why


def same_card(data, fields):
    """raises LeftOut if the figures of zh-CN are not those of Yugipedia"""
    _, _, _, _, kind, attack, defence, level, *_ = data
    if not kind & MONSTER:
        return
    ours = {"atk": attack}
    if kind & LINK:
        ours["link_arrows"] = None
    else:
        ours["def"] = defence
        ours["rank" if kind & XYZ else "level"] = level & 0xFFFF
    if kind & PENDULUM:
        ours["pendulum_scale"] = level >> 24
    for name, value in ours.items():
        theirs = fields.get(name, "")
        if value is not None and theirs != ("?" if value == -2 else str(value)):
            raise LeftOut(f"{name} is {value} in zh-CN and {theirs or 'nothing'} at Yugipedia")


def english_text(wikitext):
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", wikitext)
    text = re.sub(r"''+", "", text)
    text = re.sub(r"\s*<br ?/?>\s*", "\r\n", text)
    if re.search(r"\[\[|\]\]|\{\{|\}\}|<|(?<!\r)\n", text):
        raise LeftOut(f"markup that is not known: {text}")
    return html.unescape(text).strip()


def with_materials(text, kind):
    """the materials of a monster of the Extra Deck are a line that ends in a tab"""
    return text.replace("\r\n", "\t\r\n", 1) if kind & MATERIALS else text


# Konami

def konami_text(part):
    # its line breaks are escaped: &lt;br&gt;
    text = html.unescape(re.sub(r'<div class="text_linebreak">', "", part))
    lines = [x.strip() for x in re.split(r"<br ?/?>", text)]
    if any(re.search(r"</?\w|\n", x) for x in lines):
        raise LeftOut(f"markup that is not known: {text}")
    return "\r\n".join(x for x in lines if x)


def konami(page):
    """(name, Pendulum Effect or "", text) on the card's page, None if the card is not released in the page's language"""
    if any(x in page for x in NO_CARD):
        return None
    name = re.search(r'<div class="cardname">.*?<h1>\s*(?:<span class="ruby">.*?</span>)?(.*?)</h1>', page, re.S)
    text = re.search(r'<div class="item_box_text">\s*<div class="text_title">.*?</div>(.*?)</div>', page, re.S)
    if not (name and text):
        raise ValueError("a card page that cannot be read")
    effect = re.search(r'<div class="frame pen_effect">\s*<div class="item_box_text">(.*?)</div>', page, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", name[1])).strip(), konami_text(effect[1]) if effect else "", konami_text(text[1])


def same_text(here, name, effect, text, their_effect):
    """raises LeftOut if Konami's page has another card, or if only one of the two has a Pendulum Effect"""
    if plain(here[0]) != plain(name):
        raise LeftOut(f"{here[0]} at Konami, {name} at Yugipedia")
    if not text:
        raise LeftOut("no text")
    if bool(effect) != bool(their_effect):
        raise LeftOut(f"a Pendulum Effect only at {'Konami' if effect else 'Yugipedia'}")


def english(data, title, fields, page):
    """(name, text) for en-US: Konami's, or else Yugipedia's"""
    name = fields.get("name") or re.sub(r" \((?:card|original)\)$", "", title)    # a title cannot have the # of a name
    its = konami(page)
    if its:
        same_text(its, name, its[1], its[2], fields.get("pendulum_effect"))
        name, effect, text = its
        effect, text = (re.sub(r"^●(?=\S)", "● ", x, flags=re.M) for x in (effect, text))
    else:
        effect, text = (english_text(fields.get(x, "")) for x in ("pendulum_effect", "text"))
        same_text((name,), name, effect, text, fields.get("ja_pendulum_effect"))
    text = with_materials(text, data[4])
    if data[4] & PENDULUM:
        text = "\r\n".join([f"Pendulum Scale = {data[7] >> 24}", *(["[ Pendulum Effect ]", effect] if effect else []),
                            LINE, "[ Monster Effect ]", text])
    return name, text


def japanese(data, fields, page):
    """(name, text) for ja-JP: Konami's"""
    its = konami(page)
    if not its:
        raise LeftOut("no such card at Konami")
    same_text(its, html.unescape(re.sub(r"\{\{Ruby\|([^|}]*)[^}]*\}\}", r"\1", fields.get("ja_name", ""))), its[1], its[2],
              fields.get("ja_pendulum_effect"))
    name = its[0].translate(WIDE | {ord("."): "．"})
    effect, text = (re.sub(r"。(?=[^）」\r\n])", "。\r\n", x.translate(WIDE)) for x in its[1:])
    text = with_materials(text, data[4])
    if data[4] & PENDULUM:
        scale = str(data[7] >> 24).translate(WIDE)
        text = "\r\n".join([f"【Ｐスケール：青{scale}／赤{scale}】", effect, "【モンスター効果】", text])
    return name, text


# the databases

def read(path):
    """{code: row} of datas and of texts"""
    db = sqlite3.connect(f"file:{urllib.parse.quote(path.replace(os.sep, '/'))}?mode=ro", uri=True)
    try:
        return tuple({r[0]: r for r in db.execute(f"select * from {table}")} for table in ("datas", "texts"))
    finally:
        db.close()


def write(path, data, texts):
    db = sqlite3.connect(path)      # cdb-write: the checkout's own file
    try:
        with db:
            for table, rows in (("datas", data), ("texts", texts)):
                for row in rows.values():
                    db.execute(f"insert or replace into {table} values ({','.join('?' * len(row))})", row)
    finally:
        db.close()


def wordings(theirs, ours):
    """{prompt of zh-CN: the locale's most usual wording of it}. theirs, ours: the rows of texts of zh-CN and of the locale"""
    counts = collections.defaultdict(collections.Counter)
    for code in sorted(ours.keys() & theirs.keys()):
        for a, b in zip(theirs[code][3:], ours[code][3:]):
            if a and b:
                counts[a][b] += 1
    return {a: c.most_common(1)[0][0] for a, c in counts.items()}


def prompts(row, usual, locale):
    """str1 to str16 for the locale"""
    out = []
    for s in row[3:]:
        word = s and (PROMPTS[s][LOCALES.index(locale)] if s in PROMPTS else usual.get(s))
        if s and not word:
            raise LeftOut(f"no wording for the prompt {s}")
        out.append(word)
    return out


def artwork_of(data):
    """the code of the card that this is another artwork of, or its own"""
    return data[2] if data[2] and abs(data[2] - data[0]) < 20 else data[0]


def malformed(locale, data, texts):
    """the codes of the Pendulum Monsters whose text is not that of one, or has another scale"""
    out = []
    for code, row in texts.items():
        if code in data and data[code][4] & PENDULUM:
            m = FORM[locale].fullmatch(row[2])
            if not m or int(m[1]) != data[code][7] >> 24:
                out.append(code)
    return sorted(out)


def main(argv=None, fetch=fetch):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--locale", choices=LOCALES, action="append", help="only this one")
    p.add_argument("--rewrite", type=int, nargs="+", default=[], metavar="CODE")
    p.add_argument("--artwork", type=int, nargs="+", default=[], metavar="CODE")
    p.add_argument("--cid",nargs="+", default=[], metavar="CODE=NUMBER")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--locales", default=os.path.join(HERE, "locales"), help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    cids = {int(c): int(n) for c, n in (x.split("=") for x in a.cid)}
    paths = {x: os.path.join(a.locales, x, "cards.cdb") for x in ("zh-CN", *(a.locale or LOCALES))}
    have = {x: read(path) for x, path in paths.items()}
    zd, zt = have.pop("zh-CN")
    if unknown := [c for c in a.rewrite if c not in zd]:
        p.error(f"not in zh-CN: {unknown}")

    artworks = {}
    for card in a.artwork:
        if card not in zd or artwork_of(zd[card]) != card:
            p.error(f"not a card of zh-CN, or itself another artwork: {card}")
        code = next((c for c in range(card + 1, card + 20) if c not in zd), None)
        if code is None:
            p.error(f"no code left for another artwork of {card}")
        zd[code], zt[code] = (code, zd[card][1], card, *zd[card][3:]), (code, *zt[card][1:])
        artworks[code] = card
        print("zh-CN added:", code, zt[code][1], "| another artwork of", card)
    if artworks and not a.dry_run:
        write(paths["zh-CN"], {c: zd[c] for c in artworks}, {c: zt[c] for c in artworks})
        if read(paths["zh-CN"]) != (zd, zt):
            raise SystemExit("zh-CN is not what was written")

    todo = {x: sorted((zd.keys() & zt.keys()) - t.keys() | set(a.rewrite)) for x, (_, t) in have.items()}
    # an artwork whose card the locale has needs no source, unless the card itself is written anew
    needed = {artwork_of(zd[c]) for x, codes in todo.items() for c in codes
              if artwork_of(zd[c]) not in have[x][1] or artwork_of(zd[c]) in todo[x]}
    found, why = yugipedia(sorted(needed), cids, fetch) if needed else ({}, {})
    seen, status = {}, 0
    for locale, codes in todo.items():
        data, texts = have[locale]
        usual, new, left = wordings(zt, texts), {}, []
        for code in codes:
            card = artwork_of(zd[code])
            try:
                if card in texts and card not in codes:
                    name, text = texts[card][1:3]
                elif card not in found:
                    raise LeftOut(why[card])
                else:
                    title, fields = found[card]
                    same_card(zd[card], fields)
                    if (locale, card) not in seen:
                        seen[locale, card] = fetch(card_url(locale, fields["database_id"]))
                    page = seen[locale, card]
                    name, text = english(zd[card], title, fields, page) if locale == "en-US" else japanese(zd[card], fields, page)
                # a card that is there keeps its figures and prompts
                new[code] = (code, name, text, *(texts[code][3:] if code in texts else prompts(zt[code], usual, locale)))
            except LeftOut as e:
                left.append((code, zt[code][1], str(e)))
        for code, row in new.items():
            print(locale, "rewritten:" if code in texts else "added:", code, row[1])
            print("   ", row[2].replace("\r\n", "\n    "))
            if any(row[3:]):
                print("    prompts:", [s for s in row[3:] if s])
        for x in left:
            print(locale, "left out:", *x)
        figures = {c: zd[c] for c in new if c not in data}
        if bad := malformed(locale, data | figures, texts | new):
            print(locale, "NOT WRITTEN, not the text of a Pendulum Monster:", *bad)
            status = 1
            continue
        if new and not a.dry_run:
            write(paths[locale], figures, new)
            if read(paths[locale]) != (data | figures, texts | new):
                raise SystemExit(f"{locale} is not what was written")
        print(f"{locale}: {len(texts)} cards were there, {len(new.keys() - texts.keys())} added, "
              f"{len(new.keys() & texts.keys())} rewritten, {len(left)} left out" + (" (dry run)" if a.dry_run else ""))
    return status


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
