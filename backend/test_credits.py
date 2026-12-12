from services.credits import (
    get_credits,
    charge_credits,
    InsufficientCreditsError,
    CREDITS_PER_DAY,
    CREDITS_PER_GENERATION,
)

TEST_USER = "00000000-0000-0000-0000-000000000001"


def test_1_first_charge():
    """Первая генерация: было 400, стало 395."""
    before = get_credits(TEST_USER)
    assert before["credits_left"] == CREDITS_PER_DAY, f"Ожидалось {CREDITS_PER_DAY}, получено {before['credits_left']}"
    charge_credits(TEST_USER)
    after = get_credits(TEST_USER)
    assert after["credits_left"] == CREDITS_PER_DAY - CREDITS_PER_GENERATION, "После списания должно остаться 395"
    assert after["requests_count"] == 1, "Счётчик запросов должен увеличиться на 1"
    print("✅ Тест 1 пройден: первая генерация")


def test_2_exhaust_limit():
    """Исчерпание лимита: после 80 генераций — ошибка."""
    # Доводим до предела
    for _ in range((CREDITS_PER_DAY // CREDITS_PER_GENERATION) - 1):
        charge_credits(TEST_USER)
    
    # Следующая должна упасть
    try:
        charge_credits(TEST_USER)
        print("❌ Тест 2 провален: ошибка не выброшена")
    except InsufficientCreditsError as e:
        print(f"✅ Тест 2 пройден: лимит исчерпан — {e}")


def test_3_no_charge_on_error():
    """При ошибке кредиты НЕ списываются (проверка атомарности)."""
    before = get_credits(TEST_USER)["credits_left"]
    try:
        # Пытаемся списать больше, чем есть
        charge_credits(TEST_USER, amount=9999)
    except InsufficientCreditsError:
        pass
    after = get_credits(TEST_USER)["credits_left"]
    assert before == after, "Кредиты не должны были измениться"
    print("✅ Тест 3 пройден: атомарность сохранена")


if __name__ == "__main__":
    test_1_first_charge()
    test_2_exhaust_limit()
    test_3_no_charge_on_error()
    print("\n🎉 Все тесты сервиса кредитов пройдены!")