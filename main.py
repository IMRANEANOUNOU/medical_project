"""Point d'entrée en ligne de commande (CLI) et lanceur du serveur web.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Exemples d'utilisation ::

    # 1) Lancer l'interface web d'upload d'images (comportement par défaut) :
    python main.py
    python main.py --host 127.0.0.1 --port 8000

    # 2) Analyser une ou plusieurs images directement en ligne de commande :
    python main.py --image photo_bilan.jpg --image scan_ordonnance.png
    python main.py --image photo.jpg --ocr rapidocr --profile bilan_sanguin

    # 3) Analyser toutes les images d'un dossier :
    python main.py --dir /chemin/vers/mes_images --ocr tesseract

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit aucun diagnostic médical.
"""

from __future__ import annotations

import os
import sys

import documents
from common import ALL_STATUSES, DISCLAIMER, PROJECT_DIR, load_config, load_dotenv_if_present
from pipeline import analyze_images, save_results


def print_usage() -> None:
    """Affiche le mode d'emploi de la ligne de commande en français."""
    moteurs = ", ".join(documents.OCR_PROVIDERS)
    texte = f"""Outil pédagogique d'analyse OCR d'images de documents uploadés
{DISCLAIMER}

Usage :
    python main.py [options] [IMAGE ...]

Sans argument (ou avec --serve) :
    Lance le serveur web local d'upload et d'analyse d'images (http://127.0.0.1:8000).

Options :
    --help, -h              Affiche ce mode d'emploi et quitte (code 0).
    --serve                 Force le lancement du serveur web d'upload.
    --host HOTE             Adresse d'écoute du serveur (défaut : 127.0.0.1).
    --port PORT             Port du serveur (défaut : 8000).
    --image CHEMIN          Image à analyser en CLI (option répétable, plusieurs
                            chemins acceptés après une même option --image).
    --dir DOSSIER           Analyse toutes les images d'un dossier en CLI.
    --ocr MOTEUR            Moteur OCR à utiliser parmi : {moteurs}.
    --profile PROFIL        Profil de vérification (ex. bilan_sanguin, bilan_general,
                            bilan_cardio, fiche_traumatisme) ou vide pour auto.
    --api-key CLE           Clé API à utiliser pour cet appel uniquement (sinon lue
                            depuis .env, l'environnement ou config.json).
    --config CHEMIN         Fichier de configuration JSON (défaut : config.json).
    --no-save               En CLI, n'écrit pas les fichiers dans outputs/.
    --no-pdf                Désactive la génération automatique du rapport PDF LaTeX.

Clés API lues depuis l'environnement (ou un fichier .env à la racine du projet) :
    OCRSPACE_API_KEY, MISTRAL_API_KEY, GOOGLE_VISION_API_KEY (ou GOOGLE_VISION_ACCESS_TOKEN).

Les sorties CLI (rapport.pdf généré par LaTeX depuis doc.tex, rapport_global.txt,
rapports/*.txt, resultats.csv, resultats.json, statuts.png, problemes.png,
brouillon_email.txt) sont écrites dans outputs/.
"""
    print(texte)


def _parser_arguments(argv: list[str]) -> tuple[dict, str | None]:
    """Analyse simple des arguments CLI (fonction pure, sans classe)."""
    opts = {
        "serve": False,
        "host": "127.0.0.1",
        "port": 8000,
        "images": [],
        "dirs": [],
        "ocr": None,
        "profile": None,
        "api-key": None,
        "config": os.path.join(PROJECT_DIR, "config.json"),
        "no_save": False,
        "no_pdf": False,
        "help": False,
    }

    i = 0
    while i < len(argv):
        arg = argv[i]

        def _valeur_suivante(nom_opt: str) -> str:
            nonlocal i
            if i + 1 >= len(argv):
                raise ValueError(f"L'option {nom_opt} attend une valeur.")
            i += 1
            return argv[i]

        if arg in ("--help", "-h"):
            opts["help"] = True
            return opts, None
        if arg == "--serve":
            opts["serve"] = True
        elif arg == "--no-save":
            opts["no_save"] = True
        elif arg == "--no-pdf":
            opts["no_pdf"] = True
        elif arg in ("--host", "--port", "--ocr", "--profile", "--config", "--api-key"):
            val = _valeur_suivante(arg)
            cle = arg[2:]
            if cle == "port":
                try:
                    opts["port"] = int(val)
                except ValueError as exc:
                    raise ValueError(f"Port invalide : '{val}'.") from exc
            else:
                opts[cle] = val
        elif arg.startswith("--") and "=" in arg:
            nom, val = arg.split("=", 1)
            if nom in ("--host", "--port", "--ocr", "--profile", "--config", "--api-key"):
                if nom == "--port":
                    opts["port"] = int(val)
                else:
                    opts[nom[2:]] = val
            elif nom == "--image":
                opts["images"].append(val)
            elif nom == "--dir":
                opts["dirs"].append(val)
            else:
                return opts, f"Option inconnue : '{nom}'."
        elif arg in ("--image", "-i"):
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                return opts, f"L'option {arg} attend au moins un chemin d'image."
            while i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                i += 1
                opts["images"].append(argv[i])
        elif arg == "--dir":
            opts["dirs"].append(_valeur_suivante(arg))
        elif arg.startswith("-"):
            return opts, f"Argument non reconnu : '{arg}'."
        else:
            opts["images"].append(arg)
        i += 1

    if opts["ocr"]:
        opts["ocr"] = opts["ocr"].strip().lower()
        if opts["ocr"] not in documents.OCR_PROVIDERS:
            return opts, f"Moteur OCR inconnu '{opts['ocr']}'. Choisissez parmi : {', '.join(documents.OCR_PROVIDERS)}."
    return opts, None


def _lancer_serveur(host: str, port: int, config_path: str) -> int:
    """Démarre le serveur FastAPI/uvicorn d'upload d'images."""
    try:
        import uvicorn
    except ImportError:
        print(
            "Erreur : uvicorn n'est pas installé. Lancez : pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 1

    # Vérifie que config.json est lisible avant de démarrer.
    try:
        load_config(config_path)
    except Exception as exc:
        print(f"Erreur de configuration ({config_path}) : {exc}", file=sys.stderr)
        return 1

    print(DISCLAIMER)
    print(f"Interface d'upload d'images disponible sur : http://{host}:{port}/")
    print(f"Documentation de l'API REST (Swagger)     : http://{host}:{port}/docs")
    print("Arrêt du serveur : Ctrl+C")
    uvicorn.run("app:app", host=host, port=port, reload=False)
    return 0


def _collecter_images_cli(images: list[str], dossiers: list[str]) -> list[str]:
    """Regroupe les chemins d'images passés en CLI (fichiers + dossiers)."""
    trouvees: list[str] = []
    for chemin in images:
        chemin_abs = os.path.abspath(os.path.expanduser(chemin))
        if not os.path.isfile(chemin_abs):
            raise FileNotFoundError(f"Image introuvable : {chemin}")
        trouvees.append(chemin_abs)
    for dossier in dossiers:
        dossier_abs = os.path.abspath(os.path.expanduser(dossier))
        trouvees.extend(documents.list_image_files(dossier_abs))
    return trouvees


def main(argv: list[str] | None = None) -> int:
    """Exécute le serveur web (par défaut) ou l'analyse CLI d'images fournies."""
    if argv is None:
        argv = sys.argv[1:]

    load_dotenv_if_present()

    opts, erreur = _parser_arguments(argv)
    if erreur:
        print(f"Erreur : {erreur} Utilisez --help.", file=sys.stderr)
        return 1
    if opts["help"]:
        print_usage()
        return 0

    a_des_images = bool(opts["images"] or opts["dirs"])
    if not a_des_images or opts["serve"]:
        return _lancer_serveur(opts["host"], opts["port"], opts["config"])

    try:
        config = load_config(opts["config"])
    except Exception as exc:
        print(f"Erreur lors du chargement de la configuration : {exc}", file=sys.stderr)
        return 1

    if opts.get("no_pdf"):
        config.setdefault("pdf", {})["enabled"] = False

    try:
        chemins = _collecter_images_cli(opts["images"], opts["dirs"])
    except Exception as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1

    if not chemins:
        print("Erreur : aucune image trouvée à analyser. Indiquez --image ou --dir.", file=sys.stderr)
        return 1

    analyse = analyze_images(
        chemins,
        config,
        profile_id=opts["profile"],
        ocr_provider=opts["ocr"],
        api_key=opts["api-key"],
    )

    print(DISCLAIMER)
    moteur_lu = opts["ocr"] or (config.get("ocr") or {}).get("provider") or "tesseract"
    print(f"Moteur OCR : {moteur_lu} — {len(chemins)} image(s) analysée(s).\n")

    for res in analyse["results"]:
        tr = res.get("text_result") or {}
        print(f"- {res.get('image_name')} -> statut : {res.get('status')} (moteur : {tr.get('provider') or moteur_lu})")
        if res.get("profile_id"):
            print(f"    Profil : {res['profile_id']}")
        nb_champs = len(res.get("extracted_fields") or [])
        print(f"    Champs extraits : {nb_champs}")
        for pb in res.get("issues") or []:
            print(f"    Problème [{pb.get('code')}] : {pb.get('message')}")
        for err in tr.get("errors") or []:
            print(f"    Erreur OCR : {err}")
        for warn in res.get("warnings") or []:
            print(f"    Avertissement : {warn}")
        print()

    summary = analyse["summary"]
    print("Synthèse par statut :")
    by_status = summary.get("by_status", {})
    for statut in ALL_STATUSES:
        print(f"  - {statut} : {by_status.get(statut, 0)}")

    if not opts["no_save"]:
        try:
            sortie = save_results(analyse, config)
            print(f"\nRapports (TXT, PDF LaTeX), CSV, JSON et graphiques enregistrés dans : {sortie['outputs_dir']}")
            for f in sortie["files"]:
                print(f"  - {f}")
        except Exception as exc:
            print(f"Erreur lors de l'enregistrement des rapports : {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
