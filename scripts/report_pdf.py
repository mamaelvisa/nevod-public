# -*- coding: utf-8 -*-
"""PDF-плевалка: короткий YAML от Claude -> читабельная сводка для оператора.

ЗАЧЕМ (замысел оператора 10.09.2026). Результаты смены живут в чате и в
docs/reports/*.txt - там их дорого читать и невозможно листать. Нужен обратный
конец конвейера: агент пишет ДЕШЁВЫЙ по токенам исходник (несколько строк YAML),
а утилита делает из него документ с шапкой, таблицами и выводами. Дорогая часть -
вёрстка - живёт здесь и пишется один раз.

ФОРМА ИСХОДНИКА (ключи русские намеренно - их набирает агент, а не программа):

    тема: взаимная выручка между счетами     # 2-3 слова, попадут в имя файла
    подзаголовок: T-268, 13 ног, 2022-06..2026-07
    введение: |
      Что делалось и зачем. Три-шесть предложений, чтобы читатель вошёл в курс
      дела, не поднимая переписку.
    таблицы:
      - заголовок: Ветки сравнения
        колонки: [ветка, живых, итог]
        строки:
          - [доля корзины, 0, 39284]
          - [из кошелька, 13, 143465]
        примечание: одна строка под таблицей - как её читать
      - заголовок: Готовый отчёт прибора
        текст: |
          сюда можно вставить готовую выровненную таблицу из docs/reports/*.txt
    выводы:
      - Первый вывод одной фразой.
      - Второй.
    оговорки:
      - Чего замер НЕ говорит.

Обязательны только `тема` и `введение` - остальное по наличию. Числовые колонки
выравниваются вправо сами, ширины считаются по содержимому.

ИМЯ ФАЙЛА - дата, время и тема: `2026-09-10_2305_взаимная-выручка.pdf`, кладётся
в docs/reports/pdf/. Так папка сортируется хронологически сама.

ASCII-ПРАВИЛО КОНСТИТУЦИИ ДЕЙСТВУЕТ И ЗДЕСЬ: PDF - это отчёт, поэтому утилита
ОТКАЗЫВАЕТСЯ печатать не-ASCII матзнак вплотную к цифре (минус U+2212, знак
умножения, "примерно", неравенства). Иначе правило держалось бы в чате и текло
в документы.

    python -X utf8 scripts/report_pdf.py отчёт.yaml
    python -X utf8 scripts/report_pdf.py отчёт.yaml --open
    python -X utf8 scripts/report_pdf.py --self-test
"""
import argparse
import datetime as dt
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OUTDIR = os.path.join(ROOT, "docs", "reports", "pdf")
FONTDIR = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")

#: не-ASCII матзнаки, запрещённые рядом с цифрой (та же семья, что в chat-хуке)
BAD_GLYPHS = "\u2212\u00d7\u2248\u2264\u2265\u00b1\u2013\u2014"
BAD_NEAR_DIGIT = re.compile("(?:[0-9]\\s*[" + BAD_GLYPHS + "])|(?:[" + BAD_GLYPHS + "]\\s*[0-9])")

mm = 72.0 / 25.4                      # reportlab считает в пунктах

INK = (0.09, 0.10, 0.12)
MUTED = (0.42, 0.45, 0.50)
RULE = (0.80, 0.82, 0.86)
BAND = (0.93, 0.94, 0.96)
ZEBRA = (0.975, 0.978, 0.985)
ACCENT = (0.10, 0.35, 0.58)


def check_ascii(text: str) -> list:
    """Строки с не-ASCII матзнаком вплотную к цифре - конституция, раздел ASCII."""
    return [ln for ln in str(text).splitlines() if BAD_NEAR_DIGIT.search(ln)]


def slug(theme: str) -> str:
    s = re.sub(r"\s+", "-", str(theme).strip().lower())
    s = re.sub(r"[^0-9a-zA-Zа-яёА-ЯЁ\-]+", "", s)
    return (s or "отчёт")[:48].strip("-")


def out_path(theme: str, when=None, outdir: str = OUTDIR) -> str:
    when = when or dt.datetime.now()
    return os.path.join(outdir, "%s_%s_%s.pdf" % (
        when.strftime("%Y-%m-%d"), when.strftime("%H%M"), slug(theme)))


def _is_num(cell) -> bool:
    return bool(re.fullmatch(r"[-+]?[0-9][0-9 .,%]*", str(cell).strip()))


def wrap_words(text, width: float, measure) -> list:
    """Greedy word wrap by `measure` (text -> width). A single word wider than `width` is cut into pieces that
    fit - a path or a long token must not run into the next column (28.09, the operator's 'rows overlap')."""
    text = "" if text is None else str(text)
    if not text.strip():
        return [""]
    # a digit group is not a word boundary: "+10 591" must not end up as "+10" / "591"
    nb = chr(0xA0)
    text = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", nb, text)
    return [x.replace(nb, " ") for x in _wrap_words(text, width, measure)]


def _wrap_words(text: str, width: float, measure) -> list:
    out, line = [], ""
    for word in text.split(" "):
        while len(word) > 1 and measure(word) > width:
            k = len(word) - 1
            while k > 1 and measure(word[:k]) > width:
                k -= 1
            if line:
                out.append(line)
                line = ""
            out.append(word[:k])
            word = word[k:]
        trial = (line + " " + word).strip() if line else word
        if measure(trial) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    return out


def fit_widths(natural: list, avail: float, min_w: float) -> list:
    """Column widths that fit `avail`. Columns narrower than a fair share keep their natural width; the rest
    share what is left in proportion to their natural widths (never below `min_w`), and their text wraps.
    The first edition shrank only the single widest column, so two long columns overflowed the page."""
    n = len(natural)
    if sum(natural) <= avail:
        return list(natural)
    widths, fixed = list(natural), [False] * n
    while True:
        free = [i for i in range(n) if not fixed[i]]
        if not free:
            return widths
        left = avail - sum(widths[i] for i in range(n) if fixed[i])
        newly = [i for i in free if natural[i] <= left / len(free)]
        if not newly:
            tot = sum(natural[i] for i in free)
            for i in free:
                widths[i] = max(min_w, left * natural[i] / tot)
            return widths
        for i in newly:
            fixed[i] = True


def load_doc(path: str) -> dict:
    import yaml
    with io.open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict):
        raise ValueError("исходник должен быть словарём YAML")
    if not doc.get("тема") or not doc.get("введение"):
        raise ValueError("обязательны ключи `тема` и `введение`")
    return doc


def _fonts():
    """(обычный, жирный, моноширинный) - имена, зарегистрированные в reportlab."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pairs = [("Doc", ["calibri.ttf", "arial.ttf", "DejaVuSans.ttf"]),
             ("DocB", ["calibrib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]),
             ("DocM", ["consola.ttf", "cour.ttf", "DejaVuSansMono.ttf"])]
    got = []
    for name, files in pairs:
        for fn in files:
            p = os.path.join(FONTDIR, fn)
            if os.path.exists(p):
                try:
                    pdfmetrics.registerFont(TTFont(name, p))
                    got.append(name)
                    break
                except Exception:                              # noqa: BLE001
                    continue
        else:
            got.append({"Doc": "Helvetica", "DocB": "Helvetica-Bold",
                        "DocM": "Courier"}[name])
    return tuple(got)


class Sheet(object):
    """Лист с курсором сверху вниз и переносом страницы по мере надобности."""

    def __init__(self, canvas, width, height, margin, fonts):
        self.c, self.W, self.H, self.M = canvas, width, height, margin
        self.f, self.fb, self.fm = fonts
        self.y = height - margin
        self.page = 1
        self.footer = ""

    def room(self, need):
        if self.y - need < self.M + 14 * mm:
            self.new_page()

    def new_page(self):
        self._footer()
        self.c.showPage()
        self.page += 1
        self.y = self.H - self.M

    def _footer(self):
        self.c.setFont(self.f, 7.5)
        self.c.setFillColorRGB(*MUTED)
        self.c.drawString(self.M, self.M - 6 * mm, self.footer)
        self.c.drawRightString(self.W - self.M, self.M - 6 * mm, "с. %d" % self.page)

    def para(self, text, size=9.6, font=None, colour=INK, lead=None, gap=2.4 * mm):
        font = font or self.f
        lead = lead or size * 1.45
        self.c.setFillColorRGB(*colour)
        for block in str(text).split(chr(10)):
            for line in self._wrap(block, font, size, self.W - 2 * self.M):
                self.room(lead)
                self.c.setFont(font, size)
                self.c.drawString(self.M, self.y - size, line)
                self.y -= lead
        self.y -= gap

    def _wrap(self, text, font, size, width):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        return wrap_words(text, width, lambda s: stringWidth(s, font, size))

    def heading(self, text, size=12.5):
        self.room(size * 2.4)
        self.y -= 2.0 * mm
        self.c.setFont(self.fb, size)
        self.c.setFillColorRGB(*ACCENT)
        self.c.drawString(self.M, self.y - size, str(text))
        self.y -= size * 1.5
        self.c.setStrokeColorRGB(*RULE)
        self.c.setLineWidth(0.6)
        self.c.line(self.M, self.y + 2 * mm, self.W - self.M, self.y + 2 * mm)
        self.y -= 1.5 * mm

    def box(self, text, size=9.6, pad=3.2 * mm):
        """Врезка с заливкой - для введения и оговорок."""
        from reportlab.pdfbase.pdfmetrics import stringWidth   # noqa: F401
        lines = []
        for block in str(text).split(chr(10)):
            lines += self._wrap(block, self.f, size, self.W - 2 * self.M - 2 * pad)
        h = len(lines) * size * 1.45 + 2 * pad
        self.room(h)
        self.c.setFillColorRGB(*ZEBRA)
        self.c.setStrokeColorRGB(*RULE)
        self.c.rect(self.M, self.y - h, self.W - 2 * self.M, h, stroke=1, fill=1)
        yy = self.y - pad
        self.c.setFillColorRGB(*INK)
        self.c.setFont(self.f, size)
        for ln in lines:
            self.c.drawString(self.M + pad, yy - size, ln)
            yy -= size * 1.45
        self.y -= h + 3 * mm

    def table(self, cols, rows, size=8.6, pad=1.8 * mm):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        cols = [str(c) for c in cols]
        rows = [[("" if c is None else str(c)) for c in r] for r in rows]
        n = len(cols)
        # ЛОВУШКА ФОРМАТА: запятая внутри ячейки в [квадратных скобках] YAML режет
        # строку на лишние ячейки, и таблица молча съезжает. Ловим сразу и называем
        # строку - иначе ошибка доходит до оператора уже в готовом документе.
        for j, r in enumerate(rows):
            if len(r) != n:
                raise ValueError(
                    "строка %d: ячеек %d, а колонок %d - вероятно, запятая внутри "
                    "ячейки; возьмите такую ячейку в кавычки: %r" % (j + 1, len(r), n, r))
        numeric = [all(_is_num(r[i]) for r in rows if i < len(r) and r[i] != "")
                   for i in range(n)]
        font_of = [self.fm if numeric[i] else self.f for i in range(n)]
        natural = []
        for i in range(n):
            f_head = max([stringWidth(w, self.fb, size) for w in cols[i].split(" ")] or [0])
            f_cell = max([stringWidth(r[i], font_of[i], size) for r in rows] or [0])
            natural.append(max(f_head, f_cell) + 2 * pad + 1.0)     # +1 pt: float rounding must not wrap a word
        # ДЛИННЫЙ ТЕКСТ ПЕРЕНОСИТСЯ ВНУТРИ ЯЧЕЙКИ (28.09, замечание оператора: "строки сбиваются"). Прежде ячейка
        # рисовалась одной строкой, а при нехватке ширины сжималась ОДНА самая широкая колонка - текст остальных
        # налезал на соседей и на следующую строку. Теперь ширины делит fit_widths, а высота строки - по самой
        # длинной ячейке после переноса.
        widths = fit_widths(natural, self.W - 2 * self.M, 18 * mm)
        lead = size * 1.3

        def lines_of(text, i, font):
            return self._wrap(text, font, size, widths[i] - 2 * pad)

        head_lines = [lines_of(cols[i], i, self.fb) for i in range(n)]
        head_h = max(len(x) for x in head_lines) * lead + 2 * pad * 0.9

        def head():
            self.room(head_h * 2)
            self.c.setFillColorRGB(*BAND)
            self.c.rect(self.M, self.y - head_h, sum(widths), head_h, stroke=0, fill=1)
            x = self.M
            self.c.setFillColorRGB(*INK)
            self.c.setFont(self.fb, size)
            for i in range(n):
                self._cell_lines(head_lines[i], x, widths[i], pad, lead, size, numeric[i])
                x += widths[i]
            self.y -= head_h

        head()
        for j, r in enumerate(rows):
            cells = [lines_of(r[i], i, font_of[i]) for i in range(n)]
            rh = max(len(x) for x in cells) * lead + 2 * pad * 0.9
            if self.y - rh < self.M + 14 * mm:
                self.new_page()
                head()
            if j % 2:
                self.c.setFillColorRGB(*ZEBRA)
                self.c.rect(self.M, self.y - rh, sum(widths), rh, stroke=0, fill=1)
            x = self.M
            self.c.setFillColorRGB(*INK)
            for i in range(n):
                self.c.setFont(font_of[i], size)
                self._cell_lines(cells[i], x, widths[i], pad, lead, size, numeric[i])
                x += widths[i]
            self.y -= rh
        self.c.setStrokeColorRGB(*RULE)
        self.c.setLineWidth(0.6)
        self.c.line(self.M, self.y, self.M + sum(widths), self.y)
        self.y -= 2.5 * mm

    def _cell_lines(self, lines, x, width, pad, lead, size, right):
        """Draw a cell's wrapped lines top-down from the current row top (self.y)."""
        yy = self.y - pad * 0.9 - size
        for ln in lines:
            if right:
                self.c.drawRightString(x + width - pad, yy, ln)
            else:
                self.c.drawString(x + pad, yy, ln)
            yy -= lead

    def mono(self, text, size=7.8):
        """Готовый выровненный текст прибора - как есть, моноширинным."""
        lead = size * 1.35
        self.c.setFillColorRGB(*INK)
        for ln in str(text).split(chr(10)):
            self.room(lead)
            self.c.setFont(self.fm, size)
            self.c.drawString(self.M, self.y - size, ln.rstrip())
            self.y -= lead
        self.y -= 2.5 * mm

    def bullets(self, items, size=9.6):
        for k, it in enumerate(items, 1):
            lines = self._wrap(str(it), self.f, size, self.W - 2 * self.M - 7 * mm)
            self.room(len(lines) * size * 1.45)
            self.c.setFont(self.fb, size)
            self.c.setFillColorRGB(*ACCENT)
            self.c.drawString(self.M, self.y - size, "%d." % k)
            self.c.setFillColorRGB(*INK)
            self.c.setFont(self.f, size)
            for i, ln in enumerate(lines):
                self.c.drawString(self.M + 7 * mm, self.y - size, ln)
                self.y -= size * 1.45
            self.y -= 0.8 * mm
        self.y -= 1.5 * mm


def git_head(root: str = ROOT) -> str:
    try:
        import subprocess
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                              capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:                                          # noqa: BLE001
        return ""


def build(doc: dict, path: str, when=None) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas as pdfcanvas
    when = when or dt.datetime.now()
    bad = check_ascii(io.StringIO(_flat_text(doc)).getvalue())
    if bad:
        raise ValueError("не-ASCII матзнак рядом с цифрой (конституция): " + bad[0][:120])
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    W, H = A4
    c = pdfcanvas.Canvas(path, pagesize=A4)
    c.setTitle(str(doc["тема"]))
    s = Sheet(c, W, H, 18 * mm, _fonts())
    head = git_head()
    s.footer = "NEVOD | %s%s" % (when.strftime("%d.%m.%Y %H:%M"),
                                (" | коммит %s" % head) if head else "")

    c.setFillColorRGB(*ACCENT)
    c.setFont(s.fb, 19)
    for ln in s._wrap(str(doc["тема"]).upper(), s.fb, 19, W - 2 * s.M):
        c.drawString(s.M, s.y - 19, ln)
        s.y -= 19 * 1.25
    if doc.get("подзаголовок"):
        c.setFillColorRGB(*MUTED)
        c.setFont(s.f, 10)
        c.drawString(s.M, s.y - 10, str(doc["подзаголовок"]))
        s.y -= 10 * 1.6
    c.setFillColorRGB(*MUTED)
    c.setFont(s.f, 9)
    c.drawString(s.M, s.y - 9, when.strftime("%d.%m.%Y, %H:%M"))
    s.y -= 9 * 1.4
    c.setStrokeColorRGB(*ACCENT)
    c.setLineWidth(1.4)
    c.line(s.M, s.y, W - s.M, s.y)
    s.y -= 6 * mm

    s.heading("О ЧЁМ ЭТО")
    s.box(str(doc["введение"]).strip())

    for t in (doc.get("таблицы") or []):
        s.heading(str(t.get("заголовок") or "Таблица"), size=11.5)
        if t.get("текст"):
            s.mono(str(t["текст"]).rstrip())
        elif t.get("колонки"):
            s.table(t["колонки"], t.get("строки") or [])
        if t.get("примечание"):
            s.para(str(t["примечание"]), size=8.6, colour=MUTED)

    if doc.get("выводы"):
        s.heading("ВЫВОДЫ")
        s.bullets(list(doc["выводы"]))
    if doc.get("оговорки"):
        s.heading("ЧЕГО ЗАМЕР НЕ ГОВОРИТ")
        s.box(chr(10).join("- %s" % x for x in doc["оговорки"]), size=9.0)
    if doc.get("дальше"):
        s.heading("ЧТО ДАЛЬШЕ")
        s.bullets(list(doc["дальше"]))

    s._footer()
    c.save()
    return path


def _flat_text(doc: dict) -> str:
    out = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif x is not None:
            out.append(str(x))
    walk(doc)
    return chr(10).join(out)


def self_test() -> int:
    import tempfile
    assert slug("Взаимная выручка между счетами").startswith("взаимная-выручка")
    assert slug("  A/B тест!  ") == "ab-тест"
    when = dt.datetime(2026, 9, 10, 23, 5)
    p = out_path("взаимная выручка", when, outdir="X")
    assert os.path.basename(p) == "2026-09-10_2305_взаимная-выручка.pdf", p
    # ЧИСЛОВАЯ КОЛОНКА УЗНАЁТСЯ, ТЕКСТОВАЯ НЕТ - от этого зависит выравнивание
    assert _is_num("143465") and _is_num("-4.6") and _is_num("12,5%")
    assert not _is_num("доля корзины") and not _is_num("")
    # ДЛИННЫЙ ТЕКСТ ЯЧЕЙКИ ПЕРЕНОСИТСЯ И НЕ ВЫЛЕЗАЕТ ЗА КОЛОНКУ (28.09, "строки сбиваются"); слово длиннее
    # колонки режется по буквам, а ширины колонок вмещаются в страницу при любом числе длинных колонок
    meas = len
    lines = wrap_words("USDJPY: худший год в 3.4 раза выше окна 2022-2026; GBPCHF: стоп-аут", 12, meas)
    assert all(meas(x) <= 12 for x in lines) and len(lines) >= 5, lines
    assert " ".join(lines).replace("  ", " ").startswith("USDJPY:")
    assert all(meas(x) <= 6 for x in wrap_words("docs/reports/T470_history.txt", 6, meas))
    assert wrap_words("", 10, meas) == [""] and wrap_words("коротко", 10, meas) == ["коротко"]
    # разряды числа не рвутся: "+10 591" целиком переходит на новую строку
    nl = wrap_words("сумма -39 645 против +10 591", 15, meas)
    assert any("+10 591" in x for x in nl) and not any(x.endswith("+10") for x in nl), nl
    assert wrap_words("в 2 раза", 20, meas) == ["в 2 раза"]           # одиночная цифра - обычный пробел
    w = fit_widths([12.0, 90.0, 180.0, 60.0], 170.0, 18.0)
    assert abs(sum(w) - 170.0) < 1e-6 and w[0] == 12.0 and w[2] > w[1] > w[3], w
    assert fit_widths([10.0, 20.0], 100.0, 18.0) == [10.0, 20.0]
    # ASCII-ПРАВИЛО ДЕЙСТВУЕТ И В ДОКУМЕНТЕ: минус U+2212 рядом с цифрой ловится
    assert check_ascii("итог \u2212143465") and check_ascii("x \u00d7 3")
    assert not check_ascii("итог -143465 за 3 x 4")
    # РВАНАЯ СТРОКА НЕ ПЕЧАТАЕТСЯ МОЛЧА
    ragged = {"тема": "рвань", "введение": "проверка",
              "таблицы": [{"заголовок": "т", "колонки": ["a", "b"],
                           "строки": [["x", "y", "z"]]}]}
    import tempfile as _tf
    with _tf.TemporaryDirectory() as _d:
        try:
            build(ragged, os.path.join(_d, "r.pdf"), when)
            raise AssertionError("рваная строка обязана останавливать печать")
        except ValueError as e:
            assert "запятая" in str(e), e
    doc = {"тема": "самопроверка плевалки", "подзаголовок": "T-000, 2 ноги",
           "введение": "Короткий прогон ради проверки вёрстки. " * 6,
           "таблицы": [{"заголовок": "Числа", "колонки": ["ветка", "живых", "итог"],
                        "строки": [["доля корзины", "0", "39284"],
                                   ["из кошелька", "13", "143465"]],
                        "примечание": "как читать эту таблицу"},
                       {"заголовок": "Длинные ячейки", "колонки": ["задача", "вопрос", "ответ", "статус"],
                        "строки": [["T-470", "сколько капитала просят USDJPY и GBPCHF на длинной истории " * 2,
                                    "USDJPY: худший год в 3.4 раза выше окна 2022-2026; GBPCHF: 2008 - стоп-аут " * 2,
                                    "история сделана, кризисы франка считаются"]]},
                       {"заголовок": "Готовый отчёт", "текст": "нога   пол\nAUDCAD 793"}],
           "выводы": ["Первый вывод.", "Второй вывод, подлиннее. " * 8],
           "оговорки": ["Одна история, распределения нет."]}
    with tempfile.TemporaryDirectory() as d:
        path = build(doc, os.path.join(d, "t.pdf"), when)
        size = os.path.getsize(path)
        assert size > 3000, size
        head = io.open(path, "rb").read(8)
        assert head.startswith(b"%PDF-"), head
        # ДОКУМЕНТ С ЗАПРЕЩЁННЫМ ЗНАКОМ НЕ ПЕЧАТАЕТСЯ ВОВСЕ
        bad = dict(doc, выводы=["итог \u2212143465"])
        try:
            build(bad, os.path.join(d, "bad.pdf"), when)
            raise AssertionError("плевалка обязана отказать на матзнаке у цифры")
        except ValueError:
            pass
    print("самопроверка report_pdf: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", nargs="?", help="YAML-исходник отчёта")
    ap.add_argument("--out", default="", help="имя файла целиком (иначе дата_время_тема)")
    ap.add_argument("--outdir", default=OUTDIR)
    ap.add_argument("--open", action="store_true", help="открыть готовый PDF")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.source:
        ap.error("нужен YAML-исходник (или --self-test)")
    doc = load_doc(a.source)
    path = a.out or out_path(doc["тема"], outdir=a.outdir)
    build(doc, path)
    print("готово:", os.path.relpath(path, ROOT), "(%.0f КБ)" % (os.path.getsize(path) / 1024.0))
    if a.open:
        os.startfile(path)                                     # noqa: S606
    return 0


if __name__ == "__main__":
    sys.exit(main())
