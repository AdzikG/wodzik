import pytest

from wodzik import backup
from wodzik.engine.code_names import CodeNames
from wodzik.ui.settings_dialog import import_summary, password_problem


def test_gcm_matches_the_published_test_vector():
    # GCM specification (McGrew, Viega), test case 14: AES-256, zero key, zero nonce, 16 zero bytes
    sealed = backup._gcm(True, bytes(32), bytes(12), b"", bytes(16))
    assert sealed.hex() == "cea7403d4d606b6e074ec5d3baf39d18" "d0d1c8a799996bf0265b98b5d48ab919"
    assert backup._gcm(False, bytes(32), bytes(12), b"", sealed) == bytes(16)


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(backup, "SCRYPT_N", 2 ** 10)   # the real cost is half a second per call


def test_a_locked_file_opens_only_with_its_password(fast):
    data = {"words": {"zażółć": 3}, "settings": {"appearance": {"theme": "mist"}}}
    locked = backup.lock(data, "hasło-ąę 123")
    assert backup.is_locked(locked) and "zażółć" not in str(locked)
    assert backup.unlock(locked, "hasło-ąę 123") == data
    with pytest.raises(backup.BadPassword):
        backup.unlock(locked, "hasło-ąę 124")


def test_the_same_password_typed_with_combining_marks_opens_the_file(fast):
    locked = backup.lock({"words": {}}, "zażółć1234")
    assert backup.unlock(locked, "zaż" + "ó" + "łć1234") == {"words": {}}


def test_a_changed_header_or_body_is_refused(fast):
    locked = backup.lock({"words": {"kot": 2}}, "dobrehaslo")
    with pytest.raises(backup.BadPassword):
        backup.unlock({**locked, "salt": "AAAAAAAAAAAAAAAAAAAAAA=="}, "dobrehaslo")
    body = bytearray(__import__("base64").b64decode(locked["data"]))
    body[0] ^= 1
    with pytest.raises(backup.BadPassword):
        backup.unlock({**locked, "data": __import__("base64").b64encode(bytes(body)).decode()}, "dobrehaslo")


@pytest.mark.parametrize("change", [{"n": 2 ** 30}, {"n": 1000}, {"n": True}, {"r": 10 ** 6}, {"p": 4},
                                    {"v": 2}, {"kdf": "pbkdf2"}, {"salt": 5}, {"nonce": "AAAA"}, {"data": "!!"}])
def test_crafted_parameters_are_refused_before_any_work(fast, change):
    locked = backup.lock({"words": {}}, "dobrehaslo")
    with pytest.raises(ValueError) as error:
        backup.unlock({**locked, **change}, "dobrehaslo")
    assert not isinstance(error.value, backup.BadPassword)


def test_a_plain_export_is_not_taken_for_a_locked_one():
    assert not backup.is_locked({"words": {"kot": 2}, "settings": {}})
    assert not backup.is_locked(["zaszyfrowane"])


def test_new_password_rules():
    assert "za krótkie" in password_problem("krótkie", "krótkie")
    assert password_problem("dlugiehaslo", "dlugiehasl0") == "Hasła się różnią."
    assert password_problem("dlugiehaslo", "dlugiehaslo") == ""


def test_code_names_go_through_an_export_and_back(tmp_path):
    source = CodeNames(tmp_path / "a")
    source.folder.mkdir()
    for _ in range(3):
        source.get("python").learn("get_user_by_identifier_x", confirmed=True)
    source.get("python").save()
    learned = dict(source.get("python").uses)
    exported = CodeNames(tmp_path / "a").export_data()   # also languages not opened in this session
    assert exported["python"]["words"] == learned and "get_user_by_identifier_x" in learned
    assert set(exported) == {"python"}

    target = CodeNames(tmp_path / "b")
    target.folder.mkdir()
    target.import_data(CodeNames.clean_import(exported))
    assert CodeNames(tmp_path / "b").get("python").uses == learned


def test_code_names_from_a_file_are_cleaned():
    crafted = {"python": {"words": {"a" * 40: 2, "b" * 41: 2, "12": 5, "has space": 2, "ok_name": 1e12},
                          "blocked": ["x" * 500]},
               "cobol": {"words": {"MOVE_IT": 2}}, "java": "not a dict"}
    clean = CodeNames.clean_import(crafted)
    assert set(clean) == {"python"}
    assert set(clean["python"]["words"]) == {"a" * 40, "ok_name"}
    assert clean["python"]["blocked"] == []
    assert CodeNames.clean_import(None) == {} and CodeNames.clean_import([1, 2]) == {}


def test_import_summary_names_the_code_languages():
    text = import_summary({"words": {}, "code": {"python": {"words": {"get_user": 2, "set_user": 2}}}}, [], [])
    assert "nazwy z trybu kodu: Python: 2" in text
    assert "trybu kodu" not in import_summary({"words": {}, "code": {}}, [], [])
