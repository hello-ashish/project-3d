from __future__ import annotations

import json
import uuid
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import check_database_health
from app.main import app
from app.services.ai_providers import OpenAICompatibleAdapter, normalize_ai_operations


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _register_and_project(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"p5ai-{tag}-{uuid.uuid4()}@example.com",
            "displayName": f"Phase5 User {tag}",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}
    proj = client.post(
        "/api/v1/projects",
        json={"name": f"Phase5 AI {tag}", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    )
    assert proj.status_code in (200, 201), proj.text
    return headers, proj.json()["project"]["id"]


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_phase5_bedroom_creation_variations_reject_apply_undo_redo_and_reopen() -> None:
    with TestClient(app) as client, TestClient(app) as client_b:
        headers, pid = _register_and_project(client, "bedroom")
        headers_b, _ = _register_and_project(client_b, "outsider")

        # 1. Final Experience Target prompt -> Preview before Apply (autoApprove=False)
        prompt_bedroom = (
            "Create a 5 by 4 metre modern bedroom with a king-size bed, two bedside tables, "
            "a wardrobe, two large windows and warm oak flooring."
        )
        prop_resp = client.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={"prompt": prompt_bedroom, "autoApprove": False},
            headers=headers,
        )
        assert prop_resp.status_code in (200, 201), prop_resp.text
        prop = prop_resp.json()["proposal"]
        assert prop["status"] == "pending_review"
        assert prop["validationReport"]["valid"] is True
        assert prop["previewData"]["conflicts"] == []
        # Scene remains empty before approval
        scene_before = client.get(f"/api/v1/projects/{pid}/scene", headers=headers).json()
        assert len(scene_before["nodes"]) == 0

        # 2. Reject a separate proposal -> leaves scene untouched
        rej_prop = client.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={"prompt": "Add a modern sofa", "autoApprove": False},
            headers=headers,
        ).json()["proposal"]
        rej_res = client.post(
            f"/api/v1/projects/{pid}/ai/proposals/{rej_prop['id']}/reject",
            headers=headers,
        )
        assert rej_res.status_code == 200
        assert rej_res.json()["proposal"]["status"] == "rejected"
        assert len(client.get(f"/api/v1/projects/{pid}/scene", headers=headers).json()["nodes"]) == 0

        # 3. Approve bedroom proposal atomically -> verify walls, floor oak material, 2 windows, door, bed, 2 bedside tables, wardrobe
        app_resp = client.post(
            f"/api/v1/projects/{pid}/ai/proposals/{prop['id']}/approve",
            headers=headers,
        )
        assert app_resp.status_code == 200, app_resp.text
        sc = app_resp.json()["sceneGraph"]
        names = [n["name"] for n in sc["nodes"]]
        assert "Room Floor Slab" in names
        floor_node = next(n for n in sc["nodes"] if n["name"] == "Room Floor Slab")
        assert floor_node["materialOverrides"]["materialId"] == "mat.light_oak"
        assert any("North Wall" == nm for nm in names)
        assert any("Window 1" in nm for nm in names)
        assert any("Window 2" in nm for nm in names)
        assert any("Door" in nm for nm in names)
        assert any("Bed" in nm and "Bedside" not in nm for nm in names)
        assert sum(1 for nm in names if "Bedside" in nm) == 2
        assert any("Wardrobe" in nm for nm in names)

        # Verify all furniture fits inside 5x4 room boundaries
        for fn in sc["nodes"]:
            if fn.get("metadata", {}).get("librarySlug", "").startswith("furn."):
                tx = fn["transform"]["translation"]["x"]
                tz = fn["transform"]["translation"]["z"]
                assert -2.5 <= tx <= 2.5
                assert -2.0 <= tz <= 2.0

        # 4. Selection-aware single-instance edit (percentage smaller & style restyling)
        bed_node = next(n for n in sc["nodes"] if "Bed" in n["name"] and "Bedside" not in n["name"])
        pct_resp = client.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={
                "prompt": "Make this object approximately 20 percent smaller",
                "selectedNodeIds": [bed_node["id"]],
                "contextScope": "selection",
                "autoApprove": True,
            },
            headers=headers,
        )
        assert pct_resp.status_code in (200, 201), pct_resp.text
        sc_after_pct = pct_resp.json()["sceneGraph"]
        bed_after = next(n for n in sc_after_pct["nodes"] if n["id"] == bed_node["id"])
        assert bed_after["transform"]["scale"]["x"] == pytest.approx(0.8, abs=1e-3)

        # Style change preserves room node count cleanly
        style_resp = client.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={"prompt": "Make this room look more Scandinavian", "autoApprove": True},
            headers=headers,
        )
        assert style_resp.status_code in (200, 201), style_resp.text
        sc_styled = style_resp.json()["sceneGraph"]
        assert len(sc_styled["nodes"]) == len(sc["nodes"])
        assert sc_styled["scene"]["metadata"]["projectStyle"]["styleName"] == "Scandinavian"

        # 5. Undo & Redo complete atomic room operation + style
        u1 = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert u1.status_code == 200
        u2 = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert u2.status_code == 200
        u3 = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert u3.status_code == 200
        assert len(u3.json()["nodes"]) == 0  # Bedroom creation rolled back as 1 logical op

        r1 = client.post(f"/api/v1/projects/{pid}/scene/redo", headers=headers)
        assert r1.status_code == 200
        assert len(r1.json()["nodes"]) == len(sc["nodes"])

        # 6. Project authorization isolation (User B blocked 403/404)
        assert client_b.get(f"/api/v1/projects/{pid}/ai/history", headers=headers_b).status_code in (403, 404)
        assert client_b.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={"prompt": "Add a chair", "autoApprove": True},
            headers=headers_b,
        ).status_code in (403, 404)

        # 7. Reset conversation clears messages without losing project geometry
        pre_count = len(client.get(f"/api/v1/projects/{pid}/scene", headers=headers).json()["nodes"])
        rst = client.post(f"/api/v1/projects/{pid}/ai/reset", headers=headers)
        assert rst.status_code == 200
        hist_after = client.get(f"/api/v1/projects/{pid}/ai/history", headers=headers).json()
        assert len(hist_after["messages"]) == 0
        post_count = len(client.get(f"/api/v1/projects/{pid}/scene", headers=headers).json()["nodes"])
        assert post_count == pre_count


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_phase5_typologies_variations_streaming_mock_failures_and_security() -> None:
    with TestClient(app) as client:
        headers, pid = _register_and_project(client, "varieties")

        # 1. Streaming NDJSON progress + 3 Living Room Variations (no scene mutations before approval)
        stream_resp = client.post(
            f"/api/v1/projects/{pid}/ai/propose/stream",
            json={"prompt": "Give me three living room designs", "autoApprove": False},
            headers=headers,
        )
        assert stream_resp.status_code == 200
        lines = [json.loads(line) for line in stream_resp.text.strip().splitlines() if line.strip()]
        assert lines[0]["stage"] == "context"
        assert lines[-1]["stage"] == "complete"
        var_prop = lines[-1]["result"]["proposal"]
        assert len(var_prop["previewData"]["variations"]) == 3
        assert len(client.get(f"/api/v1/projects/{pid}/scene", headers=headers).json()["nodes"]) == 0

        # Apply Variation #2 (index=1, Scandinavian)
        app_var = client.post(
            f"/api/v1/projects/{pid}/ai/proposals/{var_prop['id']}/approve",
            json={"variationIndex": 1},
            headers=headers,
        )
        assert app_var.status_code == 200, app_var.text
        sc_v2 = app_var.json()["sceneGraph"]
        assert any(n["materialOverrides"]["materialId"] == "mat.birch" for n in sc_v2["nodes"] if n.get("materialOverrides"))

        # 2. Additional typologies: two-storey house w/ garage, dining + 6 chairs, kitchen + island, warehouse + columns, office + workstations
        for prompt_txt, check_fn in [
            ("Build a two-storey house with a garage", lambda ns: any("Garage" in n["name"] for n in ns) and any("Second Floor" in n["name"] or "Upper Floor" in n["name"] for n in ns)),
            ("Add a dining table with six chairs", lambda ns: sum(1 for n in ns if "Dining Chair" in n["name"]) == 6),
            ("Create a kitchen with cabinets, a refrigerator, an oven and an island", lambda ns: any("Island" in n["name"] for n in ns) and any("Refrigerator" in n["name"] for n in ns)),
            ("Create a simple warehouse with structural columns", lambda ns: sum(1 for n in ns if "Structural Column" in n["name"]) == 6),
            ("Make a small office with two workstations", lambda ns: sum(1 for n in ns if "Workstation Desk" in n["name"]) == 2),
        ]:
            t_proj = client.post(
                "/api/v1/projects",
                json={"name": f"Typo {uuid.uuid4().hex[:6]}", "category": "building", "unitSystem": "meter"},
                headers=headers,
            )
            assert t_proj.status_code in (200, 201), t_proj.text
            t_pid = t_proj.json()["project"]["id"]
            r = client.post(
                f"/api/v1/projects/{t_pid}/ai/propose",
                json={"prompt": prompt_txt, "autoApprove": True},
                headers=headers,
            )
            assert r.status_code in (200, 201), f"{prompt_txt} failed: {r.text}"
            nodes_out = r.json()["sceneGraph"]["nodes"]
            assert check_fn(nodes_out), f"Check failed for {prompt_txt}: {[n['name'] for n in nodes_out]}"

        # 3. Conversation follow-up: move wardrobe opposite, nudge furniture, replace table
        pid_edit = client.post(
            "/api/v1/projects",
            json={"name": f"Edits {uuid.uuid4().hex[:6]}", "category": "interior", "unitSystem": "meter"},
            headers=headers,
        ).json()["project"]["id"]
        r_bed = client.post(
            f"/api/v1/projects/{pid_edit}/ai/propose",
            json={"prompt": "Create a 5 by 4 metre bedroom with a wardrobe and a dining table", "autoApprove": True},
            headers=headers,
        ).json()["sceneGraph"]
        wardrobe_before = next(n for n in r_bed["nodes"] if "Wardrobe" in n["name"])
        orig_wx = wardrobe_before["transform"]["translation"]["x"]

        r_opp = client.post(
            f"/api/v1/projects/{pid_edit}/ai/propose",
            json={"prompt": "Move the wardrobe to the opposite side of the room", "autoApprove": True},
            headers=headers,
        )
        assert r_opp.status_code in (200, 201)
        wardrobe_after = next(n for n in r_opp.json()["sceneGraph"]["nodes"] if n["id"] == wardrobe_before["id"])
        assert wardrobe_after["transform"]["translation"]["x"] == pytest.approx(-orig_wx, abs=1e-2)

        r_rep = client.post(
            f"/api/v1/projects/{pid_edit}/ai/propose",
            json={"prompt": "Replace the existing dining table with a sofa", "autoApprove": True},
            headers=headers,
        )
        assert r_rep.status_code in (200, 201)
        assert any("Sofa" in n["name"] for n in r_rep.json()["sceneGraph"]["nodes"])

        # 4. Security & validation: reject unknown operation types / code execution attempts
        with pytest.raises(ValueError):
            from stark_operation_schema import StructuredAIOperation
            StructuredAIOperation.model_validate({
                "operationType": "exec_python_sql",
                "targetNodeIds": [],
                "parameters": {"code": "import os; os.system('rm -rf /')"},
            })

        # Mock external LLM returning invalid schema -> rejected cleanly with 422
        with patch.object(
            OpenAICompatibleAdapter,
            "interpret",
            return_value=type("R", (), {
                "provider_name": "openai",
                "model_name": "gpt-4o-mini",
                "status": "proposed",
                "interpretation": "bad",
                "operations": [{"operationType": "execute_shell", "targetNodeIds": [], "parameters": {}}],
                "candidates": [],
                "variations": [],
                "usage_metrics": {},
            })(),
        ):
            mock_adapter = OpenAICompatibleAdapter("fake-key", "gpt-4o-mini", "", 5.0)
            with patch("app.api.v1.endpoints.ai.resolve_ai_runtime", return_value=({"enabled": True, "provider": "openai", "externalLlmConfigured": True}, mock_adapter)):
                bad_op_resp = client.post(
                    f"/api/v1/projects/{pid_edit}/ai/propose",
                    json={"prompt": "run shell code"},
                    headers=headers,
                )
                assert bad_op_resp.status_code == 422
                assert bad_op_resp.json()["error"]["code"] == "INVALID_AI_OPERATION_SCHEMA"

        # Mock AI provider timeout -> fallback to deterministic interpreter or explicit 502 error without corrupting scene
        settings = get_settings()
        with patch.object(settings, "AI_PROVIDER", "openai"), patch(
            "app.api.v1.endpoints.ai.resolve_ai_runtime",
            return_value=({"enabled": True, "provider": "openai", "externalLlmConfigured": True}, OpenAICompatibleAdapter("fake-key", "gpt-4o-mini", "", 1.0)),
        ), patch.object(OpenAICompatibleAdapter, "interpret", side_effect=httpx.ReadTimeout("timed out")):
            to_resp = client.post(
                f"/api/v1/projects/{pid_edit}/ai/propose",
                json={"prompt": "Add a chair", "autoApprove": False},
                headers=headers,
            )
            # Timeout triggers safe fallback interpretation
            assert to_resp.status_code in (200, 201)
            assert to_resp.json()["proposal"]["providerName"] == "openai_fallback"

        # 5. Missing/unavailable asset returns structured needs_clarification rather than silently substituting a cube
        unavail = client.post(
            f"/api/v1/projects/{pid}/ai/propose",
            json={"prompt": "Add a quantum spaceship warp core", "autoApprove": False},
            headers=headers,
        )
        assert unavail.status_code in (200, 201)
        # Ensure we didn't silently add a generic cube if no asset matches; check empty scene vs existing
        # Test specifically on an empty project:
        pid_empty = client.post(
            "/api/v1/projects",
            json={"name": f"EmptyUnavail {uuid.uuid4().hex[:6]}", "category": "interior", "unitSystem": "meter"},
            headers=headers,
        ).json()["project"]["id"]
        unavail2 = client.post(
            f"/api/v1/projects/{pid_empty}/ai/propose",
            json={"prompt": "Add a quantum spaceship warp core", "autoApprove": False},
            headers=headers,
        )
        assert unavail2.status_code in (200, 201)
        assert unavail2.json()["proposal"]["status"] == "needs_clarification"
        assert "No matching 3D asset" in unavail2.json()["proposal"]["interpretation"]
