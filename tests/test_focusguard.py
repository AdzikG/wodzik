import pytest

from wodzik.focusguard import numeric_name


@pytest.mark.parametrize("name", ["Numer telefonu", "Telefon komórkowy*", "Nr tel.", "PESEL", "NIP", "Kod SMS",
                                  "Kod pocztowy", "Kod weryfikacyjny", "Kod BLIK", "PIN", "CVV", "Numer karty",
                                  "Nr rachunku", "Kwota przelewu", "Phone number", "ZIP code", "phoneNumber",
                                  "postal_code", "One-time code"])
def test_numeric_field_names(name):
    assert numeric_name(name)


@pytest.mark.parametrize("name", ["Imię", "Kod rabatowy", "Numer zamówienia", "Hotel", "Spinner", "E-mail",
                                  "Adres", "Szukaj", "Message input", "Telewizor", ""])
def test_other_field_names(name):
    assert not numeric_name(name)


def test_id_counts_when_the_name_says_nothing():
    assert numeric_name("", "input-phone") and not numeric_name("", "input-v-0-4-3")
