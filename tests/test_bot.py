"""Автоматические тесты умного бота-подборщика и каталога."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parent.parent
BOT_DIR = ROOT_DIR / "bot"
for _p in (str(ROOT_DIR), str(BOT_DIR)):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

import keyboards  # noqa: E402
import main as bot_main  # noqa: E402
from offers_store import CATALOG_CATEGORIES, OffersStore  # noqa: E402


def _flatten_buttons(markup):
    return [btn for row in markup.inline_keyboard for btn in row]


class OffersStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = OffersStore()

    def test_preserves_all_real_mfo_links_and_showcase(self) -> None:
        self.assertEqual(self.store.get_showcase_url(), "https://zaimstore.com/6af0613b2c6cb")
        ru_mfo = self.store.get_catalog_category_offers("ru_mfo")
        expected_links = {
            "MoneyMan": "https://t.fincpanetwork.ru/click/9436/101/1?erid=2W5zFGacKGm",
            "Webbankir": "https://t.fincpanetwork.ru/click/9436/77?erid=2W5zFHR4ffP",
            "Boostra": "https://t.fincpanetwork.ru/click/9436/381?erid=2W5zFJDXVqb",
            "СрочноДеньги": "https://t.fincpanetwork.ru/click/9436/38?erid=LjN8Kaxif",
            "У Абрамовича": "https://t.fincpanetwork.ru/click/9436/217?erid=2W5zFHzB4Br",
        }
        self.assertEqual({o.title: o.ref_link for o in ru_mfo}, expected_links)

    def test_smart_pick_branches(self) -> None:
        ru_good = self.store.get_smart_pick("ru", "loan", "good")
        self.assertIsNotNone(ru_good)
        self.assertEqual(len(ru_good.offers), 2)
        self.assertIsNone(ru_good.courier_fallback_offer)

        ru_loyal = self.store.get_smart_pick("ru", "loan", "loyal")
        self.assertIsNotNone(ru_loyal)
        self.assertEqual(len(ru_loyal.offers), 2)
        self.assertIsNotNone(ru_loyal.courier_fallback_offer)

        kz_good = self.store.get_smart_pick("kz", "loan", "good")
        self.assertIsNotNone(kz_good)
        self.assertEqual(len(kz_good.offers), 2)

        kz_loyal = self.store.get_smart_pick("kz", "loan", "loyal")
        self.assertIsNotNone(kz_loyal)
        self.assertEqual(len(kz_loyal.offers), 2)
        self.assertIsNotNone(kz_loyal.courier_fallback_offer)

        ru_ped = self.store.get_smart_pick("ru", "courier", "foot")
        self.assertIn("Яндекс Еда", ru_ped.offers[0].title)

        ru_auto = self.store.get_smart_pick("ru", "courier", "auto")
        self.assertIn("Яндекс Доставка", ru_auto.offers[0].title)

        kz_ped = self.store.get_smart_pick("kz", "courier", "foot")
        self.assertIn("Яндекс Еда", kz_ped.offers[0].title)

        kz_auto = self.store.get_smart_pick("kz", "courier", "auto")
        self.assertIn("Яндекс Доставка", kz_auto.offers[0].title)

        ru_cashback = self.store.get_smart_pick("ru", "card", "cashback")
        self.assertGreaterEqual(len(ru_cashback.offers), 1)

        ru_deposit = self.store.get_smart_pick("ru", "card", "deposit")
        self.assertGreaterEqual(len(ru_deposit.offers), 1)

        ru_rko = self.store.get_smart_pick("ru", "rko", "")
        self.assertGreaterEqual(len(ru_rko.offers), 1)

    def test_hot_reload_on_json_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = Path(tmpdir) / "offers.json"
            data = json.loads((BOT_DIR / "offers_data.json").read_text(encoding="utf-8"))
            json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

            local_store = OffersStore(data_path=json_path)
            first = local_store.get_smart_pick("ru", "courier", "foot")
            self.assertFalse(first.offers[0].has_valid_link())

            # Обновляем ссылку и mtime
            data["ru"]["courier_foot"][0]["ref_link"] = "https://partner.test/courier"
            json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            # Сдвигаем mtime вперёд, если ФС грубо округляет секунды
            local_store._cached_mtime = (local_store._cached_mtime or 0) - 10
            updated = local_store.get_smart_pick("ru", "courier", "foot")
            self.assertEqual(updated.offers[0].ref_link, "https://partner.test/courier")


class KeyboardsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = OffersStore()

    def _assert_valid_callbacks(self, markup) -> None:
        for btn in _flatten_buttons(markup):
            if btn.callback_data is not None:
                self.assertLessEqual(
                    len(btn.callback_data.encode("utf-8")),
                    64,
                    f"Callback too long: {btn.callback_data}",
                )
            if btn.url is not None:
                self.assertTrue(
                    btn.url.startswith(("http://", "https://")),
                    f"Invalid button URL: {btn.url}",
                )

    def test_main_and_wizard_labels(self) -> None:
        main_btns = _flatten_buttons(keyboards.main_menu_kb())
        self.assertEqual(
            [b.text for b in main_btns],
            ["🎯 Подобрать за 15 секунд", "📂 Весь каталог офферов"],
        )
        self._assert_valid_callbacks(keyboards.main_menu_kb())

        country_btns = _flatten_buttons(keyboards.step1_country_kb())
        self.assertIn("🇷🇺 Россия", [b.text for b in country_btns])
        self.assertIn("🇰🇿 Казахстан", [b.text for b in country_btns])

        ru_goals = [b.text for b in _flatten_buttons(keyboards.step2_goal_kb("ru"))]
        for expected in (
            "⚡ Срочно нужны деньги",
            "💳 Карта с кэшбэком / Вклад",
            "💼 Открыть ИП / РКО",
            "🚴 Быстрый заработок (Курьер)",
        ):
            self.assertIn(expected, ru_goals)

        # ИП/РКО ведёт сразу к выдаче подборки
        rko_btn = [b for b in _flatten_buttons(keyboards.step2_goal_kb("ru")) if "ИП / РКО" in b.text][0]
        self.assertEqual(rko_btn.callback_data, "res:ru:rko")

        kz_goals = [b.text for b in _flatten_buttons(keyboards.step2_goal_kb("kz"))]
        self.assertIn("⚡ Займ под 0,01%", kz_goals)
        self.assertIn("🚴 Быстрый заработок (Яндекс Курьер)", kz_goals)

        loan_step3 = [b.text for b in _flatten_buttons(keyboards.step3_detail_kb("ru", "loan"))]
        self.assertIn("✅ Хорошая / без просрочек", loan_step3)
        self.assertIn("⚠️ Были просрочки / отказы", loan_step3)

        courier_step3 = [b.text for b in _flatten_buttons(keyboards.step3_detail_kb("ru", "courier"))]
        self.assertIn("🚶 Пеший / Вело", courier_step3)
        self.assertIn("🚗 На своем авто", courier_step3)

        card_step3 = [b.text for b in _flatten_buttons(keyboards.step3_detail_kb("ru", "card"))]
        self.assertIn("🛒 Кэшбэк на покупки", card_step3)
        self.assertIn("📈 Высокий % на остаток", card_step3)
        self.assertIn("💳 Кредитная карта / Рассрочка 0%", card_step3)

    def test_credit_cards_section_links(self) -> None:
        cc_offers = self.store.get_catalog_category_offers("ru_credit_cards")
        expected_cc = {
            "Кредитная карта Т-Банк": "https://my.saleads.pro/s/hji2v?erid=2Vtzqw6fAWA",
            "ОТП Банк — «120 дней без процентов»": "https://t.fincpanetwork.ru/click/9436/941?erid=2W5zFHUSt6V",
            "Кредитная карта Супер Сплит": "https://my.saleads.pro/s/42qba?erid=2VtzqvUupZP",
        }
        self.assertEqual({o.title: o.ref_link for o in cc_offers}, expected_cc)
        for offer in cc_offers:
            self.assertFalse(self.store.is_loan_offer(offer.id))

    def test_loyal_result_has_courier_third_button(self) -> None:
        res = self.store.get_smart_pick("ru", "loan", "loyal")
        kb = keyboards.smart_result_kb(res, "ru")
        self._assert_valid_callbacks(kb)
        texts = [b.text for b in _flatten_buttons(kb)]
        self.assertTrue(any("Boostra" in t for t in texts))
        self.assertTrue(any("СрочноДеньги" in t for t in texts))
        self.assertIn("🚴 Яндекс Курьер — выплаты каждый день", texts)

        # Если ссылка на курьера задана, 3-я кнопка становится прямой URL-кнопкой
        res.courier_fallback_offer.ref_link = "https://partner.test/ya-courier"
        kb_url = keyboards.smart_result_kb(res, "ru")
        courier_btn = [b for b in _flatten_buttons(kb_url) if "Яндекс Курьер" in b.text][0]
        self.assertEqual(courier_btn.url, "https://partner.test/ya-courier")

    def test_catalog_keyboards_valid(self) -> None:
        counts = self.store.get_catalog_counts()
        self._assert_valid_callbacks(keyboards.catalog_menu_kb(counts))
        for cat_key in CATALOG_CATEGORIES:
            offers = self.store.get_catalog_category_offers(cat_key)
            self.assertGreater(len(offers), 0)
            kb = keyboards.catalog_offer_kb(cat_key, 0, len(offers), offers[0], self.store.get_showcase_url())
            self._assert_valid_callbacks(kb)


class HandlersTests(unittest.IsolatedAsyncioTestCase):
    def _make_callback(self, data: str, is_photo: bool = False):
        cb = MagicMock()
        cb.data = data
        cb.from_user = MagicMock()
        cb.from_user.full_name = "Тест <Пользователь>"
        cb.answer = AsyncMock()
        cb.message = MagicMock()
        cb.message.photo = [MagicMock()] if is_photo else []
        cb.message.edit_text = AsyncMock()
        cb.message.answer = AsyncMock()
        cb.message.delete = AsyncMock()
        return cb

    async def test_wizard_and_catalog_handlers(self) -> None:
        msg = MagicMock()
        msg.from_user = MagicMock()
        msg.from_user.full_name = "Егор"
        msg.answer = AsyncMock()
        await bot_main.cmd_start(msg)
        msg.answer.assert_awaited_once()
        self.assertEqual(len(_flatten_buttons(msg.answer.call_args.kwargs["reply_markup"])), 2)

        cb_start = self._make_callback("pick:start")
        await bot_main.on_pick_start(cb_start)
        cb_start.message.edit_text.assert_awaited()

        cb_country = self._make_callback("pick:ru")
        await bot_main.on_pick_country(cb_country)
        self.assertIn("Россия", cb_country.message.edit_text.call_args.kwargs["text"])

        cb_goal = self._make_callback("pick:kz:loan")
        await bot_main.on_pick_goal(cb_goal)
        self.assertIn("кредитную историю", cb_goal.message.edit_text.call_args.kwargs["text"])

        disclaimer_line1 = "Оценивайте свои финансовые возможности и риски"
        disclaimer_line2 = "Изучите все условия займа"

        with patch.object(bot_main, "ANALYZE_PAUSE_SECONDS", 0):
            cb_rko = self._make_callback("res:ru:rko")
            await bot_main.on_res_rko(cb_rko)
            final_text = cb_rko.message.edit_text.call_args.kwargs["text"]
            self.assertIn("регистрация ИП", final_text)
            self.assertNotIn(disclaimer_line1, final_text)

            cb_loyal = self._make_callback("res:ru:loan:loyal")
            await bot_main.on_res_detail(cb_loyal)
            loyal_text = cb_loyal.message.edit_text.call_args.kwargs["text"]
            self.assertIn("Яндекс Курьер", loyal_text)
            self.assertEqual(loyal_text.count(disclaimer_line1), 2)
            self.assertEqual(loyal_text.count(disclaimer_line2), 2)
            self.assertLessEqual(len(loyal_text), 4096)

            cb_good = self._make_callback("res:ru:loan:good")
            await bot_main.on_res_detail(cb_good)
            good_text = cb_good.message.edit_text.call_args.kwargs["text"]
            self.assertIn("MoneyMan", good_text)
            self.assertIn("Webbankir", good_text)
            self.assertEqual(good_text.count(disclaimer_line1), 2)
            self.assertLessEqual(len(good_text), 4096)

            cb_cc = self._make_callback("res:ru:card:credit")
            await bot_main.on_res_detail(cb_cc)
            cc_text = cb_cc.message.edit_text.call_args.kwargs["text"]
            self.assertIn("Т-Банк", cc_text)
            self.assertIn("ОТП Банк", cc_text)
            self.assertIn("Супер Сплит", cc_text)
            self.assertNotIn(disclaimer_line1, cc_text)
            self.assertLessEqual(len(cc_text), 4096)

        cb_cat = self._make_callback("cat:menu")
        await bot_main.on_catalog_menu(cb_cat)
        self.assertIn("Весь каталог", cb_cat.message.edit_text.call_args.kwargs["text"])

        cb_list = self._make_callback("cat:list:ru_mfo:3")
        await bot_main.on_catalog_list(cb_list)
        card_text = cb_list.message.edit_text.call_args.kwargs["text"]
        self.assertIn("СрочноДеньги", card_text)
        self.assertIn("zaimstore.com/6af0613b2c6cb", card_text)
        self.assertIn(disclaimer_line1, card_text)
        self.assertIn(disclaimer_line2, card_text)
        self.assertLessEqual(len(card_text), 4096)

        # КЗ: МФО получает дисклеймер, а курьер КЗ (индекс 4) — нет
        cb_kz_mfo = self._make_callback("cat:list:kz_all:0")
        await bot_main.on_catalog_list(cb_kz_mfo)
        self.assertIn(disclaimer_line1, cb_kz_mfo.message.edit_text.call_args.kwargs["text"])

        cb_kz_courier = self._make_callback("cat:list:kz_all:4")
        await bot_main.on_catalog_list(cb_kz_courier)
        self.assertNotIn(disclaimer_line1, cb_kz_courier.message.edit_text.call_args.kwargs["text"])

        cb_no_link = self._make_callback("no_ref_link")
        await bot_main.on_no_ref_link(cb_no_link)
        cb_no_link.answer.assert_awaited_once()

        text_msg = MagicMock()
        text_msg.answer = AsyncMock()
        await bot_main.on_any_text(text_msg)
        text_msg.answer.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
