from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from bson import ObjectId

from app.services.execution_engine import (
    ExecutionEngine,
    STATUS_APPLIED,
    STATUS_APPLY_FAILED,
    STATUS_DRY_RUN_OK,
    STATUS_SCHEDULED,
    STATUS_ROLLED_BACK,
    STATUS_ROLLBACK_CONFLICT,
    STATUS_SKIPPED_UNSUPPORTED,
)
from app.services.apply_v0 import (
    COLLECTION_APPLY_V0_APPROVALS,
    APPLY_V0_TAXONOMY_META_BLOCK_REASON,
    META_DESCRIPTION_REASON_ENTITY_MISMATCH,
    META_DESCRIPTION_REASON_GENERIC,
    META_DESCRIPTION_REASON_UNVERIFIED_CLAIM,
    apply_v0_text_suggestion_block_reason,
    approve_apply_v0_dry_run,
    compute_apply_v0_action_fingerprint,
    remove_apply_v0_dry_run_approval,
    strong_apply_v0_text_suggestion,
)
from app.services.audit_engine import ENGINE_VERSION
from app.services.mongo import close_client, get_db


class _FakeCmsClient:
    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
        self.media: dict[str, dict] = {}
        self.faq_state: dict[tuple[str, str], dict] = {}
        self.companion_seo_state: dict[tuple[str, str], dict] = {}
        self.fail_next_update = False
        self.update_calls = 0
        self.companion_seo_update_calls = 0
        self._tick = 0

    def add_resource(self, *, resource_type: str, resource_id: str, title: str = "Old", content: str = "Old", excerpt: str = "Old") -> None:
        self.resources[(resource_type, resource_id)] = {
            "id": int(resource_id),
            "title": {"rendered": title},
            "content": {"rendered": content},
            "excerpt": {"rendered": excerpt},
            "meta": {},
            "modified_gmt": "2026-02-01T10:00:00+00:00",
        }

    def add_media(self, *, media_id: str, source_url: str, alt_text: str = "") -> None:
        self.media[str(media_id)] = {
            "id": int(media_id),
            "source_url": source_url,
            "alt_text": alt_text,
        }

    async def get_resource(self, resource_type: str, resource_id: str) -> dict:
        return copy.deepcopy(self.resources[(resource_type, resource_id)])

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        self.update_calls += 1
        if self.fail_next_update:
            self.fail_next_update = False
            raise RuntimeError("CMS update failed")

        resource = self.resources[(resource_type, resource_id)]
        if "title" in payload:
            resource["title"] = {"rendered": str(payload["title"])}
        if "content" in payload:
            resource["content"] = {"rendered": str(payload["content"])}
        if "excerpt" in payload:
            resource["excerpt"] = {"rendered": str(payload["excerpt"])}
        if "meta" in payload and isinstance(payload["meta"], dict):
            resource.setdefault("meta", {}).update(payload["meta"])
        self._tick += 1
        resource["modified_gmt"] = f"2026-02-01T10:00:{self._tick:02d}+00:00"
        return copy.deepcopy(resource)

    async def get_media(self, media_id: int) -> dict:
        return copy.deepcopy(self.media[str(media_id)])

    async def find_media_by_source_url(self, source_url: str) -> dict | None:
        for item in self.media.values():
            if item["source_url"] == source_url:
                return copy.deepcopy(item)
        return None

    async def update_media_alt_text(self, media_id: int, alt_text: str) -> dict:
        media = self.media[str(media_id)]
        media["alt_text"] = alt_text
        return copy.deepcopy(media)

    async def get_companion_faq(self, resource_type: str, resource_id: str) -> dict:
        return copy.deepcopy(
            self.faq_state.get(
                (resource_type, resource_id),
                {"enabled": False, "faq_candidates": [], "jsonld": None, "summary": "", "updated_at": None},
            )
)
    async def upsert_companion_faq(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        state = {
            "enabled": bool(payload.get("enabled")),
            "faq_candidates": copy.deepcopy(list(payload.get("faq_candidates") or [])),
            "jsonld": copy.deepcopy(payload.get("jsonld")),
            "summary": str(payload.get("summary") or ""),
            "updated_at": "2026-02-01T10:30:00+00:00",
            "source": copy.deepcopy(payload.get("source") or {}),
        }
        self.faq_state[(resource_type, resource_id)] = copy.deepcopy(state)
        return copy.deepcopy(state)

    async def delete_companion_faq(self, resource_type: str, resource_id: str) -> dict:
        state = {
            "enabled": False,
            "faq_candidates": [],
            "jsonld": None,
            "summary": "",
            "updated_at": "2026-02-01T10:40:00+00:00",
            "source": {},
        }
        self.faq_state[(resource_type, resource_id)] = copy.deepcopy(state)
        return copy.deepcopy(state)

    async def get_companion_seo(self, resource_type: str, resource_id: str) -> dict:
        return copy.deepcopy(
            self.companion_seo_state.get(
                (resource_type, resource_id),
                {"seo_title": "", "meta_description": "", "updated_at": None},
            )
        )

    async def update_companion_seo(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        self.companion_seo_update_calls += 1
        state = await self.get_companion_seo(resource_type, resource_id)
        if "seo_title" in payload:
            state["seo_title"] = str(payload["seo_title"] or "")
        if "meta_description" in payload:
            state["meta_description"] = str(payload["meta_description"] or "")
        state["updated_at"] = "2026-02-01T10:45:00+00:00"
        self.companion_seo_state[(resource_type, resource_id)] = copy.deepcopy(state)
        return copy.deepcopy(state)


class _PostUpdateReadFailureCmsClient(_FakeCmsClient):
    def __init__(self) -> None:
        super().__init__()
        self.fail_after_update_read = False

    async def get_resource(self, resource_type: str, resource_id: str) -> dict:
        if self.fail_after_update_read:
            self.fail_after_update_read = False
            raise RuntimeError("CMS read-after-write failed")
        return await super().get_resource(resource_type, resource_id)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        result = await super().update_resource(resource_type, resource_id, payload)
        self.fail_after_update_read = True
        return result


VALID_APPLY_V0_META = (
    "Consultez Casque Gaming Orion Pro sur Tdiscount : format audio filaire, micro integre "
    "et categorie casque pour comparer ce modele."
)
VALID_APPLY_V0_CATEGORY_META = (
    "Consultez la categorie lave-vaisselle sur Tdiscount : modeles 13 couverts, formats "
    "encastrables et reperes pour comparer avant achat."
)
VALID_APPLY_V0_KARCHER_META = (
    "Consultez Nettoyeur Haute Pression Karcher sur Tdiscount : debit 2 l/min, autonomie "
    "15 min et categorie aspirateur pour comparer."
)


@pytest.fixture(autouse=True)
def _clean_execution_collections(test_env):
    close_client()
    db = get_db()
    db["actions"].delete_many({})
    db["cms_page_mappings"].delete_many({})
    db["cms_connections"].delete_many({})
    db["action_executions"].delete_many({})
    db[COLLECTION_APPLY_V0_APPROVALS].delete_many({})
    yield


def _insert_mapping(*, project_id: str, page_id: str, resource_type: str = "page", resource_id: str = "101"):
    now = datetime.now(timezone.utc)
    db = get_db()
    db["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/page",
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": resource_id,
            "cms_resource_slug": "page",
            "cms_title": "Page",
            "sync_status": "SYNCED",
            "created_at": now,
            "updated_at": now,
        }
    )


def _insert_wordpress_connection(
    *,
    project_id: str,
    user_id: str | None = None,
    companion_version: str = "0.2.1",
    companion_capabilities: list[str] | None = None,
    seo_provider: str = "yoast",
) -> None:
    now = datetime.now(timezone.utc)
    db = get_db()
    db["cms_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "user_id": user_id or str(ObjectId()),
            "cms_type": "wordpress",
            "status": "CONNECTED",
            "seo_provider": seo_provider,
            "companion_installed": True,
            "companion_compatible": True,
            "companion_version": companion_version,
            "companion_capabilities": companion_capabilities
            or ["companion_seo_read", "companion_meta_description_write"],
            "created_at": now,
            "updated_at": now,
        }
    )


def _insert_action(
    *,
    project_id: str,
    page_id: str,
    action_type: str = "UPDATE_TITLE",
    status: str = "APPROVED",
    proposed: str = "Better Title",
    needs_reaudit: bool = False,
    engine_version: str | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    db = get_db()
    oid = ObjectId()
    db["actions"].insert_one(
        {
            "_id": oid,
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/page",
            "type": action_type,
            "status": status,
            "payload": {"current": "Old", "proposed": proposed},
            "needs_reaudit": needs_reaudit,
            "engine_version": engine_version or ENGINE_VERSION,
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(oid)


def _build_engine(
    *,
    project_id: str,
    user_id: str,
    cms_client: _FakeCmsClient,
    companion_installed: bool = False,
    companion_compatible: bool = False,
    companion_version: str | None = None,
    companion_capabilities: list[str] | None = None,
    seo_provider: str = "unknown",
) -> ExecutionEngine:
    return ExecutionEngine(
        project_id=project_id,
        user_id=user_id,
        cms_client=cms_client,
        cms_type="wordpress",
        cms_connection={
            "companion_installed": companion_installed,
            "companion_compatible": companion_compatible,
            "companion_version": (companion_version or "0.2.1") if companion_installed else None,
            "companion_capabilities": companion_capabilities or [],
            "seo_provider": seo_provider,
        },
    )


def test_apply_v0_meta_description_gate_rejects_title_like_text():
    assert not strong_apply_v0_text_suggestion(
        "Stylo à Bille Schneider Lisse Vizz M - Tdiscount",
        action_type="UPDATE_META_DESCRIPTION",
    )


def test_apply_v0_meta_description_gate_accepts_useful_commerce_summary():
    assert strong_apply_v0_text_suggestion(
        "Consultez Casque Micro Logitech USB Noir chez Tdiscount avec les caracteristiques essentielles pour choisir un accessoire adapte.",
        action_type="UPDATE_META_DESCRIPTION",
    )


def test_apply_v0_meta_description_gate_accepts_buying_advice_summary():
    assert strong_apply_v0_text_suggestion(
        VALID_APPLY_V0_KARCHER_META,
        action_type="UPDATE_META_DESCRIPTION",
    )


def test_apply_v0_meta_description_gate_rejects_generic_filler():
    text = "Comparez ce produit chez Tdiscount et verifiez les informations importantes avant votre choix."

    assert apply_v0_text_suggestion_block_reason(
        text,
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_GENERIC


def test_apply_v0_meta_description_gate_rejects_unverified_claims():
    text = "Consultez Calculatrice Casio chez Tdiscount avec avis, prix et disponibilite pour choisir en confiance."

    assert apply_v0_text_suggestion_block_reason(
        text,
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_UNVERIFIED_CLAIM


def test_apply_v0_meta_description_gate_rejects_page_filler_and_unverified_popularity():
    assert apply_v0_text_suggestion_block_reason(
        "Notre page de produit revele les details complets du Refrigerateur Tornado NoFrost 480L, un choix populaire dans l'electromenager.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_UNVERIFIED_CLAIM

    assert apply_v0_text_suggestion_block_reason(
        "Filtre FOCUS a charbon pour hotte Galaxy 60 chez Tdiscount avec une attention particuliere aux caracteristiques techniques.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_GENERIC

    assert apply_v0_text_suggestion_block_reason(
        "Sur la page du Refrigerateur Tornado NoFrost 480L - NOIR, vous trouverez toutes les caracteristiques techniques du modele.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_GENERIC

    assert apply_v0_text_suggestion_block_reason(
        "Consultez la fiche produit pour plus d'informations sur le Filtre FOCUS a Charbon Pour Hotte Galaxy 60.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_GENERIC

    assert apply_v0_text_suggestion_block_reason(
        "Comparateur de filtres a charbon pour hotte : analysez les specifications du Filtre FOCUS a Charbon Pour Hotte Galaxy 60.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_GENERIC

    assert apply_v0_text_suggestion_block_reason(
        "Le filtre FOCUS a charbon pour hotte Galaxy 60 est un produit de qualite pour optimiser la performance de votre hotte cuisine.",
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_UNVERIFIED_CLAIM


def test_apply_v0_meta_description_gate_rejects_wrong_entity_template():
    text = "Retour a Categorie chez Tdiscount : fiche detaillee et caracteristiques pour comparer ce produit."

    assert apply_v0_text_suggestion_block_reason(
        text,
        action_type="UPDATE_META_DESCRIPTION",
    ) == META_DESCRIPTION_REASON_ENTITY_MISMATCH


@pytest.mark.anyio
async def test_execute_success_path(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="UPDATE_TITLE")
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)
    scheduled_recrawls: list[dict] = []
    monkeypatch.setattr(
        "app.services.execution_engine.schedule_post_apply_recrawl",
        lambda **kwargs: scheduled_recrawls.append(kwargs) or {"mode": "scheduled", "job_id": "recrawl-job"},
    )

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLIED

    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPLIED"
    assert "execution_claim_key" not in action

    execution = db["action_executions"].find_one({"action_id": action_id})
    assert execution["status"] == STATUS_APPLIED
    assert execution["before_snapshot"]["value"] == "Old Title"
    assert execution["after_snapshot"]["value"] == "Better Title"
    assert scheduled_recrawls
    assert scheduled_recrawls[0]["page_url"] == "https://example.com/page"


@pytest.mark.anyio
async def test_execute_cms_error_marks_apply_failed(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    cms.fail_next_update = True
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)
    scheduled_recrawls: list[dict] = []
    monkeypatch.setattr(
        "app.services.execution_engine.schedule_post_apply_recrawl",
        lambda **kwargs: scheduled_recrawls.append(kwargs) or {"mode": "scheduled", "job_id": "recrawl-job"},
    )

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLY_FAILED

    db = get_db()
    execution = db["action_executions"].find_one({"action_id": action_id})
    assert execution["status"] == STATUS_APPLY_FAILED
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"
    assert "execution_claim_key" not in action
    assert scheduled_recrawls == []


@pytest.mark.anyio
async def test_execute_retry_reuses_existing_execution_key_after_failure():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    db = get_db()
    try:
        db["action_executions"].create_index("execution_key", unique=True, name="ux_action_executions_execution_key")
    except Exception:
        pass

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    cms.fail_next_update = True
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    first = await engine.execute([action_id])
    assert first["results"][0]["status"] == STATUS_APPLY_FAILED
    first_execution_id = first["results"][0]["execution_id"]

    second = await engine.execute([action_id])
    assert second["results"][0]["status"] == STATUS_APPLIED
    assert second["results"][0]["execution_id"] == first_execution_id

    assert db["action_executions"].count_documents({"action_id": action_id}) == 1
    execution = db["action_executions"].find_one({"_id": ObjectId(first_execution_id)})
    assert execution["status"] == STATUS_APPLIED
    assert execution["attempts"] == 2


@pytest.mark.anyio
async def test_execute_marks_reconcile_needed_when_remote_apply_succeeds_but_local_finalize_fails():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _PostUpdateReadFailureCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLY_FAILED

    db = get_db()
    execution = db["action_executions"].find_one({"action_id": action_id})
    assert execution["status"] == STATUS_APPLY_FAILED
    assert "Remote CMS update may have succeeded" in str(execution.get("error_detail") or "")
    assert (execution.get("after_snapshot") or {}).get("value") == "Better Title"


@pytest.mark.anyio
async def test_rollback_success():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    rollback_payload = await engine.rollback(execution_id)
    assert rollback_payload["status"] == STATUS_ROLLED_BACK

    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"
    execution = db["action_executions"].find_one({"_id": ObjectId(execution_id)})
    assert execution["status"] == STATUS_ROLLED_BACK


@pytest.mark.anyio
async def test_rollback_conflict_detection():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    cms.resources[("page", "101")]["title"] = {"rendered": "Changed elsewhere"}
    cms.resources[("page", "101")]["modified_gmt"] = "2026-02-01T10:30:00+00:00"

    rollback_payload = await engine.rollback(execution_id, force=False)
    assert rollback_payload["status"] == STATUS_ROLLBACK_CONFLICT


@pytest.mark.anyio
async def test_force_rollback_bypasses_conflict():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    cms.resources[("page", "101")]["title"] = {"rendered": "Changed elsewhere"}

    conflict_payload = await engine.rollback(execution_id, force=False)
    assert conflict_payload["status"] == STATUS_ROLLBACK_CONFLICT

    rollback_payload = await engine.rollback(execution_id, force=True)
    assert rollback_payload["status"] == STATUS_ROLLED_BACK


@pytest.mark.anyio
async def test_deterministic_idempotence():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    first = await engine.execute([action_id])
    assert first["results"][0]["status"] == STATUS_APPLIED

    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {"$set": {"status": "APPROVED", "updated_at": datetime.now(timezone.utc)}, "$unset": {"applied_at": ""}},
    )
    second = await engine.execute([action_id])
    assert second["results"][0]["status"] == "SKIPPED_IDEMPOTENT"


@pytest.mark.anyio
async def test_sleep_called_between_actions(monkeypatch):
    project_id = str(ObjectId())
    page_id_a = str(ObjectId())
    page_id_b = str(ObjectId())
    action_id_a = _insert_action(project_id=project_id, page_id=page_id_a, proposed="Title A")
    action_id_b = _insert_action(project_id=project_id, page_id=page_id_b, proposed="Title B")
    _insert_mapping(project_id=project_id, page_id=page_id_a, resource_id="101")
    _insert_mapping(project_id=project_id, page_id=page_id_b, resource_id="102")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old A")
    cms.add_resource(resource_type="page", resource_id="102", title="Old B")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    calls: list[float] = []

    async def _fake_sleep(seconds: float):
        calls.append(seconds)

    monkeypatch.setattr("app.services.execution_engine.asyncio.sleep", _fake_sleep)
    await engine.execute([action_id_a, action_id_b])
    assert calls == [1, 1]


@pytest.mark.anyio
async def test_only_approved_actions_are_processed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="PROPOSED")
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_NOT_APPROVED"


@pytest.mark.anyio
async def test_execute_stale_action_requires_reaudit():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, needs_reaudit=True)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_UNSUPPORTED"
    assert "re-audit" in str(payload["results"][0]["error"]).lower()
    assert get_db()["action_executions"].count_documents({"action_id": action_id}) == 0


@pytest.mark.anyio
async def test_project_isolation_on_action_lookup():
    project_a = str(ObjectId())
    project_b = str(ObjectId())
    page_id_b = str(ObjectId())
    action_id_b = _insert_action(project_id=project_b, page_id=page_id_b)

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_a, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id_b])
    assert payload["results"][0]["status"] == "ERROR"


@pytest.mark.anyio
async def test_rollback_action_update_is_conditional():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    db = get_db()
    db["actions"].update_one({"_id": ObjectId(action_id)}, {"$set": {"status": "REJECTED"}})

    await engine.rollback(execution_id, force=True)
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "REJECTED"


@pytest.mark.anyio
async def test_dry_run_does_not_modify_cms():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_DRY_RUN_OK
    assert cms.update_calls == 0


@pytest.mark.anyio
async def test_dry_run_stale_action_requires_reaudit():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, needs_reaudit=True)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert "re-audit" in str(payload["results"][0]["error"]).lower()
    assert cms.update_calls == 0


@pytest.mark.anyio
async def test_dry_run_skips_when_execution_already_active():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")
    now = datetime.now(timezone.utc)
    get_db()["action_executions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "action_id": action_id,
            "page_id": page_id,
            "status": STATUS_SCHEDULED,
            "execution_key": f"scheduled-{action_id}",
            "created_at": now,
            "updated_at": now,
        }
    )

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_ALREADY_CLAIMED"


@pytest.mark.anyio
async def test_dry_run_unsupported_action_is_persisted():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="SET_CANONICAL")

    cms = _FakeCmsClient()
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED


def test_timeline_sorted_desc():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["action_executions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-{project_id}-1",
                "created_at": now - timedelta(minutes=2),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-{project_id}-2",
                "created_at": now,
            },
        ]
    )
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = engine.get_timeline(page_id=page_id, limit=20, offset=0)
    assert payload["items"][0]["created_at"] > payload["items"][1]["created_at"]


def test_timeline_pagination():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    for idx in range(5):
        db["action_executions"].insert_one(
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-page-{project_id}-{idx}",
                "created_at": now - timedelta(minutes=idx),
            }
        )

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = engine.get_timeline(page_id=page_id, limit=2, offset=2)
    assert payload["limit"] == 2
    assert payload["offset"] == 2
    assert len(payload["items"]) == 2


def test_timeline_includes_current_action_approval_state():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="PROPOSED")
    now = datetime.now(timezone.utc)
    db = get_db()
    db["action_executions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "action_id": action_id,
            "status": STATUS_ROLLED_BACK,
            "execution_key": f"timeline-action-status-{project_id}",
            "created_at": now,
        }
    )

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = engine.get_timeline(page_id=page_id, limit=20, offset=0)

    assert payload["items"][0]["action_status"] == "PROPOSED"
    assert payload["items"][0]["action_approved"] is False


@pytest.mark.anyio
async def test_apply_unsupported_action_type():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="UPDATE_ROBOTS")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED


@pytest.mark.anyio
async def test_dry_run_add_alt_text_uses_media_targets():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_ALT_TEXT",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": "201",
                            "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                            "current_alt": "",
                            "proposed_alt": "Gaming laptop",
                            "resolved_by": "wp-image-class",
                            "image_index": 0,
                        }
                    ],
                }
            }
        },
    )

    cms = _FakeCmsClient()
    cms.add_media(media_id="201", source_url="https://example.com/wp-content/uploads/2026/03/a.jpg", alt_text="")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    result = payload["results"][0]
    assert result["status"] == STATUS_DRY_RUN_OK
    assert "Gaming laptop" in (result.get("diff_preview") or "")


@pytest.mark.anyio
async def test_apply_v0_dry_run_uses_separate_approval_without_action_approval():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="page", resource_id="101")
    db = get_db()

    approval_payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )
    assert approval_payload["approved"] == 1
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", excerpt="Existing summary")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run_apply_v0([action_id])
    result = payload["results"][0]
    assert result["status"] == STATUS_DRY_RUN_OK
    assert result["publish_requires_separate_confirmation"] is True
    assert result["proposed_value"] == VALID_APPLY_V0_META
    assert cms.update_calls == 0


@pytest.mark.anyio
async def test_apply_v0_dry_run_supports_meta_description_without_publishing():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="page", resource_id="101")
    db = get_db()

    approval_payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )
    assert approval_payload["approved"] == 1
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", excerpt="Existing summary")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run_apply_v0([action_id])
    result = payload["results"][0]
    assert result["status"] == STATUS_DRY_RUN_OK
    assert result["field"] == "meta_description"
    assert result["publish_requires_separate_confirmation"] is True
    assert result["proposed_value"] == VALID_APPLY_V0_META
    assert cms.resources[("page", "101")]["excerpt"]["rendered"] == "Existing summary"
    assert cms.update_calls == 0


@pytest.mark.anyio
async def test_apply_v0_execute_requires_successful_preview_first():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    cms = _FakeCmsClient()
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )

    payload = await engine.execute_apply_v0([action_id])

    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert payload["results"][0]["block_reason"] == "preview_required"
    assert cms.companion_seo_update_calls == 0
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"


@pytest.mark.anyio
async def test_apply_v0_execute_publishes_companion_meta_description_after_preview(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    cms = _FakeCmsClient()
    cms.companion_seo_state[("product", "101")] = {"seo_title": "", "meta_description": "", "updated_at": None}
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )
    scheduled_recrawls: list[dict] = []
    measurement_jobs: list[dict] = []
    monkeypatch.setattr(
        "app.services.execution_engine.schedule_post_apply_recrawl",
        lambda **kwargs: scheduled_recrawls.append(kwargs) or {"mode": "scheduled", "job_id": "recrawl-job"},
    )
    monkeypatch.setattr(
        "app.services.execution_engine.create_measurement_job",
        lambda **kwargs: measurement_jobs.append(kwargs) or {"id": "measurement-job"},
    )

    dry_run = await engine.dry_run_apply_v0([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK
    assert cms.companion_seo_update_calls == 0

    applied = await engine.execute_apply_v0([action_id])

    result = applied["results"][0]
    assert result["status"] == STATUS_APPLIED
    assert result["write_target"] == "companion_seo_meta_description"
    assert cms.companion_seo_state[("product", "101")]["meta_description"] == (
        VALID_APPLY_V0_META
    )
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == STATUS_APPLIED
    execution = db["action_executions"].find_one({"_id": ObjectId(result["execution_id"])})
    assert execution["approval_scope"] == "apply_v0_publish"
    assert execution["rollback_safe"] is True
    assert execution["rollback_conflict_reason"] is None
    assert execution["before_snapshot"]["value"] == ""
    assert execution["after_snapshot"]["value"] == VALID_APPLY_V0_META
    assert scheduled_recrawls
    assert measurement_jobs


@pytest.mark.anyio
async def test_apply_v0_rollback_restores_companion_meta_description_after_publish(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    cms = _FakeCmsClient()
    cms.companion_seo_state[("product", "101")] = {
        "seo_title": "",
        "meta_description": "Original meta description",
        "updated_at": None,
    }
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )
    monkeypatch.setattr(
        "app.services.execution_engine.schedule_post_apply_recrawl",
        lambda **kwargs: {"mode": "scheduled", "job_id": "recrawl-job"},
    )
    monkeypatch.setattr(
        "app.services.execution_engine.create_measurement_job",
        lambda **kwargs: {"id": "measurement-job"},
    )

    dry_run = await engine.dry_run_apply_v0([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK
    applied = await engine.execute_apply_v0([action_id])
    execution_id = applied["results"][0]["execution_id"]
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {"$set": {"superseded_by_job_id": str(ObjectId())}},
    )
    assert cms.companion_seo_state[("product", "101")]["meta_description"] == (
        VALID_APPLY_V0_META
    )

    rollback = await engine.rollback(execution_id)

    assert rollback["status"] == STATUS_ROLLED_BACK
    assert cms.companion_seo_state[("product", "101")]["meta_description"] == "Original meta description"
    execution = db["action_executions"].find_one({"_id": ObjectId(execution_id)})
    assert execution["status"] == STATUS_ROLLED_BACK
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"
    assert not action.get("applied_at")
    assert "superseded_by_job_id" not in action


@pytest.mark.anyio
async def test_apply_v0_rollback_blocks_if_companion_meta_changed_after_publish(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    cms = _FakeCmsClient()
    cms.companion_seo_state[("product", "101")] = {"seo_title": "", "meta_description": "", "updated_at": None}
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )
    monkeypatch.setattr(
        "app.services.execution_engine.schedule_post_apply_recrawl",
        lambda **kwargs: {"mode": "scheduled", "job_id": "recrawl-job"},
    )
    monkeypatch.setattr(
        "app.services.execution_engine.create_measurement_job",
        lambda **kwargs: {"id": "measurement-job"},
    )

    dry_run = await engine.dry_run_apply_v0([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK
    applied = await engine.execute_apply_v0([action_id])
    execution_id = applied["results"][0]["execution_id"]
    cms.companion_seo_state[("product", "101")]["meta_description"] = "Edited directly in WordPress"

    rollback = await engine.rollback(execution_id)

    assert rollback["status"] == STATUS_ROLLBACK_CONFLICT
    assert rollback["error"] == "CMS SEO field changed since apply"
    assert cms.companion_seo_state[("product", "101")]["meta_description"] == "Edited directly in WordPress"
    execution = db["action_executions"].find_one({"_id": ObjectId(execution_id)})
    assert execution["status"] == STATUS_ROLLBACK_CONFLICT
    assert execution["rollback_conflict_reason"] == "CMS SEO field changed since apply"


@pytest.mark.anyio
async def test_apply_v0_execute_blocks_when_preview_is_stale():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    cms = _FakeCmsClient()
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )

    dry_run = await engine.dry_run_apply_v0([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK
    cms.companion_seo_state[("product", "101")] = {
        "seo_title": "",
        "meta_description": "Changed in WordPress",
        "updated_at": "2026-02-01T10:50:00+00:00",
    }

    applied = await engine.execute_apply_v0([action_id])

    assert applied["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert applied["results"][0]["block_reason"] == "preview_stale"
    assert cms.companion_seo_update_calls == 0
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"


@pytest.mark.anyio
async def test_apply_v0_execute_blocks_after_preview_approval_removed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()

    approve_apply_v0_dry_run(project_id=project_id, action_ids=[action_id], user_id=user_id, db=db)
    cms = _FakeCmsClient()
    engine = _build_engine(
        project_id=project_id,
        user_id=user_id,
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )
    dry_run = await engine.dry_run_apply_v0([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK

    remove_apply_v0_dry_run_approval(project_id=project_id, action_ids=[action_id], user_id=user_id, db=db)
    applied = await engine.execute_apply_v0([action_id])

    assert applied["results"][0]["status"] == "SKIPPED_NOT_APPROVED"
    assert applied["results"][0]["block_reason"] == "dry_run_approval_missing"
    assert cms.companion_seo_update_calls == 0
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"


@pytest.mark.anyio
async def test_apply_v0_execute_keeps_product_schema_out_of_publish_path():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="PRODUCT_SCHEMA_QUALITY",
        status="PROPOSED",
        proposed="{}",
    )
    db = get_db()
    cms = _FakeCmsClient()
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
    )

    payload = await engine.execute_apply_v0([action_id])

    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert payload["results"][0]["block_reason"] == "unsupported_action_type"
    assert db["actions"].find_one({"_id": ObjectId(action_id)})["status"] == "PROPOSED"
    assert cms.companion_seo_update_calls == 0


@pytest.mark.anyio
async def test_apply_v0_dry_run_blocks_candidate_changed_after_approval():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="101")
    _insert_wordpress_connection(project_id=project_id)
    db = get_db()
    approve_apply_v0_dry_run(project_id=project_id, action_ids=[action_id], user_id=str(ObjectId()), db=db)
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload.proposed": (
                    "Consultez Casque Gaming Orion Pro sur Tdiscount : format audio filaire, micro integre "
                    "et categorie gaming pour refaire une preview."
                )
            }
        },
    )

    cms = _FakeCmsClient()
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )

    payload = await engine.dry_run_apply_v0([action_id])
    result = payload["results"][0]
    assert result["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert result["block_reason"] == "candidate_changed_after_approval"
    assert cms.companion_seo_update_calls == 0


def test_apply_v0_dry_run_approval_rejects_alt_text_outside_initial_scope():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_ALT_TEXT",
        status="PROPOSED",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": "201",
                            "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                            "current_alt": "",
                            "proposed_alt": "ecouteur-sans-fil-promate-match-rouge (3)",
                            "resolved_by": "wp-image-class",
                            "image_index": 0,
                        }
                    ],
                }
            }
        },
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == "unsupported_action_type"


def test_apply_v0_dry_run_approval_rejects_code_like_alt_text_outside_initial_scope():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_ALT_TEXT",
        status="PROPOSED",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": "201",
                            "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                            "current_alt": "",
                            "proposed_alt": "DQ8426-071 2",
                            "resolved_by": "wp-image-class",
                            "image_index": 0,
                        }
                    ],
                }
            }
        },
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=db,
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == "unsupported_action_type"


def test_apply_v0_dry_run_approval_rejects_meta_without_cms_mapping():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_META,
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == "cms_mapping_missing"


def test_apply_v0_dry_run_approval_rejects_unsafe_meta_write_policy():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed="A clear product search summary that still needs a safe SEO write target.",
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="501")

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == "write_policy_not_safe"


def test_apply_v0_dry_run_approval_rejects_product_category_until_public_verification():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_CATEGORY_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product_cat", resource_id="204")

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == APPLY_V0_TAXONOMY_META_BLOCK_REASON


def test_apply_v0_dry_run_approval_allows_verified_product_category_companion():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_CATEGORY_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product_cat", resource_id="204")
    _insert_wordpress_connection(
        project_id=project_id,
        companion_version="0.3.2",
        companion_capabilities=[
            "companion_seo_read",
            "companion_meta_description_write",
            "companion_taxonomy_sync",
            "companion_taxonomy_meta_description_write",
        ],
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 1
    assert payload["results"][0]["status"] == "APPROVED_FOR_DRY_RUN"


def test_apply_v0_dry_run_approval_keeps_rankmath_product_category_review_only():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_CATEGORY_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product_cat", resource_id="204")
    _insert_wordpress_connection(
        project_id=project_id,
        seo_provider="rankmath",
        companion_version="0.3.2",
        companion_capabilities=[
            "companion_seo_read",
            "companion_meta_description_write",
            "companion_taxonomy_sync",
            "companion_taxonomy_meta_description_write",
        ],
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == APPLY_V0_TAXONOMY_META_BLOCK_REASON


@pytest.mark.anyio
async def test_apply_v0_dry_run_blocks_stale_product_category_approval():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_CATEGORY_META,
        needs_reaudit=True,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product_cat", resource_id="204")
    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    db[COLLECTION_APPLY_V0_APPROVALS].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "action_id": action_id,
            "purpose": "dry_run",
            "status": "APPROVED_FOR_DRY_RUN",
            "user_id": user_id,
            "approved_by": user_id,
            "approved_at": datetime.now(timezone.utc),
            "action_fingerprint": compute_apply_v0_action_fingerprint(action),
            "target_fingerprints": [],
            "approval_scope": "dry_run_only",
            "batch_limit": 3,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )

    engine = _build_engine(
        project_id=project_id,
        user_id=user_id,
        cms_client=_FakeCmsClient(),
        companion_installed=True,
        companion_compatible=True,
        companion_version="0.3.2",
        companion_capabilities=[
            "companion_seo_read",
            "companion_meta_description_write",
            "companion_taxonomy_sync",
            "companion_taxonomy_meta_description_write",
        ],
        seo_provider="yoast",
    )
    payload = await engine.dry_run_apply_v0([action_id])

    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert payload["results"][0]["block_reason"] == "stale_data"


@pytest.mark.anyio
async def test_apply_v0_dry_run_previews_product_category_with_verified_companion():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed=VALID_APPLY_V0_CATEGORY_META,
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product_cat", resource_id="204")
    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    db[COLLECTION_APPLY_V0_APPROVALS].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "action_id": action_id,
            "purpose": "dry_run",
            "status": "APPROVED_FOR_DRY_RUN",
            "user_id": user_id,
            "approved_by": user_id,
            "approved_at": datetime.now(timezone.utc),
            "action_fingerprint": compute_apply_v0_action_fingerprint(action),
            "target_fingerprints": [],
            "approval_scope": "dry_run_only",
            "batch_limit": 3,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )

    cms_client = _FakeCmsClient()
    cms_client.companion_seo_state[("product_cat", "204")] = {
        "seo_title": "",
        "meta_description": "",
        "updated_at": "2026-02-01T09:00:00+00:00",
    }
    engine = _build_engine(
        project_id=project_id,
        user_id=user_id,
        cms_client=cms_client,
        companion_installed=True,
        companion_compatible=True,
        companion_version="0.3.2",
        companion_capabilities=[
            "companion_seo_read",
            "companion_meta_description_write",
            "companion_taxonomy_sync",
            "companion_taxonomy_meta_description_write",
        ],
        seo_provider="yoast",
    )

    payload = await engine.dry_run_apply_v0([action_id])

    assert payload["results"][0]["status"] == STATUS_DRY_RUN_OK
    assert payload["results"][0]["write_target"] == "companion_seo_meta_description"


@pytest.mark.anyio
async def test_apply_v0_dry_run_creates_fresh_preview_for_new_approval():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="UPDATE_META_DESCRIPTION",
        status="PROPOSED",
        proposed="Consultez Hama Chargeur USB Type-C chez Tdiscount avec les caracteristiques essentielles pour choisir un accessoire adapte.",
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_type="product", resource_id="5226")
    _insert_wordpress_connection(project_id=project_id, user_id=user_id)

    cms_client = _FakeCmsClient()
    cms_client.companion_seo_state[("product", "5226")] = {
        "seo_title": "",
        "meta_description": "",
        "updated_at": "2026-02-01T09:00:00+00:00",
    }
    engine = _build_engine(
        project_id=project_id,
        user_id=user_id,
        cms_client=cms_client,
        companion_installed=True,
        companion_compatible=True,
        companion_version="0.2.1",
        companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        seo_provider="yoast",
    )
    db = get_db()

    first_approval = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=user_id,
        db=db,
    )
    first_preview = await engine.dry_run_apply_v0([action_id])

    db[COLLECTION_APPLY_V0_APPROVALS].delete_many({"project_id": project_id, "action_id": action_id})
    second_approval = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=user_id,
        db=db,
    )
    second_preview = await engine.dry_run_apply_v0([action_id])

    first_approval_id = first_approval["results"][0]["approval_id"]
    second_approval_id = second_approval["results"][0]["approval_id"]
    assert first_approval_id != second_approval_id
    assert first_preview["results"][0]["approval_id"] == first_approval_id
    assert second_preview["results"][0]["approval_id"] == second_approval_id
    assert first_preview["results"][0]["execution_id"] != second_preview["results"][0]["execution_id"]


def test_apply_v0_dry_run_approval_rejects_product_schema():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="PRODUCT_SCHEMA_QUALITY",
        status="PROPOSED",
        proposed="",
    )

    payload = approve_apply_v0_dry_run(
        project_id=project_id,
        action_ids=[action_id],
        user_id=str(ObjectId()),
        db=get_db(),
    )

    assert payload["approved"] == 0
    assert payload["results"][0]["reason"] == "unsupported_action_type"


@pytest.mark.anyio
async def test_execute_add_alt_text_updates_media():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_ALT_TEXT",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": "201",
                            "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                            "current_alt": "",
                            "proposed_alt": "Gaming laptop",
                            "resolved_by": "wp-image-class",
                            "image_index": 0,
                        }
                    ],
                }
            }
        },
    )

    cms = _FakeCmsClient()
    cms.add_media(media_id="201", source_url="https://example.com/wp-content/uploads/2026/03/a.jpg", alt_text="")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLIED
    assert cms.media["201"]["alt_text"] == "Gaming laptop"


@pytest.mark.anyio
async def test_execute_add_alt_text_falls_back_to_manual_when_resolution_ratio_too_low():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_ALT_TEXT",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": None,
                            "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                            "current_alt": "",
                            "proposed_alt": "Gaming laptop",
                            "resolved_by": "source_url",
                            "image_index": 0,
                        },
                        {
                            "media_id": None,
                            "img_src": "https://example.com/wp-content/uploads/2026/03/b.jpg",
                            "current_alt": "",
                            "proposed_alt": "Ultrabook",
                            "resolved_by": "source_url",
                            "image_index": 1,
                        },
                        {
                            "media_id": None,
                            "img_src": "https://example.com/wp-content/uploads/2026/03/c.jpg",
                            "current_alt": "",
                            "proposed_alt": "Tablet",
                            "resolved_by": "source_url",
                            "image_index": 2,
                        },
                    ],
                }
            }
        },
    )

    cms = _FakeCmsClient()
    cms.add_media(media_id="201", source_url="https://example.com/wp-content/uploads/2026/03/a.jpg", alt_text="")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED


@pytest.mark.anyio
async def test_dry_run_add_faq_schema_requires_companion():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_FAQ_SCHEMA",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": True,
                    "support_mode": "manual_only",
                    "summary": "3 FAQ candidates generated from page content. Manual review required.",
                    "faq_candidates": [
                        {"question": "Q1", "answer": "A1", "evidence_excerpt": "e1"},
                        {"question": "Q2", "answer": "A2", "evidence_excerpt": "e2"},
                        {"question": "Q3", "answer": "A3", "evidence_excerpt": "e3"},
                    ],
                    "jsonld": {"@context": "https://schema.org", "@type": "FAQPage"},
                }
            }
        },
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED
    assert "Companion" in (payload["results"][0]["error"] or "")


@pytest.mark.anyio
async def test_execute_add_faq_schema_with_companion_and_rollback():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_FAQ_SCHEMA",
        proposed="",
    )
    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "payload": {
                    "manual_only": True,
                    "support_mode": "manual_only",
                    "summary": "3 FAQ candidates generated from page content. Manual review required.",
                    "faq_candidates": [
                        {"question": "What is SmartGEO?", "answer": "It helps manage SEO tasks.", "evidence_excerpt": "manage SEO tasks"},
                        {"question": "How does it work?", "answer": "It audits pages and proposes actions.", "evidence_excerpt": "proposes actions"},
                        {"question": "Can I review changes?", "answer": "Yes, you review them before deploy.", "evidence_excerpt": "review them before deploy"},
                    ],
                    "jsonld": {
                        "@context": "https://schema.org",
                        "@type": "FAQPage",
                        "mainEntity": [],
                    },
                }
            }
        },
    )
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=cms,
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_faq_render", "companion_jsonld_render"],
    )

    dry_run = await engine.dry_run([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK
    assert dry_run["results"][0]["field"] == "faq_schema"
    assert len(dry_run["results"][0]["faq_preview"]["proposed_items"]) == 3

    applied = await engine.execute([action_id])
    assert applied["results"][0]["status"] == STATUS_APPLIED
    assert cms.faq_state[("page", "101")]["enabled"] is True
    execution_id = applied["results"][0]["execution_id"]

    rolled_back = await engine.rollback(execution_id)
    assert rolled_back["status"] == STATUS_ROLLED_BACK
    assert cms.faq_state[("page", "101")]["enabled"] is False


@pytest.mark.anyio
async def test_dry_run_then_execute_use_distinct_execution_keys():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    db = get_db()
    try:
        db["action_executions"].create_index("execution_key", unique=True, name="ux_action_executions_execution_key")
    except Exception:
        pass

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    dry_run = await engine.dry_run([action_id])
    assert dry_run["results"][0]["status"] == STATUS_DRY_RUN_OK

    applied = await engine.execute([action_id])
    assert applied["results"][0]["status"] == STATUS_APPLIED

    executions = list(db["action_executions"].find({"action_id": action_id}).sort("created_at", 1))
    assert len(executions) == 2
    assert executions[0]["dry_run"] is True
    assert executions[1]["dry_run"] is False
    assert executions[0]["execution_key"] != executions[1]["execution_key"]


@pytest.mark.anyio
async def test_no_mapping_returns_apply_failed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)

    cms = _FakeCmsClient()
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLY_FAILED


def test_cleanup_zombie_executions_marks_stale_records():
    project_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["action_executions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "status": "APPLYING",
                "execution_key": f"zombie-{project_id}-old",
                "started_at": now - timedelta(minutes=10),
                "created_at": now - timedelta(minutes=10),
                "updated_at": now - timedelta(minutes=10),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "status": "APPLYING",
                "execution_key": f"zombie-{project_id}-fresh",
                "started_at": now - timedelta(minutes=1),
                "created_at": now - timedelta(minutes=1),
                "updated_at": now - timedelta(minutes=1),
            },
        ]
    )

    changed = ExecutionEngine.cleanup_zombie_executions(timeout_minutes=5)
    assert changed == 1
    stale = list(db["action_executions"].find({"project_id": project_id}).sort("started_at", 1))
    assert stale[0]["status"] == STATUS_APPLY_FAILED
    assert "Remote CMS update may have succeeded" in str(stale[0].get("error_detail") or "")
    assert stale[1]["status"] == "APPLYING"


def test_cleanup_zombie_executions_clears_orphan_action_claims():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    claim_key = "orphan-claim-key"
    now = datetime.now(timezone.utc)
    db = get_db()

    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "execution_claim_key": claim_key,
                "execution_claimed_at": now - timedelta(minutes=10),
            }
        },
    )
    db["action_executions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "action_id": action_id,
            "execution_key": claim_key,
            "status": STATUS_DRY_RUN_OK,
            "dry_run": True,
            "created_at": now - timedelta(minutes=10),
            "updated_at": now - timedelta(minutes=10),
        }
    )

    changed = ExecutionEngine.cleanup_zombie_executions(timeout_minutes=5)
    assert changed == 1

    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert "execution_claim_key" not in action
    assert "execution_claimed_at" not in action


@pytest.mark.anyio
async def test_double_apply_atomic_claim_skips_when_already_claimed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "execution_claim_key": "already-claimed",
                "execution_claimed_at": datetime.now(timezone.utc),
            }
        },
    )

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_ALREADY_CLAIMED"


@pytest.mark.anyio
async def test_schedule_action_success():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    future_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)

    payload = await engine.schedule([action_id], future_date)
    assert payload["results"][0]["status"] == STATUS_SCHEDULED

    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"

    execution = db["action_executions"].find_one({"action_id": action_id, "status": STATUS_SCHEDULED})
    assert execution is not None
    assert "scheduled_at" in execution
    assert execution["scheduled_at"].replace(tzinfo=None) == future_date.replace(tzinfo=None)


@pytest.mark.anyio
async def test_estimate_impact():
    project_id = str(ObjectId())
    page_id1 = str(ObjectId())
    page_id2 = str(ObjectId())

    action_id1 = _insert_action(project_id=project_id, page_id=page_id1)
    action_id2 = _insert_action(project_id=project_id, page_id=page_id2)

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())

    payload = await engine.estimate_impact([action_id1, action_id2])

    assert payload["total_actions"] == 2
    assert payload["pages_affected"] == 2
    assert payload["confidence"] == "MEDIUM"
    assert payload["estimated_traffic_change_pct"] == 1.0  # 2 actions * 0.5
    assert payload["estimated_impressions_change"] == 300  # 2 pages * 150


@pytest.mark.anyio
async def test_schedule_past_datetime_raises():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    past_date = datetime.now(timezone.utc) - timedelta(hours=1)

    with pytest.raises(ValueError, match="must be in the future"):
        await engine.schedule([action_id], past_date)


@pytest.mark.anyio
async def test_schedule_non_approved_action():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="PROPOSED")
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    future_date = datetime.now(timezone.utc) + timedelta(days=2)

    payload = await engine.schedule([action_id], future_date)
    assert payload["results"][0]["status"] == "SKIPPED_NOT_APPROVED"


@pytest.mark.anyio
async def test_schedule_stale_action_requires_reaudit():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, needs_reaudit=True)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    future_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)

    payload = await engine.schedule([action_id], future_date)
    assert payload["results"][0]["status"] == "SKIPPED_UNSUPPORTED"
    assert "re-audit" in str(payload["results"][0]["error"]).lower()
    assert get_db()["action_executions"].count_documents({"action_id": action_id}) == 0


@pytest.mark.anyio
async def test_schedule_add_faq_schema_stores_payload_snapshot():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        action_type="ADD_FAQ_SCHEMA",
        proposed="",
    )
    db = get_db()
    faq_payload = {
        "manual_only": True,
        "support_mode": "manual_only",
        "summary": "3 FAQ candidates generated from page content. Manual review required.",
        "faq_candidates": [
            {"question": "Q1", "answer": "A1", "evidence_excerpt": "e1"},
            {"question": "Q2", "answer": "A2", "evidence_excerpt": "e2"},
            {"question": "Q3", "answer": "A3", "evidence_excerpt": "e3"},
        ],
        "jsonld": {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []},
    }
    db["actions"].update_one({"_id": ObjectId(action_id)}, {"$set": {"payload": faq_payload}})
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(
        project_id=project_id,
        user_id=str(ObjectId()),
        cms_client=_FakeCmsClient(),
        companion_installed=True,
        companion_compatible=True,
        companion_capabilities=["companion_faq_render", "companion_jsonld_render"],
    )
    future_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)

    payload = await engine.schedule([action_id], future_date)
    assert payload["results"][0]["status"] == STATUS_SCHEDULED

    execution = db["action_executions"].find_one({"action_id": action_id, "status": STATUS_SCHEDULED})
    assert execution is not None
    assert execution["scheduled_payload"]["summary"] == faq_payload["summary"]
    assert len(execution["scheduled_payload"]["faq_candidates"]) == 3


@pytest.mark.anyio
async def test_schedule_idempotent_duplicate():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    # Ensure unique index exists so DuplicateKeyError fires
    db = get_db()
    try:
        db["action_executions"].create_index("execution_key", unique=True, name="ux_action_executions_execution_key")
    except Exception:
        pass  # index already exists

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    future_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)

    first = await engine.schedule([action_id], future_date)
    assert first["results"][0]["status"] == STATUS_SCHEDULED

    second = await engine.schedule([action_id], future_date)
    assert second["results"][0]["status"] == "SKIPPED_IDEMPOTENT"


@pytest.mark.anyio
async def test_schedule_reschedules_existing_execution():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    first_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    second_date = first_date + timedelta(hours=3)

    first = await engine.schedule([action_id], first_date)
    execution_id = first["results"][0]["execution_id"]

    second = await engine.schedule([action_id], second_date)
    assert second["results"][0]["status"] == STATUS_SCHEDULED
    assert second["results"][0]["execution_id"] == execution_id

    docs = list(get_db()["action_executions"].find({"action_id": action_id, "status": STATUS_SCHEDULED}))
    assert len(docs) == 1
    assert docs[0]["scheduled_at"].replace(tzinfo=None) == second_date.replace(tzinfo=None)


@pytest.mark.anyio
async def test_schedule_reschedule_returns_claimed_when_update_loses_race(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    first_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    second_date = first_date + timedelta(hours=1)
    first = await engine.schedule([action_id], first_date)
    execution_id = first["results"][0]["execution_id"]

    real_collection = engine._col_executions()

    class _RaceCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, *args, **kwargs):
            real_collection.update_one({"_id": ObjectId(execution_id)}, {"$set": {"status": "APPLYING"}})
            return SimpleNamespace(matched_count=0)

    monkeypatch.setattr(engine, "_col_executions", lambda: _RaceCollection())

    second = await engine.schedule([action_id], second_date)
    assert second["results"][0]["status"] == "SKIPPED_ALREADY_CLAIMED"
    assert second["results"][0]["execution_id"] == execution_id


def test_pick_due_scheduled_claims_due_only():
    project_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()

    # Due (past)
    due_id = ObjectId()
    db["action_executions"].insert_one(
        {
            "_id": due_id,
            "project_id": project_id,
            "status": "SCHEDULED",
            "scheduled_at": now - timedelta(minutes=5),
            "execution_key": f"sched-due-{project_id}",
            "created_at": now - timedelta(minutes=10),
            "updated_at": now - timedelta(minutes=10),
        }
    )
    # Future (not due)
    future_id = ObjectId()
    db["action_executions"].insert_one(
        {
            "_id": future_id,
            "project_id": project_id,
            "status": "SCHEDULED",
            "scheduled_at": now + timedelta(hours=2),
            "execution_key": f"sched-future-{project_id}",
            "created_at": now - timedelta(minutes=10),
            "updated_at": now - timedelta(minutes=10),
        }
    )

    picked = ExecutionEngine.pick_due_scheduled(limit=10)
    assert len(picked) == 1
    assert picked[0]["id"] == str(due_id)

    # The due execution should now be APPLYING
    doc = db["action_executions"].find_one({"_id": due_id})
    assert doc["status"] == "APPLYING"

    # The future one stays SCHEDULED
    doc_future = db["action_executions"].find_one({"_id": future_id})
    assert doc_future["status"] == "SCHEDULED"


@pytest.mark.anyio
async def test_cancel_scheduled_success_restores_action_status():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    future_date = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1)

    scheduled = await engine.schedule([action_id], future_date)
    execution_id = scheduled["results"][0]["execution_id"]

    db = get_db()
    action_before = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action_before is not None
    assert action_before["status"] == "APPROVED"

    cancelled = engine.cancel_scheduled(execution_id)
    assert cancelled["status"] == "CANCELLED"

    execution_doc = db["action_executions"].find_one({"_id": ObjectId(execution_id)})
    assert execution_doc is not None
    assert execution_doc["status"] == "CANCELLED"

    action_after = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action_after is not None
    assert action_after["status"] == "APPROVED"


def test_cancel_scheduled_raises_when_not_found():
    project_id = str(ObjectId())
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())

    with pytest.raises(ValueError, match="Scheduled execution not found"):
        engine.cancel_scheduled(str(ObjectId()))
