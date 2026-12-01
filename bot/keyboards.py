"""Inline-клавиатуры для главного меню, умного подбора и каталога."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from offers_store import CATALOG_CATEGORIES, Offer, SmartPickResult, is_valid_http_url


def _offer_action_button(label: str, offer: Offer) -> InlineKeyboardButton:
    """Создаёт URL-кнопку для оффера или безопасный коллбек, если ссылка ещё не задана."""
    if offer.has_valid_link():
        return InlineKeyboardButton(text=label, url=offer.ref_link.strip())
    return InlineKeyboardButton(text=label, callback_data="no_ref_link")


def main_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню с двумя ключевыми режимами."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎯 Подобрать за 15 секунд",
                    callback_data="pick:start",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📂 Весь каталог офферов",
                    callback_data="cat:menu",
                )
            ],
        ]
    )


def step1_country_kb() -> InlineKeyboardMarkup:
    """Шаг 1 умного подбора: выбор страны."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇷🇺 Россия", callback_data="pick:ru"),
                InlineKeyboardButton(text="🇰🇿 Казахстан", callback_data="pick:kz"),
            ],
            [
                InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:main"),
            ],
        ]
    )


_GOAL_BUTTONS: Dict[str, List[Tuple[str, str]]] = {
    "ru": [
        ("⚡ Срочно нужны деньги", "pick:ru:loan"),
        ("💳 Карта с кэшбэком / Вклад", "pick:ru:card"),
        ("💼 Открыть ИП / РКО", "res:ru:rko"),
        ("🚴 Быстрый заработок (Курьер)", "pick:ru:courier"),
    ],
    "kz": [
        ("⚡ Займ под 0,01%", "pick:kz:loan"),
        ("🚴 Быстрый заработок (Яндекс Курьер)", "pick:kz:courier"),
    ],
}


def step2_goal_kb(country: str) -> InlineKeyboardMarkup:
    """Шаг 2 умного подбора: выбор цели для выбранной страны."""
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=label, callback_data=cb)]
        for label, cb in _GOAL_BUTTONS.get(country, _GOAL_BUTTONS["ru"])
    ]
    rows.append(
        [
            InlineKeyboardButton(text="◀️ Назад", callback_data="pick:start"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


_DETAIL_BUTTONS: Dict[str, List[Tuple[str, str]]] = {
    "loan": [
        ("✅ Хорошая / без просрочек", "good"),
        ("⚠️ Были просрочки / отказы", "loyal"),
    ],
    "courier": [
        ("🚶 Пеший / Вело", "foot"),
        ("🚗 На своем авто", "auto"),
    ],
    "card": [
        ("🛒 Кэшбэк на покупки", "cashback"),
        ("📈 Высокий % на остаток", "deposit"),
        ("💳 Кредитная карта / Рассрочка 0%", "credit"),
    ],
}


def step3_detail_kb(country: str, goal: str) -> InlineKeyboardMarkup:
    """Шаг 3 умного подбора: индивидуальное уточнение под цель."""
    options = _DETAIL_BUTTONS.get(goal, [])
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=label, callback_data=f"res:{country}:{goal}:{detail}")]
        for label, detail in options
    ]
    rows.append(
        [
            InlineKeyboardButton(text="◀️ Назад", callback_data=f"pick:{country}"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def smart_result_kb(
    result: SmartPickResult,
    country: str,
) -> InlineKeyboardMarkup:
    """Клавиатура итоговой подборки с партнёрскими кнопками и навигацией."""
    rows: List[List[InlineKeyboardButton]] = []

    for idx, offer in enumerate(result.offers, start=1):
        btn_label = f"{idx}. {offer.title} — Оформить"
        rows.append([_offer_action_button(btn_label, offer)])

    if result.courier_fallback_offer is not None:
        courier_offer = result.courier_fallback_offer
        courier_label = "🚴 Яндекс Курьер — выплаты каждый день"
        if courier_offer.has_valid_link():
            rows.append([InlineKeyboardButton(text=courier_label, url=courier_offer.ref_link.strip())])
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=courier_label,
                        callback_data=f"pick:{country}:courier",
                    )
                ]
            )

    if is_valid_http_url(result.showcase_url):
        rows.append(
            [
                InlineKeyboardButton(
                    text="🚀 Все 50+ МФО на одной витрине",
                    url=result.showcase_url,
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(text="◀️ Назад", callback_data=result.back_callback),
            InlineKeyboardButton(text="🔄 Заново", callback_data="pick:start"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text="📂 Весь каталог", callback_data="cat:menu"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def catalog_menu_kb(counts: Dict[str, int]) -> InlineKeyboardMarkup:
    """Меню выбора категории в полном каталоге офферов."""
    rows: List[List[InlineKeyboardButton]] = []
    for cat_key, title in CATALOG_CATEGORIES.items():
        count = counts.get(cat_key, 0)
        if count > 0:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"{title} ({count})",
                        callback_data=f"cat:list:{cat_key}:0",
                    )
                ]
            )

    rows.append(
        [
            InlineKeyboardButton(text="🎯 Подобрать за 15 секунд", callback_data="pick:start"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def catalog_offer_kb(
    cat_key: str,
    page: int,
    total: int,
    offer: Offer,
    showcase_url: str = "",
) -> InlineKeyboardMarkup:
    """Клавиатура карточки оффера в каталоге с пагинацией."""
    rows: List[List[InlineKeyboardButton]] = [
        [_offer_action_button(f"📝 Оформить — {offer.title}", offer)]
    ]

    if cat_key == "ru_mfo" and is_valid_http_url(showcase_url):
        rows.append(
            [
                InlineKeyboardButton(
                    text="🚀 Ещё больше займов (Витрина)",
                    url=showcase_url,
                )
            ]
        )

    if total > 1:
        nav: List[InlineKeyboardButton] = []
        if page > 0:
            nav.append(
                InlineKeyboardButton(
                    text="◀️ Назад",
                    callback_data=f"cat:list:{cat_key}:{page - 1}",
                )
            )
        nav.append(
            InlineKeyboardButton(
                text=f" {page + 1} / {total} ",
                callback_data="noop",
            )
        )
        if page < total - 1:
            nav.append(
                InlineKeyboardButton(
                    text="Вперёд ▶️",
                    callback_data=f"cat:list:{cat_key}:{page + 1}",
                )
            )
        rows.append(nav)

    rows.append(
        [
            InlineKeyboardButton(text="📂 Категории", callback_data="cat:menu"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
