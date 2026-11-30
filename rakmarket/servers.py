"""Numbered Black Russia servers, verified against the published server lists.

92 TASHKENT opened October 17, 2026. The separate Brazilian RIO server is
not part of the numbered Russian-language selector.
Sources: https://black-russia.info/servery/
https://www.blackrussia.wiki/ru/servers
https://arz-wiki.com/black-russia/articles/servera-black-russia/
"""
import re

SERVER_NAMES = (
    "RED", "GREEN", "BLUE", "YELLOW", "ORANGE", "PURPLE", "LIME", "PINK",
    "CHERRY", "BLACK", "INDIGO", "WHITE", "MAGENTA", "CRIMSON", "GOLD", "AZURE",
    "PLATINUM", "AQUA", "GRAY", "ICE", "CHILLI", "CHOCO", "MOSCOW", "SPB",
    "UFA", "SOCHI", "KAZAN", "SAMARA", "ROSTOV", "ANAPA", "EKB", "KRASNODAR",
    "ARZAMAS", "NOVOSIB", "GROZNY", "SARATOV", "OMSK", "IRKUTSK",
    "VOLGOGRAD", "VORONEZH", "BELGOROD", "MAKHACHKALA", "VLADIKAVKAZ",
    "VLADIVOSTOK", "KALININGRAD", "CHELYABINSK", "KRASNOYARSK", "CHEBOKSARY",
    "KHABAROVSK", "PERM", "TULA", "RYAZAN", "MURMANSK", "PENZA", "KURSK",
    "ARKHANGELSK", "ORENBURG", "KIROV", "KEMEROVO", "TYUMEN", "TOLYATTI",
    "IVANOVO", "STAVROPOL", "SMOLENSK", "PSKOV", "BRYANSK", "OREL", "YAROSLAVL",
    "BARNAUL", "LIPETSK", "ULYANOVSK", "YAKUTSK", "TAMBOV", "BRATSK",
    "ASTRAKHAN", "CHITA", "KOSTROMA", "VLADIMIR", "KALUGA", "NOVGOROD",
    "TAGANROG", "VOLOGDA", "TVER", "TOMSK", "IZHEVSK", "SURGUT",
    "PODOLSK", "MAGADAN", "CHEREPOVETS", "NORILSK", "ASTANA", "TASHKENT",
)
SERVER_ALIASES = (
    "Красный", "Зелёный", "Синий", "Жёлтый", "Оранжевый", "Фиолетовый", "Лайм",
    "Розовый", "Вишнёвый", "Чёрный", "Индиго", "Белый", "Маджента", "Малиновый",
    "Золотой", "Лазурный", "Платиновый", "Аква", "Серый", "Лёд", "Чили", "Шоколад",
    "Москва", "Санкт-Петербург", "Уфа", "Сочи", "Казань", "Самара", "Ростов",
    "Анапа", "Екатеринбург", "Краснодар", "Арзамас", "Новосибирск", "Грозный",
    "Саратов", "Омск", "Иркутск", "Волгоград", "Воронеж", "Белгород", "Махачкала",
    "Владикавказ", "Владивосток", "Калининград", "Челябинск", "Красноярск",
    "Чебоксары", "Хабаровск", "Пермь", "Тула", "Рязань", "Мурманск", "Пенза",
    "Курск", "Архангельск", "Оренбург", "Киров", "Кемерово", "Тюмень", "Тольятти",
    "Иваново", "Ставрополь", "Смоленск", "Псков", "Брянск", "Орёл", "Ярославль",
    "Барнаул", "Липецк", "Ульяновск", "Якутск", "Тамбов", "Братск", "Астрахань",
    "Чита", "Кострома", "Владимир", "Калуга", "Нижний Новгород", "Таганрог",
    "Вологда", "Тверь", "Томск", "Ижевск", "Сургут", "Подольск", "Магадан",
    "Череповец", "Норильск", "Астана", "Ташкент",
)
assert len(SERVER_NAMES) == len(SERVER_ALIASES) == 92 and len(set(SERVER_NAMES)) == 92


def options():
    return [{"id":i,"name":name,"label":f"{i:02d} · {name}","alias":SERVER_ALIASES[i-1]}
            for i,name in enumerate(SERVER_NAMES,1)]


def canonical_server(value):
    """Recognize validated IDs and legacy exact names; never accept free-form text."""
    if not isinstance(value,str):
        return None
    value=value.strip().upper()
    aliases=[a.upper().replace("Ё","Е") for a in SERVER_ALIASES]
    if value in SERVER_NAMES:
        n=SERVER_NAMES.index(value)+1
    elif value.replace("Ё","Е") in aliases:
        n=aliases.index(value.replace("Ё","Е"))+1
    else:
        match=re.fullmatch(r"(?:№\s*)?(\d{1,2})(?:\s*[·|—-]\s*([A-Z]+))?",value)
        if not match:
            return None
        n=int(match.group(1))
        if not 1 <= n <= len(SERVER_NAMES):
            return None
        if match.group(2) and match.group(2)!=SERVER_NAMES[n-1]:
            return None
    return f"{n:02d} · {SERVER_NAMES[n-1]}"
