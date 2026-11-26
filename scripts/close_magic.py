# -*- coding: utf-8 -*-
"""Закрыть позиции ОДНОЙ магии, дождавшись открытия рынка. Только закрытие, никогда открытие.

ЗАЧЕМ (T-294, 15.09.2026). Боты live_demo и live_alfa выведены, но stop.flag гасит бота,
а корзину не ликвидирует: шестнадцать позиций остались висеть. Оператор закрыл восемь на
робо руками и дал команду закрыть остальные; отправка вернула 10018 Market closed - ночной
перерыв ликвидности (у Альфы тики встали в 02:54 серверного, у робо спред раздуло со
штатных 21 до 100 пунктов, живые боты тоже молчали). Команда остаётся в силе, меняется
только момент исполнения - значит её надо не повторять руками, а поручить прибору.

ПОЧЕМУ order_check НЕ СПАС: он проверяет корректность заявки (объём, цена, заполнение,
маржа) и вернул Done, а расписание сессии НЕ проверяет. Годен как проверка режима
заполнения - у Альфы принимается только FOK, IOC и RETURN дают 10030, - но не как
проверка того, что рынок открыт.

ГРАНИЦЫ, ВПИСАННЫЕ В ПРИБОР НАМЕРЕННО:
  * только TRADE_ACTION_DEAL с полем position - то есть ЗАКРЫТИЕ существующей позиции;
    открыть что-либо этим прибором нельзя в принципе;
  * только одна названная магия, всё остальное на счёте не трогается;
  * закончив (позиций этой магии не осталось), прибор выходит - он не сторож и не
    возвращается;
  * предел времени: не дождавшись рынка, выходит с отчётом, а не висит вечно.

    python -X utf8 scripts/close_magic.py --terminal alfa --magic 771002 --dry
    python -X utf8 scripts/close_magic.py --terminal alfa --magic 771002 --go
    python -X utf8 scripts/close_magic.py --self-test
"""
import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
LOG = os.path.join(ROOT, "logs", "close_magic.log")
TERMINALS = {
    "alfa": r"C:\Program Files\MetaTrader 5 Alfa-Forex\terminal64.exe",
    "robo": r"<MT5_LIVE_HOME>\terminal64.exe",
    "cent": r"<MT5_CENT_HOME>\terminal64.exe",
}
#: 10018 - рынок закрыт; ждать и пробовать снова имеет смысл только на этих кодах
RETRY_CODES = (10018, 10021, 10004, 10006, 10027)
POLL_SEC = 60.0
MAX_HOURS = 14.0


#: куда пишет say(). Самопроверка подменяет его, чтобы НЕ СОРИТЬ В БОЕВОМ ЖУРНАЛЕ:
#: строки со счётом-двойником (login 1, эквити 1.00) в logs/close_magic.log при разборе
#: настоящего инцидента читаются как настоящие и сбивают с толку (поймано 15.09).
_LOG_PATH = [None]


def say(line, path=None):
    path = path or _LOG_PATH[0] or LOG
    stamp = time.strftime("%d.%m %H:%M:%S")
    text = "%s %s" % (stamp, line)
    print(text, flush=True)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        io.open(path, "a", encoding="utf-8", newline="\n").write(text + NL)
    except OSError:
        pass


def close_request(mt5, p):
    """Заявка на ЗАКРЫТИЕ позиции. Поле position - то, что делает её закрытием."""
    t = mt5.symbol_info_tick(p.symbol)
    return {"action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": p.volume,
            "type": mt5.ORDER_TYPE_SELL if p.type == 0 else mt5.ORDER_TYPE_BUY,
            "position": p.ticket,
            "price": t.bid if p.type == 0 else t.ask,
            "deviation": 30, "magic": p.magic, "comment": "close by operator",
            "type_filling": 0}          # FOK: у Альфы остальные дают 10030


def should_retry(codes):
    """Ждать рынка стоит, только если ВСЕ отказы - из-за него, а не из-за заявки."""
    codes = [c for c in codes if c is not None]
    return bool(codes) and all(c in RETRY_CODES for c in codes)


def run(terminal, magic, go=False, poll=POLL_SEC, max_hours=MAX_HOURS, mt5=None):
    if mt5 is None:
        import MetaTrader5 as mt5                                   # noqa: N813
    path = TERMINALS.get(terminal, terminal)
    if not mt5.initialize(path):
        say("НЕТ СВЯЗИ с терминалом %s: %s" % (terminal, mt5.last_error()))
        return 2
    acc = mt5.account_info()
    say("терминал %s, счёт %s, эквити %.2f, магия %d, режим %s"
        % (terminal, getattr(acc, "login", "?"), getattr(acc, "equity", 0.0), magic,
           "ЗАКРЫВАЮ" if go else "только смотрю"))
    deadline = time.time() + max_hours * 3600.0
    closed = 0
    while True:
        pos = [p for p in (mt5.positions_get() or []) if p.magic == magic]
        if not pos:
            say("позиций магии %d не осталось - закрыто за прогон: %d" % (magic, closed))
            mt5.shutdown()
            return 0
        if not go:
            for p in pos:
                say("   [смотрю] %d %s %s %.2f" % (p.ticket, p.symbol,
                                                   "buy" if p.type == 0 else "sell", p.volume))
            mt5.shutdown()
            return 0
        codes = []
        for p in pos:
            r = mt5.order_send(close_request(mt5, p))
            code = getattr(r, "retcode", None)
            codes.append(code)
            if code == mt5.TRADE_RETCODE_DONE:
                closed += 1
                say("   ЗАКРЫТ %d %s %.2f по %.5f" % (p.ticket, p.symbol, p.volume,
                                                      getattr(r, "price", 0.0)))
            else:
                say("   отказ %d: retcode=%s %s" % (p.ticket, code,
                                                    getattr(r, "comment", "")))
            time.sleep(0.4)
        left = [p for p in (mt5.positions_get() or []) if p.magic == magic]
        if not left:
            say("ГОТОВО: закрыто %d позиций магии %d" % (closed, magic))
            mt5.shutdown()
            return 0
        if not should_retry(codes):
            say("ОТКАЗ НЕ ИЗ-ЗА РЫНКА (%s) - жду не буду, разбираться руками"
                % sorted(set(c for c in codes if c is not None)))
            mt5.shutdown()
            return 1
        if time.time() > deadline:
            say("ПРЕДЕЛ ВРЕМЕНИ %.0f ч исчерпан, осталось %d позиций" % (max_hours, len(left)))
            mt5.shutdown()
            return 1
        say("рынок закрыт, осталось %d - повторю через %.0f с" % (len(left), poll))
        time.sleep(poll)


class _FakeMT5:
    """Терминал-двойник для самопроверки: без сети и без денег."""
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL = 1, 0, 1
    TRADE_RETCODE_DONE = 10009

    class _P:
        def __init__(self, t, m, typ=0):
            self.ticket, self.magic, self.type = t, m, typ
            self.symbol, self.volume, self.profit = "EURUSDrfd", 0.01, 0.0

    class _T:
        bid = ask = 1.1
        time = 0

    class _R:
        def __init__(self, code): self.retcode, self.comment, self.price = code, "", 1.1

    def __init__(self, codes):
        self.codes, self.sent, self.pos = list(codes), [], [self._P(1, 771002),
                                                          self._P(2, 771002),
                                                          self._P(3, 999)]
    def initialize(self, path): return True
    def shutdown(self): pass
    def last_error(self): return (0, "")
    def account_info(self): return type("A", (), {"login": 1, "equity": 1.0})()
    def symbol_info_tick(self, s): return self._T()
    def positions_get(self): return list(self.pos)
    def order_send(self, req):
        self.sent.append(req)
        code = self.codes.pop(0) if self.codes else self.TRADE_RETCODE_DONE
        if code == self.TRADE_RETCODE_DONE:
            self.pos = [p for p in self.pos if p.ticket != req["position"]]
        return self._R(code)


def self_test():
    import tempfile
    _LOG_PATH[0] = os.path.join(tempfile.mkdtemp(), "close_magic_selftest.log")
    # ЗАЯВКА - ЭТО ЗАКРЫТИЕ: поле position обязано быть, тип обязан быть встречным
    fake = _FakeMT5([])
    req = close_request(fake, fake._P(7, 771002, typ=0))
    assert req["position"] == 7 and req["type"] == fake.ORDER_TYPE_SELL, req
    assert req["type_filling"] == 0, "у Альфы проходит только FOK"
    req2 = close_request(fake, fake._P(8, 771002, typ=1))
    assert req2["type"] == fake.ORDER_TYPE_BUY, req2
    # ЧУЖИЕ ПОЗИЦИИ НЕ ТРОГАЮТСЯ: на счёте есть магия 999, её не должно быть в заявках
    f = _FakeMT5([_FakeMT5.TRADE_RETCODE_DONE, _FakeMT5.TRADE_RETCODE_DONE])
    assert run("alfa", 771002, go=True, poll=0, mt5=f) == 0
    assert sorted(r["position"] for r in f.sent) == [1, 2], f.sent
    assert any(p.magic == 999 for p in f.pos), "чужая позиция обязана остаться"
    # РЫНОК ЗАКРЫТ - ждём и пробуем снова, а не сдаёмся
    assert should_retry([10018, 10018]) is True
    # ОТКАЗ НЕ ИЗ-ЗА РЫНКА - не ждём вовсе: чинить надо заявку, а не время
    assert should_retry([10030]) is False
    assert should_retry([10018, 10030]) is False
    assert should_retry([]) is False
    f2 = _FakeMT5([10030, 10030])
    assert run("alfa", 771002, go=True, poll=0, max_hours=0.0, mt5=f2) == 1
    # ПРЕДЕЛ ВРЕМЕНИ: рынок закрыт и время вышло - выходим с отчётом, а не висим
    f3 = _FakeMT5([10018, 10018])
    assert run("alfa", 771002, go=True, poll=0, max_hours=0.0, mt5=f3) == 1
    # БЕЗ --go прибор НИЧЕГО не отправляет
    f4 = _FakeMT5([])
    assert run("alfa", 771002, go=False, mt5=f4) == 0 and f4.sent == []
    # НЕЧЕГО ЗАКРЫВАТЬ - это успех, а не ошибка
    f5 = _FakeMT5([])
    f5.pos = [f5._P(3, 999)]
    assert run("alfa", 771002, go=True, poll=0, mt5=f5) == 0 and f5.sent == []
    # САМОПРОВЕРКА НЕ ПИШЕТ В БОЕВОЙ ЖУРНАЛ - проверяем это прямо здесь
    assert _LOG_PATH[0] and os.path.exists(_LOG_PATH[0]), "лог самопроверки не создан"
    assert "close_magic_selftest" in _LOG_PATH[0], _LOG_PATH[0]
    _LOG_PATH[0] = None
    print("самопроверка close_magic: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--terminal", default="alfa", help="alfa, robo, cent или путь")
    ap.add_argument("--magic", type=int, default=0)
    ap.add_argument("--go", action="store_true", help="действительно закрывать")
    ap.add_argument("--dry", action="store_true", help="только показать")
    ap.add_argument("--poll", type=float, default=POLL_SEC)
    ap.add_argument("--max-hours", type=float, default=MAX_HOURS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.magic:
        print("нужна --magic: прибор закрывает позиции ОДНОЙ магии")
        return 2
    return run(a.terminal, a.magic, go=a.go and not a.dry,
               poll=a.poll, max_hours=a.max_hours)


if __name__ == "__main__":
    sys.exit(main())
