from __future__ import annotations

import asyncio
from collections import Counter

import pytest
from bson import ObjectId

from app.services import meta_description_draft_refresh
from app.services.apply_v0 import apply_v0_text_suggestion_block_reason
from app.services.meta_description_draft_refresh import (
    apply_meta_description_draft_refresh_changes,
    build_meta_description_fact_pack,
    build_deterministic_meta_candidate,
    build_meta_description_rewrite_prompt,
    generation_readiness,
    refresh_meta_description_drafts,
    refresh_meta_description_drafts_with_llm,
    select_best_meta_description_candidate,
    select_meta_description_variant,
    _repair_short_llm_variant,
    _restore_verified_entity_casing,
    _safe_source_fragment,
)


def test_repair_short_llm_variant_does_not_duplicate_existing_category_context():
    fact_pack = {
        "language": "French",
        "site_name": "Demo Shop",
        "page_type": "product",
        "main_entity": "Batterie Externe Crosscall X-POWER",
        "title": "Batterie Externe Crosscall X-POWER",
        "h1": "Batterie Externe Crosscall X-POWER",
        "url": "https://demo-shop.com/produit/accessoire/power-bank/batterie-externe-crosscall-x-power",
        "current_meta": "",
        "current_draft": "",
        "schema_types": ["Product"],
        "category_path": ["accessoire", "power bank"],
        "safe_topics": ["batterie", "externe", "power", "bank"],
        "safe_entities": ["Batterie Externe Crosscall X-POWER"],
        "safe_source_sentences": ["Batterie externe X-LINK USB pour accessoire power bank."],
        "safe_description_terms": ["batterie", "externe"],
        "allowed_numbers": [],
        "forbidden_entities": [],
        "content_depth": {},
    }
    candidate = (
        "Comparez Batterie Externe Crosscall X-POWER sur Demo Shop : "
        "batterie externe X-LINK USB, rayon power bank."
    )

    assert _repair_short_llm_variant(candidate, fact_pack=fact_pack) is None


def test_refresh_meta_description_drafts_updates_only_weak_drafts(test_env, monkeypatch):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    ready_page_id = str(ObjectId())
    action_id = ObjectId()
    ready_action_id = ObjectId()
    strong_meta = (
        "Consultez Four Electrique Encastrable ARISTON chez Tdiscount : format 66L, finition inox "
        "et elements de comparaison pour ce modele."
    )
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/electromenager/four-electrique-encastrable-ariston",
            "title": "Four Electrique Encastrable ARISTON FA3-530-H-IX-A 66L - Inox | Marketplace Tdiscount",
            "title_length": 91,
            "h1": "Four Electrique Encastrable ARISTON FA3-530-H-IX-A 66L - Inox",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
            "meta_description_length": 0,
            "meta_description_missing": True,
        }
    )
    db["actions"].insert_many(
        [
            {
                "_id": action_id,
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {
                    "current": None,
                    "proposed": "Four Electrique Encastrable ARISTON FA3-530-H-IX-A 66L - Inox - Tdiscount",
                },
            },
            {
                "_id": ready_action_id,
                "project_id": project_id,
                "page_id": ready_page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {"current": None, "proposed": strong_meta},
            },
        ]
    )
    monkeypatch.setattr(
        meta_description_draft_refresh,
        "build_action_payload",
        lambda action_type, features: {"current": None, "proposed": strong_meta},
    )

    dry_run = refresh_meta_description_drafts(project_id=project_id, db=db)
    assert dry_run["mode"] == "dry-run"
    assert dry_run["changed"] == 1
    assert db["actions"].find_one({"_id": action_id})["payload"]["proposed"].endswith("- Tdiscount")

    applied = refresh_meta_description_drafts(project_id=project_id, db=db, apply=True)
    assert applied["changed"] == 1
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["proposed"] == strong_meta
    unchanged = db["actions"].find_one({"_id": ready_action_id})
    assert unchanged["payload"]["proposed"] == strong_meta
    assert db["migration_logs"].count_documents({"project_id": project_id}) == 1


def test_meta_description_quality_gate_rejects_generic_and_unverified_llm_phrases(test_env):
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Decouvrez la selection de GT Store sur Tdiscount, comparez les produits avec les informations "
                "importantes et trouvez votre option ideale."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Barrette Memoire SODIMM 4 Go DDR4 chez Tdiscount : comparez ce modele compatible avec les ports "
                "de type 260 pour votre ordinateur portable."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le salon de jardin SOFPINCE Syphax 5 places noir chez Tdiscount avec sa structure "
                "robuste et facile a monter pour les grandes familles."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Review Sand Table Lamp on Demo Shop: perfect for reading corners, combines linen and brushed "
                "brass with warm lighting for evening spaces."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez les robots de cuisine SRL Robot sur Tdiscount avec des modèles performants et faciles "
                "à utiliser, dans la catégorie robot de cuisine."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le kit de chargement ACME CH13 sur Tdiscount : comprend un chargeur secteur et "
                "des câbles USB, dans la catégorie chargeur cable."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            "Comparez nos modeles d'archives de robots de cuisine pour trouver le votre.",
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le lave-vaisselle Brandt DFH147TX 14 couverts inox chez Tdiscount avec son format, "
                "ses programmes et ses elements de comparaison"
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_title_like"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez notre Barrette Memoire SODIMM 4 Go DDR4 avec ses specifications verifiees, "
                "son contexte de categorie et des reperes utiles pour evaluer ce modele."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Explorez la gamme d'Appareils Photos chez Tdiscount : comparez les modèles et trouvez "
                "l'option qui vous convient le mieux."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le casque micro Logitech USB Noir sur Tdiscount : sensibilit√© 111 dBSPL "
                "et r√©ponse en fr√©quence 100 Hz √† 10 kHz."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le lave-vaisselle Brandt DFH147TX avec ses caracteristiques verifiees, "
                "son contexte de categorie et des reperes utiles pour evaluer ce modele."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le salon de jardin SOFPINCE Syphax 5 places noir avec d autres modeles de mobilier "
                "de jardin, dans la categorie salon de jardin."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez la Barrette Memoire SODIMM 4 Go DDR4 de chez Tdiscount avec autres modeles "
                "pour optimiser votre PC, dans la categorie barrette memoire."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez le cable Enter HDMI BLINDE 3M chez Tdiscount : longueur 3m, blinde pour une "
                "transmission optimale, dans la categorie cables adaptateurs."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez la sortie de clinique pour fille My Baby Love sur Tdiscount : tres pauvre taux parfait "
                "bon moyenne, dans la categorie vetements bebe."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_unverified_claim"
    )
    assert (
        apply_v0_text_suggestion_block_reason(
            (
                "Comparez Robot de cuisine chez Tdiscount : [concrete detail from title] et "
                "[concrete detail from title], avec une formulation claire pour comparer."
            ),
            action_type="UPDATE_META_DESCRIPTION",
        )
        == "meta_description_generic"
    )


def test_meta_description_variant_rejects_page_fact_conflict_between_slug_and_h1(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/informatique/barrette-memoire/barette-memoire-kingfast-ddr4-3200mhz-32gb-sodimm",
        "title": "Barrette Memoire KINGSTON 32Go DDR4 3200 MHz | Marketplace Tdiscount",
        "h1": "Barrette Memoire KINGSTON 32Go DDR4 3200 MHz",
        "page_type": "product",
    }
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez Barrette Memoire KINGSTON 32Go DDR4 3200 MHz chez Tdiscount avec ses "
                "details DDR4, sa capacite 32Go et son format memoire pour comparer ce modele."
            )
        ],
        features=features,
    )

    assert selected is None
    assert rejected[0]["variant"] == (
        "Comparez Barrette Memoire KINGSTON 32Go DDR4 3200 MHz chez Tdiscount avec ses "
        "details DDR4, sa capacite 32Go et son format memoire pour comparer ce modele."
    )
    assert rejected[0]["reason"] == "meta_description_page_fact_conflict"
    assert rejected[0]["gate"] == "page_fact_conflict"
    assert rejected[0]["candidate_score"] == 0.0


def test_meta_description_fact_pack_exposes_forbidden_entities_and_safe_signals(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/informatique/barrette-memoire/barette-memoire-kingfast-ddr4-3200mhz-32gb-sodimm",
        "title": "Barrette Memoire KINGSTON 32Go DDR4 3200 MHz | Marketplace Tdiscount",
        "h1": "Barrette Memoire KINGSTON 32Go DDR4 3200 MHz",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "word_count": 600,
        "h2_count": 3,
    }
    nlp_signals = {
        "topics": [
            {"topic": "barrette"},
            {"topic": "panier"},
            {"topic": "memoire"},
            {"topic": "garantie"},
            {"topic": "option"},
            {"topic": "maison"},
        ],
        "entities": [
            {"text": "KINGSTON", "label": "ORG"},
            {"text": "Ajouter", "label": "ORG"},
            {"text": "Compare SKU : KING-DDR4-32G-3200-SOD", "label": "PRODUCT"},
            {"text": "GT Store Statut", "label": "MISC"},
            {"text": "DT 9.9 DT", "label": "MISC"},
            {"text": "Garantie", "label": "MISC"},
            {"text": "Taux Parfait Bon Moyenne", "label": "MISC"},
            {"text": "Très pauvre", "label": "MISC"},
            {"text": "Name * Email", "label": "MISC"},
            {"text": "Apple iMac", "label": "PRODUCT"},
        ],
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Barrette Memoire KINGSTON 32Go DDR4 3200 MHz - Tdiscount",
        nlp_signals=nlp_signals,
    )
    prompt = build_meta_description_rewrite_prompt(
        features=features,
        current_draft="Barrette Memoire KINGSTON 32Go DDR4 3200 MHz - Tdiscount",
        nlp_signals=nlp_signals,
    )

    assert fact_pack["forbidden_entities"] == ["kingfast"]
    assert "barrette" in fact_pack["safe_topics"]
    assert "garantie" not in fact_pack["safe_topics"]
    assert "option" not in fact_pack["safe_topics"]
    assert "maison" not in fact_pack["safe_topics"]
    assert "KINGSTON" in fact_pack["safe_entities"]
    assert "Compare SKU : KING-DDR4-32G-3200-SOD" not in fact_pack["safe_entities"]
    assert "GT Store Statut" not in fact_pack["safe_entities"]
    assert "DT 9.9 DT" not in fact_pack["safe_entities"]
    assert "Garantie" not in fact_pack["safe_entities"]
    assert "Taux Parfait Bon Moyenne" not in fact_pack["safe_entities"]
    assert "Très pauvre" not in fact_pack["safe_entities"]
    assert "Name * Email" not in fact_pack["safe_entities"]
    assert "Apple iMac" not in fact_pack["safe_entities"]
    assert "Forbidden entities: kingfast" in prompt
    assert "Safe topics: barrette, memoire" in prompt


def test_meta_description_fact_pack_uses_safe_visible_description_terms(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/informatique/clavier-gaming/k100/",
        "title": "Clavier Gaming K100 | Marketplace Tdiscount",
        "h1": "Clavier Gaming K100",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "<p>Clavier mecanique avec retroeclairage RGB et format gaming.</p>"
            "<p>Livraison rapide et prix promo.</p>"
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"] == ["Clavier mecanique avec retroeclairage RGB et format gaming"]
    assert fact_pack["safe_description_terms"] == ["clavier", "mecanique", "retroeclairage", "format", "gaming"]

    safe_pack = build_meta_description_fact_pack(
        features={**features, "cms_visible_description": "<p>Clavier mecanique avec retroeclairage RGB gaming.</p>"},
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    prompt = build_meta_description_rewrite_prompt(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
        fact_pack=safe_pack,
    )

    assert safe_pack["safe_description_terms"] == ["clavier", "mecanique", "retroeclairage", "gaming"]
    assert safe_pack["safe_source_sentences"] == ["Clavier mecanique avec retroeclairage RGB gaming"]
    assert "Safe source sentences: Clavier mecanique avec retroeclairage RGB gaming" in prompt
    assert "Visible description terms: clavier, mecanique, retroeclairage, gaming" in prompt


def test_meta_description_fact_pack_salvages_long_safe_visible_description(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/electromenager/hotte-cuisine/filtre-focus-charbon-hotte-galaxy-60/",
            "title": "Filtre FOCUS à Charbon Pour Hotte Galaxy 60 | Demo Shop",
            "h1": "Filtre FOCUS à Charbon Pour Hotte Galaxy 60",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Filtre FOCUS à Charbon Pour Hotte FOCUS - "
                "Le charbon actif utilisé dans le filtre absorbe les odeurs désagréables générées pendant la cuisson, "
                "grâce auxquelles l’air purifié peut retourner dans la cuisine - "
                "Compatible avec hotte FOCUS: F1000X & GALAXY & F605"
            ),
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["safe_source_sentences"] == [
        "Le charbon actif utilisé dans le filtre absorbe les odeurs désagréables générées pendant la cuisson"
    ]
    assert candidate is not None
    assert "absorbe les odeurs désagréables" in candidate
    assert "Compatible" not in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_fact_pack_extracts_safe_cms_clauses_from_dash_separated_specs(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/electromenager/refrigerateurs/tornado-refrigerator-digital-no-frost-480l-noir/",
        "title": "TORNADO Refrigerator Digital No Frost 480L, NOIR | Marketplace Tdiscount",
        "h1": "TORNADO Refrigerator Digital No Frost 480L, NOIR",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "Réfrigérateur TORNADO – 2 Portes – Système de refroidissement: NoFrost – "
            "Capacité brut: 480 Litres – Couleur: Noir – Garantie: 2 ans"
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["safe_source_sentences"][:3] == [
        "2 Portes",
        "Système de refroidissement: NoFrost",
        "Capacité brut: 480 Litres",
    ]
    assert "Garantie: 2 ans" not in fact_pack["safe_source_sentences"]
    assert "480" in fact_pack["allowed_numbers"]
    assert candidate is not None
    folded_candidate = meta_description_draft_refresh._folded_text(candidate)
    assert folded_candidate.startswith("comparez refrigerateur tornado")
    assert "tornado refrigerator" not in folded_candidate
    assert "2 Portes" in candidate
    assert "No Frost" in candidate
    assert "Rayon : réfrigérateurs" in candidate
    assert "Capacité brut" not in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_fact_pack_splits_no_space_dash_specs(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/tv-image-son/audio/haut-parleur/speaker-celly-pantone-rose/",
            "title": "Haut Parleur Portable CELLY-PANTONE Rose | Demo Shop",
            "h1": "Haut Parleur Portable CELLY-PANTONE Rose",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Haut Parleur Celly Portable Puissance de sortie : 5W Durée de vie de la batterie : "
                "8 heures -Technologie de connectivité : Bluetooth, Auxiliaire"
            ),
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert "Technologie de connectivité : Bluetooth, Auxiliaire" in fact_pack["safe_source_sentences"]
    assert candidate is not None
    assert "Puissance de sortie 5W" in candidate
    assert "Bluetooth et auxiliaire" in candidate
    assert "Haut Parleur Celly Portable Puissance" not in candidate
    assert "Durée de vie. Rayon" not in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_source_sentence_rejects_sensitive_beauty_claims(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/beaute/soin-visage/serum-vitamine-c/",
            "title": "Serum Vitamine C | Demo Shop",
            "h1": "Serum Vitamine C",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Formule éclaircissante et antioxydante sans eau stable pour la peau.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"] == []
    assert build_deterministic_meta_candidate(fact_pack) is None


def test_meta_description_generation_readiness_blocks_sensitive_personal_care_context(test_env):
    features = {
        "url": "https://demo-shop.com/produit/beaute/soin-du-visage/serum-vitamine-c/",
        "title": "Serum Vitamine C | Demo Shop",
        "h1": "Serum Vitamine C",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Serum Vitamine C avec extrait botanique et flacon 30 ml.",
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    readiness = generation_readiness(fact_pack, features=features)

    assert readiness["status"] == "diagnostic_only"
    assert readiness["reasons"] == ["sensitive_personal_care_context"]


def test_meta_description_candidate_rejects_weak_mention_wording(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/accessoire/power-bank/batterie-externe-crosscall-x-power/",
            "title": "Batterie Externe Crosscall X-POWER | Demo Shop",
            "h1": "Batterie Externe Crosscall X-POWER",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Batterie externe X-LINK USB pour accessoire power bank.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    selected, rejected = select_best_meta_description_candidate(
        candidates=[
            {
                "text": (
                    "Consultez la Batterie Externe Crosscall X-POWER sur Demo Shop, "
                    "dans la catégorie power bank et accessoire téléphonie, avec mention X-LINK USB."
                ),
                "source": "llm_rewrite",
                "generation_mode": "deterministic_then_llm_rewrite",
                "uses_source_sentence": True,
            }
        ],
        features={
            "url": "https://demo-shop.com/produit/accessoire/power-bank/batterie-externe-crosscall-x-power/",
            "title": "Batterie Externe Crosscall X-POWER | Demo Shop",
            "h1": "Batterie Externe Crosscall X-POWER",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Batterie externe X-LINK USB pour accessoire power bank.",
        },
        fact_pack=fact_pack,
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_incomplete_or_weak_phrase"


def test_meta_description_source_fragment_strips_risky_claim_words(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/telephonie-tablette/accessoire-telephonie/power-bank/batterie-externe-crosscall-x-power",
        "title": "Batterie Externe Crosscall X-POWER | Marketplace Tdiscount",
        "h1": "Batterie Externe Crosscall X-POWER",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Batterie externe X-LINK / USB Résistant",
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "X-POWER" in candidate
    assert "Résistant" not in candidate
    assert "resistant" not in meta_description_draft_refresh._folded_text(candidate)
    assert "Batterie externe X-LINK USB" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_entity_compaction_preserves_focal_range_models(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/tv-image-son/objectif-canon-ef-24-70mm-f-2-8l-ii-usm/",
            "title": "Objectif CANON EF 24-70mm f/2.8L II USM | Demo Shop",
            "h1": "Objectif CANON EF 24-70mm f/2.8L II USM",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Objectif Canon EF 24-70mm avec moteur autofocus USM annulaire et 9 lamelles de diaphragme.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "EF 24-70mm" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_source_sentence_rejects_marketing_claims(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/tv-image-son/appareils-photos/canon-eos-r6/",
            "title": "Appareil photo hybride Canon EOS R6 Mark II | Demo Shop",
            "h1": "Appareil photo hybride Canon EOS R6 Mark II",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Cet appareil photo hybride offre une polyvalence hors pair pour les amateurs.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"] == []
    assert build_deterministic_meta_candidate(fact_pack) is None


def test_meta_description_product_family_label_avoids_noisy_title_terms(test_env):
    features = {
        "url": "https://demo-shop.com/produit/electromenager/gros-electromenager/plaque-de-cuisson/plaque-5-feux-gaz-90cm-fonte-termocoupl-inox-focus/",
        "title": "Plaque 5 Feux Gaz 90cm Fonte Termocoupl inox FOCUS | Demo Shop",
        "h1": "Plaque 5 Feux Gaz 90cm Fonte Termocoupl inox FOCUS",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "5 brûleurs à gaz, l’un triple couronnes - "
            "Flamme stabilisée - Grilles et chapeaux de brûleurs en fonte"
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    folded_candidate = meta_description_draft_refresh._folded_text(candidate)
    assert folded_candidate.startswith("comparez la plaque de cuisson focus 5 feux gaz 90 cm")
    assert "termocoupl" not in folded_candidate
    assert "bruleurs" in folded_candidate
    assert "rayon : plaque de cuisson" in folded_candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_fact_pack_uses_title_when_h1_is_navigation_label(test_env):
    features = {
        "url": "https://demo-shop.com/produit/electromenager/autre-petit-electromenager/appareil-a-gaufre-donuts-cupcake-pizza/princess-madeleine-maker-lilas/",
        "title": "Machine à Madeleine Princess 132404 | Demo Shop",
        "h1": "Retour à Catégorie",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "Machine à Madeleine Princess 132404 - Puissance : 700 Watts - "
            "Revêtement anti-adhésif - Nombre de madeleines: 6"
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Retour à Catégorie chez Demo Shop : fiche détaillée.",
    )
    readiness = generation_readiness(fact_pack, features=features)
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["main_entity"] == "Machine à Madeleine Princess 132404 | Demo Shop"
    assert readiness["status"] != "diagnostic_only"
    assert "meta_description_entity_mismatch" not in readiness["reasons"]
    assert candidate is not None
    folded_candidate = meta_description_draft_refresh._folded_text(candidate)
    assert "retour a categorie" not in folded_candidate
    assert "autre petit electromenager" in folded_candidate


def test_meta_description_deterministic_candidate_preserves_safe_units(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/electromenager/hygiene-soin-maison/aspirateur/karcher-nettoyeur-haute-pression-oc3/",
        "title": "Nettoyeur Haute Pression KÄRCHER OC3 1.680-000.0 | Marketplace Tdiscount",
        "h1": "Nettoyeur Haute Pression KÄRCHER OC3 1.680-000.0",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "Nettoyeur Haute Pression KÄRCHER OC3 – Débit :2 l/min – "
            "Autonomie de la batterie : 15 min – Durée de recharge: 180 min"
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "2 l/min" in candidate
    assert "Rayon : aspirateur" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_fact_pack_skips_title_only_cms_clauses(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/telephonie-tablette/montre-connectee/accessoire-montre-connectee/bracelet-silicone-colmi-c81-gold/",
        "title": "Bracelet Silicone Colmi C81 GOLD | Marketplace Tdiscount",
        "h1": "Bracelet Silicone Colmi C81 GOLD",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Bracelet Silicone Colmi C81 GOLD",
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"] == []
    assert build_deterministic_meta_candidate(fact_pack) is None


def test_meta_description_title_specs_can_build_deterministic_candidate_without_source_sentence(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/produit/informatique/composants/barrette-memoire/sodimm-adata-premier-8-go-ddr4-3200mhz",
            "title": "Barrette Memoire SO-DIMM ADATA Premier 8 Go DDR4 3200 MHz | Demo Shop",
            "h1": "Barrette Memoire SO-DIMM ADATA Premier 8 Go DDR4 3200 MHz",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["safe_source_sentences"] == []
    assert candidate is not None
    assert "capacité 8 Go" in candidate
    assert "DDR4" in candidate
    assert "fréquence 3200 MHz" in candidate
    assert "Demo Shop" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_title_specs_score_as_reviewable_without_source_sentence(test_env):
    features = {
        "url": "https://demo-shop.com/produit/electromenager/refrigerateurs/tornado-refrigerator-digital-no-frost-480l-noir/",
        "title": "TORNADO Refrigerator Digital No Frost 480L, NOIR | Demo Shop",
        "h1": "TORNADO Refrigerator Digital No Frost 480L, NOIR",
        "html_lang": "fr-FR",
        "page_type": "product",
        "jsonld_types": ["Product"],
        "meta_description": None,
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["safe_source_sentences"] == []
    assert candidate is not None
    selected, rejected = select_best_meta_description_candidate(
        candidates=[
            {
                "text": candidate,
                "source": "deterministic_meta_candidate",
                "generation_mode": "deterministic_title_specs",
                "uses_source_sentence": False,
            }
        ],
        features=features,
        fact_pack=fact_pack,
    )

    assert rejected == []
    assert selected is not None
    assert selected["score"]["score"] >= 0.88
    folded_text = meta_description_draft_refresh._folded_text(selected["text"])
    assert folded_text.startswith("comparez refrigerateur tornado")
    assert "tornado refrigerator" not in folded_text
    assert "No Frost" in selected["text"]
    assert "480 L" in selected["text"]
    assert "electromenager" in meta_description_draft_refresh._folded_text(selected["text"])


def test_meta_description_template_compacts_long_code_like_product_names(test_env):
    features = {
        "url": "https://demo-shop.com/produit/electromenager/refrigerateurs/refrigerateur-hoover-monoporte-inox-350l-nofrost/",
        "title": "Refrigerateur HOOVER MONOPORTE-INOX-350L-NOFROST | Demo Shop",
        "h1": "Refrigerateur HOOVER MONOPORTE-INOX-350L-NOFROST",
        "html_lang": "fr-FR",
        "page_type": "product",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "Systeme de refroidissement: NoFrost. Capacite de refrigerateur: 350 Litres. "
            "Nombre d'etageres refrigerateur: 5."
        ),
        "meta_description": None,
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "MONOPORTE-INOX" not in candidate
    assert "Systeme de refroidissement No Frost" in candidate
    assert "capacite 350 litres" in meta_description_draft_refresh._folded_text(candidate)
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_llm_rewrite_needs_source_sentence_or_title_specs(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez Bracelet Acier Colmi C81 GOLD sur Tdiscount : accessoire de montre connectee en "
                "acier gold, dans le rayon accessoire montre connectee."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/telephonie-tablette/montre-connectee/accessoire-montre-connectee/bracelet-silicone-colmi-c81-gold/",
            "title": "Bracelet Silicone Colmi C81 GOLD | Marketplace Tdiscount",
            "h1": "Bracelet Silicone Colmi C81 GOLD",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_insufficient_source_evidence"
    assert rejected[0]["gate"] == "llm_gate"


def test_meta_description_fact_pack_filters_cross_sell_and_usage_claims(test_env):
    base_features = {
        "url": "https://tdiscount.tn/produit/autres-categories/sante-et-beaute/soin-du-visage/exfoliant-nettoyant/biobalance-cleanser/",
        "title": "BIOBALANCE HELLO CLEAN CLEANSING BALM | Marketplace Tdiscount",
        "h1": "BIOBALANCE HELLO CLEAN CLEANSING BALM",
        "page_type": "product",
        "html_lang": "fr-FR",
        "jsonld_types": ["Product"],
    }

    cross_sell_pack = build_meta_description_fact_pack(
        features={
            **base_features,
            "cms_visible_description": "Nous vous recommandons de l’utiliser avec BioBalance Pure Vitamin C Superserum.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    usage_pack = build_meta_description_fact_pack(
        features={
            **base_features,
            "cms_visible_description": "Appliquez 2 à 3 gouttes de sérum sur une peau propre en évitant le contour des yeux.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    claim_pack = build_meta_description_fact_pack(
        features={
            **base_features,
            "cms_visible_description": "Le rétinol stimule la croissance de nouvelles cellules cutanées et la protection de collagène.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert cross_sell_pack["safe_source_sentences"] == []
    assert usage_pack["safe_source_sentences"] == []
    assert claim_pack["safe_source_sentences"] == []
    assert build_deterministic_meta_candidate(cross_sell_pack) is None
    assert build_deterministic_meta_candidate(usage_pack) is None
    assert build_deterministic_meta_candidate(claim_pack) is None


def test_meta_description_source_fragment_separates_compound_words(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/informatique/composants-informatique/barrette-memoire/barrette-memoire-sodimm-adata-premier-16-go-ddr4-3200mhz",
            "title": "Barrette Memoire SoDIMM ADATA Premier 16 Go DDR4 3200MHz | Marketplace Tdiscount",
            "h1": "Barrette Memoire SoDIMM ADATA Premier 16 Go DDR4 3200MHz",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Barrette Memoire SoDIMM ADATA PremierePour Pc De Portable – "
                "Capacite: 16 Go – Vitesse de l’horloge de la memoire: 3200 MHz"
            ),
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "PremierePour" not in candidate
    assert "Capacité 16 Go" in candidate
    assert "fréquence mémoire 3200 MHz" in candidate


def test_meta_description_source_fragment_preserves_mah_units(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/telephonie-tablette/accessoire-telephonie/power-bank/batterie-externe-crosscall-x-power",
            "title": "Batterie Externe Crosscall X-POWER | Marketplace Tdiscount",
            "h1": "Batterie Externe Crosscall X-POWER",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Batterie externe X-LINK USB avec autonomie 6000mAh et format power bank.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "6000mAh" in candidate
    assert "6000m Ah" not in candidate


def test_meta_description_source_fragment_preserves_capacity_unit(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/product/electromenager/refrigerateurs/refrigerateur-hoover-350l-nofrost",
            "title": "Réfrigérateur HOOVER MONOPORTE-INOX-350L-NOFROST | Demo Shop",
            "h1": "Réfrigérateur HOOVER MONOPORTE-INOX-350L-NOFROST",
            "page_type": "product",
            "html_lang": "fr-FR",
            "site_name": "Demo Shop",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Système de refroidissement: NoFrost – "
                "Capacité de Réfrigérateur: 350 Litres – "
                "Nombre d’étagères réfrigérateur: 5"
            ),
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "Capacité 350 Litres" in candidate
    assert "Capacité de Réfrigérateur 350" not in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_source_fragment_polishes_raw_spec_labels(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/product/office-supplies/officeplast-folder-box-green",
            "title": "Pack 5 Boites de Classement OfficePlast 80mm Vert | Demo Shop",
            "h1": "Pack 5 Boites de Classement OfficePlast 80mm Vert",
            "page_type": "product",
            "html_lang": "fr-FR",
            "site_name": "Demo Shop",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Type Boite de classement Format a classer A4 Epaisseur du dos 80 mm",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "Boite de classement, format A4" in candidate
    assert "80mm" in candidate
    assert "80 mm" not in candidate
    assert "Type Boite" not in candidate


def test_meta_description_source_fragment_trims_bare_measurement_values(test_env):
    fragment = meta_description_draft_refresh._polish_spec_fragment(
        "Boite de classement Format a classer A4 epaisseur du dos 80"
    )

    assert fragment == "Boite de classement, format A4"
    assert "dos 80" not in fragment


def test_meta_description_source_fragment_polishes_program_count(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/product/dishwasher/candy-built-in-dishwasher",
            "title": "Lave vaisselle Candy Semi-encastrable 13 Couverts - Inox | Demo Shop",
            "h1": "Lave vaisselle Candy Semi-encastrable 13 Couverts - Inox",
            "page_type": "product",
            "html_lang": "fr-FR",
            "site_name": "Demo Shop",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Lave vaisselle Candy 9x Programmes et systeme de triple filtre auto-nettoyant",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "9 programmes" in candidate
    assert "9x Programmes" not in candidate


def test_meta_description_source_sentences_reject_foreign_product_identifiers(test_env):
    features = {
        "url": "https://demo-shop.com/product/audio/headphones/bt362-white-headset",
        "title": "BT362 CASQUE Blanc | Demo Shop",
        "h1": "BT362 CASQUE Blanc",
        "page_type": "product",
        "html_lang": "fr-FR",
        "site_name": "Demo Shop",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Casque Micro SBOX Blanc HS-501W, connectivite filaire via USB 2.0.",
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"] == []
    assert (
        meta_description_draft_refresh._source_sentence_rejected_reasons(features)[
            "source_sentence_foreign_identifier"
        ]
        == 1
    )
    assert build_deterministic_meta_candidate(fact_pack) is None


def test_meta_description_source_sentences_allow_safe_interface_acronyms(test_env):
    features = {
        "url": "https://demo-shop.com/product/audio/headphones/bt362-white-headset",
        "title": "BT362 CASQUE Blanc | Demo Shop",
        "h1": "BT362 CASQUE Blanc",
        "page_type": "product",
        "html_lang": "fr-FR",
        "site_name": "Demo Shop",
        "jsonld_types": ["Product"],
        "cms_visible_description": (
            "BT362 casque blanc avec connectivite filaire via USB 2.0, "
            "format casque audio et arceau reglable."
        ),
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    assert fact_pack["safe_source_sentences"]
    assert "USB" in fact_pack["safe_source_sentences"][0]
    assert "source_sentence_foreign_identifier" not in meta_description_draft_refresh._source_sentence_rejected_reasons(
        features
    )


def test_meta_description_rejects_corrupted_french_source_artifacts(test_env):
    features = {
        "url": "https://demo-shop.com/produit/bureautique/calculatrice/calculatrice-canon-ls/",
        "title": "Calculatrice de bureau Canon LS | Demo Shop",
        "h1": "Calculatrice de bureau Canon LS",
        "page_type": "product",
        "html_lang": "fr-FR",
        "site_name": "Demo Shop",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Grand ecran e 12 chiffres avec fonction Taxe. Fonction de correction.",
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = (
        "Consultez Calculatrice de bureau Canon LS sur Demo Shop : Grand ecran e 12 chiffres "
        "avec fonction Taxe. Rayon : calculatrice."
    )
    selected, rejected = select_best_meta_description_candidate(
        candidates=[
            {
                "text": candidate,
                "source": "extractive_candidate",
                "generation_mode": "extractive_source_sentence",
                "uses_source_sentence": True,
            }
        ],
        features=features,
        fact_pack=fact_pack,
    )

    assert selected is None
    assert fact_pack["safe_source_sentences"] == []
    assert (
        meta_description_draft_refresh._source_sentence_rejected_reasons(features)[
            "source_sentence_text_artifact"
        ]
        == 1
    )
    assert rejected[0]["gate_results"]["mojibake"] == "meta_description_mojibake"

    duplicate_selected, duplicate_rejected = select_best_meta_description_candidate(
        candidates=[
            {
                "text": (
                    "Consultez Calculatrice de bureau Canon LS sur Demo Shop : Fonctions Fonctions "
                    "financieres economiques, 12 chiffres. Rayon : calculatrice."
                ),
                "source": "extractive_candidate",
                "generation_mode": "extractive_source_sentence",
                "uses_source_sentence": True,
            }
        ],
        features={**features, "cms_visible_description": "Calculatrice de bureau Canon LS avec 12 chiffres."},
        fact_pack=build_meta_description_fact_pack(
            features={**features, "cms_visible_description": "Calculatrice de bureau Canon LS avec 12 chiffres."},
            current_draft="Details cles ici pour faire un choix eclaire.",
        ),
    )
    assert duplicate_selected is None
    assert duplicate_rejected[0]["gate_results"]["mojibake"] == "meta_description_mojibake"


def test_meta_description_infers_product_type_from_jsonld_without_title_suffix_as_site_name(test_env):
    features = {
        "url": "https://demo-shop.com/products/washable-rug-sand",
        "title": "Sand Washable Rug | Easy-Care Layering For Busy Homes",
        "h1": "Sand Washable Rug",
        "jsonld_types": ["Product", "BreadcrumbList"],
        "cms_visible_description": (
            "Shop the sand washable rug for living rooms and entryways. "
            "It combines low-pile blend with easy-care layering for busy homes."
        ),
    }

    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Missing meta description.",
    )

    assert fact_pack["page_type"] == "product"
    assert fact_pack["site_name"] == "Demo Shop"
    assert fact_pack["category_path"] == []
    assert fact_pack["safe_source_sentences"] == [
        "Shop the sand washable rug for living rooms and entryways",
        "It combines low-pile blend with easy-care layering for busy homes",
    ]
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert candidate.startswith("Compare Sand Washable Rug on Demo Shop for living rooms")
    assert "Category:" not in candidate
    assert "Shop the" not in candidate
    assert ": for " not in candidate
    assert "sand washable rug for" not in candidate.lower()
    assert "with low-pile blend and easy-care layering" in candidate
    assert not candidate.endswith(" for.")
    assert " and," not in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_batch_repetition_caps_same_sentence_skeleton(test_env):
    skeleton_counts: Counter[str] = Counter()
    rejected = []

    for color in ("Sand", "Clay", "Stone", "Olive", "Indigo"):
        features = {
            "url": f"https://demo-shop.com/products/washable-rug-{color.lower()}",
            "title": f"{color} Washable Rug | Demo Shop",
            "h1": f"{color} Washable Rug",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                f"Shop the {color.lower()} washable rug for living rooms and entryways. "
                "It combines low-pile blend with easy-care layering for busy homes."
            ),
        }
        fact_pack = build_meta_description_fact_pack(features=features, current_draft="")
        candidate = build_deterministic_meta_candidate(fact_pack)
        assert candidate is not None
        selected, rejected = select_best_meta_description_candidate(
            candidates=[
                {
                    "text": candidate,
                    "source": "deterministic_meta_candidate",
                    "generation_mode": "deterministic_extract",
                    "uses_source_sentence": True,
                }
            ],
            features=features,
            fact_pack=fact_pack,
            batch_skeleton_counts=skeleton_counts,
        )
        if selected:
            skeleton_counts[meta_description_draft_refresh._candidate_batch_skeleton(selected["text"])] += 1

    assert sum(skeleton_counts.values()) == 4
    assert rejected[-1]["reason"] == "meta_description_batch_repetitive_template"
    assert rejected[-1]["gate"] == "template_repetition"


def test_meta_description_blocks_conflicting_product_and_category_facts(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/impression/photocopieuse/photocopieur-couleur/laser-monochrome-canon/",
        "title": "Photocopieur Laser Monochrome Canon | Marketplace Tdiscount",
        "h1": "Photocopieur Laser Monochrome Canon",
        "html_lang": "fr-FR",
        "page_type": "product",
        "jsonld_types": ["Product"],
        "cms_visible_description": "Impression copie numerisation envoi pour environnement bureautique.",
    }
    fact_pack = build_meta_description_fact_pack(features=features, current_draft="")
    candidate = (
        "Comparez Photocopieur Laser Monochrome Canon sur Tdiscount : "
        "Impression copie numerisation envoi et fonctions bureautiques. "
        "Rayon : photocopieur couleur."
    )

    selected, rejected = select_best_meta_description_candidate(
        candidates=[
            {
                "text": candidate,
                "source": "deterministic_meta_candidate",
                "generation_mode": "deterministic_extract",
                "uses_source_sentence": True,
            }
        ],
        features=features,
        fact_pack=fact_pack,
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_page_fact_conflict"
    assert rejected[0]["gate"] == "page_fact_conflict"


def test_meta_description_normalizes_common_french_display_typos(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/impression/imprimante/imprimante-jet-dencre/imprimante-laser-canon-lbp226dw-monochome/",
            "title": "Imprimante Laser CANON LBP226DW Monochome | Marketplace Tdiscount",
            "h1": "Imprimante Laser CANON LBP226DW Monochome",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Vitesse d'impression 38 ppm, recto verso automatique, ecran LCD.",
        },
        current_draft="",
    )

    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "Monochrome" in candidate
    assert "Monochome" not in candidate
    assert "imprimante jet d'encre" in candidate


def test_meta_description_source_fragment_trims_trailing_connectors(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/onduleur-2/onduleur-apc-line-interactive-450w-800va-avec-prises-schuko",
            "title": "Onduleur APC line-interactive 450W / 800VA avec prises Schuko | Marketplace Tdiscount",
            "h1": "Onduleur APC line-interactive 450W / 800VA avec prises Schuko",
            "page_type": "product",
            "html_lang": "fr-FR",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Onduleur APC line-interactive 450W / 800VA avec prises Schuko – "
                "Format de l’onduleur: Multiprise – Batterie et prises protegees contre les surtensions"
            ),
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )
    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert "avec, dans" not in candidate


def test_meta_description_prompt_uses_two_variant_contract_and_existing_fact_pack(test_env):
    features = {
        "url": "https://tdiscount.tn/produit/audio/casque-gaming/casque-gaming-orion-pro/",
        "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
        "h1": "Casque Gaming Orion Pro",
        "html_lang": "fr-FR",
        "page_type": "product",
        "jsonld_types": ["Product"],
    }
    fact_pack = build_meta_description_fact_pack(
        features=features,
        current_draft="Details cles ici pour faire un choix eclaire.",
        nlp_signals={"topics": [{"topic": "audio"}, {"topic": "gaming"}]},
    )

    prompt = build_meta_description_rewrite_prompt(
        features={**features, "title": "Wrong Title If Rebuilt"},
        current_draft="Details cles ici pour faire un choix eclaire.",
        fact_pack=fact_pack,
    )

    assert '{"variants":["...","..."]}' in prompt
    assert '{"variants":["...","...","..."]}' not in prompt
    assert "Casque Gaming Orion Pro" in prompt
    assert "Wrong Title If Rebuilt" not in prompt


def test_meta_description_deterministic_candidate_is_safe_and_factual(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/electromenager/lave-vaisselle/lave-vaisselle-ariston-15-couverts-inox/",
            "title": "Lave Vaisselle ARISTON 15 Couverts - Inox | Marketplace Tdiscount",
            "h1": "Lave Vaisselle ARISTON 15 Couverts - Inox",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Lave vaisselle Ariston inox avec format 15 couverts pour la categorie lave-vaisselle.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
        nlp_signals={"topics": [{"topic": "lave"}, {"topic": "vaisselle"}, {"topic": "inox"}]},
    )

    candidate = build_deterministic_meta_candidate(fact_pack)

    assert candidate is not None
    assert candidate.startswith("Comparez Lave Vaisselle ARISTON")
    assert "Rayon : lave-vaisselle" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_deterministic_candidate_uses_current_site_name(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://electro-mbh.tn/produit/electromenager/refrigerateurs/refrigerateur-alpha-480l/",
            "title": "Réfrigérateur Alpha 480L | Electro MBH",
            "h1": "Réfrigérateur Alpha 480L",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "cms_visible_description": "Réfrigérateur Alpha 480L avec 2 portes, froid No Frost et capacité 480 litres.",
        },
        current_draft="Details cles ici pour faire un choix eclaire.",
    )

    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["site_name"] == "Electro MBH"
    assert candidate is not None
    assert "Electro MBH" in candidate
    assert "Tdiscount" not in candidate
    assert "Rayon : réfrigérateurs" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_deterministic_candidate_supports_english_sites(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://demo-shop.com/product/audio/headphones/orion-pro/",
            "title": "Orion Pro Gaming Headset | Demo Shop",
            "h1": "Orion Pro Gaming Headset",
            "html_lang": "en-US",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Wired audio headset with detachable microphone and adjustable headband."
            ),
        },
        current_draft="Key details here to make an informed choice.",
    )

    candidate = build_deterministic_meta_candidate(fact_pack)

    assert fact_pack["site_name"] == "Demo Shop"
    assert candidate is not None
    assert candidate.startswith("Compare Orion Pro Gaming Headset on Demo Shop")
    assert "Category: headphones" in candidate
    assert apply_v0_text_suggestion_block_reason(candidate, action_type="UPDATE_META_DESCRIPTION") is None


def test_meta_description_generation_readiness_separates_llm_from_diagnostic(test_env):
    strong_features = {
        "url": "https://tdiscount.tn/produit/audio/casque-gaming/casque-gaming-orion-pro/",
        "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
        "h1": "Casque Gaming Orion Pro",
        "html_lang": "fr-FR",
        "page_type": "product",
        "jsonld_types": ["Product"],
    }
    strong_pack = build_meta_description_fact_pack(
        features=strong_features,
        current_draft="Details cles ici pour faire un choix eclaire.",
        nlp_signals={"topics": [{"topic": "audio"}, {"topic": "gaming"}], "entities": [{"text": "Orion", "label": "PRODUCT"}]},
    )
    weak_features = {
        "url": "https://tdiscount.tn/store/tdiscount",
        "title": "Our Press | Marketplace Tdiscount",
        "h1": "GT Store",
        "page_type": "category",
    }
    weak_pack = build_meta_description_fact_pack(features=weak_features, current_draft="Weak draft.")

    assert generation_readiness(strong_pack, features=strong_features)["status"] == "llm_eligible"
    weak_readiness = generation_readiness(weak_pack, features=weak_features)
    assert weak_readiness["status"] == "diagnostic_only"
    assert "meta_description_unsupported_page_context" in weak_readiness["reasons"]


def test_meta_description_variant_rejects_vendor_store_pages(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez GT Store chez Tdiscount avec ses informations de boutique, ses reperes de categorie "
                "et les details utiles pour evaluer cette page."
            )
        ],
        features={
            "url": "https://tdiscount.tn/store/tdiscount",
            "title": "Our Press | Marketplace Tdiscount",
            "h1": "GT Store",
            "page_type": "category",
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_unsupported_page_context"


def test_meta_description_variant_rejects_return_to_category_product_entity(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Consultez Machine a Madeleine Princess sur Tdiscount : madeleine, machine et princess, "
                "dans la catégorie appareil a gaufre donuts cupcake pizza."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/electromenager/appareil-a-gaufre/princess-madeleine-maker-lilas",
            "title": "Retour à Catégorie | Marketplace Tdiscount",
            "h1": "Retour à Catégorie",
            "page_type": "product",
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_entity_mismatch"
    assert rejected[0]["gate"] == "page_fact_conflict"


def test_meta_description_variant_rejects_new_numeric_claims(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez le lave-vaisselle Focus Smart-1015 15 couverts en inox sur Tdiscount avec "
                "une capacite de 6 kg et un niveau sonore de 48 dB."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/electromenager/lave-vaisselle/lave-vaisselle-inverter-focus-smart-1015-15-couverts-dark-inox",
            "title": "Lave Vaisselle Inverter FOCUS SMART-1015 15 Couverts - Dark Inox",
            "h1": "Lave Vaisselle Inverter FOCUS SMART-1015 15 Couverts - Dark Inox",
            "page_type": "product",
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_unverified_numeric_fact"


def test_meta_description_variant_rejects_reused_number_with_new_context(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez le lave-vaisselle Brandt DFH147TX 14 couverts inox chez Tdiscount avec "
                "sa finition inox et ses 14 programmes, dans la categorie lave vaisselle."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/electromenager/lave-vaisselle/lave-vaisselle-brandt-dfh147tx-14-couverts-inox",
            "title": "Lave Vaisselle BRANDT DFH147TX 14 couverts - Inox",
            "h1": "Lave Vaisselle BRANDT DFH147TX 14 couverts - Inox",
            "page_type": "product",
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_unverified_numeric_context"


def test_meta_description_variant_rejects_composed_code_not_seen_in_page(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez la sortie de clinique pour fille DRI-6 sur Tdiscount : vêtements et accessoires pour "
                "bébé, dans la catégorie vêtements bébé."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/vetements-et-accessoires/vetements-bebe/sortie-de-clinique-pour-fille-6",
            "title": "sortie de clinique pour fille",
            "h1": "sortie de clinique pour fille",
            "page_type": "product",
        },
    )

    assert selected is None
    assert rejected[0]["reason"] == "meta_description_unverified_code_fact"
    assert rejected[0]["gate"] == "code_context"


def test_meta_description_short_variant_repair_keeps_french_category_label(test_env):
    selected, rejected = select_meta_description_variant(
        variants=[
            (
                "Comparez le Casque Gaming Orion Pro chez Tdiscount avec son format casque, "
                "son usage audio et ses reperes gaming."
            )
        ],
        features={
            "url": "https://tdiscount.tn/produit/audio/casque-gaming/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "cms_visible_description": "Casque Gaming Orion Pro format casque, usage audio et reperes gaming.",
        },
    )

    assert rejected == []
    assert selected is not None
    assert "Rayon : casque gaming" in selected


def test_meta_description_source_fragment_does_not_keep_label_without_value(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://tdiscount.tn/produit/electromenager/hygiene-soin-maison/aspirateur/karcher-oc3/",
            "title": "Nettoyeur Haute Pression KÄRCHER OC3 | Marketplace Tdiscount",
            "h1": "Nettoyeur Haute Pression KÄRCHER OC3",
            "html_lang": "fr-FR",
            "page_type": "product",
        },
        current_draft="",
    )
    fragment = _safe_source_fragment(
        [
            "Débit :2 l/min",
            "Autonomie de la batterie : 15 min",
            "Durée de recharge de la batterie 180 min, Filtre à eau intégré",
        ],
        max_words=12,
        max_chars=72,
        fact_pack=fact_pack,
    )

    assert "Débit 2 l/min" in fragment
    assert "Autonomie de la batterie 15 min" in fragment
    assert "Durée de recharge" not in fragment


def test_meta_description_candidate_restores_verified_brand_casing(test_env):
    fact_pack = build_meta_description_fact_pack(
        features={
            "url": "https://example.com/produit/electromenager/gros-electromenager/plaque-de-cuisson/plaque-5-feux-focus/",
            "title": "Plaque 5 Feux Gaz 90cm Fonte Termocoupl inox focus",
            "h1": "Plaque 5 Feux Gaz 90cm Fonte Termocoupl inox focus",
            "html_lang": "fr-FR",
            "page_type": "product",
            "cms_visible_description": "5 brûleurs à gaz, l’un triple couronnes. Flamme stabilisée.",
        },
        current_draft="",
        nlp_signals={"entities": [{"text": "FOCUS", "label": "ORG"}]},
    )

    candidate = _restore_verified_entity_casing(
        "Plaque 5 Feux Gaz 90cm Fonte Termocoupl inox focus",
        fact_pack,
    )

    assert "FOCUS" in candidate


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_uses_nlp_signals_in_fact_pack(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "panier"}, {"topic": "gaming"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}, {"text": "Marketplace", "label": "ORG"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )

    async def fake_generator(prompt: str) -> str:
        assert "Safe topics: audio, gaming" in prompt
        assert "Safe entities: Orion" in prompt
        return """{"variants": []}"""

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        generator=fake_generator,
    )

    assert report["changed"] == 0
    assert report["llm_rejected"] == 1
    assert report["rejected_samples"][0]["fact_pack_summary"]["safe_topics"] == ["audio", "gaming"]
    assert report["rejected_samples"][0]["fact_pack_summary"]["safe_entities"] == ["Orion"]


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_respects_attempt_budget(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    action_ids: list[ObjectId] = []
    for index in range(2):
        page_id = str(ObjectId())
        action_id = ObjectId()
        action_ids.append(action_id)
        db["page_features"].insert_one(
            {
                "project_id": project_id,
                "page_id": page_id,
                "url": f"https://tdiscount.tn/produit/audio/casque-gaming-orion-pro-{index}/",
                "title": f"Casque Gaming Orion Pro {index} | Marketplace Tdiscount",
                "h1": f"Casque Gaming Orion Pro {index}",
                "html_lang": "fr-FR",
                "page_type": "product",
                "jsonld_types": ["Product"],
                "meta_description": None,
            }
        )
        db["nlp_signals_latest"].insert_one(
            {
                "project_id": project_id,
                "page_id": page_id,
                "topics": [{"topic": "audio"}, {"topic": "gaming"}],
                "entities": [{"text": "Orion", "label": "PRODUCT"}],
            }
        )
        db["actions"].insert_one(
            {
                "_id": action_id,
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
            }
        )

    calls = 0

    async def fake_generator(prompt: str) -> str:
        nonlocal calls
        calls += 1
        return """{"variants": []}"""

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        generator=fake_generator,
        limit=2,
        max_llm_attempts=1,
    )

    assert calls == 1
    assert report["llm_attempted"] == 1
    assert report["llm_skipped_due_to_attempt_limit"] == 1
    assert report["llm_budget_exhausted"] is True
    assert report["llm_skipped_reasons"]["max_llm_attempts_reached"] == 1
    assert report["rejected_reasons_by_gate"]["llm_budget"]["max_llm_attempts_reached"] == 1


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_times_out_slow_calls(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )

    async def slow_generator(prompt: str) -> str:
        await asyncio.sleep(1)
        return """{"variants": []}"""

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        generator=slow_generator,
        llm_timeout_seconds=0.001,
    )

    assert report["llm_attempted"] == 1
    assert report["llm_errors"] == 1
    assert report["llm_timeout"] == 1
    assert report["rejected_reasons_by_gate"]["llm_error"]["llm_timeout"] == 1


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_skips_strong_local_candidate(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://demo-shop.com/produit/audio/casque-gaming/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Demo Shop",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "word_count": 300,
            "cms_visible_description": "Format audio filaire avec micro amovible et arceau reglable pour sessions gaming.",
            "meta_description": None,
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )
    calls = 0

    async def fake_generator(prompt: str) -> str:
        nonlocal calls
        calls += 1
        return """{"variants": []}"""

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        apply=True,
        generator=fake_generator,
    )

    assert calls == 0
    assert report["changed"] == 1
    assert report["llm_attempted"] == 0
    assert report["llm_skipped_reasons"]["deterministic_candidate_passed"] == 1
    assert report["samples"][0]["selected_candidate_score"] >= 0.90
    assert report["samples"][0]["selected_candidate_gate_status"] == "passed"
    assert report["samples"][0]["candidate_pool_counts"]["valid_candidates_count"] >= 1
    assert report["accepted_by_automatic_gates"] == 1
    assert "accepted_without_hallucination" not in report


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_updates_only_valid_grounded_variants(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "word_count": 300,
            "cms_visible_description": "Format casque audio filaire avec micro amovible et arceau reglable pour sessions gaming.",
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}, {"topic": "casque"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )

    async def fake_generator(prompt: str) -> str:
        assert "Casque Gaming Orion Pro" in prompt
        return """
        {
          "variants": [
            "Details cles ici pour faire un choix eclaire avec les informations importantes du produit chez Tdiscount.",
            "Casque Gaming Orion Pro chez Tdiscount : comparez ce modele audio, son format casque avec micro et arceau reglable.",
            "Casque Gaming Orion Pro disponible au meilleur prix avec livraison rapide, garantie complete et avis clients verifies chez Tdiscount."
          ]
        }
        """

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        apply=True,
        generator=fake_generator,
    )

    assert report["changed"] == 1
    assert report["llm_rejected"] == 0
    assert report["best_valid_candidate_selected"] == 1
    assert (
        report["extractive_selected"]
        + report["deterministic_selected"]
        + report["llm_rewrite_selected"]
        == report["best_valid_candidate_selected"]
    )
    assert report["samples"][0]["candidate_score"] >= 0.88
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["generation_source"] in {"extractive_candidate", "deterministic_meta_candidate", "llm_rewrite"}
    assert "Casque Gaming Orion Pro" in updated["payload"]["proposed"]
    assert db["migration_logs"].count_documents({"project_id": project_id}) == 1


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_rejects_ungrounded_variants(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    original = "Informations importantes pour faire un choix eclaire."
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "word_count": 300,
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}, {"topic": "casque"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": original},
        }
    )

    async def fake_generator(prompt: str) -> str:
        _ = prompt
        return """
        {
          "variants": [
            "Parcourez la selection audio chez Tdiscount avec des informations produit claires pour comparer les modeles avant achat."
          ]
        }
        """

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        apply=True,
        generator=fake_generator,
    )

    assert report["changed"] == 0
    assert report["llm_rejected"] == 1
    assert report["rejected_reasons"]["meta_description_missing_page_anchor"] == 1
    assert report["rejected_reasons_by_gate"]["grounding"]["meta_description_missing_page_anchor"] == 1
    assert report["rejected_samples"][0]["action_id"] == str(action_id)
    assert report["rejected_samples"][0]["rejected_variants"][0]["reason"] == "meta_description_missing_page_anchor"
    assert report["rejected_samples"][0]["rejected_variants"][0]["gate"] == "grounding"
    assert report["rejected_samples"][0]["fact_pack_summary"]["main_entity"] == "Casque Gaming Orion Pro"
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["proposed"] == original


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_skips_when_provider_is_not_configured(test_env, monkeypatch):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )
    monkeypatch.setattr(meta_description_draft_refresh, "get_llm_config", lambda: None)

    report = await refresh_meta_description_drafts_with_llm(project_id=project_id, db=db)

    assert report["llm_configured"] is False
    assert report["eligible_weak"] == 1
    assert report["llm_skipped"] == 1
    assert report["llm_skipped_reasons"]["llm_provider_not_configured"] == 1
    assert report["changed"] == 0
    assert report["deterministic_selected"] == 0


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_reports_quality_score_and_trace(test_env, monkeypatch):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/audio/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Marketplace Tdiscount",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "word_count": 300,
            "cms_visible_description": "Format audio filaire avec micro amovible et arceau reglable pour sessions gaming.",
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}, {"topic": "casque"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": "Details cles ici pour faire un choix eclaire."},
        }
    )
    monkeypatch.setattr(meta_description_draft_refresh, "get_llm_config", lambda: None)

    report = await refresh_meta_description_drafts_with_llm(
        project_id=project_id,
        db=db,
        apply=True,
    )

    assert report["changed"] == 1
    assert report["with_safe_source_sentence"] == 1
    assert report["with_cms_visible_description"] == 1
    assert report["best_valid_candidate_selected"] == 1
    assert report["samples"][0]["candidate_score"] >= 0.72
    assert report["samples"][0]["gate_results"]["apply_v0"] is None
    assert report["samples"][0]["generation_source"] in {"extractive_candidate", "deterministic_meta_candidate"}
    assert report["change_traces"][0]["refresh_run_id"] == report["refresh_run_id"]
    assert report["change_traces"][0]["before_draft"] == "Details cles ici pour faire un choix eclaire."
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["candidate_score"] >= 0.72
    migration_log = db["migration_logs"].find_one({"project_id": project_id})
    assert migration_log["refresh_run_id"] == report["refresh_run_id"]
    assert migration_log["changes"][0]["candidate_score"] >= 0.72


@pytest.mark.anyio
async def test_apply_meta_description_refresh_changes_revalidates_reviewed_dry_run_trace(test_env, monkeypatch):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    original = "Details cles ici pour faire un choix eclaire."
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://demo-shop.com/produit/audio/casque-gaming/casque-gaming-orion-pro/",
            "title": "Casque Gaming Orion Pro | Demo Shop",
            "h1": "Casque Gaming Orion Pro",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "word_count": 300,
            "cms_visible_description": "Format audio filaire avec micro amovible et arceau reglable pour sessions gaming.",
            "meta_description": None,
        }
    )
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "topics": [{"topic": "audio"}, {"topic": "gaming"}, {"topic": "casque"}],
            "entities": [{"text": "Orion", "label": "PRODUCT"}],
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"current": None, "proposed": original},
        }
    )
    monkeypatch.setattr(meta_description_draft_refresh, "get_llm_config", lambda: None)

    dry_run = await refresh_meta_description_drafts_with_llm(project_id=project_id, db=db)
    reviewed_text = dry_run["change_traces"][0]["after_draft"]

    apply_report = apply_meta_description_draft_refresh_changes(
        project_id=project_id,
        db=db,
        apply=True,
        changes=dry_run["change_traces"],
    )

    assert apply_report["mode"] == "apply-report"
    assert apply_report["applied"] == 1
    assert apply_report["skipped"] == 0
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["proposed"] == reviewed_text
    assert updated["payload"]["generation_version"] == meta_description_draft_refresh.LLM_REFRESH_VERSION
    assert updated["payload"]["candidate_score"] >= 0.72
    migration_log = db["migration_logs"].find_one({"project_id": project_id, "mode": "apply-report"})
    assert migration_log["changes"][0]["after_draft"] == reviewed_text


@pytest.mark.anyio
async def test_refresh_meta_description_drafts_with_llm_repolishes_old_generated_strong_drafts(test_env, monkeypatch):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    old_generated = (
        "Consultez Nettoyeur Haute Pression KARCHER OC3 1.680-000.0 sur Tdiscount : "
        "Debit 2 l/min, Autonomie de la batterie 15 min, dans la categorie aspirateur."
    )
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/electromenager/hygiene-soin-maison/aspirateur/karcher-nettoyeur-haute-pression-oc3/",
            "title": "Nettoyeur Haute Pression KARCHER OC3 1.680-000.0 | Marketplace Tdiscount",
            "h1": "Nettoyeur Haute Pression KARCHER OC3 1.680-000.0",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "cms_visible_description": (
                "Nettoyeur Haute Pression KARCHER OC3 - Debit :2 l/min - "
                "Autonomie de la batterie : 15 min - Duree de recharge: 180 min"
            ),
            "meta_description": None,
        }
    )
    db["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {
                "current": None,
                "proposed": old_generated,
                "generation_source": "extractive_candidate",
                "generation_version": "meta_description_llm_rewrite_2026_05_20",
            },
        }
    )
    monkeypatch.setattr(meta_description_draft_refresh, "get_llm_config", lambda: None)

    report = await refresh_meta_description_drafts_with_llm(project_id=project_id, db=db, apply=True)

    assert report["changed"] == 1
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["proposed"] != old_generated
    assert "Rayon : aspirateur" in updated["payload"]["proposed"]
    assert updated["payload"]["generation_version"] == meta_description_draft_refresh.LLM_REFRESH_VERSION
