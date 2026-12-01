"""Tests for the parts that keep the agent safe and the page parsing honest; no browser needed."""

import pytest

from avito_mcp.browser import IMAGE_HOSTS, AvitoError, host_allowed, normalize_url, site_of
from avito_mcp.server import RISKY, _section, _snapshot_line, _text_sections


@pytest.mark.parametrize(
    "url, ok",
    [
        ("https://www.avito.ru/profile", True),
        ("https://m.avito.ru/item", True),
        ("https://avito.ru/", True),
        ("https://evil-avito.ru/", False),
        ("https://avito.ru.evil.com/", False),
        ("https://example.com/?u=avito.ru", False),
    ],
)
def test_host_allowed(url, ok):
    assert host_allowed(url) is ok


def test_normalize_url_paths_and_scheme():
    assert normalize_url("/profile") == "https://www.avito.ru/profile"
    assert normalize_url("www.avito.ru/favorites") == "https://www.avito.ru/favorites"
    assert normalize_url("http://www.avito.ru/x") == "https://www.avito.ru/x"
    with pytest.raises(AvitoError):
        normalize_url("https://google.com")
    with pytest.raises(AvitoError):
        normalize_url("  ")


@pytest.mark.parametrize(
    "label",
    ["Отправить", "Опубликовать", "Удалить навсегда", "Оплатить", "Сохранить изменения", "Снять с публикации",
     "Показать телефон", "Купить", "В архив"],
)
def test_risky_controls_need_confirmation(label):
    assert RISKY.search(label)


@pytest.mark.parametrize("label", ["Найти", "Добавить", "Изменить", "Пропустить", "Архив 1", "Написать", "Ещё"])
def test_safe_controls_do_not(label):
    assert not RISKY.search(label)


def test_snapshot_line_is_compact():
    line = _snapshot_line({"ref": "e5", "tag": "a", "name": "Разместить объявление", "href": "/additem",
                           "marker": "header/add", "offscreen": True})
    assert line == "e5 a 'Разместить объявление' → /additem #header/add offscreen"


PAGE = """Описание шапки
Подробности
Опыт работы: 4–7 лет
Прайс-лист
Плазмолифтинг
3 000 ₽
Курс, 5 процедур
18 000 ₽
Образование, курсы
лечебное дело · 2020 г.
Описание
Текст
Статистика за 7 дней
Показы
104
Просмотры
20
Документы проверены
"""


def test_text_sections_price_list_details_and_stats():
    out = _text_sections(PAGE, {"price_list": [], "params": ""})
    assert out["price_list"] == ["Плазмолифтинг — 3 000 ₽", "Курс, 5 процедур — 18 000 ₽"]
    assert out["params"] == "Опыт работы: 4–7 лет"
    assert out["owner_stats_7d"] == "Показы 104 Просмотры 20"


def test_section_missing_returns_empty():
    assert _section(PAGE, "Отзывы", ("Описание",)) == ""


@pytest.mark.parametrize(
    "url, site",
    [
        ("https://www.avito.ru/profile", "avito"),
        ("https://www.ozon.ru/search/?text=x", "ozon"),
        ("https://seller.ozon.ru/app/products", "ozon"),
        ("https://www.wildberries.ru/catalog/0/search.aspx?search=x", "wildberries"),
        ("https://seller.wildberries.ru/", "wildberries"),
        ("https://www.wb.ru/", "wildberries"),
        ("https://ozon.ru.evil.com/", None),
        ("https://notozon.ru/", None),
    ],
)
def test_marketplace_sites(url, site):
    assert site_of(url) == site
    assert host_allowed(url) is (site is not None)


def test_normalize_marketplace_urls():
    assert normalize_url("ozon.ru/my/main") == "https://ozon.ru/my/main"
    assert normalize_url("http://www.wildberries.ru/x") == "https://www.wildberries.ru/x"
    assert host_allowed("https://basket-12.wbbasket.ru/vol1/part2/3/images/big/1.webp", IMAGE_HOSTS)
    assert host_allowed("https://ir.ozone.ru/s3/multimedia-1/123.jpg", IMAGE_HOSTS)


# --- stay: date params, booking-widget text, category slugs (no browser needed) ---

from avito_mcp.browser import AvitoError as _AvitoError  # noqa: E402
from avito_mcp.stay import (  # noqa: E402
    booking_status,
    clean_category_path,
    control_window,
    find_window,
    nights_between,
    parse_booking_text,
    stay_params,
    with_stay_params,
)


def test_stay_params_shape():
    params = stay_params("2027-01-03", "2027-01-07", guests=2)
    assert params[1:] == ["checkIn=2027-01-03", "checkOut=2027-01-07"]
    assert params[0].startswith("guestsDetailed=%7B")
    assert "%22adultsCount%22%3A2" in params[0]
    assert nights_between("2027-01-03", "2027-01-07") == 4


def test_stay_params_without_dates_is_empty():
    assert stay_params(None, None) == []


def test_stay_params_rejects_bad_input():
    for ci, co, guests in [("2027-01-03", None, 2), (None, "2027-01-07", 2),
                           ("03.01.2027", "07.01.2027", 2), ("2027-01-07", "2027-01-03", 2),
                           ("2027-01-03", "2027-01-07", 0), ("2027-01-03", "2027-01-07", 99)]:
        with pytest.raises(_AvitoError):
            stay_params(ci, co, guests)


def test_with_stay_params_appends_with_ampersand():
    assert with_stay_params("https://www.avito.ru/x?q=1", "2027-01-03", "2027-01-07").startswith(
        "https://www.avito.ru/x?q=1&guestsDetailed="
    )
    assert with_stay_params("https://www.avito.ru/x", "2027-01-03", "2027-01-07").startswith(
        "https://www.avito.ru/x?guestsDetailed="
    )
    assert with_stay_params("https://www.avito.ru/x", None, None) == "https://www.avito.ru/x"


def test_control_window_is_far_and_fixed_length():
    assert control_window("2027-01-03") == ("2027-03-04", "2027-03-08")


# Real widget text captured from Avito, with word-joiners kept to prove stripping works.
BOOKING_OK = (
    "Квартира\nЦены по датам\n"
    "7 200 ₽ −18%\n23⁠—⁠27 декабря\n"
    "8 800 ₽\n2⁠—⁠6 января\n"
    "8 800 ₽\n3⁠—⁠7 января\n"
    "8 800 ₽\n4⁠—⁠8 января\n"
    "Забронировать\n+880 бонусов после проживания\n"
    "Мгновенная бронь без подтверждения\nБесплатная отмена до 28 декабря\n"
)
BOOKING_CROSS_MONTH = (
    "Цены по датам\n10 000 ₽\n31 дек⁠—⁠4 янв\n10 000 ₽\n1⁠—⁠5 января\n"
    "Забронировать\nОплата после подтверждения брони\nминимум 3 ночи\n"
)
BOOKING_DEFAULT = "Цены по датам\n10 000 ₽\n1⁠—⁠2 декабря\n10 000 ₽\n2⁠—⁠3 декабря\nВыбрать даты\nЧтобы уточнить цену\n"
BOOKING_ABSENT = "Обычное объявление без календаря\nОписание\nРасположение\n"


def test_parse_booking_available_windows():
    b = parse_booking_text(BOOKING_OK)
    assert b["found"] and b["button"] == "Забронировать"
    assert b["windows"][0] == {"price": 7200, "from_day": 23, "to_day": 27, "month": "декабря",
                               "raw": "7 200 ₽ −18% 23—27 декабря"}
    assert b["windows"][2]["from_day"] == 3 and b["windows"][2]["to_day"] == 7
    assert b["cancellation"] == "Бесплатная отмена до 28 декабря"
    assert "Мгновенная бронь" in b["payment"]


def test_parse_booking_cross_month_and_rules():
    b = parse_booking_text(BOOKING_CROSS_MONTH)
    assert b["windows"][0] == {"price": 10000, "from_day": 31, "to_day": 4, "month": "янв",
                               "raw": "10 000 ₽ 31 дек—4 янв"}
    assert b["payment"] == "Оплата после подтверждения брони"
    assert b["min_nights"] == "минимум 3 ночи"


def test_parse_booking_default_state_and_absent():
    b = parse_booking_text(BOOKING_DEFAULT)
    assert b["button"] == "Выбрать даты" and [w["from_day"] for w in b["windows"]] == [1, 2]
    assert parse_booking_text(BOOKING_ABSENT) == {"found": False}


def test_find_window_and_status_transitions():
    b = parse_booking_text(BOOKING_OK)
    assert find_window(b, "2027-01-03", "2027-01-07")["price"] == 8800
    assert find_window(b, "2027-01-05", "2027-01-09") is None
    assert booking_status(b, "2027-01-03", "2027-01-07") == "available_for_dates"
    assert booking_status(b, "2027-01-05", "2027-01-09") == "unresolved_needs_control_probe"
    assert booking_status(b, "2027-01-05", "2027-01-09", {"windows_found": 3}) == "unavailable_for_dates"
    assert booking_status(b, "2027-01-05", "2027-01-09", {"windows_found": 0}) == "dates_not_applied"
    assert booking_status({"found": False}, "2027-01-03", "2027-01-07") == "no_booking_widget"
    assert booking_status(b, None, None) == "no_dates_requested"


@pytest.mark.parametrize(
    "href, city, path",
    [
        ("/pyatigorsk/kvartiry/sdam/posutochno", "pyatigorsk", "kvartiry/sdam/posutochno"),
        ("/pyatigorsk/doma_dachi_kottedzhi/sdam/posutochno", "pyatigorsk", "doma_dachi_kottedzhi/sdam/posutochno"),
        ("/pyatigorsk/kvartiry/sdam/posutochno/nedorogo-ASgBAgICA0SSA8gQ8AeSUrCzFP6hjwM", "pyatigorsk",
         "kvartiry/sdam/posutochno"),
        ("/pyatigorsk/kvartiry/1-k._kvartira_25_m_1_krovat_2643549520", "pyatigorsk", None),
        ("/lermontov/doma_dachi_kottedzhi/2-k._dom_30_m_7643122435", "lermontov", None),
        ("/pyatigorsk/kvartiry/kvartira-studiya_20_m_1_krovat_7571308043", "pyatigorsk", None),
        ("/moskva/kvartiry/sdam/posutochno", "pyatigorsk", None),
        ("/pyatigorsk/kvartiry?cd=1", "pyatigorsk", "kvartiry"),
        ("/pyatigorsk/", "pyatigorsk", None),
    ],
)
def test_clean_category_path(href, city, path):
    assert clean_category_path(href, city) == path
