#!/usr/bin/env python3
"""
finanedly · еженедельное обновление базы компаний.

Источники:
  • Wikidata (CC0) — компании с биржевым листингом: страна, отрасль, год основания,
    биржа и тикер, основатели, CEO, штаб-квартира, названия, известность.
  • SEC EDGAR (бесплатно, без ключа) — выручка и прибыль компаний из США.
    Включается, если задана переменная окружения SEC_CONTACT (ваш e-mail).
  • data/overrides.json — ручные правки автора (статус ok/no и верные значения).

Результат:
  data/companies.json — полная база
  data/game.json      — облегчённая база для игр
  data/review.json    — компании, которые не прошли проверку (на ручной разбор)
  data/changes.md     — что изменилось с прошлого запуска

Только стандартная библиотека Python 3.9+, ничего устанавливать не нужно.
"""
import json, os, re, sys, time, datetime, urllib.request, urllib.parse
from collections import defaultdict

# ---------------- Настройки ----------------
MIN_SITELINKS = int(os.environ.get("MIN_SITELINKS", "10"))  # минимум статей в Википедиях
BATCH = 250                                                   # компаний в одном запросе
WIKIDATA_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "finanedly-data/1.0 (https://finanedly.com; " + os.environ.get("SEC_CONTACT", "contact not set") + ")"
SEC_CONTACT = os.environ.get("SEC_CONTACT", "").strip()
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
CAP_FRESH_DAYS = 365   # капитализация старше года в игре не показывается
EMP_OLD_DAYS = 730     # число сотрудников старше двух лет помечается как устаревшее
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"  # курсы ЕЦБ, бесплатно, можно публиковать
YEAR_SPREAD_OK = 10  # годы основания расходятся сильнее — компания попадает в список «проверить год» в changes.md

# Уровни сложности по числу языковых версий статьи в Википедии
LEVELS = [(80, "лёгкий"), (40, "средний"), (20, "сложный"), (0, "эксперт")]

# ---------------- Биржи ----------------
# Английское название в Wikidata → как показываем в игре
EXCHANGES = {
    "new york stock exchange": "NYSE", "nyse american": "NYSE", "nyse arca": "NYSE",
    "nasdaq": "NASDAQ", "nasdaq stock market": "NASDAQ", "nasdaq global select market": "NASDAQ",
    "nasdaq global market": "NASDAQ", "nasdaq capital market": "NASDAQ",
    "tokyo stock exchange": "Токио", "frankfurt stock exchange": "Франкфурт", "xetra": "Франкфурт",
    "boerse frankfurt": "Франкфурт", "börse frankfurt": "Франкфурт",
    "london stock exchange": "Лондон", "euronext paris": "Париж", "euronext amsterdam": "Амстердам",
    "euronext brussels": "Брюссель", "euronext lisbon": "Лиссабон", "euronext dublin": "Дублин",
    "irish stock exchange": "Дублин", "euronext milan": "Милан", "borsa italiana": "Милан",
    "hong kong stock exchange": "Гонконг", "stock exchange of hong kong": "Гонконг",
    "korea exchange": "Сеул", "six swiss exchange": "Цюрих", "moscow exchange": "Мосбиржа",
    "toronto stock exchange": "Торонто", "shanghai stock exchange": "Шанхай", "shenzhen stock exchange": "Шэньчжэнь",
    "bolsa de madrid": "Мадрид", "madrid stock exchange": "Мадрид", "nasdaq stockholm": "Стокгольм",
    "australian securities exchange": "Сидней", "national stock exchange of india": "Мумбаи (NSE)",
    "bombay stock exchange": "Мумбаи (BSE)", "taiwan stock exchange": "Тайбэй", "b3": "Сан-Паулу",
    "nasdaq copenhagen": "Копенгаген", "oslo stock exchange": "Осло", "oslo børs": "Осло",
    "nasdaq helsinki": "Хельсинки", "singapore exchange": "Сингапур", "johannesburg stock exchange": "Йоханнесбург",
    "warsaw stock exchange": "Варшава", "vienna stock exchange": "Вена", "wiener börse": "Вена",
    "borsa istanbul": "Стамбул", "tel aviv stock exchange": "Тель-Авив", "mexican stock exchange": "Мехико",
    "bolsa mexicana de valores": "Мехико", "saudi exchange": "Эр-Рияд", "tadawul": "Эр-Рияд",
    "stock exchange of thailand": "Бангкок", "indonesia stock exchange": "Джакарта",
    "bursa malaysia": "Куала-Лумпур", "new zealand exchange": "Окленд",
    # варианты названий, найденные в review.json 27.11
    "korean stock exchange": "Сеул", "kosdaq": "Сеул", "nasdaq helsinki ltd": "Хельсинки",
    "italian stock exchange": "Милан", "stock exchange in milano": "Милан", "nasdaq copenhagen a/s": "Копенгаген",
    "nasdaq stockholm ab": "Стокгольм", "omx ab": "Стокгольм", "são paulo stock exchange": "Сан-Паулу",
    "sao paulo stock exchange": "Сан-Паулу", "swiss stock exchange": "Цюрих", "amsterdam stock exchange": "Амстердам",
    "zagreb stock exchange": "Загреб", "wiener boerse ag": "Вена", "tehran stock exchange": "Тегеран",
    "iran fara bourse": "Тегеран", "saudi stock exchange": "Эр-Рияд", "tadawul holding group": "Эр-Рияд",
    "singapore stock exchange": "Сингапур", "budapest stock exchange": "Будапешт", "russian trading system": "Мосбиржа",
    "pfts stock exchange": "Киев", "euronext athens": "Афины", "athens stock exchange": "Афины",
    "prague stock exchange": "Прага", "philippine stock exchange": "Манила", "egyptian exchange": "Каир",
    "bucharest stock exchange": "Бухарест", "belgrade stock exchange": "Белград", "paris bourse": "Париж",
    "kazakhstan stock exchange": "Алматы", "astana international exchange": "Астана", "taipei exchange": "Тайбэй",
    "tashkent stock exchange": "Ташкент", "warsaw stock exchange/ equities/new connect-mtf": "Варшава",
    "tokyo stock exchange jasdaq": "Токио", "boerse berlin": "Берлин", "dubai financial market": "Дубай",
    "santiago stock exchange": "Сантьяго", "bolsas y mercados españoles": "Мадрид", "new zealand exchange ltd": "Окленд",
    "bulgarian stock exchange": "София", "iex market": "NYSE", "london stock exchange - aim mtf": "Лондон",
    "luxembourg stock exchange": "Люксембург",
}
# Общие названия площадок, у которых биржа зависит от страны компании
EXCHANGE_BY_COUNTRY = {
    "euronext": {"Q55": "Амстердам", "Q142": "Париж", "Q31": "Брюссель", "Q45": "Лиссабон", "Q27": "Дублин",
                 "Q20": "Осло", "Q38": "Милан", "_": "Париж"},
    "nasdaq nordic": {"Q34": "Стокгольм", "Q33": "Хельсинки", "Q35": "Копенгаген", "Q189": "Исландия", "_": "Стокгольм"},
}
# Внебиржевой рынок США: не основная биржа. Если других бирж нет — биржа берётся по стране компании.
OTC = {"otc markets group", "otc markets", "otc pink", "otcqx", "otc bulletin board"}
# Криптобиржи: листинг на них — признак криптовалюты, а не компании
CRYPTO_EXCHANGES = {"binance", "coinbase", "kucoin exchange", "kucoin", "etoro", "kraken", "bitfinex", "okx",
                    "huobi", "bybit", "gate.io", "bitstamp", "gemini"}
# Страна каждой биржи (Q-id Wikidata) — чтобы основной считалась биржа родной страны компании,
# а не депозитарные расписки в США (иначе Toyota попадает на NYSE, Samsung — в Лондон).
EXCHANGE_COUNTRY = {
    "NYSE": "Q30", "NASDAQ": "Q30", "Токио": "Q17", "Франкфурт": "Q183", "Лондон": "Q145", "Париж": "Q142",
    "Амстердам": "Q55", "Брюссель": "Q31", "Лиссабон": "Q45", "Дублин": "Q27", "Милан": "Q38",
    "Гонконг": "Q148", "Шанхай": "Q148", "Шэньчжэнь": "Q148", "Сеул": "Q884", "Цюрих": "Q39",
    "Мосбиржа": "Q159", "Торонто": "Q16", "Мадрид": "Q29", "Стокгольм": "Q34", "Сидней": "Q408",
    "Мумбаи (NSE)": "Q668", "Мумбаи (BSE)": "Q668", "Тайбэй": "Q865", "Сан-Паулу": "Q155",
    "Копенгаген": "Q35", "Осло": "Q20", "Хельсинки": "Q33", "Сингапур": "Q334", "Йоханнесбург": "Q258",
    "Варшава": "Q36", "Вена": "Q40", "Стамбул": "Q43", "Тель-Авив": "Q801", "Мехико": "Q96",
    "Эр-Рияд": "Q851", "Бангкок": "Q869", "Джакарта": "Q252", "Куала-Лумпур": "Q833", "Окленд": "Q664",
    "Загреб": "Q224", "Тегеран": "Q794", "Будапешт": "Q28", "Киев": "Q212", "Афины": "Q41", "Прага": "Q213",
    "Манила": "Q928", "Каир": "Q79", "Бухарест": "Q218", "Белград": "Q403", "Алматы": "Q232", "Астана": "Q232",
    "Ташкент": "Q265", "Берлин": "Q183", "Дубай": "Q878", "Сантьяго": "Q298", "София": "Q219",
    "Люксембург": "Q32", "Исландия": "Q189",
}
# Главная биржа страны — для компаний, у которых в Wikidata есть только OTC
COUNTRY_HOME_EXCHANGE = {
    "Q145": "Лондон", "Q17": "Токио", "Q183": "Франкфурт", "Q142": "Париж", "Q55": "Амстердам", "Q31": "Брюссель",
    "Q45": "Лиссабон", "Q27": "Дублин", "Q38": "Милан", "Q148": "Гонконг", "Q884": "Сеул", "Q39": "Цюрих",
    "Q159": "Мосбиржа", "Q16": "Торонто", "Q29": "Мадрид", "Q34": "Стокгольм", "Q408": "Сидней",
    "Q668": "Мумбаи (NSE)", "Q865": "Тайбэй", "Q155": "Сан-Паулу", "Q35": "Копенгаген", "Q20": "Осло",
    "Q33": "Хельсинки", "Q334": "Сингапур", "Q258": "Йоханнесбург", "Q36": "Варшава", "Q40": "Вена",
    "Q43": "Стамбул", "Q801": "Тель-Авив", "Q96": "Мехико", "Q851": "Эр-Рияд", "Q869": "Бангкок",
    "Q252": "Джакарта", "Q833": "Куала-Лумпур", "Q664": "Окленд", "Q928": "Манила", "Q41": "Афины",
    "Q213": "Прага", "Q28": "Будапешт", "Q218": "Бухарест", "Q79": "Каир", "Q32": "Люксембург",
}
# Офшорные юрисдикции: если у компании есть и «настоящая» страна, офшор не учитываем
OFFSHORE = {"Q5785", "Q25305", "Q23635", "Q781", "Q785", "Q25230", "Q9676"}  # Кайманы, БВО, Бермуды, Антигуа, Джерси, Гернси, Мэн
# Если родной биржи нет (или их несколько) — какую считать основной
EXCHANGE_PRIORITY = ["NYSE", "NASDAQ", "Токио", "Лондон", "Франкфурт", "Париж", "Гонконг", "Шанхай",
                     "Шэньчжэнь", "Сеул", "Цюрих", "Амстердам", "Торонто", "Мосбиржа",
                     "Мумбаи (NSE)", "Мумбаи (BSE)", "Алматы", "Астана"]
US_EXCHANGES = {"NYSE", "NASDAQ"}

# ---------------- Секторы (утверждены 27.11) ----------------
# (сектор, короткое название для плашек «Классики», группа — одна группа даёт жёлтый)
SECTORS = [
    ("Программы и облачные сервисы", "Софт и облака", "Технологии"),
    ("Интернет-сервисы", "Интернет", "Технологии"),
    ("Полупроводники", "Чипы", "Технологии"),
    ("Электроника и компьютеры", "Электроника", "Технологии"),
    ("Телеком", "Телеком", "Связь и медиа"),
    ("Медиа и стриминг", "Медиа", "Связь и медиа"),
    ("Видеоигры", "Видеоигры", "Связь и медиа"),
    ("Электронная торговля", "E-commerce", "Торговля"),
    ("Розничные сети", "Розница", "Торговля"),
    ("Рестораны", "Рестораны", "Торговля"),
    ("Напитки", "Напитки", "Потребительские товары"),
    ("Продукты питания", "Продукты", "Потребительские товары"),
    ("Табак", "Табак", "Потребительские товары"),
    ("Бытовая химия и косметика", "Бытовая химия", "Потребительские товары"),
    ("Одежда и обувь", "Одежда", "Потребительские товары"),
    ("Роскошь", "Роскошь", "Потребительские товары"),
    ("Автомобили и автодетали", "Авто", "Транспорт"),
    ("Перевозки и логистика", "Логистика", "Транспорт"),
    ("Туризм и отели", "Туризм", "Транспорт"),
    ("Авиация, космос и оборона", "Авиакосмос", "Промышленность"),
    ("Промышленное оборудование", "Оборудование", "Промышленность"),
    ("Строительство и материалы", "Строительство", "Промышленность"),
    ("Бизнес-услуги", "Услуги", "Промышленность"),            # добавлен 01.12
    ("Нефть и газ", "Нефть и газ", "Энергетика и сырьё"),
    ("Электроэнергетика", "Электроэнергия", "Энергетика и сырьё"),
    ("Металлы и добыча", "Металлы", "Энергетика и сырьё"),
    ("Химия и удобрения", "Химия", "Энергетика и сырьё"),
    ("Упаковка и бумага", "Упаковка", "Энергетика и сырьё"),  # добавлен 01.12
    ("Банки", "Банки", "Финансы"),
    ("Платежи и финтех", "Платежи", "Финансы"),
    ("Страхование", "Страхование", "Финансы"),
    ("Инвестиции и биржи", "Инвестиции", "Финансы"),
    ("Недвижимость", "Недвижимость", "Финансы"),
    ("Фармацевтика", "Фарма", "Здоровье"),
    ("Биотехнологии", "Биотех", "Здоровье"),
    ("Медтехника и клиники", "Медтехника", "Здоровье"),
]
SECTOR_INFO = {s: {"short": sh, "group": g} for s, sh, g in SECTORS}

# Отрасли Wikidata (английские названия) → наши секторы.
# Ищем целые слова: «oil» не найдётся внутри «toiletries». Слово со * на конце — начало слова
# («biotechnolog*» найдёт biotechnology). Порядок важен: каждая отрасль голосует за первое совпадение,
# поэтому узкие правила стоят выше общих, а самые общие слова — в конце, с наименьшим приоритетом.
SECTOR_RULES = [
    ("Табак", ["tobacco", "cigarette", "cigar"]),
    ("Видеоигры", ["online game", "video game", "video game developer", "video game publisher", "esports", "game console"]),
    ("Рестораны", ["gastronomy", "café", "cafe", "restaurant", "fast food", "fast-food", "coffeehouse", "coffee shop", "catering", "foodservice", "pizza", "coffee"]),
    ("Напитки", ["alcohol industry", "winemaking", "beverage", "soft drink", "drink", "brewing", "brewery", "beer", "wine", "winery", "spirits", "distill*", "alcoholic beverage", "bottled water", "juice"]),
    ("Роскошь", ["horology", "luxury", "luxury goods", "jewel*", "watch", "watchmaking", "haute couture"]),
    ("Одежда и обувь", ["clothing", "apparel", "footwear", "fashion", "textile", "sportswear", "shoe"]),
    ("Электронная торговля", ["e-commerce", "ecommerce", "online shopping", "electronic commerce", "online retail*", "online marketplace", "food delivery", "online food ordering", "online food delivery"]),
    ("Розничные сети", ["hardware store", "bricolage", "bookselling", "bookstore", "direct selling", "retail", "supermarket", "hypermarket", "department store", "wholesale", "convenience store", "discount store", "grocery", "variety store"]),
    ("Продукты питания", ["meatpacking", "ice cream", "biscuit", "fish farming", "aquaculture", "food", "food processing", "confectionery", "dairy", "meat", "snack", "agribusiness", "agriculture", "sugar", "chocolate", "bakery", "cereal", "pet food", "seafood"]),
    ("Полупроводники", ["integrated device manufacturer", "central processing unit", "semiconductor", "integrated circuit", "microchip", "microprocessor", "chip", "foundry"]),
    ("Телеком", ["telecommunication", "telecom", "mobile network", "wireless", "internet service provider", "cable television", "mobile telephony", "telecommunications service", "mobile telecommunications", "mobile phone operator", "telephone company"]),
    ("Авиация, космос и оборона", ["space industry", "aerospace", "aircraft", "aircraft manufactur*", "defense", "defence", "arms industry", "military", "spaceflight", "weapon"]),
    ("Автомобили и автодетали", ["transit bus", "bus manufactur*", "automotive", "automobile", "car manufactur*", "motor vehicle", "electric vehicle", "auto parts", "automotive parts", "tire", "tyre", "truck", "motorcycle"]),
    ("Электроника и компьютеры", ["photography", "headphone", "audio equipment", "video surveillance", "communication equipment", "electronic component", "printer", "audio signal processing", "recording medium", "battery", "battery industry", "office equipment", "consumer electronics", "electronics", "home appliance", "computer hardware", "personal computer", "mobile phone", "smartphone", "telecommunications equipment", "networking hardware", "camera", "optics", "household appliance", "home appliances", "data storage", "hard disk drive", "storage media", "computer data storage", "networking equipment"]),
    ("Платежи и финтех", ["payment", "financial technology", "fintech", "credit card", "payment card", "money transfer", "payment processor", "digital payment"]),
    ("Бытовая химия и косметика", ["cosmetic*", "personal care", "household", "toiletries", "beauty", "hygiene", "consumer goods", "fast-moving consumer goods"]),
    ("Медтехника и клиники", ["prosthes*", "medical device", "medical equipment", "medical technology", "hospital", "health insurance", "managed care", "diagnostic*", "medical imaging"]),
    ("Биотехнологии", ["biotechnolog*", "biopharm*", "genetic*", "genomic*", "life science"]),
    ("Фармацевтика", ["pharmaceutical", "pharmaceutics", "drug", "medicine", "vaccine", "generic drug"]),
    ("Интернет-сервисы", ["mobile app", "internet", "search engine", "social media", "social network*", "online service", "web portal", "online advertising", "ride-sharing", "ridesharing", "online platform", "web service"]),
    ("Программы и облачные сервисы", ["video conference", "videoconferencing", "software", "cloud computing", "cloud", "information technology", "it service", "it consulting", "computer security", "cybersecurity", "artificial intelligence", "enterprise software", "software as a service", "data"]),
    ("Медиа и стриминг", ["cinematography", "show business", "motion picture", "video on demand", "journalism", "scientific publication", "talent agent", "professional wrestling", "television channel", "film", "mass media", "media", "broadcasting", "television", "publishing", "music", "streaming", "entertainment", "newspaper", "radio", "advertising", "cinema", "movie theater"]),
    ("Страхование", ["insurance", "reinsurance"]),
    ("Банки", ["bank", "banking", "commercial bank", "investment banking"]),
    ("Инвестиции и биржи", ["investment", "asset management", "stock exchange", "private equity", "brokerage", "venture capital", "wealth management", "hedge fund", "credit rating", "credit rating agency", "financial market"]),
    ("Недвижимость", ["real estate", "property", "real estate investment trust", "reit"]),
    ("Химия и удобрения", ["chemical", "chemistry", "fertilizer", "fertiliser", "plastic", "potash", "agrochemical", "paint", "industrial gas"]),
    ("Нефть и газ", ["oilfield service", "petroleum", "oil", "natural gas", "gas industry", "oil and gas", "oil refinery", "refining", "coal", "pipeline transport", "liquefied natural gas"]),
    ("Электроэнергетика", ["photovoltaic*", "water supply", "water collection", "solar power", "electric utility", "electricity", "electric power", "utility", "public utility", "renewable energy", "power generation", "nuclear power", "water utility", "solar energy", "wind power", "hydroelectricity"]),
    ("Металлы и добыча", ["zinc", "metalworking", "mineral exploration", "mining", "steel", "metal", "metallurgy", "aluminium", "aluminum", "gold", "copper", "iron", "nickel", "diamond", "iron ore"]),
    ("Туризм и отели", ["bookmaker", "hotel", "travel", "tourism", "cruise", "cruise line", "casino", "gambling", "hospitality", "resort", "online travel"]),
    ("Перевозки и логистика", ["airport authority", "aviation", "commercial aviation", "civil aviation", "mail", "postal service", "fixed-base operator", "tram", "airline", "shipping", "logistics", "railway", "rail transport", "transport", "courier", "freight", "delivery", "port", "maritime", "container shipping"]),
    ("Упаковка и бумага", ["packaging", "product packaging", "pulp and paper", "paper", "pulp", "paperboard", "corrugated", "forestry", "forest product", "wood industry", "timber", "glass container", "metal container", "paper container"]),
    ("Строительство и материалы", ["house-building", "construction", "building material", "cement", "civil engineering", "glass", "homebuilding", "infrastructure", "construction industry"]),
    ("Бизнес-услуги", ["professional service", "professional services industry", "employment", "employment agency", "staffing", "recruitment", "human resource*", "temporary work", "facility management", "facility service", "security service", "private security", "security company", "cash-in-transit", "management consulting", "consulting", "market research", "outsourcing", "business process outsourcing", "waste management", "recycling", "testing", "inspection", "certification", "pest control", "uniform", "business service", "corporate service", "auction", "funeral", "private prison", "marketing", "office supply"]),
    # --- самые общие слова: голосуют, но проигрывают любому узкому правилу при равенстве ---
    ("Банки", ["financial services", "finance", "financial"]),
    ("Нефть и газ", ["energy", "energy industry"]),
    ("Программы и облачные сервисы", ["technology", "computer", "high tech*"]),
    ("Медтехника и клиники", ["health care", "healthcare", "medical", "health"]),
    ("Промышленное оборудование", ["electrical industry", "electrical device", "heavy industry", "crane", "lifting and handling", "plumbing", "personal protective equipment", "scientific instrument", "vending machine", "shipbuilding", "power tool", "3d printing", "rapid prototyping", "sōgō shōsha", "sogo shosha", "trading company", "rail vehicle", "machinery", "industrial", "engineering", "conglomerate", "manufacturing", "electrical equipment", "heavy equipment", "robotics", "automation", "industrial machinery"]),
]

def _pattern(key):
    if key.endswith("*"):
        return r"\b" + re.escape(key[:-1])
    return r"\b" + re.escape(key) + r"(?:s|es)?\b"

SECTOR_RE = [(sector, re.compile("|".join(_pattern(k) for k in keys))) for sector, keys in SECTOR_RULES]
assert all(s in SECTOR_INFO for s, _ in SECTOR_RULES), "В SECTOR_RULES есть сектор, которого нет в SECTORS"

# ---------------- Фильтр «не компания» ----------------
# Если в Wikidata объект — электростанция, фонд, индекс, клуб и т. п., он не идёт в игру сразу,
# а попадает на проверку с пометкой «возможно, не компания» (решение автора 27.11).
NOT_COMPANY = re.compile("|".join(_pattern(k) for k in [
    "power station", "power plant", "hydroelectric power station", "dam", "exchange-traded fund",
    "mutual fund", "investment fund", "closed-end fund", "index fund", "stock market index", "unit trust",
    "investment trust", "special-purpose acquisition company", "blank check company", "share class",
    "cryptocurrency", "cryptocurrency token", "stablecoin", "central bank",
    "multilateral development bank", "development bank", "international financial institution",
]))

# ---------------- Wikidata ----------------
def sparql(query, retries=4):
    data = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    for attempt in range(retries):
        try:
            req = urllib.request.Request(WIKIDATA_URL, data=data, headers={
                "User-Agent": USER_AGENT, "Accept": "application/sparql-results+json",
                "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except Exception as e:
            wait = 10 * (attempt + 1)
            print(f"  ! ошибка запроса Wikidata ({e}), повтор через {wait} с", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("Wikidata не отвечает")

def qid(uri): return uri.rsplit("/", 1)[-1]
def val(b, k): return b[k]["value"] if k in b else None

def fetch_listed():
    """Компании с действующим биржевым листингом и известностью от MIN_SITELINKS."""
    q = f"""
    SELECT ?item ?exchange ?exchangeLabel ?ticker ?links WHERE {{
      ?item p:P414 ?st . ?st ps:P414 ?exchange .
      FILTER NOT EXISTS {{ ?st pq:P582 ?ended . }}
      OPTIONAL {{ ?st pq:P249 ?ticker . }}
      ?item wikibase:sitelinks ?links . FILTER(?links >= {MIN_SITELINKS})
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}"""
    rows = sparql(q)
    items = defaultdict(lambda: {"listings": [], "links": 0})
    for b in rows:
        it = items[qid(val(b, "item"))]
        it["links"] = int(val(b, "links"))
        it["listings"].append({"exchange_en": (val(b, "exchangeLabel") or "").strip(),
                               "ticker": val(b, "ticker")})
    return items

def batch_values(ids): return " ".join("wd:" + i for i in ids)

def fetch_sitelinks(ids):
    q = f"SELECT ?item ?links WHERE {{ VALUES ?item {{ {batch_values(ids)} }} ?item wikibase:sitelinks ?links . }}"
    return {qid(val(b, "item")): int(val(b, "links")) for b in sparql(q)}

def fetch_prop(ids, prop, lang="ru,mul,en", literal=False):
    """item -> список (qid значения, подпись) для свойства prop."""
    out = defaultdict(list)
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        if literal:
            q = f"SELECT ?item ?val WHERE {{ VALUES ?item {{ {batch_values(chunk)} }} ?item wdt:{prop} ?val . }}"
        else:
            q = f"""SELECT ?item ?val ?valLabel WHERE {{ VALUES ?item {{ {batch_values(chunk)} }}
                    ?item wdt:{prop} ?val .
                    SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{lang}". }} }}"""
        for b in sparql(q):
            v = val(b, "val")
            out[qid(val(b, "item"))].append(v if literal else (qid(v), val(b, "valLabel")))
        time.sleep(1)
    return out

def fetch_quantity(ids, prop, with_unit=False):
    """item -> список (число, дата или None, валюта-QID или None) для количественного свойства (P2226, P1128)."""
    out = defaultdict(list)
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        unit = "?v wikibase:quantityUnit ?unit ." if with_unit else ""
        q = f"""SELECT ?item ?amount ?unit ?date WHERE {{ VALUES ?item {{ {batch_values(chunk)} }}
                ?item p:{prop} ?st . ?st psv:{prop} ?v . ?v wikibase:quantityAmount ?amount . {unit}
                FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank . }}
                OPTIONAL {{ ?st pq:P585 ?date . }} }}"""
        for b in sparql(q):
            try: amount = float(val(b, "amount"))
            except Exception: continue
            d = (val(b, "date") or "")[:10] or None
            if d and d.startswith(("+", "-")): d = d[1:11]
            out[qid(val(b, "item"))].append((amount, d, qid(val(b, "unit")) if val(b, "unit") else None))
        time.sleep(1)
    return out

def fetch_ecb_rates():
    """Курсы ЕЦБ: код валюты → сколько её за 1 евро. При ошибке — пустой словарь (капитализация не пересчитается)."""
    try:
        req = urllib.request.Request(ECB_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            xml = r.read().decode("utf-8")
        rates = {m.group(1): float(m.group(2)) for m in re.finditer(r"currency='([A-Z]{3})' rate='([0-9.]+)'", xml)}
        rates["EUR"] = 1.0
        return rates
    except Exception as e:
        print(f"  ! курсы ЕЦБ не загрузились ({e}) — капитализация не в долларах будет пропущена", file=sys.stderr)
        return {}

def latest(values):
    """Самое свежее значение с датой; если дат нет ни у одного — (последнее значение, None)."""
    dated = [v for v in values if v[1]]
    if dated: return max(dated, key=lambda v: v[1])
    return values[-1] if values else None

def days_since(d):
    try: return (datetime.date.today() - datetime.date.fromisoformat(d)).days
    except Exception: return None

def fetch_names(ids):
    """Названия и синонимы на русском и английском."""
    out = defaultdict(lambda: {"ru": None, "en": None, "mul": None, "alt": set()})
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        q = f"""SELECT ?item ?label ?alt WHERE {{ VALUES ?item {{ {batch_values(chunk)} }}
                {{ ?item rdfs:label ?label . FILTER(LANG(?label) IN ("ru","en","mul")) }}
                UNION {{ ?item skos:altLabel ?alt . FILTER(LANG(?alt) IN ("ru","en","mul")) }} }}"""
        for b in sparql(q):
            rec = out[qid(val(b, "item"))]
            if "label" in b: rec[b["label"].get("xml:lang")] = b["label"]["value"]
            if "alt" in b: rec["alt"].add(b["alt"]["value"])
        time.sleep(1)
    return out

# ---------------- Нормализация ----------------
def sector_votes(industry_labels):
    """Каждая отрасль компании голосует за первый подходящий сектор.
    Возвращает список (сектор, голосов) от победителя вниз; при равенстве выше тот, что выше в SECTOR_RULES."""
    votes = {}
    for l in (re.split(r",?\s+except\b", x.lower())[0] for x in industry_labels if x):
        for rank, (sector, rx) in enumerate(SECTOR_RE):
            if rx.search(l):
                v = votes.setdefault(sector, [0, rank]); v[0] += 1
                if rank < v[1]: v[1] = rank
                break
    return [(s, v[0]) for s, v in sorted(votes.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]

def map_sector(industry_labels):
    v = sector_votes(industry_labels)
    return v[0][0] if v else None

def map_exchange(listings, home_country=None):
    """Основная биржа: сначала биржа страны компании, потом по EXCHANGE_PRIORITY.
    Возвращает (биржа, тикер, известна ли биржа, заметка)."""
    named, otc = [], []
    for l in listings:
        raw = l["exchange_en"].lower()
        if raw in CRYPTO_EXCHANGES: continue
        if raw in OTC: otc.append(l); continue
        short = EXCHANGES.get(raw)
        if not short and raw in EXCHANGE_BY_COUNTRY:
            m = EXCHANGE_BY_COUNTRY[raw]; short = m.get(home_country) or m["_"]
        named.append((short or l["exchange_en"], l["ticker"], short is not None))
    known = [n for n in named if n[2]]
    home = [n for n in known if home_country and EXCHANGE_COUNTRY.get(n[0]) == home_country]
    pool = home or known or named
    pool.sort(key=lambda n: (EXCHANGE_PRIORITY.index(n[0]) if n[0] in EXCHANGE_PRIORITY else 99, n[0],
                             n[1] is None, len(n[1] or ""), n[1] or ""))
    if pool: return pool[0] + (None,)
    if otc and home_country in COUNTRY_HOME_EXCHANGE:
        return (COUNTRY_HOME_EXCHANGE[home_country], None, True,
                "в Wikidata есть только внебиржевой рынок США (OTC) — биржа взята по стране компании, проверить")
    if otc: return ("OTC", otc[0]["ticker"], False, None)
    return (None, None, False, None)

NOT_COMPANY_EXACT = {"airport", "international airport", "football club", "association football club"}

def m_index(label):
    return bool(re.search(r"\bstock market index\b|\baktien-index\b", label.lower()))

def only_crypto(listings):
    return bool(listings) and all(l["exchange_en"].lower() in CRYPTO_EXCHANGES for l in listings)

LEGAL_SUFFIXES = [", Inc.", " Inc.", ", Inc", " Inc", " Incorporated", " Corporation", " Corp.", " Corp",
    " Company", " Co., Ltd.", " Co., Ltd", " Co. Ltd.", " Ltd.", " Ltd", " Limited", " plc", " PLC", " p.l.c.",
    " AG", " SE", " S.A.", " SA", " N.V.", " NV", " S.p.A.", " SpA", " GmbH", " Holdings", " Holding", " Group", " Co."]

def short_name(name):
    """Apple Inc. → Apple, Tesla, Inc. → Tesla. Полное название уходит в синонимы."""
    s = name.strip()
    changed = True
    while changed:
        changed = False
        for suf in LEGAL_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf) + 1:
                s = s[: -len(suf)].rstrip(" ,"); changed = True
    s = s.rstrip(" ,&")
    if s.endswith(" and"): s = s[:-4].rstrip(" ,")
    if s != name.strip() and s.startswith("The ") and len(s) > 6:
        s = s[4:]
    return s

# Короткие названия известных компаний (решение автора 01.12): «Toyota Motor» → «Toyota».
# Только для известных (статей в Википедиях не меньше KNOWN_LINKS) и только если короткое имя не занято
# другой компанией (Yamaha Motor остаётся: есть Yamaha). Полное название остаётся в синонимах для поиска.
KNOWN_LINKS = 60
GENERIC_TAILS = [" Motor Company", " Motor Corporation", " Motor Co.", " Motor", " Companies", " Company",
                 " Group", " Holdings", " Holding", " Corporation", " Corp.", " Corp", " International", " Incorporated"]
GENERIC_WORDS = {"general", "american", "united", "national", "first", "royal", "china", "japan", "international",
                 "global", "world", "new", "great", "central", "standard", "universal", "public", "state", "bank"}
SHORT_NAMES = {"Walt Disney": "Disney", "International Business Machines": "IBM"}


def known_short(name):
    if name in SHORT_NAMES:
        return SHORT_NAMES[name]
    s = name
    for t in GENERIC_TAILS:
        if s.endswith(t) and len(s) - len(t) >= 3:
            cut = s[: -len(t)].rstrip(" ,&")
            # «General Motors», «American Express»: остаток — общее слово, не сокращаем
            if cut.lower() not in GENERIC_WORDS:
                s = cut
            break
    return s


def year_of(s):
    try: return int(s[:5].lstrip("+")) if s.startswith(("+", "-")) else int(s[:4])
    except Exception: return None

def level_of(links):
    for threshold, name in LEVELS:
        if links >= threshold: return name

# ---------------- Ручные правки (data/overrides.json) ----------------
# Формат: {"companies": {"Q312": {"check": "Apple", "status": "ok", "sector": "Электроника и компьютеры; Видеоигры",
#          "country": "США", "founded": 1976, "exchange": "NASDAQ", "name": "Apple", "comment": "…"}}}
#   status "no"  — компания убирается из базы;
#   status "ok"  — компания идёт в игру, даже если у неё были замечания;
#   остальные поля заменяют данные Wikidata. sector — один или два сектора через «;».
#   check — название, по которому сверяется ID: если не совпало, правка НЕ применяется (защита от опечатки в ID).
#   include: true — добавить компанию, даже если в Wikidata у неё не указана биржа (тогда укажите exchange).
def load_overrides():
    path = os.path.join(OUT_DIR, "overrides.json")
    if not os.path.exists(path): return {}
    data = json.load(open(path, encoding="utf-8"))
    return {k: v for k, v in data.get("companies", {}).items() if not k.startswith("_")}

def resolve_name_overrides(overrides, ids, names):
    """Ключ вида «name:Enel» — правка по названию, если ID неизвестен. Применяется, только если название
    однозначно (ровно одна компания с таким названием или английской подписью)."""
    by = defaultdict(list)
    for i in ids:
        nm = names[i]
        for n in {nm.get("en"), nm.get("mul"), nm.get("ru"), short_name(nm["en"]) if nm.get("en") else None}:
            if n: by[n.casefold()].append(i)
    out, bad = {}, []
    for k, v in overrides.items():
        if not k.startswith("name:"): out[k] = v; continue
        hits = sorted(set(by.get(k[5:].strip().casefold(), [])))
        if len(hits) == 1 and hits[0] not in out: out[hits[0]] = v
        else: bad.append(f"{k} — " + ("не найдено" if not hits else "несколько совпадений: " + ", ".join(hits)))
    return out, bad

def split_sectors(v):
    items = v if isinstance(v, list) else re.split(r"\s*[;/]\s*", str(v))
    return [s.strip() for s in items if s and s.strip()][:2]

def check_matches(check, rec, nm):
    c = str(check).casefold()
    names = [rec.get("name"), nm.get("en"), nm.get("ru")] + list(nm.get("alt", []))
    return any(n and (c in n.casefold() or n.casefold() in c) for n in names)

# ---------------- SEC EDGAR ----------------
REVENUE_TAGS = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]

def sec_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"finanedly-data {SEC_CONTACT}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def latest_annual(facts, tags):
    best = None
    for tag in tags:
        units = facts.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", [])
        for u in units:
            if u.get("form") == "10-K" and u.get("fp") == "FY" and u.get("fy"):
                if best is None or (u["end"], u["fy"]) > (best["end"], best["fy"]):
                    best = u
    return best

def fetch_sec_exchanges():
    """Тикер → биржа (NYSE / NASDAQ) из официального списка SEC; пусто, если SEC выключен."""
    if not SEC_CONTACT:
        return {}
    try:
        d = sec_get("https://www.sec.gov/files/company_tickers_exchange.json")
    except Exception as e:
        print(f"  ! SEC: список бирж не загрузился ({e})", file=sys.stderr)
        return {}
    f = d.get("fields", [])
    ti, ei = f.index("ticker"), f.index("exchange")
    m = {"nyse": "NYSE", "nasdaq": "NASDAQ"}
    return {str(r[ti]).upper(): m[str(r[ei]).lower()] for r in d.get("data", [])
            if r[ti] and str(r[ei]).lower() in m}

def enrich_sec(companies):
    if not SEC_CONTACT:
        print("SEC_CONTACT не задан — пропускаю SEC EDGAR")
        return
    print("SEC EDGAR: загружаю список тикеров…")
    tickers = {v["ticker"].upper(): str(v["cik_str"]).zfill(10)
               for v in sec_get("https://www.sec.gov/files/company_tickers.json").values()}
    n = 0
    for c in companies:
        if c["exchange"] not in US_EXCHANGES or not c.get("ticker"): continue
        cik = tickers.get(c["ticker"].upper())
        if not cik: continue
        try:
            facts = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
        except Exception as e:
            print(f"  ! SEC {c['name']}: {e}", file=sys.stderr); continue
        rev = latest_annual(facts, REVENUE_TAGS)
        ni = latest_annual(facts, ["NetIncomeLoss"])
        c["sec"] = {"cik": cik,
                    "revenue_usd": rev and rev["val"], "net_income_usd": ni and ni["val"],
                    "fiscal_year": (rev or ni or {}).get("fy"),
                    "source": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"}
        if rev and rev.get("val") and (not c.get("revenue_usd") or c.get("revenue_old") or (c.get("revenue_date") or "") < rev["end"]):
            c["revenue_usd"] = rev["val"]; c["revenue_date"] = rev["end"]; c.pop("revenue_old", None)
            c["revenue_source"] = "SEC"
        n += 1
        time.sleep(0.15)  # ≈7 запросов в секунду, лимит SEC — 10
    print(f"SEC EDGAR: обогащено {n} компаний")

# ---------------- Сборка ----------------
# ---------------- Индексы (состав — из Википедии и с сайта Мосбиржи; факты — по-прежнему из Wikidata) ----------------
# kind: wiki — таблица на странице Википедии (company — столбец с названием компании, ticker — с тикером);
#       wikilinks — все ссылки на странице (шаблон-навигация); moex — официальный API Мосбиржи (ISS).
# country — Q-id страны биржи: тикеры сопоставляются только с листингами в этой стране.
INDEXES = [
    {"code": "SP500", "name": "S&P 500", "kind": "wiki", "host": "en.wikipedia.org", "page": "List of S&P 500 companies",
     "company": r"security|company", "ticker": r"symbol", "country": "Q30"},
    {"code": "SP400", "name": "S&P 400", "kind": "wiki", "host": "en.wikipedia.org", "page": "List of S&P 400 companies",
     "company": r"security|company", "ticker": r"symbol", "country": "Q30"},
    {"code": "SP600", "name": "S&P 600", "kind": "wiki", "host": "en.wikipedia.org", "page": "List of S&P 600 companies",
     "company": r"security|company", "ticker": r"symbol", "country": "Q30"},
    {"code": "IMOEX", "name": "Индекс МосБиржи", "kind": "moex", "index": "IMOEX", "country": "Q159"},
    {"code": "MOEXBMI", "name": "Индекс широкого рынка МосБиржи", "kind": "moex", "index": "MOEXBMI", "country": "Q159"},
    {"code": "FTSE100", "name": "FTSE 100", "kind": "wiki", "host": "en.wikipedia.org", "page": "FTSE 100 Index",
     "company": r"company", "ticker": r"ticker|epic", "country": "Q145"},
    {"code": "TSX60", "name": "S&P/TSX 60", "kind": "wiki", "host": "en.wikipedia.org", "page": "S&P/TSX 60",
     "company": r"company", "ticker": r"symbol|ticker", "country": "Q16"},
    {"code": "ASX200", "name": "S&P/ASX 200", "kind": "wiki", "host": "en.wikipedia.org", "page": "S&P/ASX 200",
     "company": r"company", "ticker": r"code|ticker", "country": "Q408"},
    {"code": "KASE", "name": "Индекс KASE", "kind": "wikilinks", "host": "en.wikipedia.org", "page": "Template:Index KASE",
     "country": "Q232"},
]
# Если строк меньше — значит, страница изменилась: индекс пропускаем, прежние отметки не трогаем
MIN_INDEX_SIZE = {"SP500": 450, "SP400": 350, "SP600": 500, "IMOEX": 30, "MOEXBMI": 80, "FTSE100": 90,
                  "TSX60": 50, "ASX200": 150, "KASE": 5}


def http_json(url, params=None, timeout=60):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def wiki_wikitext(host, page):
    d = http_json(f"https://{host}/w/api.php", {"action": "parse", "page": page, "prop": "wikitext",
                                                 "format": "json", "formatversion": "2", "redirects": "1"})
    return d["parse"]["wikitext"]


def wiki_titles_to_qids(host, titles):
    """Названия статей Википедии → Q-id Wikidata (с учётом перенаправлений)."""
    out, titles = {}, list(dict.fromkeys(t for t in titles if t))
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        d = http_json(f"https://{host}/w/api.php", {"action": "query", "prop": "pageprops", "ppprop": "wikibase_item",
                      "titles": "|".join(chunk), "redirects": "1", "format": "json", "formatversion": "2"})
        q = d.get("query", {})
        back = {}
        for n in q.get("normalized", []):
            back[n["to"]] = n["from"]
        for r in q.get("redirects", []):
            back[r["to"]] = back.get(r["from"], r["from"])
        for pg in q.get("pages", []):
            item = pg.get("pageprops", {}).get("wikibase_item")
            if item:
                t = pg["title"]
                out[t] = item
                seen, orig = set(), t
                while orig in back and orig not in seen:
                    seen.add(orig)
                    orig = back[orig]
                    out[orig] = item
        time.sleep(0.5)
    return out


LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


def _cell_text(c):
    c = re.sub(r"\{\{[^{}]*?\|([^{}|]+)\}\}", r"\1", c)                 # {{NyseSymbol|MMM}} → MMM
    c = LINK_RE.sub(lambda m: m.group(0).strip("[]").split("|")[-1], c)  # [[Статья|текст]] → текст
    c = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", c)
    c = re.sub(r"<[^>]+>|\{\{[^}]*\}\}", "", c)
    c = c.replace("'''", "").replace("''", "")
    return re.sub(r"\s+", " ", c).strip()


def parse_wiki_tables(wt):
    """Простой разбор таблиц вики-разметки: [(заголовки, [ячейки строки…]), …]."""
    tables = []
    for block in re.findall(r"\{\|.*?\n\|\}", wt, re.S):
        rows = re.split(r"\n\|-[^\n]*", block)
        headers, data = [], []
        for row in rows:
            lines = [l for l in row.split("\n") if l.strip() and not l.startswith("{|") and not l.startswith("|+")]
            if not lines:
                continue
            if lines[0].startswith("!") and not headers:
                for l in lines:
                    if l.startswith("!"):
                        headers += [_cell_text(h.split("|")[-1]) for h in l[1:].split("!!")]
                continue
            cells = []
            for l in lines:
                if l.startswith("|") or l.startswith("!"):
                    for c in re.split(r"\|\||!!", l[1:]):
                        # «style="…" | значение» → значение
                        if re.match(r'^\s*[a-z-]+\s*=\s*"[^"]*"\s*\|', c):
                            c = c.split("|", 1)[1]
                        cells.append(c)
                elif cells:
                    cells[-1] += "\n" + l
            if cells:
                data.append(cells)
        if headers and data:
            tables.append((headers, data))
    return tables


# --- Сектор из таблицы индекса (классификация GICS / FTSE ICB) → наши 34 сектора ---
# Используется только если по Wikidata сектор не определился.
GICS_SUB = [  # (регулярное выражение по подотрасли GICS или ICB, наш сектор) — от узких к общим
    # Слишком общие названия (уровень сектора GICS / ICB) — не угадываем: «Financial Services» у TSX — это и банки,
    # и страховщики; ICB «Travel and Leisure» — и авиакомпании, и отели; «Health Care» — и фарма, и клиники
    (r"^(financials?|financial services|health ?care|travel and leisure|consumer (discretionary|staples)|industrials|materials|information technology|communication services)$", None),
    (r"personal care, drug and grocery", None),   # ICB: в одной группе Tesco и Unilever — не угадываем
    (r"reit|real estate", "Недвижимость"),
    (r"drug retail|food retail", "Розничные сети"),
    (r"oil|gas (drilling|equipment|exploration|refining|storage)|integrated oil", "Нефть и газ"),
    (r"paper|packaging|containers|forest products", "Упаковка и бумага"),
    (r"commercial printing|environmental & facilities|office services|diversified support|security & alarm|human resource|research & consulting|industrial support services|waste and disposal", "Бизнес-услуги"),
    (r"semiconductor", "Полупроводники"),
    (r"application software|systems software|it consulting|internet services|data processing|software", "Программы и облачные сервисы"),
    (r"technology hardware|communications equipment|electronic (components|equipment|manufacturing)|technology distributors|consumer electronics", "Электроника и компьютеры"),
    (r"interactive media", "Интернет-сервисы"),
    (r"interactive home entertainment", "Видеоигры"),
    (r"movies|entertainment|broadcasting|cable|publishing|advertising|^media$", "Медиа и стриминг"),
    (r"telecom|alternative carriers", "Телеком"),
    (r"internet & direct marketing|internet retail", "Электронная торговля"),
    (r"restaurant", "Рестораны"),
    (r"automobile|automotive|tires|motorcycle", "Автомобили и автодетали"),
    (r"hotels|cruise|casinos|leisure facilities", "Туризм и отели"),
    (r"apparel|footwear|textiles|personal goods", "Одежда и обувь"),
    (r"homebuilding|home construction|construction and materials", "Строительство и материалы"),
    (r"soft drinks|brewers|distillers|vintners|beverages", "Напитки"),
    (r"packaged foods|agricultural products|food distributors|food producers", "Продукты питания"),
    (r"tobacco", "Табак"),
    (r"household products|personal care|personal products", "Бытовая химия и косметика"),
    (r"trading companies", "Промышленное оборудование"),
    (r"health care distributors", "Медтехника и клиники"),
    (r"retail|department stores|specialty stores|^distributors$", "Розничные сети"),
    (r"coal|uranium", "Металлы и добыча"),
    (r"transaction & payment|payment", "Платежи и финтех"),
    (r"asset management|investment banking|exchanges|capital markets|multi-sector holdings|specialized finance|mortgage finance|finance and credit|closed end investments", "Инвестиции и биржи"),
    (r"banks|consumer finance|thrifts", "Банки"),
    (r"insurance|reinsurance", "Страхование"),
    (r"pharmaceutical", "Фармацевтика"),
    (r"biotechnology|life sciences", "Биотехнологии"),
    (r"health care|healthcare|managed health|medical", "Медтехника и клиники"),
    (r"aerospace|defense", "Авиация, космос и оборона"),
    (r"airlines|air freight|logistics|marine|railroads|trucking|ground transportation|airport|highways|industrial transportation", "Перевозки и логистика"),
    (r"building products|construction & engineering|construction materials", "Строительство и материалы"),
    (r"machinery|electrical components|electrical equipment|heavy electrical|heavy trucks|industrial conglomerates|industrial engineering|general industrials", "Промышленное оборудование"),
    (r"steel|aluminum|gold|silver|copper|metals|mining", "Металлы и добыча"),
    (r"chemicals|fertilizers|industrial gases", "Химия и удобрения"),
    (r"utilit|electricity|power producers", "Электроэнергетика"),
]
# Если подотрасли нет (только сектор GICS) — сопоставляем лишь однозначные сектора
KEEP_WIKIDATA_SECTOR = {"Электронная торговля", "Роскошь", "Видеоигры"}
INDEX_COUNTRY_RU = {"Q30": "США", "Q159": "Россия", "Q145": "Великобритания", "Q16": "Канада", "Q408": "Австралия", "Q232": "Казахстан"}
GICS_SECTOR = {"real estate": "Недвижимость", "utilities": "Электроэнергетика", "energy": "Нефть и газ"}


def gics_to_sector(text):
    t = (text or "").lower().strip()
    if not t:
        return None
    for rx, sec in GICS_SUB:
        if re.search(rx, t):
            return sec
    return GICS_SECTOR.get(t)


# --- Запасной разбор таблиц по готовой HTML-странице Википедии (если разметка не разобралась) ---
from html.parser import HTMLParser


class _TableHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack = [], []   # stack: [(rows, row, cell)]
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.stack.append({"rows": [], "row": None, "cell": None})
        elif not self.stack:
            return
        t = self.stack[-1]
        if tag in ("sup", "style", "script"):
            self.skip += 1
        elif tag == "tr":
            t["row"] = []
            t["rows"].append(t["row"])
        elif tag in ("td", "th") and t["row"] is not None:
            t["cell"] = {"th": tag == "th", "text": "", "title": None}
            t["row"].append(t["cell"])
        elif tag == "a" and t["cell"] is not None and t["cell"]["title"] is None:
            href = a.get("href") or ""
            if href.startswith("/wiki/") and ":" not in href[6:] and "redlink" not in (a.get("class") or ""):
                t["cell"]["title"] = urllib.parse.unquote(href[6:].split("#")[0]).replace("_", " ")

    def handle_endtag(self, tag):
        if tag in ("sup", "style", "script") and self.skip:
            self.skip -= 1
        elif tag == "table" and self.stack:
            self.tables.append(self.stack.pop()["rows"])
        elif tag in ("td", "th") and self.stack:
            self.stack[-1]["cell"] = None

    def handle_data(self, d):
        if self.stack and not self.skip and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"]["text"] += d


def rows_from_html(html, company_re, ticker_re, sector_re=None):
    p = _TableHTML(); p.feed(html)
    best = None
    for rows in p.tables:
        if len(rows) < 2:
            continue
        head = [re.sub(r"\s+", " ", c["text"]).strip().lower() for c in rows[0]]
        ci = next((k for k, h in enumerate(head) if re.search(company_re, h)), None)
        ti = next((k for k, h in enumerate(head) if re.search(ticker_re, h)), None)
        if ci is None:
            continue
        score = (ti is not None, len(rows))
        if best is None or score > best[0]:
            best = (score, rows, ci, ti, _sector_col(head, sector_re),
                    next((k for k, h in enumerate(head) if "founded" in h), None))
    if not best:
        return []
    _, rows, ci, ti, si, fi = best
    out = []
    for r in rows[1:]:
        if len(r) <= ci or all(c["th"] for c in r):
            continue
        txt = lambda k: re.sub(r"\s+", " ", r[k]["text"]).strip() if k is not None and len(r) > k else ""
        cik = re.search(r"\b(\d{10})\b", " ".join(c["text"] for c in r))
        tick = txt(ti)
        tick = re.split(r"[\s(]", tick)[0].upper() if tick else ""
        fy = re.search(r"\b(1[5-9]\d\d|20[0-2]\d)\b", txt(fi))
        out.append({"name": txt(ci), "title": r[ci]["title"], "ticker": tick or None,
                    "cik": cik.group(1) if cik else None, "sector": txt(si) or None,
                    "founded": int(fy.group(1)) if fy else None})
    return out


def _sector_col(head, sector_re=None):
    """Колонка с отраслью: подотрасль GICS важнее сектора."""
    for rx in ([sector_re] if sector_re else []) + [r"sub-?industry", r"industry|sector"]:
        k = next((k for k, h in enumerate(head) if re.search(rx, h)), None)
        if k is not None:
            return k
    return None


def wiki_html(host, page):
    d = http_json(f"https://{host}/w/api.php", {"action": "parse", "page": page, "prop": "text",
                                                 "format": "json", "formatversion": "2", "redirects": "1"})
    return d["parse"]["text"]


def rows_from_tables(tables, company_re, ticker_re):
    best = None
    for headers, rows in tables:
        hl = [h.lower() for h in headers]
        ci = next((k for k, h in enumerate(hl) if re.search(company_re, h)), None)
        ti = next((k for k, h in enumerate(hl) if re.search(ticker_re, h)), None)
        if ci is None:
            continue
        if best is None or (ti is not None, len(rows)) > (best[3] is not None, len(best[1])):
            best = (headers, rows, ci, ti)
    if not best:
        return []
    headers, rows, ci, ti = best
    si = _sector_col([h.lower() for h in headers])
    fi = next((k for k, h in enumerate(headers) if re.search(r"founded", h.lower())), None)
    out = []
    for cells in rows:
        cells = [c.lstrip("|").strip() for c in cells]
        if len(cells) <= ci:
            continue
        raw = cells[ci]
        m = LINK_RE.search(raw)
        cik = re.search(r"(?:CIK=|cik=|\b)(\d{10})\b", " ".join(cells))
        tick = _cell_text(cells[ti]) if ti is not None and len(cells) > ti else ""
        tick = re.split(r"[\s(]", tick.strip())[0].upper() if tick else ""
        sec = _cell_text(cells[si]) if si is not None and len(cells) > si else ""
        fy = re.search(r"\b(1[5-9]\d\d|20[0-2]\d)\b", _cell_text(cells[fi])) if fi is not None and len(cells) > fi else None
        out.append({"name": _cell_text(raw), "title": m.group(1).strip() if m else None,
                    "ticker": tick or None, "cik": cik.group(1) if cik else None, "sector": sec or None,
                    "founded": int(fy.group(1)) if fy else None})
    return out


def fetch_wiki_index(ix):
    """Строки индекса из таблицы Википедии: [{'name', 'title', 'ticker', 'cik'}]."""
    rows = rows_from_tables(parse_wiki_tables(wiki_wikitext(ix["host"], ix["page"])), ix["company"], ix["ticker"])
    if len(rows) < MIN_INDEX_SIZE.get(ix["code"], 1):
        # разметка не разобралась (шаблоны, нестандартная таблица) — читаем готовую страницу
        rows = rows_from_html(wiki_html(ix["host"], ix["page"]), ix["company"], ix["ticker"])
    return rows


def fetch_wikilinks_index(ix):
    wt = wiki_wikitext(ix["host"], ix["page"])
    body = re.split(r"<noinclude>", wt)[0]
    out = []
    for m in LINK_RE.finditer(body):
        t = m.group(1).strip()
        if ":" in t or t.lower().startswith(("kase", "kazakhstan stock")):
            continue
        out.append({"name": t, "title": t, "ticker": None, "cik": None, "sector": None})
    return out


def moex_json(path, params=None):
    try:
        return http_json("https://" + path, params)
    except Exception as e:
        # у сайта Мосбиржи российский сертификат, которому не доверяют серверы GitHub — те же открытые данные по http
        if "CERTIFICATE" not in str(e).upper() and "SSL" not in str(e).upper():
            raise
        return http_json("http://" + path, params)


def moex_security(secid):
    """Описание бумаги с сайта Мосбиржи: полное и английское название, ISIN, тип (обычная / привилегированная)."""
    d = moex_json(f"iss.moex.com/iss/securities/{secid}.json", {"iss.meta": "off", "iss.only": "description"})
    desc = d.get("description", {})
    cols = desc.get("columns", [])
    ni, vi = cols.index("name"), cols.index("value")
    return {r[ni]: r[vi] for r in desc.get("data", [])}


def _clean_ru_name(n):
    n = re.sub(r"\b(ПАО|ОАО|АО|МКПАО|ао|ап|ап\.|ао\.|-п|-ао)\b", " ", n or "")
    n = re.sub(r"[\"«»“”]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def wikidata_by_isin(isins):
    out = {}
    isins = sorted(set(x for x in isins if x))
    for i in range(0, len(isins), 150):
        q = ("SELECT ?item ?isin WHERE { VALUES ?isin { " + " ".join(json.dumps(x) for x in isins[i:i + 150]) +
             " } ?item wdt:P946 ?isin . }")
        for b in sparql(q):
            out.setdefault(val(b, "isin"), qid(val(b, "item")))
        time.sleep(1)
    return out


def wikidata_search_company(names):
    """Поиск в Wikidata по названию; берётся первый результат, который в Wikidata — организация/компания."""
    cands = []
    for n, lang in names:
        if not n:
            continue
        try:
            d = http_json("https://www.wikidata.org/w/api.php", {"action": "wbsearchentities", "search": n,
                          "language": lang, "uselang": lang, "type": "item", "limit": "5", "format": "json"})
        except Exception:
            continue
        cands += [x["id"] for x in d.get("search", []) if x["id"] not in cands]
        time.sleep(0.3)
    if not cands:
        return None
    q = ("SELECT DISTINCT ?item WHERE { VALUES ?item { " + " ".join("wd:" + c for c in cands) +
         " } ?item wdt:P31/wdt:P279* ?t . VALUES ?t { wd:Q4830453 wd:Q783794 wd:Q891723 } }")
    ok = {qid(val(b, "item")) for b in sparql(q)}
    return next((c for c in cands if c in ok), None)


def moex_resolve(rows, report_name=""):
    """Тикеры Мосбиржи, которых нет в Wikidata: ISIN → Wikidata, иначе поиск по названию (такие — на проверку).
    Возвращает {тикер: (Q-id, как найдено)}."""
    out = {}
    descs = {}
    for r in rows:
        try:
            descs[r["ticker"]] = moex_security(r["ticker"])
        except Exception as e:
            print(f"  ! Мосбиржа {r['ticker']}: {e}", file=sys.stderr)
        time.sleep(0.3)
    by_isin = wikidata_by_isin([d.get("ISIN") for d in descs.values()])
    for t, d in descs.items():
        q = by_isin.get(d.get("ISIN"))
        if q:
            out[t] = (q, "isin")
            continue
        q = wikidata_search_company([(_clean_ru_name(d.get("NAME") or d.get("SHORTNAME")), "ru"),
                                     (d.get("LATNAME"), "en")])
        if q:
            out[t] = (q, "name")
    return out


def fetch_en_titles(ids):
    """Q-id → название статьи английской Википедии."""
    out = {}
    for i in range(0, len(ids), BATCH):
        q = f"""SELECT ?item ?article WHERE {{ VALUES ?item {{ {batch_values(ids[i:i + BATCH])} }}
                ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> . }}"""
        for b in sparql(q):
            out[qid(val(b, "item"))] = urllib.parse.unquote(val(b, "article").rsplit("/wiki/", 1)[-1]).replace("_", " ")
        time.sleep(1)
    return out


INFOBOX_FOUNDED = re.compile(r"\n\s*\|\s*(?:founded|foundation|established|formation)[ \t]*=[ \t]*([^\n]*)", re.I)


INFOBOX_INDUSTRY = re.compile(r"\n\s*\|\s*industry[ \t]*=[ \t]*([^\n]*(?:\n(?!\s*\|)[^\n]*)*)", re.I)


def _industry_labels(raw):
    raw = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", raw, flags=re.S)
    raw = re.sub(r"\{\{\s*(?:ubl|unbulleted list|plainlist|flatlist|hlist|plain list)\s*\|", "", raw, flags=re.I)
    raw = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", raw)
    raw = re.sub(r"\{\{|\}\}|<br\s*/?>|\n\*|\*", "|", raw)
    return [x.strip(" ,;'") for x in re.split(r"[|,;]", raw) if x.strip(" ,;'") and len(x.strip()) > 2][:8]


INFOBOX_INDUSTRIES = {}   # название статьи → отрасли из карточки (заполняется infobox_years)


def infobox_years(titles):
    """Название статьи → год из поля «Founded» карточки (инфобокса) английской Википедии.
    По этому правилу автор сам выбирал годы (Adidas 1949, Coca-Cola 1892, Mercedes-Benz 1926)."""
    out = {}
    titles = sorted(set(titles))
    for i in range(0, len(titles), 50):
        try:
            d = http_json("https://en.wikipedia.org/w/api.php", {"action": "query", "prop": "revisions",
                          "rvprop": "content", "rvslots": "main", "titles": "|".join(titles[i:i + 50]),
                          "redirects": "1", "format": "json", "formatversion": "2"})
        except Exception as e:
            print(f"  ! Википедия, годы основания: {e}", file=sys.stderr)
            continue
        q = d.get("query", {})
        back = {r["to"]: r["from"] for r in q.get("redirects", [])}
        back.update({n["to"]: n["from"] for n in q.get("normalized", [])})
        for pg in q.get("pages", []):
            revs = pg.get("revisions") or []
            if not revs:
                continue
            text = revs[0].get("slots", {}).get("main", {}).get("content", "")
            ind = INFOBOX_INDUSTRY.search(text[:20000])
            if ind:
                labs = _industry_labels(ind.group(1))
                if labs:
                    t = pg["title"]
                    INFOBOX_INDUSTRIES[t] = labs
                    while t in back:
                        t = back[t]; INFOBOX_INDUSTRIES[t] = labs
            m = INFOBOX_FOUNDED.search(text[:20000])
            if not m:
                continue
            raw = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", m.group(1))
            y = re.search(r"\b(1[0-9]\d\d|20[0-2]\d)\b", raw)
            if y:
                t = pg["title"]
                out[t] = int(y.group(1))
                while t in back:
                    t = back[t]; out[t] = int(y.group(1))
        time.sleep(1)
    return out


def fetch_moex_index(ix):
    """Состав индекса Мосбиржи с официального API (ISS): тикеры."""
    out, start = [], 0
    while True:
        d = moex_json(f"iss.moex.com/iss/statistics/engines/stock/markets/index/analytics/{ix['index']}.json",
                      {"iss.meta": "off", "limit": "100", "start": str(start)})
        a = d.get("analytics", {})
        cols, rows = a.get("columns", []), a.get("data", [])
        if not rows:
            break
        ci = cols.index("secids") if "secids" in cols else cols.index("ticker")
        ni = cols.index("shortnames") if "shortnames" in cols else None
        for r in rows:
            out.append({"name": r[ni] if ni is not None else r[ci], "title": None,
                        "ticker": str(r[ci]).upper(), "cik": None, "sector": None})
        if len(rows) < 100:
            break
        start += 100
        time.sleep(0.5)
    return out


def fetch_ciks(ids):
    """Q-id → CIK (номер компании в SEC), из Wikidata P5531."""
    out = {}
    for k, v in fetch_prop(ids, "P5531", literal=True).items():
        for c in v:
            out.setdefault(k, c.zfill(10))
    return out


def wikidata_by_cik(ciks):
    out = {}
    vals = sorted({c for x in ciks for c in (x, x.lstrip("0"))})
    for i in range(0, len(vals), 200):
        q = ("SELECT ?item ?cik WHERE { VALUES ?cik { " + " ".join(f'"{c}"' for c in vals[i:i + 200]) +
             " } ?item wdt:P5531 ?cik . }")
        for b in sparql(q):
            out[val(b, "cik").zfill(10)] = qid(val(b, "item"))
        time.sleep(1)
    return out


def wikidata_by_ticker(tickers, country):
    """Тикер → Q-id по листингам Wikidata (P414 с квалификатором P249) на биржах нужной страны."""
    out = {}
    tickers = sorted(set(t for t in tickers if t))
    for i in range(0, len(tickers), 150):
        q = ("SELECT ?item ?t ?exLabel WHERE { VALUES ?t { " + " ".join(json.dumps(t) for t in tickers[i:i + 150]) +
             ' } ?item p:P414 ?st . ?st pq:P249 ?t ; ps:P414 ?ex . '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
        for b in sparql(q):
            short = EXCHANGES.get((val(b, "exLabel") or "").lower())
            if short and EXCHANGE_COUNTRY.get(short) == country:
                out.setdefault(val(b, "t").upper(), qid(val(b, "item")))
        time.sleep(1)
    return out


def names_agree(row_name, nm):
    """Первое значимое слово названия из таблицы индекса встречается в названиях компании из Wikidata."""
    if not nm:
        return True
    words = [w for w in re.findall(r"[a-z0-9]+", (row_name or "").lower()) if w not in ("the", "inc", "corp", "co", "plc")]
    if not words:
        return True
    names = " ".join(re.findall(r"[a-z0-9]+", " ".join(x for x in (nm.get("en"), nm.get("mul"), nm.get("ru")) if x).lower()))
    return words[0] in names.split() or words[0][:5] in names


def norm_ticker(t):
    return re.sub(r"(\.L|\.TO|\.AX|\.ME|:[A-Z]+)$", "", (t or "").upper().strip()).replace(" ", "")


INDEX_FETCHERS = {"wiki": "fetch_wiki_index", "wikilinks": "fetch_wikilinks_index", "moex": "fetch_moex_index"}


def _key(n):
    return re.sub(r"[^a-zа-я0-9]", "", short_name(n or "").lower())


def fetch_indexes(listed, names_hint=None):
    """Возвращает: {Q-id: [коды индексов]}, список новых Q-id, отчёт, {Q-id: (наш сектор, отрасль из таблицы)}."""
    report = []
    idx_sector = {}
    by_name = set()   # найдены по названию — на проверку
    ids = sorted(listed)
    ciks = fetch_ciks(ids)
    cik_to_id = {c: i for i, c in ciks.items()}
    tick = defaultdict(set)   # (страна, тикер) → Q-id из листингов выборки
    for i, it in listed.items():
        for l in it["listings"]:
            short = EXCHANGES.get(l["exchange_en"].lower())
            if short and l["ticker"]:
                tick[(EXCHANGE_COUNTRY.get(short), norm_ticker(l["ticker"]))].add(i)
    members = defaultdict(set)
    new_ids = set()
    name_index = defaultdict(list)
    for i, nm in (names_hint or {}).items():
        for n in {nm.get("en"), nm.get("mul"), nm.get("ru")}:
            if n:
                name_index[_key(n)].append(i)
    for ix in INDEXES:
        try:
            rows = globals()[INDEX_FETCHERS[ix["kind"]]](ix)
        except Exception as e:
            report.append(f"- {ix['name']}: не загрузился ({e}) — пропущен")
            continue
        if len(rows) < MIN_INDEX_SIZE.get(ix["code"], 1):
            report.append(f"- {ix['name']}: найдено только {len(rows)} строк — похоже, страница изменилась; индекс пропущен")
            continue
        title_q = {}
        if any(r["title"] for r in rows):
            try:
                title_q = wiki_titles_to_qids(ix.get("host", "en.wikipedia.org"), [r["title"] for r in rows if r["title"]])
            except Exception as e:
                report.append(f"- {ix['name']}: ссылки на статьи не разобрались ({e})")
        need_cik = [r["cik"] for r in rows if r["cik"] and r["cik"] not in cik_to_id]
        cik_q = wikidata_by_cik(need_cik) if need_cik else {}
        found, unmatched = {}, []
        for r in rows:
            q = None
            if r["cik"]:
                q = cik_to_id.get(r["cik"]) or cik_q.get(r["cik"])
            if not q and r["ticker"]:
                hit = tick.get((ix["country"], norm_ticker(r["ticker"])))
                if hit and len(hit) == 1:
                    q = next(iter(hit))
                    # тикер мог перейти к другой компании (Actavis → Rithm): для таблиц Википедии сверяем название
                    if ix["kind"] == "wiki" and not names_agree(r["name"], (names_hint or {}).get(q)):
                        q = None
            if not q and r["title"]:
                q = title_q.get(r["title"])
                # ссылка ведёт на объект вне базы, а по названию в базе есть ровно одна компания — берём её (бренд ≠ компания)
                if q and q not in listed:
                    same = [i for i in name_index.get(_key(r["name"]), [])]
                    if len(same) == 1: q = same[0]
            if q:
                found[q] = r
            else:
                unmatched.append(r)
        if unmatched:
            tq = wikidata_by_ticker([norm_ticker(r["ticker"]) for r in unmatched if r["ticker"]], ix["country"])
            still = []
            for r in unmatched:
                q = tq.get(norm_ticker(r["ticker"])) if r["ticker"] else None
                if q:
                    found[q] = r
                else:
                    still.append(r)
            unmatched = still
        if unmatched and ix["kind"] == "moex":
            # привилегированные акции (SBERP, SNGSP…) — та же компания, что и обычные
            all_t = {norm_ticker(r["ticker"]) for r in rows if r.get("ticker")}
            prefs = [r for r in unmatched if norm_ticker(r["ticker"]).endswith("P") and norm_ticker(r["ticker"])[:-1] in all_t]
            unmatched = [r for r in unmatched if r not in prefs]
            # решение автора 01.12: недостающие российские компании добавляем — по ISIN или по названию
            try:
                res = moex_resolve(unmatched)
            except Exception as e:
                res = {}
                report.append(f"- {ix['name']}: поиск недостающих компаний не удался ({e})")
            still = []
            for r in unmatched:
                hit = res.get(r["ticker"])
                if hit:
                    found[hit[0]] = r
                    if hit[1] == "name":
                        by_name.add(hit[0])
                else:
                    still.append(r)
            t2q = {norm_ticker(r["ticker"]) for r in found.values() if r.get("ticker")}
            unmatched = still + [r for r in prefs if norm_ticker(r["ticker"])[:-1] not in t2q]
        added = [q for q in found if q not in listed]
        for q, r in found.items():
            members[q].add(ix["code"])
            info = idx_sector.setdefault(q, {"sector": None, "founded": None, "ticker": None, "country": ix["country"]})
            if q in by_name:
                info["check"] = True
            sec = gics_to_sector(r.get("sector"))
            if sec and not info["sector"]:
                info["sector"] = (sec, r.get("sector"))
            if r.get("founded") and not info["founded"]:
                info["founded"] = r["founded"]
            if r.get("ticker") and not info["ticker"]:
                info["ticker"] = norm_ticker(r["ticker"])
        new_ids.update(added)
        miss = ", ".join((r["name"] or r["ticker"] or "?") + (f" ({r['ticker']})" if r["ticker"] else "")
                         for r in unmatched[:40]) + (" …" if len(unmatched) > 40 else "")
        report.append(f"- **{ix['name']}**: в составе {len(rows)}, сопоставлено {len(found)}, "
                      f"из них новых для базы — {len(added)}; не найдено в Wikidata — {len(unmatched)}"
                      + (": " + miss if unmatched else ""))
    return {q: sorted(v) for q, v in members.items()}, sorted(new_ids), report, idx_sector


def fetch_listings(ids):
    """Листинги (биржа, тикер) и число статей для конкретных Q-id — для членов индексов вне основной выборки."""
    out = {}
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        q = f"""SELECT ?item ?exchangeLabel ?ticker ?links WHERE {{ VALUES ?item {{ {batch_values(chunk)} }}
                ?item wikibase:sitelinks ?links .
                OPTIONAL {{ ?item p:P414 ?st . ?st ps:P414 ?exchange . FILTER NOT EXISTS {{ ?st pq:P582 ?e . }}
                           OPTIONAL {{ ?st pq:P249 ?ticker . }} }}
                SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}"""
        for b in sparql(q):
            it = out.setdefault(qid(val(b, "item")), {"listings": [], "links": int(val(b, "links"))})
            if val(b, "exchangeLabel"):
                it["listings"].append({"exchange_en": val(b, "exchangeLabel").strip(), "ticker": val(b, "ticker")})
        time.sleep(1)
    return out


# ---------------- Карточка компании: город штаб-квартиры и действующий CEO на двух языках ----------------
def fetch_current_ceo(ids, lang):
    out = {}
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        q = f"""SELECT ?item ?ceoLabel ?start WHERE {{ VALUES ?item {{ {batch_values(chunk)} }}
                ?item p:P169 ?st . ?st ps:P169 ?ceo .
                FILTER NOT EXISTS {{ ?st pq:P582 ?e . }}
                FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank . }}
                OPTIONAL {{ ?st pq:P580 ?start . }}
                SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{lang}". }} }}"""
        best = {}
        for b in sparql(q):
            k, st = qid(val(b, "item")), val(b, "start") or ""
            if k not in best or st > best[k][1]:
                best[k] = (val(b, "ceoLabel"), st)
        for k, v in best.items():
            if v[0] and not re.fullmatch(r"Q\d+", v[0]):
                out[k] = v[0]
        time.sleep(1)
    return out


def fetch_hq(ids, lang):
    out = {}
    for k, v in fetch_prop(ids, "P159", lang=lang).items():
        lab = next((x[1] for x in v if x[1] and not re.fullmatch(r"Q\d+", x[1])), None)
        if lab:
            out[k] = lab
    return out


# ---------------- Курсы ЦБ РФ — для валют, которых нет у ЕЦБ (рубль, тенге, дирхам и др.) ----------------
CBR_URLS = ["https://www.cbr.ru/scripts/XML_daily.asp", "https://www.cbr-xml-daily.ru/daily_utf8.xml"]


def parse_cbr_xml(xml):
    out = {"RUB": 1.0}
    for v in re.findall(r"<Valute.*?</Valute>", xml, re.S):
        code = re.search(r"<CharCode>(\w+)</CharCode>", v).group(1)
        nominal = float(re.search(r"<Nominal>([\d,.]+)</Nominal>", v).group(1).replace(",", "."))
        value = float(re.search(r"<Value>([\d,.]+)</Value>", v).group(1).replace(",", "."))
        out[code] = value / nominal
    return out


def fetch_cbr_rub():
    """Код валюты → рублей за 1 единицу. Официальные курсы ЦБ РФ; запасной адрес — зеркало тех же данных."""
    for url in CBR_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            m = re.search(rb'encoding="([^"]+)"', raw[:200])
            out = parse_cbr_xml(raw.decode(m.group(1).decode() if m else "utf-8", errors="replace"))
            if len(out) > 10:
                return out
        except Exception as e:
            print(f"  ! курсы ЦБ РФ не загрузились с {url} ({e})", file=sys.stderr)
    return {}


def merge_rates(ecb, cbr):
    """Дополняет курсы ЕЦБ (единиц за 1 евро) курсами ЦБ РФ для валют, которых у ЕЦБ нет."""
    rates = dict(ecb)
    if cbr.get("EUR"):
        for code, rub in cbr.items():
            if code not in rates and rub:
                rates[code] = cbr["EUR"] / rub
    return rates


def build():
    print(f"Wikidata: ищу компании с листингом и ≥{MIN_SITELINKS} статьями в Википедиях…")
    listed = fetch_listed()
    overrides = load_overrides()
    # Компании, которых нет в выборке (в Wikidata у них не указана биржа), но автор просит добавить: include: true
    extra = [k for k, v in overrides.items() if v.get("include") and k not in listed]
    if extra:
        for k, n in fetch_sitelinks(extra).items():
            listed[k] = {"listings": [], "links": n}
        print(f"  добавлено по списку автора: {len(extra)}")
    # Индексы: члены индексов, которых нет в выборке, добавляются и идут на проверку
    try:
        idx_of, idx_new, idx_report, idx_sector = fetch_indexes(listed, fetch_names(sorted(listed)))
    except Exception as e:
        print(f"  ! индексы не собраны ({e})", file=sys.stderr)
        idx_of, idx_new, idx_report, idx_sector = {}, [], [f"- индексы не собраны: {e}"], {}
    if idx_new:
        for k, v in fetch_listings(idx_new).items():
            if k not in listed:
                listed[k] = v
        print(f"  добавлено из индексов: {len(idx_new)}")
    ids = sorted(listed)
    print(f"  найдено {len(ids)}")
    names = fetch_names(ids)
    overrides, name_ov_bad = resolve_name_overrides(overrides, ids, names)
    kind = fetch_prop(ids, "P31", lang="en,mul")
    country = fetch_prop(ids, "P17")
    inception = fetch_prop(ids, "P571", literal=True)
    # Год из карточки английской Википедии — для тех, у кого в Wikidata года нет или их несколько
    need_year = [i for i in ids if len({y for y in (year_of(s) for s in inception.get(i, [])) if y}) != 1]
    wiki_year, wiki_industry = {}, {}
    industry = fetch_prop(ids, "P452", lang="en,mul")
    try:
        # и год, и отрасль из карточки: для тех, у кого в Wikidata нет года (или их несколько) или нет отрасли
        need = sorted(set(need_year) | {i for i in ids if not industry.get(i)})
        en_titles = fetch_en_titles(need)
        by_title = infobox_years(list(en_titles.values()))
        wiki_year = {i: by_title[t] for i, t in en_titles.items() if t in by_title and i in need_year}
        wiki_industry = {i: INFOBOX_INDUSTRIES[t] for i, t in en_titles.items() if t in INFOBOX_INDUSTRIES}
    except Exception as e:
        print(f"  ! годы из Википедии не собраны ({e})", file=sys.stderr)
    print(f"  год из карточки Википедии найден у {len(wiki_year)} из {len(need_year)}")
    founders = fetch_prop(ids, "P112")
    ceo = fetch_prop(ids, "P169")
    hq = fetch_prop(ids, "P159")
    hq_ids = sorted({h[0] for v in hq.values() for h in v})
    hq_country = fetch_prop(hq_ids, "P17")
    country_ids = sorted({c[0] for v in list(country.values()) + list(hq_country.values()) for c in v} | set(INDEX_COUNTRY_RU))
    sec_exch = fetch_sec_exchanges() if any(v["country"] == "Q30" for v in idx_sector.values()) else {}
    continent = fetch_prop(country_ids, "P30")
    # Капитализация и сотрудники (с датами)
    caps = fetch_quantity(ids, "P2226", with_unit=True)
    emps = fetch_quantity(ids, "P1128")
    revs = fetch_quantity(ids, "P2139", with_unit=True)
    cur_ids = sorted({v[2] for vs in list(caps.values()) + list(revs.values()) for v in vs if v[2]})
    cur_code = {k: v[0] for k, v in fetch_prop(cur_ids, "P498", literal=True).items() if v} if cur_ids else {}
    rates = merge_rates(fetch_ecb_rates(), fetch_cbr_rub())
    # Карточка компании
    hq_en, hq_ru = fetch_hq(ids, "en,mul"), fetch_hq(ids, "ru,mul,en")
    ceo_en, ceo_ru = fetch_current_ceo(ids, "en,mul"), fetch_current_ceo(ids, "ru,mul,en")
    # страна (подпись) → регион, чтобы правильно ставить регион при ручной правке страны
    region_of = {}
    for v in list(country.values()) + list(hq_country.values()):
        for cq, cl in v:
            if cl and continent.get(cq): region_of.setdefault(cl, continent[cq][0][1])

    report = {"not_company": [], "removed_by_author": [], "ov_applied": 0, "ov_mismatch": [], "ov_missing": [],
              "second_sector_candidates": [], "year_check": [],
              "cap": {"fresh": 0, "stale": 0, "no_rate": 0, "none": 0}, "emp": {"fresh": 0, "old": 0, "nodate": 0, "none": 0},
              "rev": {"fresh": 0, "old": 0, "no_rate": 0, "none": 0, "sec": 0},
              "idx": idx_report, "card": {"hq": 0, "ceo": 0}}
    seen_ov = set()
    companies, review = [], []
    # Занятые названия: короткое имя не должно совпасть с другой компанией
    taken = defaultdict(set)
    for k in ids:
        for n in (names[k]["en"], names[k].get("mul"), names[k]["ru"]):
            if n:
                taken[short_name(n).lower()].add(k)
    for i in ids:
        nm = names[i]
        full = nm["en"] or nm.get("mul") or nm["ru"]
        name = short_name(full) if full else None
        if name and listed[i]["links"] >= KNOWN_LINKS:
            sn = known_short(name)
            if sn != name and not (taken.get(sn.lower(), set()) - {i}):
                report.setdefault("short_names", []).append((listed[i]["links"], f"{name} → {sn}"))
                nm.setdefault("alt", set()).add(name)
                name = sn

        # Фильтр «не компания»
        kinds = [k[1] for k in kind.get(i, []) if k[1]]
        bad = [k for k in kinds if NOT_COMPANY.search(k.lower()) or k.lower() in NOT_COMPANY_EXACT]
        bad += [x[1] for x in industry.get(i, []) if x[1] and m_index(x[1])]
        if only_crypto(listed[i]["listings"]): bad.append("торгуется только на криптобиржах")
        problems, notes = [], []   # problems: (поле, текст)
        if bad:
            # Не убираем, а отправляем на проверку: автор сам решит (статус ok — в игру, no — убрать)
            bad = list(dict.fromkeys(bad))
            report["not_company"].append(f"{name or i} ({i}) — {', '.join(bad)}")
            problems.append(("kind", "возможно, не компания: " + ", ".join(bad)))
            if i in idx_of:   # входит в биржевой индекс — значит, всё-таки компания
                problems.pop()
                report["not_company"].pop()
                notes.append("тип объекта в Wikidata странный (" + ", ".join(bad) + "), но компания входит в индекс")
        # Страна: по штаб-квартире (надёжнее), если её нет — по свойству «страна» компании
        hq_c = list(dict.fromkeys(c for h in hq.get(i, []) for c in hq_country.get(h[0], [])))
        own_c = list(dict.fromkeys(country.get(i, [])))
        pool = hq_c if len(hq_c) == 1 else own_c
        if len(pool) > 1 and hq_c:
            common = [c for c in own_c if c in hq_c]
            if len(common) == 1: pool = common
        if len(pool) > 1:
            onshore = [c for c in pool if c[0] not in OFFSHORE]
            if onshore and len(onshore) < len(pool):
                notes.append("офшорная страна регистрации не учитывается: " + ", ".join(c[1] for c in pool if c[0] in OFFSHORE))
                pool = onshore
        countries = list(dict.fromkeys(c[1] for c in pool))
        ii = idx_sector.get(i) or {}
        if not countries and ii.get("country") in INDEX_COUNTRY_RU:
            pool = [(ii["country"], INDEX_COUNTRY_RU[ii["country"]])]
            countries = [pool[0][1]]
            notes.append("страны в Wikidata нет — взята страна индекса")
        if not countries: problems.append(("country", "нет страны"))
        elif len(countries) > 1: problems.append(("country", "несколько стран: " + ", ".join(countries)))
        elif hq_c and own_c and hq_c[0][0] not in [c[0] for c in own_c]:
            notes.append("страна компании (" + ", ".join(c[1] for c in own_c) + ") не совпадает со страной штаб-квартиры (" + hq_c[0][1] + ") — взята страна штаб-квартиры")
        cid = countries[0] if countries else None
        c_qid = next((c[0] for c in pool if c[1] == cid), None)
        region = (continent.get(c_qid) or [(None, None)])[0][1] if c_qid else None

        # Сектор
        ind_labels = [x[1] for x in industry.get(i, [])]
        votes = sector_votes(ind_labels)
        if not votes and wiki_industry.get(i):
            votes = sector_votes(wiki_industry[i])
            if votes:
                notes.append("сектор по отрасли из карточки Википедии: " + ", ".join(wiki_industry[i]))
                report["infobox_sector"] = report.get("infobox_sector", 0) + 1
        if not votes and kinds:
            votes = sector_votes(kinds)
            if votes: notes.append("сектор определён по типу объекта в Wikidata: " + ", ".join(kinds))
        sectors = [votes[0][0]] if votes else []
        gs = ii.get("sector")
        if gs and not sectors:
            sectors = [gs[0]]
            notes.append("сектор взят из таблицы индекса: " + gs[1])
            report["idx_sector"] = report.get("idx_sector", 0) + 1
        elif gs and sectors[0] != gs[0] and sectors[0] not in KEEP_WIKIDATA_SECTOR:
            # классификация индекса (GICS / ICB) надёжнее отраслей Wikidata
            notes.append(f"сектор по таблице индекса ({gs[1]}) вместо Wikidata ({sectors[0]})")
            report.setdefault("idx_sector_changed", []).append((listed[i]["links"], f"{nm.get('en') or i} — {sectors[0]} → {gs[0]} ({gs[1]})"))
            sectors = [gs[0]]
            votes = [(gs[0], 99)]
        if not sectors: problems.append(("sector", "сектор не определён: " + (", ".join(ind_labels) or "отрасль не указана")))
        tie = (len(votes) > 1 and votes[1][1] == votes[0][1] and votes[0][1] >= 2
               and SECTOR_INFO[votes[1][0]]["group"] != SECTOR_INFO[votes[0][0]]["group"])

        # Год основания
        years = sorted({y for y in (year_of(s) for s in inception.get(i, [])) if y})
        wy = wiki_year.get(i)
        if wy and len(years) != 1:
            if years:
                notes.append("в Wikidata несколько годов (" + ", ".join(map(str, years)) + ") — взят год из карточки Википедии: " + str(wy))
                report.setdefault("year_wiki", []).append((listed[i]["links"], f"{name} ({i}) — {wy}; в Wikidata: " + ", ".join(map(str, years))))
            else:
                notes.append("год основания взят из карточки Википедии")
                report["year_wiki_filled"] = report.get("year_wiki_filled", 0) + 1
            years = [wy]
        if not years and ii.get("founded"):
            years = [ii["founded"]]
            notes.append("год основания взят из таблицы индекса")
        if not years: problems.append(("founded", "нет года основания"))
        elif len(years) > 1:
            notes.append("в Wikidata несколько годов основания (" + ", ".join(map(str, years)) + ") — взят ранний")
            if years[-1] - years[0] > YEAR_SPREAD_OK:
                report["year_check"].append((listed[i]["links"], f"{name} ({i}) — взят {years[0]}, в Wikidata: " + ", ".join(map(str, years))))

        # Биржа: сначала биржа родной страны
        exch, ticker, known, ex_note = map_exchange(listed[i]["listings"], c_qid)
        if ex_note: notes.append(ex_note)
        if not exch and ii.get("ticker"):
            if ii["country"] == "Q30" and sec_exch.get(ii["ticker"]):
                exch, ticker, known = sec_exch[ii["ticker"]], ii["ticker"], True
                notes.append("биржа взята из SEC по тикеру индекса")
            elif ii["country"] in COUNTRY_HOME_EXCHANGE:
                exch, ticker, known = COUNTRY_HOME_EXCHANGE[ii["country"]], ii["ticker"], True
                notes.append("биржа — основная биржа страны индекса")
        if not exch: problems.append(("exchange", "нет биржи"))
        elif not known: problems.append(("exchange", "незнакомая биржа: " + exch))
        if not name: problems.append(("name", "нет названия"))
        elif len(name) < 2 or not any(ch.isalnum() for ch in name) or (name.islower() and len(name) < 6):
            problems.append(("name", "странное название: " + name))

        aliases = sorted({a for a in ([nm["ru"], full] + list(nm["alt"]) + [l["ticker"] for l in listed[i]["listings"]]) if a and a != name})
        rec = {
            "id": i, "name": name, "name_ru": nm["ru"], "aliases": aliases,
            "country": cid, "region": region, "sector": sectors[0] if sectors else None, "sectors": sectors,
            "industries": ind_labels, "founded": years[0] if years else None, "exchange": exch, "ticker": ticker,
            "founders": [x[1] for x in founders.get(i, [])], "ceo": [x[1] for x in ceo.get(i, [])],
            "hq": [x[1] for x in hq.get(i, [])],
            "popularity": listed[i]["links"], "level": level_of(listed[i]["links"]),
            "idx": idx_of.get(i, []),
            "card": {k: v for k, v in {"hq_ru": hq_ru.get(i), "hq_en": hq_en.get(i),
                                       "ceo_ru": ceo_ru.get(i), "ceo_en": ceo_en.get(i)}.items() if v},
            "source": f"https://www.wikidata.org/wiki/{i}",
        }

        # Капитализация: самое свежее значение, в долларах по курсу ЕЦБ; в игре — только не старше года
        c_best = latest(caps.get(i, []))
        if c_best:
            amount, d, unit = c_best
            code = cur_code.get(unit) if unit else None
            usd = None
            if code and code in rates and "USD" in rates:
                usd = amount / rates[code] * rates["USD"]
            if usd is None:
                report["cap"]["no_rate"] += 1
            else:
                age = days_since(d) if d else None
                rec["market_cap_usd"] = round(usd); rec["market_cap_date"] = d
                rec["market_cap_currency"] = code
                if age is not None and age <= CAP_FRESH_DAYS: report["cap"]["fresh"] += 1
                else: report["cap"]["stale"] += 1; rec["market_cap_stale"] = True
        else:
            report["cap"]["none"] += 1
        # Выручка за год: самое свежее значение, в долларах; старше двух лет — пометка
        r_best = latest([v for v in revs.get(i, []) if v[1]])
        if r_best:
            code = cur_code.get(r_best[2]) if r_best[2] else None
            if code and code in rates and "USD" in rates:
                rec["revenue_usd"] = round(r_best[0] / rates[code] * rates["USD"]); rec["revenue_date"] = r_best[1]
                age = days_since(r_best[1])
                if age is not None and age > EMP_OLD_DAYS: rec["revenue_old"] = True; report["rev"]["old"] += 1
                else: report["rev"]["fresh"] += 1
            else:
                report["rev"]["no_rate"] += 1
        else:
            report["rev"]["none"] += 1
        # Сотрудники: самое свежее значение; старше двух лет — пометка
        e_best = latest(emps.get(i, []))
        if e_best:
            rec["employees"] = int(e_best[0]); rec["employees_date"] = e_best[1]
            age = days_since(e_best[1]) if e_best[1] else None
            if age is None: report["emp"]["nodate"] += 1; rec["employees_old"] = True
            elif age > EMP_OLD_DAYS: report["emp"]["old"] += 1; rec["employees_old"] = True
            else: report["emp"]["fresh"] += 1
        else:
            report["emp"]["none"] += 1

        if i in idx_new:
            # решение автора 01.12: член индекса со всеми полями идёт в игру сразу; на проверку — только если чего-то не хватает
            notes.append("добавлена из индекса (" + ", ".join(idx_of.get(i, [])) + ")")
        if (idx_sector.get(i) or {}).get("check"):
            problems.append(("index", "найдена по названию с сайта Мосбиржи (в Wikidata нет тикера) — проверить, та ли компания"))
        if rec["card"].get("hq_ru") or rec["card"].get("hq_en"):
            report["card"]["hq"] += 1
        if rec["card"].get("ceo_ru") or rec["card"].get("ceo_en"):
            report["card"]["ceo"] += 1

        # Ручные правки автора
        ov = overrides.get(i)
        if ov:
            seen_ov.add(i)
            if ov.get("check") and not check_matches(ov["check"], rec, nm):
                report["ov_mismatch"].append(f"{i}: в правке «{ov['check']}», в Wikidata «{name}» — правка не применена")
                ov = None
        if ov:
            report["ov_applied"] += 1
            if str(ov.get("status", "")).strip().lower() == "no":
                report["removed_by_author"].append(f"{name} ({i})")
                continue
            if ov.get("name"):
                if rec["name"] and rec["name"] != ov["name"]: rec["aliases"] = sorted(set(rec["aliases"]) | {rec["name"]})
                rec["name"] = ov["name"]
            if ov.get("country"):
                rec["country"] = ov["country"]
                rec["region"] = region_of.get(ov["country"], rec["region"])
            if ov.get("sector"):
                ss = split_sectors(ov["sector"])
                unknown = [s for s in ss if s not in SECTOR_INFO]
                if unknown: problems.append(("sector", "в правке незнакомый сектор: " + ", ".join(unknown)))
                rec["sectors"] = ss; rec["sector"] = ss[0] if ss else None
            if ov.get("founded"):
                try: rec["founded"] = int(ov["founded"])
                except Exception: problems.append(("founded", "в правке неверный год: " + str(ov["founded"])))
            if ov.get("exchange"): rec["exchange"] = ov["exchange"]
            if ov.get("market_cap_usd"):
                rec["market_cap_usd"] = int(float(ov["market_cap_usd"])); rec["market_cap_date"] = ov.get("market_cap_date") or datetime.date.today().isoformat()
                rec.pop("market_cap_stale", None)
            if ov.get("employees"):
                rec["employees"] = int(float(ov["employees"])); rec["employees_date"] = ov.get("employees_date"); rec.pop("employees_old", None)
            fixed = {f for f in ("name", "country", "sector", "founded", "exchange") if ov.get(f)}
            problems = [p for p in problems if p[0] not in fixed or p[1].startswith("в правке")]
            if str(ov.get("status", "")).strip().lower() == "ok":
                problems = [p for p in problems if p[1].startswith("в правке")]
            if ov.get("comment"): notes.append("комментарий автора: " + str(ov["comment"]))
            rec["edited"] = True

        if tie and not (ov and ov.get("sector")):
            notes.append("возможен второй сектор: " + votes[1][0])
            report["second_sector_candidates"].append(f"{rec['name']} ({i}) — {votes[0][0]} или {votes[1][0]}")
        rec["sector_group"] = SECTOR_INFO.get(rec["sector"], {}).get("group") if rec["sector"] else None
        if notes: rec["notes"] = notes
        if problems:
            review.append(dict(rec, problems=[p[1] for p in problems]))
        else:
            companies.append(rec)

    report["ov_missing"] = [f"{k} ({v.get('check', '')})" for k, v in overrides.items() if k not in seen_ov] + name_ov_bad
    companies.sort(key=lambda c: -c["popularity"])
    review.sort(key=lambda c: -c["popularity"])
    enrich_sec(companies)
    report["rev"]["sec"] = sum(1 for c in companies if c.get("revenue_source") == "SEC")
    return companies, review, report

# ---------------- Изменения ----------------
WATCH = ["name", "country", "sector", "sectors", "founded", "exchange", "ticker", "ceo"]

def diff(old, new):
    o = {c["id"]: c for c in old}; n = {c["id"]: c for c in new}
    added = [n[k] for k in n if k not in o]
    removed = [o[k] for k in o if k not in n]
    changed = []
    for k in n:
        if k in o:
            d = [(f, o[k].get(f), n[k].get(f)) for f in WATCH if o[k].get(f) != n[k].get(f) and not (f == "sectors" and o[k].get(f) is None)]
            if d: changed.append((n[k], d))
    return added, removed, changed

def write_changes(path, added, removed, changed, total, review_count, report):
    today = datetime.date.today().isoformat()
    lines = [f"# Изменения базы компаний — {today}", "",
             f"В игре: **{total}** компаний. На ручной проверке: **{review_count}** (data/review.json).", ""]
    def block(title, rows):
        lines.append(f"## {title} ({len(rows)})"); lines.extend(rows[:200] or ["—"])
        if len(rows) > 200: lines.append(f"- … и ещё {len(rows) - 200}")
        lines.append("")
    sec = lambda c: " · ".join(c.get("sectors") or [c.get("sector") or "—"])
    block("Добавлены", [f"- {c['name']} — {c['country']}, {sec(c)}, {c['exchange']}" for c in added])
    block("Убраны", [f"- {c['name']}" for c in removed])
    block("Изменились", [f"- {c['name']}: " + "; ".join(f"{f}: {a} → {b}" for f, a, b in d) for c, d in changed])
    lines.append(f"## Ручные правки (overrides.json): применено {report['ov_applied']}"); lines.append("")
    block("Правки не применены: ID и название не совпали", ["- " + x for x in report["ov_mismatch"]])
    block("Правки для компаний, которых нет в Wikidata-выборке", ["- " + x for x in report["ov_missing"]])
    block("Убраны автором (статус no)", ["- " + x for x in report["removed_by_author"]])
    block("Возможно, не компании — отправлены на проверку", ["- " + x for x in report["not_company"]])
    block("Кандидаты на второй сектор (решить в таблице)", ["- " + x for x in report["second_sector_candidates"]])
    cp, em = report["cap"], report["emp"]
    lines.extend([f"## Капитализация и сотрудники", "",
        f"- Капитализация (Wikidata, в долларах по курсу ЕЦБ): свежая, не старше года — **{cp['fresh']}**; "
        f"старше года (в игре не показывается) — {cp['stale']}; валюта без курса ЕЦБ — {cp['no_rate']}; нет данных — {cp['none']}.",
        f"- Сотрудники (Wikidata): не старше двух лет — **{em['fresh']}**; старше двух лет (с пометкой) — {em['old']}; "
        f"без даты (с пометкой) — {em['nodate']}; нет данных — {em['none']}.",
        f"- Выручка за год (Wikidata, в долларах): не старше двух лет — **{report['rev']['fresh']}**; старше двух лет — {report['rev']['old']}; "
        f"валюта без курса ЕЦБ — {report['rev']['no_rate']}; нет данных — {report['rev']['none']}. "
        f"Из SEC (США): {report['rev']['sec']}" + ("" if SEC_CONTACT else " — SEC выключен: на GitHub не задан секрет SEC_CONTACT") + ".", ""])
    lines.extend(["## Индексы", ""] + (report.get("idx") or ["—"]) +
                 [f"- Сектор взят из таблицы индекса (в Wikidata отрасли нет): {report.get('idx_sector', 0)}", ""])
    ch = sorted(report.get("idx_sector_changed", []), key=lambda t: -t[0])
    block("Сектор заменён по таблице индекса (GICS / ICB надёжнее Wikidata)",
          ["- " + x for _, x in ch[:150]] + ([f"- … и ещё {len(ch) - 150}"] if len(ch) > 150 else []))
    cd = report.get("card", {})
    lines.extend(["## Карточка компании", "",
                  f"- Город штаб-квартиры есть у {cd.get('hq', 0)}, действующий CEO — у {cd.get('ceo', 0)} компаний (файл data/cards.json).", ""])
    sn = sorted(report.get("short_names", []), key=lambda t: -t[0])
    block("Короткие названия известных компаний (прежнее название осталось в поиске)", ["- " + x for _, x in sn])
    yw = sorted(report.get("year_wiki", []), key=lambda t: -t[0])
    block("Год основания по карточке английской Википедии (в Wikidata несколько годов)",
          ["- " + x for _, x in yw[:150]] + ([f"- … и ещё {len(yw) - 150}"] if len(yw) > 150 else []))
    lines.extend([f"Год взят из карточки Википедии там, где в Wikidata его не было: {report.get('year_wiki_filled', 0)}",
                  f"Сектор определён по отрасли из карточки Википедии (в Wikidata отрасли нет): {report.get('infobox_sector', 0)}", ""])
    block("Проверить год основания: в Wikidata годы расходятся больше чем на 10 лет, взят ранний",
          ["- " + x for _, x in sorted(report["year_check"], key=lambda t: -t[0])])
    open(path, "w", encoding="utf-8").write("\n".join(lines))

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "companies.json")
    old = json.load(open(path, encoding="utf-8"))["companies"] if os.path.exists(path) else []
    companies, review, report = build()
    if len(companies) < 0.7 * len(old):
        sys.exit(f"Подозрительно мало компаний ({len(companies)} против {len(old)}) — файл не перезаписан")
    meta = {"updated": datetime.date.today().isoformat(), "count": len(companies),
            "sources": ["Wikidata (CC0)", "SEC EDGAR"] if SEC_CONTACT else ["Wikidata (CC0)"],
            "levels": {name: sum(1 for c in companies if c["level"] == name) for _, name in LEVELS}}
    sectors_meta = {s: SECTOR_INFO[s] for s, _, _ in SECTORS}
    json.dump(dict(meta, sectors=sectors_meta, companies=companies), open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"updated": meta["updated"], "count": len(review), "companies": review},
              open(os.path.join(OUT_DIR, "review.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_changes(os.path.join(OUT_DIR, "changes.md"), *diff(old, companies), len(companies), len(review), report)
    # Компактный файл для игр: только нужные поля, без отступов (грузится быстрее).
    # Новые поля добавляются только в конец списка fields — игры читают поля по имени, старый код не ломается.
    def short_aliases(c):
        seen, out = {c["name"].lower()}, []
        for x in sorted(c["aliases"], key=len):
            if x.lower() not in seen and len(x) <= 40:
                seen.add(x.lower()); out.append(x)
        return out[:10]
    game = {"updated": meta["updated"],
            "sectors": sectors_meta,
            "fields": ["id", "name", "aliases", "country", "region", "sector", "founded", "exchange", "ticker",
                       "popularity", "level", "sector2", "cap", "cap_date", "emp", "emp_date", "emp_old",
                       "rev", "rev_date", "rev_old", "idx"],
            "companies": [[c["id"], c["name"], short_aliases(c), c["country"], c["region"], c["sector"], c["founded"],
                           c["exchange"], c["ticker"], c["popularity"], c["level"],
                           (c.get("sectors") or [None, None])[1] if len(c.get("sectors") or []) > 1 else None,
                           # капитализация — млрд долларов, только свежая (не старше года)
                           round(c["market_cap_usd"] / 1e9, 2) if c.get("market_cap_usd") and not c.get("market_cap_stale") else None,
                           c.get("market_cap_date") if c.get("market_cap_usd") and not c.get("market_cap_stale") else None,
                           c.get("employees"), c.get("employees_date"), bool(c.get("employees_old")),
                           # выручка — млрд долларов
                           round(c["revenue_usd"] / 1e9, 2) if c.get("revenue_usd") else None,
                           c.get("revenue_date"), bool(c.get("revenue_old")),
                           c.get("idx") or []]
                          for c in companies]}
    json.dump(game, open(os.path.join(OUT_DIR, "game.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    # Карточка компании (показывается после ответа): отдельный файл, чтобы не утяжелять game.json
    cards = {"updated": meta["updated"],
             "indexes": {ix["code"]: ix["name"] for ix in INDEXES},
             "companies": {c["id"]: dict(c.get("card") or {}, **({"idx": c["idx"]} if c.get("idx") else {}))
                           for c in companies if c.get("card") or c.get("idx")}}
    json.dump(cards, open(os.path.join(OUT_DIR, "cards.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Готово: {len(companies)} в игре, {len(review)} на проверке (из них «возможно, не компании»: {len(report['not_company'])}), "
          f"правок применено: {report['ov_applied']}")

if __name__ == "__main__":
    main()
