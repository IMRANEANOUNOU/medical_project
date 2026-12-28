"""Génère les 40 dossiers fictifs (transcriptions .txt et images .jpg).

« simulation pédagogique, sans usage diagnostique »

Ce script procédural (aucune classe) produit des documents **100 % fictifs**
pour alimenter ``data/manifest.csv`` et ``data/expected_status.csv`` :

- une transcription de secours ``data/transcriptions/CASE_xxx.txt`` ;
- une image ``data/images/inbox/CASE_xxx.jpg`` rendue à partir du même texte
  (pour tester l'OCR si Tesseract est installé) ;
- des cas particuliers conformes aux notes du manifeste :
  - ``CASE_009`` : image absente (recours à la transcription) ;
  - ``CASE_010`` : copie binaire exacte de l'image de ``CASE_001`` (doublon SHA-256) ;
  - ``CASE_028`` : image et transcription absentes (``NON_EVALUABLE``) ;
  - ``CASE_036`` : image corrompue et transcription absente (``REJETE``) ;
  - ``CASE_039`` : image absente et transcription vide (``NON_EVALUABLE``).

Usage :

    python scripts/generate_fictitious_cases.py
"""

from __future__ import annotations

import os
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from common import DISCLAIMER, load_csv_rows  # noqa: E402

IMAGES_DIR = os.path.join(PROJECT_DIR, "data", "images", "inbox")
TRANSCRIPTIONS_DIR = os.path.join(PROJECT_DIR, "data", "transcriptions")
MANIFEST_PATH = os.path.join(PROJECT_DIR, "data", "manifest.csv")

MENTION = DISCLAIMER


def _lignes(profil: str, *champs: str) -> str:
    """Assemble un texte de document fictif lisible par ``extraction.parse_text``."""
    ligne_profil = f"Profil : {profil}" if profil else "Profil : aucun"
    return "\n".join([MENTION, ligne_profil, *champs, ""]) + "\n"


# Textes des dossiers normaux, limites et en erreur (les dossiers spéciaux
# CASE_009, CASE_010, CASE_028, CASE_036, CASE_039 sont gérés à part ci-dessous).
TEXTES: dict[str, str] = {
    # --- bilan_general ---
    "CASE_001": _lignes(
        "bilan_general",
        "Température : 37.1 C",
        "Poids : 72.5 kg",
        "Taille : 176 cm",
        "Fréquence cardiaque : 74 bpm",
        "Fièvre signalée : Non",
        "Allergie connue : Non",
        "Traitement en cours : Non",
    ),
    "CASE_002": _lignes(
        "bilan_general",
        "Température : 98.6 F",
        "Poids : 68500 g",
        "Taille : 1.72 m",
        "Pouls : 70 bpm",
        "Fièvre signalée : Non",
    ),
    "CASE_003": _lignes(
        "bilan_general",
        "Temp : 36.7 C",
        "Masse : 68 kg",
        "Taille : 170 cm",
        "FC : 75 bpm",
        "Fièvre signalée : Non",
    ),
    "CASE_004": _lignes(
        "bilan_general",
        "Température : 36.8 C",
        "Taille : 175 cm",
        "Fréquence cardiaque : 72 bpm",
        "Allergie connue : Non",
    ),
    "CASE_005": _lignes(
        "bilan_general",
        "Température : 36.8 C",
        "Poids : 70 xyz",
        "Taille : 175 cm",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_006": _lignes(
        "bilan_general",
        "Température : 37.0 C",
        "Température : 39.8 C",
        "Poids : 70 kg",
        "Taille : 175 cm",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_007": _lignes(
        "bilan_general",
        "Température : 37.0 C",
        "Température : 39.5 C",
        "Poids : 70 xyz",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_008": _lignes(
        "bilan_general",
        "Température : -30 C",
        "Poids : -5 kg",
        "Taille : 175 cm",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_009": _lignes(
        "bilan_general",
        "Température : 36.9 C",
        "Poids : 71 kg",
        "Taille : 174 cm",
        "Fréquence cardiaque : 73 bpm",
        "Fièvre signalée : Non",
    ),
    # CASE_010 est une copie exacte de CASE_001 (voir generer_dossiers).
    "CASE_011": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.00 g/L",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.80 g/L",
        "À jeun : Oui",
        "Anticoagulant : Non",
        "Prélèvement conforme : Oui",
    ),
    "CASE_012": _lignes(
        "bilan_sanguin",
        "Glycémie : 105 mg/dL",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 190 mg/dL",
        "À jeun : Oui",
    ),
    "CASE_013": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.10 g/L",
        "Hémoglobine : 14 g/dL",
        "Cholestérol : 200 mg/dL",
        "À jeun : Non",
        "Anticoagulant : Oui",
        "Prélèvement conforme : Oui",
    ),
    "CASE_014": _lignes(
        "bilan_sanguin",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
        "À jeun : Oui",
    ),
    "CASE_015": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.15 blabla",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
    ),
    "CASE_016": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.20 kg",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
    ),
    "CASE_017": _lignes(
        "bilan_sanguin",
        "Glycémie : 0.95 g/L",
        "Glycémie : 1.85 g/L",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
    ),
    "CASE_018": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.0 g/L",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
        "À jeun : Oui",
        "À jeun : Non",
    ),
    "CASE_019": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.0 g/L",
        "Hémoglobine : 135 g/L",
        "Cholestérol : 1.8 g/L",
        "À jeun : Oui",
        "Code tube : T-12",
    ),
    "CASE_020": _lignes(
        "bilan_sanguin",
        "Glycémie : 1.0 g/L",
        "Hémoglobine : -2 g/dL",
        "Cholestérol : 1.8 g/L",
    ),
    # --- bilan_cardio ---
    "CASE_021": _lignes(
        "bilan_cardio",
        "Pression systolique : 120 mmHg",
        "Pression diastolique : 80 mmHg",
        "Fréquence cardiaque : 70 bpm",
        "SpO2 : 98 %",
        "Au repos : Oui",
        "Essoufflement : Non",
        "Douleur thoracique : Non",
    ),
    "CASE_022": _lignes(
        "bilan_cardio",
        "PAS : 118 mmHg",
        "Tension diastolique : 78 mmHg",
        "Pouls : 68 bpm",
        "Saturation : 97 %",
        "Au repos : Oui",
    ),
    "CASE_023": _lignes(
        "bilan_cardio",
        "Pression systolique : 135 mmHg",
        "Pression diastolique : 85 mmHg",
        "FC : 98 bpm",
        "SpO2 : 96 %",
        "Au repos : Non",
        "Essoufflement : Oui",
        "Douleur thoracique : Non",
    ),
    "CASE_024": _lignes(
        "bilan_cardio",
        "Pression systolique : 120 mmHg",
        "Pression diastolique : 80 mmHg",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_025": _lignes(
        "bilan_cardio",
        "Pression systolique : 120 bar_inconnue",
        "Pression diastolique : 80 mmHg",
        "Fréquence cardiaque : 72 bpm",
        "SpO2 : 98 %",
    ),
    "CASE_026": _lignes(
        "bilan_cardio",
        "Pression systolique : 120 mmHg",
        "Pression diastolique : 80 mmHg",
        "Fréquence cardiaque : 68 bpm",
        "Fréquence cardiaque : 112 bpm",
        "SpO2 : 98 %",
    ),
    "CASE_027": _lignes(
        "bilan_cardio",
        "Pression systolique : 120 mmHg",
        "Pression diastolique : 80 mmHg",
        "Fréquence cardiaque : 72 bpm",
        "SpO2 : 145 %",
    ),
    # CASE_028 n'a ni image ni transcription (fichiers absents).
    # --- fiche_traumatisme ---
    "CASE_029": _lignes(
        "fiche_traumatisme",
        "Température : 36.9 C",
        "Fréquence cardiaque : 76 bpm",
        "SpO2 : 98 %",
        "Niveau de douleur : 4 pts",
        "Plaie ouverte : Oui",
        "Mobilité réduite : Non",
        "Imagerie demandée : Non",
        "Saignement actif : Non",
    ),
    "CASE_030": _lignes(
        "fiche_traumatisme",
        "Température : 98.6 F",
        "Fréquence cardiaque : 80 bpm",
        "SpO2 : 97 %",
        "Niveau de douleur : 5 /10",
    ),
    "CASE_031": _lignes(
        "fiche_traumatisme",
        "Température : 36.5 C",
        "FC : 70 bpm",
        "SpO2 : 99 %",
        "Douleur : 2 pts",
        "Plaie ouverte : Oui",
        "Saignement actif : Non",
    ),
    "CASE_032": _lignes(
        "fiche_traumatisme",
        "Température : 37.0 C",
        "Fréquence cardiaque : 82 bpm",
        "SpO2 : 96 %",
    ),
    "CASE_033": _lignes(
        "fiche_traumatisme",
        "Température : 37 kelv_err",
        "Fréquence cardiaque : 80 bpm",
        "SpO2 : 97 %",
        "Niveau de douleur : 3 pts",
    ),
    "CASE_034": _lignes(
        "fiche_traumatisme",
        "Température : 36.8 C",
        "Fréquence cardiaque : 78 bpm",
        "SpO2 : 98 %",
        "Niveau de douleur : 4 pts",
        "Plaie ouverte : Oui",
        "Plaie ouverte : Non",
    ),
    "CASE_035": _lignes(
        "fiche_traumatisme",
        "Température : 37.2 C",
        "Fréquence cardiaque : 88 bpm",
        "Niveau de douleur : 3 pts",
        "Niveau de douleur : 8 pts",
    ),
    # CASE_036 a une image corrompue et aucune transcription.
    "CASE_037": _lignes(
        "aucun",
        "Température : 36.8 C",
        "Poids : 70 kg",
        "SpO2 : 98 %",
        "Fréquence cardiaque : 72 bpm",
    ),
    "CASE_038": _lignes(
        "aucun",
        "Température : 36.7 C",
        "Poids : 68 zzz",
    ),
    # CASE_039 n'a pas d'image et possède une transcription vide.
    "CASE_040": _lignes(
        "aucun",
        "Note administrative concernant le dossier fictif",
        "Aucune mesure clinique dans ce courrier",
        "Commentaire : RAS",
    ),
}


def _charger_police(taille: int):
    """Charge une police TrueType lisible, avec repli sur la police par défaut."""
    for nom in ("DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(nom, taille)
        except OSError:
            continue
    return ImageFont.load_default()


def enregistrer_image(texte: str, chemin_jpg: str) -> None:
    """Dessine le texte sur une image JPEG blanche à fond haut contraste."""
    police = _charger_police(28)
    lignes = texte.strip().splitlines()
    hauteur = max(300, 60 + len(lignes) * 44)
    image = Image.new("RGB", (1150, hauteur), color=(255, 255, 255))
    dessin = ImageDraw.Draw(image)
    y = 30
    for ligne in lignes:
        dessin.text((35, y), ligne, fill=(0, 0, 0), font=police)
        y += 44
    image.save(chemin_jpg, format="JPEG", quality=95)


def _supprimer_si_present(chemin: str) -> None:
    """Supprime un fichier s'il existe (pour garantir l'idempotence)."""
    if os.path.exists(chemin):
        os.remove(chemin)


def generer_dossiers() -> dict[str, int]:
    """Génère tous les fichiers du manifeste et renvoie un petit compte rendu."""
    os.makedirs(IMAGES_DIR, exist_ok=True)
    os.makedirs(TRANSCRIPTIONS_DIR, exist_ok=True)

    lignes_manifeste = load_csv_rows(MANIFEST_PATH)
    compteurs = {"images": 0, "transcriptions": 0, "corrompues": 0}

    for ligne in lignes_manifeste:
        case_id = (ligne.get("case_id") or "").strip()
        if not case_id:
            continue

        chemin_jpg = os.path.join(IMAGES_DIR, f"{case_id}.jpg")
        chemin_txt = os.path.join(TRANSCRIPTIONS_DIR, f"{case_id}.txt")

        if case_id == "CASE_010":
            # Doublon binaire exact de CASE_001 (même empreinte SHA-256).
            shutil.copyfile(
                os.path.join(IMAGES_DIR, "CASE_001.jpg"), chemin_jpg
            )
            shutil.copyfile(
                os.path.join(TRANSCRIPTIONS_DIR, "CASE_001.txt"), chemin_txt
            )
            compteurs["images"] += 1
            compteurs["transcriptions"] += 1
            continue

        if case_id == "CASE_028":
            # Image absente ET transcription absente -> NON_EVALUABLE.
            _supprimer_si_present(chemin_jpg)
            _supprimer_si_present(chemin_txt)
            continue

        if case_id == "CASE_036":
            # Image corrompue (octets non image) ET transcription absente -> REJETE.
            with open(chemin_jpg, "wb") as f:
                f.write(b"FICHIER IMAGE CORROMPU - SIMULATION PEDAGOGIQUE\n\x00\xff\xfe")
            _supprimer_si_present(chemin_txt)
            compteurs["corrompues"] += 1
            continue

        if case_id == "CASE_039":
            # Image absente et transcription vide -> NON_EVALUABLE.
            _supprimer_si_present(chemin_jpg)
            with open(chemin_txt, "w", encoding="utf-8") as f:
                f.write("")
            compteurs["transcriptions"] += 1
            continue

        texte = TEXTES[case_id]

        with open(chemin_txt, "w", encoding="utf-8") as f:
            f.write(texte)
        compteurs["transcriptions"] += 1

        if case_id == "CASE_009":
            # Image absente -> recours automatique à la transcription.
            _supprimer_si_present(chemin_jpg)
        else:
            enregistrer_image(texte, chemin_jpg)
            compteurs["images"] += 1

    return compteurs


def main() -> int:
    """Point d'entrée du script de génération."""
    compteurs = generer_dossiers()
    print(DISCLAIMER)
    print(
        f"Dossiers fictifs générés : {compteurs['images']} images valides, "
        f"{compteurs['transcriptions']} transcriptions, "
        f"{compteurs['corrompues']} image corrompue volontairement."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
