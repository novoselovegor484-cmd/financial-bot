"""Загрузка, валидация и подбор офферов из bot/offers_data.json."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_DATA_PATH = Path(__file__).resolve().parent / "offers_data.json"
DEFAULT_SHOWCASE_URL = "https://zaimstore.com/6af0613b2c6cb"


def is_valid_http_url(url: Optional[str]) -> bool:
    """Проверяет, является ли строка корректной HTTP(S)-ссылкой."""
    cleaned = (url or "").strip()
    return cleaned.startswith("http://") or cleaned.startswith("https://")


class Offer(BaseModel):
    """Универсальная модель финансового или карьерного оффера."""

    id: str
    title: str
    badge: str = ""
    rate: str = ""
    amount: str = ""
    term: str = ""
    requirements: str = ""
    bonus: str = ""
    description: str = ""
    ref_link: str = ""
    image_url: str = ""

    def has_valid_link(self) -> bool:
        return is_valid_http_url(self.ref_link)

    def has_valid_image(self) -> bool:
        return is_valid_http_url(self.image_url)


class CountryOffers(BaseModel):
    """Офферы в разрезе категорий для конкретной страны."""

    mfo_zero: List[Offer] = Field(default_factory=list)
    mfo_loyal: List[Offer] = Field(default_factory=list)
    mfo_catalog_extra: List[Offer] = Field(default_factory=list)
    credit_cards: List[Offer] = Field(default_factory=list)
    cards_cashback: List[Offer] = Field(default_factory=list)
    cards_deposit: List[Offer] = Field(default_factory=list)
    rko: List[Offer] = Field(default_factory=list)
    courier_foot: List[Offer] = Field(default_factory=list)
    courier_auto: List[Offer] = Field(default_factory=list)


class OffersCatalog(BaseModel):
    """Корневая схема файла bot/offers_data.json."""

    showcase_url: str = ""
    ru: CountryOffers = Field(default_factory=CountryOffers)
    kz: CountryOffers = Field(default_factory=CountryOffers)


@dataclass(frozen=True)
class SelectionRule:
    """Правило формирования выдачи для ветки умного подбора."""

    heading: str
    subtitle: str
    section: str
    back_callback: str
    limit: Optional[int] = None
    include_courier_fallback: bool = False
    include_showcase: bool = False
    is_loan: bool = False


@dataclass(frozen=True)
class SmartPickResult:
    """Готовый результат умного подбора."""

    heading: str
    subtitle: str
    offers: List[Offer]
    back_callback: str
    courier_fallback_offer: Optional[Offer] = None
    showcase_url: str = ""
    is_loan: bool = False


COUNTRY_LABELS: Dict[str, str] = {
    "ru": "🇷🇺 Россия",
    "kz": "🇰🇿 Казахстан",
}

GOAL_LABELS: Dict[str, str] = {
    "loan": "⚡ Займ / Срочные деньги",
    "card": "💳 Карта с кэшбэком / Вклад",
    "rko": "💼 Открыть ИП / РКО",
    "courier": "🚴 Быстрый заработок (Курьер)",
}

CATALOG_CATEGORIES: Dict[str, str] = {
    "ru_mfo": "💸 Микрозаймы РФ (МФО)",
    "ru_credit_cards": "💳 Кредитные карты (РФ)",
    "ru_cards": "💳 Дебетовые карты и Вклады (РФ)",
    "ru_rko": "💼 ИП и РКО (РФ)",
    "ru_courier": "🚴 Работа Курьером (РФ)",
    "kz_all": "🇰🇿 Офферы Казахстан",
}

_SELECTION_RULES: Dict[Tuple[str, str, str], SelectionRule] = {
    ("ru", "loan", "good"): SelectionRule(
        heading="✅ Подобрано для вас: ТОП-2 МФО под 0%",
        subtitle=(
            "При хорошей кредитной истории вы можете получить первый займ "
            "под <b>0%</b> без переплат:"
        ),
        section="mfo_zero",
        back_callback="pick:ru:loan",
        limit=2,
        include_showcase=True,
        is_loan=True,
    ),
    ("ru", "loan", "loyal"): SelectionRule(
        heading="⚠️ Подобрано: 2 самых лояльных МФО + доход без отказов",
        subtitle=(
            "Эти МФО чаще всего одобряют даже при отказах и просрочках.\n"
            "А если нужен гарантированный заработок без проверок — "
            "обратите внимание на 3-ю кнопку:"
        ),
        section="mfo_loyal",
        back_callback="pick:ru:loan",
        limit=2,
        include_courier_fallback=True,
        include_showcase=True,
        is_loan=True,
    ),
    ("kz", "loan", "good"): SelectionRule(
        heading="✅ Подобрано: ТОП-2 МФО Казахстана под 0,01%",
        subtitle=(
            "Лучшие предложения для первого микрокредита с минимальной "
            "переплатой <b>0,01%</b>:"
        ),
        section="mfo_zero",
        back_callback="pick:kz:loan",
        limit=2,
        is_loan=True,
    ),
    ("kz", "loan", "loyal"): SelectionRule(
        heading="⚠️ Подобрано: Лояльные МФО Казахстана + доход без отказов",
        subtitle=(
            "Эти сервисы чаще всего одобряют онлайн по ИИН даже при сложной КИ.\n"
            "Третьей кнопкой — стабильные ежедневные выплаты в Яндекс:"
        ),
        section="mfo_loyal",
        back_callback="pick:kz:loan",
        limit=2,
        include_courier_fallback=True,
        is_loan=True,
    ),
    ("ru", "courier", "foot"): SelectionRule(
        heading="🚶 Подобрано: Пеший / Велокурьер (Яндекс Еда)",
        subtitle="Свободный график рядом с домом, ежедневные выплаты и бонус за старт:",
        section="courier_foot",
        back_callback="pick:ru:courier",
    ),
    ("ru", "courier", "auto"): SelectionRule(
        heading="🚗 Подобрано: Курьер на своём авто (Яндекс Доставка)",
        subtitle="Повышенный доход на личном автомобиле и бонус за первые заказы:",
        section="courier_auto",
        back_callback="pick:ru:courier",
    ),
    ("kz", "courier", "foot"): SelectionRule(
        heading="🚶 Подобрано: Яндекс Еда Казахстан (Пеший / Вело)",
        subtitle="Быстрый выход на заказы, выплаты без задержек и бонус новичкам:",
        section="courier_foot",
        back_callback="pick:kz:courier",
    ),
    ("kz", "courier", "auto"): SelectionRule(
        heading="🚗 Подобрано: Яндекс Доставка Казахстан (На авто)",
        subtitle="Повышенный тариф для автокурьеров и бонус за первые доставки:",
        section="courier_auto",
        back_callback="pick:kz:courier",
    ),
    ("ru", "card", "cashback"): SelectionRule(
        heading="🛒 Подобрано: Дебетовые карты с максимальным кэшбэком",
        subtitle="Бесплатное обслуживание и высокий кэшбэк рублями за покупки:",
        section="cards_cashback",
        back_callback="pick:ru:card",
    ),
    ("ru", "card", "deposit"): SelectionRule(
        heading="📈 Подобрано: Накопительные счета и вклады с высоким %",
        subtitle="Высокий процент на остаток с удобным пополнением и снятием:",
        section="cards_deposit",
        back_callback="pick:ru:card",
    ),
    ("ru", "card", "credit"): SelectionRule(
        heading="💳 Подобрано: Кредитные карты с периодом без % и рассрочкой",
        subtitle="Длинный льготный период до 120 дней, кэшбэк и оплата частями:",
        section="credit_cards",
        back_callback="pick:ru:card",
    ),
    ("ru", "rko", ""): SelectionRule(
        heading="💼 Подобрано: Бесплатная регистрация ИП + РКО с бонусами",
        subtitle="Банки подготовят документы без визита в налоговую и подарят бонусы:",
        section="rko",
        back_callback="pick:ru",
    ),
}


def _deduplicate_offers(offers: List[Offer]) -> List[Offer]:
    """Удаляет дубликаты по id с сохранением исходного порядка."""
    seen: set[str] = set()
    unique: List[Offer] = []
    for offer in offers:
        if offer.id not in seen:
            seen.add(offer.id)
            unique.append(offer)
    return unique


class OffersStore:
    """Хранилище офферов с автоматической перезагрузкой при изменении JSON-файла."""

    def __init__(self, data_path: Path = DEFAULT_DATA_PATH) -> None:
        self.data_path = Path(data_path)
        self._cached_mtime: Optional[float] = None
        self._cached_catalog: OffersCatalog = OffersCatalog()

    def get_catalog(self) -> OffersCatalog:
        """Возвращает актуальный каталог офферов (перечитывает при изменении файла)."""
        try:
            mtime = self.data_path.stat().st_mtime
        except OSError as exc:
            logger.error("Файл офферов недоступен (%s): %s", self.data_path, exc)
            return self._cached_catalog

        if self._cached_mtime == mtime:
            return self._cached_catalog

        try:
            raw = json.loads(self.data_path.read_text(encoding="utf-8"))
            self._cached_catalog = OffersCatalog.model_validate(raw)
            self._cached_mtime = mtime
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.error("Ошибка загрузки %s: %s", self.data_path, exc)

        return self._cached_catalog

    def get_showcase_url(self) -> str:
        """Возвращает актуальную ссылку на витрину займов."""
        catalog_url = (self.get_catalog().showcase_url or "").strip()
        if is_valid_http_url(catalog_url):
            return catalog_url
        env_url = (os.getenv("SHOWCASE_URL") or "").strip()
        if is_valid_http_url(env_url):
            return env_url
        return DEFAULT_SHOWCASE_URL

    def get_smart_pick(self, country: str, goal: str, detail: str = "") -> Optional[SmartPickResult]:
        """Возвращает подобранные офферы для заданного шага (country, goal, detail)."""
        rule = _SELECTION_RULES.get((country, goal, detail))
        if not rule:
            return None

        catalog = self.get_catalog()
        country_data: Optional[CountryOffers] = getattr(catalog, country, None)
        if not country_data:
            return None

        items: List[Offer] = list(getattr(country_data, rule.section, []))
        if rule.limit is not None:
            items = items[: rule.limit]

        courier_fallback: Optional[Offer] = None
        if rule.include_courier_fallback and country_data.courier_foot:
            courier_fallback = country_data.courier_foot[0]

        showcase = self.get_showcase_url() if rule.include_showcase else ""

        return SmartPickResult(
            heading=rule.heading,
            subtitle=rule.subtitle,
            offers=items,
            back_callback=rule.back_callback,
            courier_fallback_offer=courier_fallback,
            showcase_url=showcase,
            is_loan=rule.is_loan,
        )

    def is_loan_offer(self, offer_id: str) -> bool:
        """Возвращает True, если оффер относится к категории микрозаймов (МФО)."""
        catalog = self.get_catalog()
        loan_offers = (
            catalog.ru.mfo_zero
            + catalog.ru.mfo_loyal
            + catalog.ru.mfo_catalog_extra
            + catalog.kz.mfo_zero
            + catalog.kz.mfo_loyal
            + catalog.kz.mfo_catalog_extra
        )
        return any(offer.id == offer_id for offer in loan_offers)

    def get_catalog_category_offers(self, cat_key: str) -> List[Offer]:
        """Возвращает список офферов для указанной категории общего каталога."""
        catalog = self.get_catalog()
        category_sources: Dict[str, List[Offer]] = {
            "ru_mfo": _deduplicate_offers(
                catalog.ru.mfo_zero + catalog.ru.mfo_loyal + catalog.ru.mfo_catalog_extra
            ),
            "ru_credit_cards": catalog.ru.credit_cards,
            "ru_cards": catalog.ru.cards_cashback + catalog.ru.cards_deposit,
            "ru_rko": catalog.ru.rko,
            "ru_courier": catalog.ru.courier_foot + catalog.ru.courier_auto,
            "kz_all": (
                catalog.kz.mfo_zero
                + catalog.kz.mfo_loyal
                + catalog.kz.courier_foot
                + catalog.kz.courier_auto
            ),
        }
        return list(category_sources.get(cat_key, []))

    def get_catalog_counts(self) -> Dict[str, int]:
        """Возвращает количество офферов в каждой категории каталога."""
        return {
            cat_key: len(self.get_catalog_category_offers(cat_key))
            for cat_key in CATALOG_CATEGORIES
        }
