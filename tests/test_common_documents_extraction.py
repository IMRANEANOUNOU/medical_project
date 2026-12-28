"""Tests des modules common.py, documents.py et extraction.py (Développeur A)."""

import hashlib
import json
import os

import pytest

import common
import documents
import extraction
from common import DISCLAIMER


# ---------------------------------------------------------------------------
# common.py
# ---------------------------------------------------------------------------


def test_load_config_default():
    cfg = common.load_config()
    assert isinstance(cfg, dict)
    assert "paths" in cfg and "rules" in cfg and "ocr" in cfg


def test_load_config_from_other_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    cfg = common.load_config()
    assert "paths" in cfg


def test_load_config_errors(tmp_path):
    vide = tmp_path / "vide.json"
    vide.write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        common.load_config(str(vide))

    invalide = tmp_path / "invalide.json"
    invalide.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(ValueError):
        common.load_config(str(invalide))

    liste = tmp_path / "liste.json"
    liste.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        common.load_config(str(liste))

    with pytest.raises(FileNotFoundError):
        common.load_config(str(tmp_path / "absent.json"))


def test_load_csv_rows(tmp_path):
    p = tmp_path / "data.csv"
    p.write_text("case_id,expected_status\nCASE_001,A_VERIFIER\nCASE_002,\n", encoding="utf-8")
    rows = common.load_csv_rows(str(p))
    assert rows == [
        {"case_id": "CASE_001", "expected_status": "A_VERIFIER"},
        {"case_id": "CASE_002", "expected_status": ""},
    ]

    header_only = tmp_path / "header.csv"
    header_only.write_text("a,b\n", encoding="utf-8")
    assert common.load_csv_rows(str(header_only)) == []

    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert common.load_csv_rows(str(empty)) == []

    with pytest.raises(FileNotFoundError):
        common.load_csv_rows(str(tmp_path / "nope.csv"))


def test_resolve_path():
    cfg = {"paths": {"images_dir": "data/images/inbox", "abs": "/tmp/absolu"}}
    res = common.resolve_path(cfg, "images_dir")
    assert os.path.isabs(res)
    assert res == os.path.join(common.PROJECT_DIR, "data/images/inbox")
    assert common.resolve_path(cfg, "abs") == "/tmp/absolu"
    with pytest.raises(KeyError):
        common.resolve_path(cfg, "inconnu")


# ---------------------------------------------------------------------------
# documents.py
# ---------------------------------------------------------------------------


def test_list_and_check_images(tmp_path):
    (tmp_path / "b.png").write_bytes(b"contenu png")
    (tmp_path / "a.JPG").write_bytes(b"contenu jpg")
    (tmp_path / "c.txt").write_text("texte", encoding="utf-8")
    (tmp_path / "sous_dossier.jpg").mkdir()

    files = documents.list_image_files(str(tmp_path), [".jpg", ".png"])
    assert [os.path.basename(p) for p in files] == ["a.JPG", "b.png"]

    assert documents.is_supported_image(str(tmp_path / "a.JPG"), [".jpg", ".jpeg", ".png"]) is True
    assert documents.is_supported_image(str(tmp_path / "c.txt"), [".jpg"]) is False
    assert documents.is_supported_image(str(tmp_path / "sous_dossier.jpg"), [".jpg"]) is False
    assert documents.is_supported_image(str(tmp_path / "absent.jpg"), [".jpg"]) is False

    with pytest.raises(FileNotFoundError):
        documents.list_image_files(str(tmp_path / "inexistant"), [".png"])


def test_list_images_empty_dir(tmp_path):
    assert documents.list_image_files(str(tmp_path), [".jpg"]) == []


def test_hash_and_duplicates(tmp_path):
    f1 = tmp_path / "1.jpg"
    f2 = tmp_path / "2.jpg"
    f3 = tmp_path / "3.jpg"
    f1.write_bytes(b"meme contenu")
    f2.write_bytes(b"meme contenu")
    f3.write_bytes(b"autre contenu")

    attendu = hashlib.sha256(b"meme contenu").hexdigest()
    assert documents.compute_file_hash(str(f1)) == attendu
    assert len(documents.compute_file_hash(str(f1), "md5")) == 32

    doublons = documents.find_duplicate_images([str(f1), str(f3), str(f2)])
    assert doublons == {attendu: [str(f1), str(f2)]}
    assert documents.find_duplicate_images([]) == {}
    assert documents.find_duplicate_images([str(f1), str(f3)]) == {}

    with pytest.raises(FileNotFoundError):
        documents.compute_file_hash(str(tmp_path / "absent.jpg"))


def test_run_ocr_missing_file_and_missing_tesseract(tmp_path, monkeypatch):
    res = documents.run_ocr(str(tmp_path / "absent.jpg"))
    assert res["success"] is False
    assert res["text"] == ""
    assert res["source"] == "image_ocr"
    assert res["errors"]

    # Image valide mais Tesseract non installé (ou simulé absent).
    import pytesseract
    from PIL import Image

    img_path = tmp_path / "doc.png"
    Image.new("RGB", (120, 60), color="white").save(img_path)

    def fake_not_found(*args, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_string", fake_not_found)
    res = documents.run_ocr(str(img_path), language="fra")
    assert res["success"] is False
    assert res["errors"]


def test_run_ocr_success_and_empty(tmp_path, monkeypatch):
    import pytesseract
    from PIL import Image

    img_path = tmp_path / "doc.png"
    Image.new("RGB", (120, 60), color="white").save(img_path)

    monkeypatch.setattr(pytesseract, "image_to_string", lambda *a, **k: "CRP : 12 mg/L\n")
    res = documents.run_ocr(str(img_path))
    assert res["success"] is True
    assert res["source"] == "image_ocr"
    assert res["text"] == "CRP : 12 mg/L"

    monkeypatch.setattr(pytesseract, "image_to_string", lambda *a, **k: "   \n ")
    res = documents.run_ocr(str(img_path))
    assert res["success"] is False
    assert res["errors"]

    def fake_error(*args, **kwargs):
        raise pytesseract.TesseractError(1, "langue absente")

    monkeypatch.setattr(pytesseract, "image_to_string", fake_error)
    res = documents.run_ocr(str(img_path))
    assert res["success"] is False
    assert res["errors"]


def test_load_transcription(tmp_path):
    tdir = tmp_path / "transcriptions"
    tdir.mkdir()
    (tdir / "CASE_001.txt").write_text("CRP : 12 mg/L\n", encoding="utf-8")
    (tdir / "CASE_002.txt").write_text("   \n", encoding="utf-8")

    ok = documents.load_transcription("CASE_001", str(tdir))
    assert ok["success"] is True
    assert ok["source"] == "transcription_file"
    assert "CRP" in ok["text"]

    vide = documents.load_transcription("CASE_002", str(tdir))
    assert vide["success"] is False
    assert vide["source"] == "transcription_file"
    assert vide["errors"]

    with pytest.raises(FileNotFoundError):
        documents.load_transcription("CASE_999", str(tdir))


def test_get_text_for_case_priority_and_fallback(tmp_path, monkeypatch):
    import pytesseract
    from PIL import Image

    img = tmp_path / "img.png"
    Image.new("RGB", (120, 60), color="white").save(img)
    tdir = tmp_path / "transcriptions"
    tdir.mkdir()
    (tdir / "CASE_001.txt").write_text("CRP : 8 mg/L", encoding="utf-8")

    cfg = {
        "ocr": {"enabled": True, "language": "fra"},
        "paths": {"transcriptions_dir": str(tdir)},
    }

    # 1) OCR réussit -> source image_ocr
    monkeypatch.setattr(pytesseract, "image_to_string", lambda *a, **k: "CRP : 99 mg/L")
    res = documents.get_text_for_case("CASE_001", str(img), None, cfg)
    assert res["source"] == "image_ocr" and res["success"] is True
    assert "99" in res["text"]

    # 2) OCR échoue -> transcription de secours, warnings renseignés
    def fake_fail(*a, **k):
        raise RuntimeError("panne OCR")

    monkeypatch.setattr(pytesseract, "image_to_string", fake_fail)
    res = documents.get_text_for_case("CASE_001", str(img), None, cfg)
    assert res["success"] is True
    assert res["source"] == "transcription_file"
    assert res["text"] == "CRP : 8 mg/L"
    assert res["warnings"]

    # 3) OCR désactivé -> directement transcription
    cfg_off = {"ocr": {"enabled": False}, "paths": {"transcriptions_dir": str(tdir)}}
    res = documents.get_text_for_case("CASE_001", None, None, cfg_off)
    assert res["success"] is True and res["source"] == "transcription_file"

    # 4) transcription_path explicite hors du dossier par défaut
    autre = tmp_path / "ailleurs"
    autre.mkdir()
    (autre / "custom.txt").write_text("Glucose : 1,1 g/L", encoding="utf-8")
    res = documents.get_text_for_case(
        "CASE_001", None, str(autre / "custom.txt"), {"ocr": {"enabled": False}}
    )
    assert res["success"] is True and "Glucose" in res["text"]


def test_get_text_for_case_no_source(tmp_path):
    cfg = {"ocr": {"enabled": True, "language": "fra"}, "paths": {"transcriptions_dir": str(tmp_path)}}
    res = documents.get_text_for_case("CASE_404", None, None, cfg)
    assert res["success"] is False
    assert res["source"] == "unknown"
    assert res["text"] == ""
    assert res["errors"]


# ---------------------------------------------------------------------------
# extraction.py
# ---------------------------------------------------------------------------


def test_extract_value_and_unit():
    assert extraction.extract_value_and_unit("Vitamine D : 25 ng/mL") == {
        "value": "25",
        "unit": "ng/mL",
        "number": 25.0,
    }
    assert extraction.extract_value_and_unit("Hémoglobine : 13,5 g/dL") == {
        "value": "13,5",
        "unit": "g/dL",
        "number": 13.5,
    }
    assert extraction.extract_value_and_unit("70") == {"value": "70", "unit": None, "number": 70.0}
    non_num = extraction.extract_value_and_unit("Groupe : A+")
    assert non_num["value"] == "A+" and non_num["number"] is None and non_num["unit"] is None
    assert extraction.extract_value_and_unit("") == {"value": None, "unit": None, "number": None}
    vide_val = extraction.extract_value_and_unit("CRP : ")
    assert vide_val["value"] is None and vide_val["number"] is None and vide_val["unit"] is None


def test_parse_text():
    texte = (
        "COMPTE RENDU DE BIOLOGIE\n"
        "\n"
        "Hémoglobine : 13,5 g/dL\n"
        "  CRP: 12 mg/L  \n"
        "- Vitamine D = 18 ng/mL\n"
        "Champ Inconnu : xyz\n"
        "CRP : 20 mg/L\n"
        "Champ sans valeur :\n"
    )
    champs = extraction.parse_text(texte)
    labels = [c["label"] for c in champs]
    assert labels == ["Hémoglobine", "CRP", "Vitamine D", "Champ Inconnu", "CRP", "Champ sans valeur"]

    assert champs[0]["value"] == "13,5"
    assert champs[0]["number"] == 13.5
    assert champs[0]["unit"] == "g/dL"
    assert champs[0]["source"] == "Hémoglobine : 13,5 g/dL"
    assert champs[0]["label"] == "Hémoglobine"  # casse d'origine conservée

    assert champs[3]["field_id"] is None
    assert champs[3]["status"] == "unknown"
    assert champs[5]["value"] is None

    assert extraction.parse_text("") == []
    assert extraction.parse_text(None) == []
    assert extraction.parse_text("Titre sans valeur\nAutre ligne") == []


def test_match_label_and_fields():
    index = {"hémoglobine": "HGB", "crp": "CRP", "alias ambigu": ["F1", "F2"]}
    assert extraction.match_label("  Hémoglobine  ", index) == {"field_id": "HGB", "status": "recognized"}
    assert extraction.match_label("CRP", index) == {"field_id": "CRP", "status": "recognized"}
    assert extraction.match_label("inconnu", index) == {"field_id": None, "status": "unknown"}
    assert extraction.match_label("alias ambigu", index) == {"field_id": None, "status": "ambiguous"}
    assert extraction.match_label("", index) == {"field_id": None, "status": "unknown"}
    assert extraction.match_label("CRP", {}) == {"field_id": None, "status": "unknown"}

    fields = extraction.parse_text("Hémoglobine : 14 g/dL\nInconnu : 3 foo")
    originaux = [dict(f) for f in fields]
    enrichis = extraction.match_fields(fields, index)
    assert enrichis[0]["field_id"] == "HGB"
    assert enrichis[0]["status"] == "recognized"
    assert enrichis[1]["field_id"] is None
    assert enrichis[1]["status"] == "unknown"
    assert enrichis[1]["label"] == "Inconnu" and enrichis[1]["value"] == "3"
    # Pas de mutation de la liste d'entrée
    assert fields == originaux
    assert extraction.match_fields([], index) == []
