"""Точка входа и логика Telegram-бота подборщика финансовых и карьерных офферов (aiogram 3.x)."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import suppress
from html import escape
from pathlib import Path
from typing import List, Optional

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
    URLInputFile,
)
from dotenv import load_dotenv

# Обеспечиваем корректные импорты при запуске через python bot/main.py,
# python -m bot.main или python bot.py из корня проекта.
BOT_DIR = Path(__file__).resolve().parent
ROOT_DIR = BOT_DIR.parent
for _path in (str(ROOT_DIR), str(BOT_DIR)):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)

from keyboards import (  # noqa: E402
    catalog_menu_kb,
    catalog_offer_kb,
    main_menu_kb,
    smart_result_kb,
    step1_country_kb,
    step2_goal_kb,
    step3_detail_kb,
)
from offers_store import (  # noqa: E402
    CATALOG_CATEGORIES,
    COUNTRY_LABELS,
    GOAL_LABELS,
    Offer,
    OffersStore,
    SmartPickResult,
    is_valid_http_url,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

RETRY_DELAY_SECONDS = 10
MAX_START_RETRIES = 20
ANALYZE_PAUSE_SECONDS = 0.35

_STEP3_PROMPTS = {
    ("ru", "loan"): (
        "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
        "🌍 Страна: <b>🇷🇺 Россия</b>\n"
        "🎯 Цель: <b>⚡ Срочно нужны деньги</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📊 <b>Как вы оцениваете свою кредитную историю?</b>\n"
        "<i>Подберём сервисы с максимальным шансом одобрения или под 0%.</i>"
    ),
    ("kz", "loan"): (
        "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
        "🌍 Страна: <b>🇰🇿 Казахстан</b>\n"
        "🎯 Цель: <b>⚡ Займ под 0,01%</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📊 <b>Как вы оцениваете свою кредитную историю?</b>\n"
        "<i>От этого зависит выбор МФО: под 0,01% или с самым лояльным скорингом.</i>"
    ),
    ("ru", "courier"): (
        "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
        "🌍 Страна: <b>🇷🇺 Россия</b>\n"
        "🎯 Цель: <b>🚴 Быстрый заработок (Курьер)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🚦 <b>Какой формат доставки вам удобнее?</b>\n"
        "<i>Покажем подходящие условия Яндекс Еды или Яндекс Доставки с бонусом за старт.</i>"
    ),
    ("kz", "courier"): (
        "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
        "🌍 Страна: <b>🇰🇿 Казахстан</b>\n"
        "🎯 Цель: <b>🚴 Быстрый заработок (Яндекс Курьер)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🚦 <b>Как планируете доставлять заказы?</b>\n"
        "<i>Подберём оптимальный тариф с бонусом за первые заказы.</i>"
    ),
    ("ru", "card"): (
        "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
        "🌍 Страна: <b>🇷🇺 Россия</b>\n"
        "🎯 Цель: <b>💳 Карта с кэшбэком / Вклад</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>Что для вас сейчас в приоритете?</b>\n"
        "<i>Выберите между выгодным кэшбэком на покупки и доходом на остаток.</i>"
    ),
}

store = OffersStore()
router = Router()


def _format_offer_specs(offer: Offer, is_loan: bool = False) -> List[str]:
    """Форматирует характеристики одного оффера без пустых полей."""
    lines: List[str] = []
    specs = (
        ("📊 Ставка / доход:", offer.rate),
        ("💰 Сумма / лимит:", offer.amount),
        ("⏳ Срок / выплаты:", offer.term),
        ("🎁 Бонус:", offer.bonus),
        ("👤 Требования:", offer.requirements),
    )
    for label, value in specs:
        cleaned = (value or "").strip()
        if cleaned and cleaned != "—":
            lines.append(f"  {label} {escape(cleaned)}")

    desc = (offer.description or "").strip()
    if desc and desc != "—":
        lines.append(f"  💬 <i>{escape(desc)}</i>")

    if is_loan:
        lines.append(
            "  ⚠️ <i>Оценивайте свои финансовые возможности и риски\n"
            "  Изучите все условия займа</i>"
        )
    return lines


def format_smart_result_text(result: SmartPickResult) -> str:
    """Формирует HTML-сообщение с персонализированной подборкой офферов."""
    lines: List[str] = [
        f"<b>{result.heading}</b>",
        f"{result.subtitle}\n",
    ]

    if not result.offers:
        lines.append("😔 В этой подборке пока нет активных предложений.")
        return "\n".join(lines)

    for idx, offer in enumerate(result.offers, start=1):
        badge_suffix = f"  <i>[{escape(offer.badge.strip())}]</i>" if offer.badge.strip() else ""
        lines.append("━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"<b>{idx}. {escape(offer.title)}</b>{badge_suffix}")
        lines.extend(_format_offer_specs(offer, is_loan=result.is_loan))
        lines.append("")

    if result.courier_fallback_offer is not None:
        lines.append("━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("<b>3. Яндекс Курьер — выплаты каждый день</b>  <i>[Без отказов]</i>")
        lines.append(
            "  💡 <i>Нет одобрения по займам? Гарантированный заработок с выплатами каждый день!</i>"
        )
        lines.append("")

    if is_valid_http_url(result.showcase_url):
        lines.append(
            f"🔎 <i>Нужно ещё больше вариантов? Откройте "
            f"<a href=\"{escape(result.showcase_url, quote=True)}\">полную витрину займов</a>.</i>"
        )

    return "\n".join(lines).strip()


def format_catalog_card_text(
    offer: Offer,
    page: int,
    total: int,
    cat_label: str,
    cat_key: str,
    showcase_url: str,
    is_loan: Optional[bool] = None,
) -> str:
    """Формирует HTML-текст для одной карточки в режиме общего каталога."""
    if is_loan is None:
        is_loan = store.is_loan_offer(offer.id)

    badge = f" · <i>{escape(offer.badge.strip())}</i>" if offer.badge.strip() else ""
    lines: List[str] = [
        f"<b>{escape(cat_label)}</b>  ·  {page + 1} из {total}",
        "━━━━━━━━━━━━━━━━━━━━━━",
        f"\n🏦 <b>{escape(offer.title)}</b>{badge}\n",
    ]
    lines.extend(_format_offer_specs(offer, is_loan=is_loan))

    if cat_key == "ru_mfo" and is_valid_http_url(showcase_url):
        lines.append(
            f"\n━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🚀 <b>Нужно больше вариантов?</b>\n"
            f"👉 <a href=\"{escape(showcase_url, quote=True)}\"><b>Онлайн-витрина займов (50+ МФО)</b></a>"
        )

    return "\n".join(lines)


async def _show_text_screen(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    """Обновляет текущее текстовое сообщение либо заменяет фото-карточку на текст."""
    if not callback.message:
        return

    if callback.message.photo:
        with suppress(TelegramBadRequest):
            await callback.message.delete()
        await callback.message.answer(text=text, reply_markup=reply_markup)
        return

    try:
        await callback.message.edit_text(text=text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            logger.debug("Fallback to answer after edit_text error: %s", exc)
            await callback.message.answer(text=text, reply_markup=reply_markup)


def _main_menu_text(user_name: str) -> str:
    return (
        f"👋 Привет, <b>{escape(user_name)}</b>!\n\n"
        "Я помогу подобрать лучшие финансовые предложения и варианты быстрого заработка.\n\n"
        "⏱ <b>Умный подбор за 15 секунд</b> — 3 быстрых клика без ввода текста, "
        "и я отберу идеальные варианты под вашу ситуацию.\n"
        "📂 <b>Весь каталог</b> — полный список доступных предложений.\n\n"
        "👇 <b>Выберите режим:</b>"
    )


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    """Команда /start — приветствие и главное меню с двумя кнопками."""
    raw_name = message.from_user.full_name if message.from_user else "друг"
    await message.answer(
        _main_menu_text(raw_name),
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data == "menu:main")
async def on_main_menu(callback: CallbackQuery) -> None:
    """Возврат в главное меню."""
    raw_name = callback.from_user.full_name if callback.from_user else "друг"
    await _show_text_screen(callback, _main_menu_text(raw_name), main_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "pick:start")
async def on_pick_start(callback: CallbackQuery) -> None:
    """Шаг 1 умного подбора: выбор страны."""
    text = (
        "🎯 <b>Умный подбор · Шаг 1 из 3</b>\n\n"
        "🌍 <b>Выберите вашу страну:</b>\n"
        "<i>Отобразим предложения, которые работают именно в вашем регионе.</i>"
    )
    await _show_text_screen(callback, text, step1_country_kb())
    await callback.answer()


@router.callback_query(F.data.regexp(r"^pick:(ru|kz)$"))
async def on_pick_country(callback: CallbackQuery) -> None:
    """Шаг 2 умного подбора: выбор цели под страну."""
    country = callback.data.split(":")[1]
    country_label = COUNTRY_LABELS.get(country, country)
    text = (
        "🎯 <b>Умный подбор · Шаг 2 из 3</b>\n\n"
        f"🌍 Страна: <b>{country_label}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💼 <b>Какая у вас цель сейчас?</b>\n"
        "<i>Нажмите на подходящий вариант:</i>"
    )
    await _show_text_screen(callback, text, step2_goal_kb(country))
    await callback.answer()


@router.callback_query(F.data.regexp(r"^pick:(ru|kz):(loan|courier|card)$"))
async def on_pick_goal(callback: CallbackQuery) -> None:
    """Шаг 3 умного подбора: индивидуальный уточняющий вопрос."""
    _, country, goal = callback.data.split(":")
    prompt_text = _STEP3_PROMPTS.get((country, goal))
    if not prompt_text:
        country_label = COUNTRY_LABELS.get(country, country)
        goal_label = GOAL_LABELS.get(goal, goal)
        prompt_text = (
            "🎯 <b>Умный подбор · Шаг 3 из 3</b>\n\n"
            f"🌍 Страна: <b>{country_label}</b>\n"
            f"🎯 Цель: <b>{goal_label}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👇 <b>Уточните детали:</b>"
        )
    await _show_text_screen(callback, prompt_text, step3_detail_kb(country, goal))
    await callback.answer()


async def _send_smart_result(
    callback: CallbackQuery,
    country: str,
    goal: str,
    detail: str = "",
) -> None:
    """Общий обработчик показа результата умного подбора."""
    result = store.get_smart_pick(country, goal, detail)
    if not result:
        await callback.answer("⚠️ Подборка временно недоступна.", show_alert=True)
        return

    await callback.answer()

    # Небольшой эффект индивидуального анализа перед выдачей
    if callback.message and not callback.message.photo:
        with suppress(TelegramBadRequest):
            await callback.message.edit_text(
                "⏳ <b>Анализирую условия и подбираю лучшие предложения...</b>"
            )
        await asyncio.sleep(ANALYZE_PAUSE_SECONDS)

    text = format_smart_result_text(result)
    kb = smart_result_kb(result, country)
    await _show_text_screen(callback, text, kb)


@router.callback_query(F.data == "res:ru:rko")
async def on_res_rko(callback: CallbackQuery) -> None:
    """Мгновенная выдача подборки бесплатной регистрации ИП + РКО с бонусами."""
    await _send_smart_result(callback, country="ru", goal="rko", detail="")


@router.callback_query(F.data.regexp(r"^res:(ru|kz):(loan|courier|card):([a-z]+)$"))
async def on_res_detail(callback: CallbackQuery) -> None:
    """Выдача финальной подборки после Шага 3."""
    _, country, goal, detail = callback.data.split(":")
    await _send_smart_result(callback, country=country, goal=goal, detail=detail)


@router.callback_query(F.data == "cat:menu")
async def on_catalog_menu(callback: CallbackQuery) -> None:
    """Главное меню раздела «Весь каталог офферов»."""
    counts = store.get_catalog_counts()
    text = (
        "📂 <b>Весь каталог офферов</b>\n\n"
        "Здесь собраны все доступные предложения по категориям.\n"
        "👇 <b>Выберите нужный раздел:</b>"
    )
    await _show_text_screen(callback, text, catalog_menu_kb(counts))
    await callback.answer()


@router.callback_query(F.data.regexp(r"^cat:list:([a-z_]+):(\d+)$"))
async def on_catalog_list(callback: CallbackQuery) -> None:
    """Показ карточки оффера и пагинация внутри категории каталога."""
    _, _, cat_key, page_str = callback.data.split(":")
    page = int(page_str)

    cat_label = CATALOG_CATEGORIES.get(cat_key, cat_key)
    offers = store.get_catalog_category_offers(cat_key)

    if not offers:
        await callback.answer("😔 В этой категории пока нет активных предложений.", show_alert=True)
        return
    if page < 0 or page >= len(offers):
        await callback.answer("⚠️ Оффер не найден.", show_alert=True)
        return

    offer = offers[page]
    showcase_url = store.get_showcase_url()
    caption = format_catalog_card_text(
        offer=offer,
        page=page,
        total=len(offers),
        cat_label=cat_label,
        cat_key=cat_key,
        showcase_url=showcase_url,
    )
    kb = catalog_offer_kb(
        cat_key=cat_key,
        page=page,
        total=len(offers),
        offer=offer,
        showcase_url=showcase_url,
    )

    msg = callback.message
    if not msg:
        await callback.answer()
        return

    current_is_photo = bool(msg.photo)
    next_has_photo = offer.has_valid_image()

    if current_is_photo and next_has_photo:
        try:
            media = InputMediaPhoto(
                media=URLInputFile(offer.image_url.strip(), filename=f"{offer.id}.png"),
                caption=caption,
            )
            await msg.edit_media(media=media, reply_markup=kb)
            await callback.answer()
            return
        except Exception as exc:
            logger.warning("Не удалось обновить фото (%s): %s", offer.image_url, exc)

    if not current_is_photo and not next_has_photo:
        await _show_text_screen(callback, caption, kb)
        await callback.answer()
        return

    with suppress(TelegramBadRequest):
        await msg.delete()

    if next_has_photo:
        try:
            await msg.answer_photo(
                photo=URLInputFile(offer.image_url.strip(), filename=f"{offer.id}.png"),
                caption=caption,
                reply_markup=kb,
            )
            await callback.answer()
            return
        except Exception as exc:
            logger.warning("Не удалось отправить фото (%s): %s", offer.image_url, exc)

    await msg.answer(text=caption, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "no_ref_link")
async def on_no_ref_link(callback: CallbackQuery) -> None:
    """Уведомление, если партнёрская ссылка в offers_data.json ещё не заполнена."""
    await callback.answer(
        "⚙️ Партнёрская ссылка для этого оффера скоро будет добавлена.",
        show_alert=True,
    )


@router.callback_query(F.data == "noop")
async def on_noop(callback: CallbackQuery) -> None:
    """Пустой обработчик для кнопки-счётчика страниц."""
    await callback.answer()


@router.message(F.text)
async def on_any_text(message: Message) -> None:
    """Мягкая подсказка, если пользователь отправил текст вместо нажатия на кнопки."""
    await message.answer(
        "👆 <b>Печатать ничего не нужно!</b>\n"
        "Всё управление работает в 1 клик по кнопкам ниже:",
        reply_markup=main_menu_kb(),
    )


def _load_runtime_settings() -> tuple[str, str]:
    """Загружает .env и возвращает (BOT_TOKEN, PROXY_URL)."""
    for env_candidate in (ROOT_DIR / ".env", BOT_DIR / ".env"):
        if env_candidate.exists():
            load_dotenv(env_candidate)
            break

    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token or token == "ВСТАВЬТЕ_ВАШ_ТОКЕН_СЮДА":
        raise RuntimeError(
            "❌ BOT_TOKEN не найден! Укажите BOT_TOKEN в .env или переменных окружения."
        )
    proxy_url = (os.getenv("PROXY_URL") or "").strip()
    return token, proxy_url


def build_session(proxy_url: str) -> AiohttpSession:
    """Создаёт aiohttp-сессию (через SOCKS5-прокси, если задан PROXY_URL)."""
    if proxy_url:
        logger.info("Используется прокси: %s", proxy_url)
        return AiohttpSession(proxy=proxy_url)
    return AiohttpSession()


async def start_healthcheck_server(port: int) -> web.AppRunner:
    """Веб-сервер проверки здоровья для облачных платформ (Render / Koyeb / Docker)."""

    async def ping(_request: web.Request) -> web.Response:
        return web.Response(text="Bot is running 24/7!", content_type="text/plain")

    app = web.Application()
    app.router.add_get("/", ping)
    app.router.add_get("/health", ping)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("Веб-сервер healthcheck запущен на порту %d", port)
    return runner


async def main() -> None:
    """Точка входа: инициализация бота, healthcheck и polling."""
    bot_token, proxy_url = _load_runtime_settings()

    web_runner: Optional[web.AppRunner] = None
    port_env = os.getenv("PORT")
    if port_env:
        try:
            web_runner = await start_healthcheck_server(int(port_env))
        except Exception as exc:
            logger.warning("Не удалось запустить healthcheck-сервер: %s", exc)

    bot = Bot(
        token=bot_token,
        session=build_session(proxy_url),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    @dp.error()
    async def on_error(event: ErrorEvent) -> None:
        logger.error("Необработанная ошибка: %r", event.exception, exc_info=True)
        if event.update and event.update.callback_query:
            with suppress(Exception):
                await event.update.callback_query.answer(
                    "Произошла ошибка. Попробуйте ещё раз.",
                    show_alert=True,
                )

    for attempt in range(1, MAX_START_RETRIES + 1):
        try:
            logger.info("Попытка %d/%d: подключаемся к Telegram...", attempt, MAX_START_RETRIES)
            await bot.delete_webhook(drop_pending_updates=True)
            logger.info("Бот запущен! Polling активен.")
            await dp.start_polling(bot)
            break
        except TelegramNetworkError as exc:
            logger.warning("Сетевая ошибка (%s). Повтор через %d сек...", exc, RETRY_DELAY_SECONDS)
            if attempt < MAX_START_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
        except KeyboardInterrupt:
            logger.info("Бот остановлен вручную.")
            break
        except Exception as exc:
            logger.error("Неожиданная ошибка: %r", exc, exc_info=True)
            if attempt < MAX_START_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)

    if web_runner:
        await web_runner.cleanup()
    await bot.session.close()
    logger.info("Сессия закрыта.")


if __name__ == "__main__":
    asyncio.run(main())
