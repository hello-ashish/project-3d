"""Phase 9 real-workload benchmark runner executed inside stark_api container.

Measures genuine latency & payload metrics against PostgreSQL + LocalStorageAdapter + Open3D
across increasing scene sizes (10, 50, 120 objects) with zero synthetic numbers.
"""
from __future__ import annotations

import json
import time
import uuid

from fastapi.testclient import TestClient

from app.main import app


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 2)


def run_benchmark() -> dict:
    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"bench-{uuid.uuid4()}@example.com",
            "displayName": "Benchmark Runner",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    # 1. Catalog load & 3D GLB model fetch
    t0 = time.perf_counter()
    cat_resp = client.get("/api/v1/library/assets", params={"page_size": 50}, headers=headers)
    catalog_ms = _ms(t0)
    assert cat_resp.status_code == 200
    items = cat_resp.json()["items"]
    chair_item = next(i for i in items if i["slug"] == "furn.chair")
    wall_item = next(i for i in items if i["slug"] == "arch.wall")
    sofa_item = next(i for i in items if i["slug"] == "furn.sofa")

    t0 = time.perf_counter()
    model_resp = client.get(f"/api/v1/library/assets/{chair_item['id']}/model?lod=high", headers=headers)
    model_fetch_ms = _ms(t0)
    assert model_resp.status_code == 200
    chair_glb_bytes = len(model_resp.content)

    # 2. Scale complexity tests: 10, 50, 120 objects
    tiers = []
    for target_count in (10, 50, 120):
        t0 = time.perf_counter()
        proj = client.post(
            "/api/v1/projects",
            json={"name": f"Bench-{target_count}", "category": "interior", "unitSystem": "meter"},
            headers=headers,
        ).json()["project"]
        pid = proj["id"]
        create_proj_ms = _ms(t0)

        insert_times: list[float] = []
        pool = [chair_item, wall_item, sofa_item]
        last_node_id = None
        for idx in range(target_count):
            asset = pool[idx % len(pool)]
            row = idx // 10
            col = idx % 10
            t_ins = time.perf_counter()
            r = client.post(
                f"/api/v1/projects/{pid}/scene/instances",
                json={
                    "assetId": asset["id"],
                    "position": {"x": col * 1.4, "y": 0.45, "z": row * 1.8},
                },
                headers=headers,
            )
            assert r.status_code == 201
            insert_times.append(_ms(t_ins))
            last_node_id = r.json()["insertedNodeId"]

        # Scene load after N objects
        t0 = time.perf_counter()
        sg_resp = client.get(f"/api/v1/projects/{pid}/scene", headers=headers)
        scene_load_ms = _ms(t0)
        assert sg_resp.status_code == 200

        # Transform mutation latency
        t0 = time.perf_counter()
        tr_resp = client.patch(
            f"/api/v1/projects/{pid}/scene/nodes/{last_node_id}",
            json={"transform": {"translation": {"x": 2.5, "y": 0.45, "z": 3.0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}}},
            headers=headers,
        )
        transform_ms = _ms(t0)
        assert tr_resp.status_code == 200

        # Explicit save checkpoint + restore latency
        t0 = time.perf_counter()
        ver_resp = client.post(
            f"/api/v1/projects/{pid}/versions",
            json={"label": f"Checkpoint-{target_count}"},
            headers=headers,
        )
        version_save_ms = _ms(t0)
        assert ver_resp.status_code == 201
        vid = ver_resp.json()["id"]

        t0 = time.perf_counter()
        rest_resp = client.post(f"/api/v1/projects/{pid}/versions/{vid}/restore", headers=headers)
        version_restore_ms = _ms(t0)
        assert rest_resp.status_code == 200

        # Scene GLB export latency & payload size
        t0 = time.perf_counter()
        exp_resp = client.get(f"/api/v1/projects/{pid}/scene/export/glb", headers=headers)
        export_glb_ms = _ms(t0)
        assert exp_resp.status_code == 200

        insert_times.sort()
        tiers.append({
            "objectCount": target_count,
            "createProjectMs": create_proj_ms,
            "insertAvgMs": round(sum(insert_times) / len(insert_times), 2),
            "insertP95Ms": insert_times[int(len(insert_times) * 0.95)],
            "sceneLoadMs": scene_load_ms,
            "transformPatchMs": transform_ms,
            "versionSaveMs": version_save_ms,
            "versionRestoreMs": version_restore_ms,
            "exportGlbMs": export_glb_ms,
            "exportGlbBytes": len(exp_resp.content),
        })

    return {
        "catalogFetch50Ms": catalog_ms,
        "chairGlbFetchMs": model_fetch_ms,
        "chairGlbBytes": chair_glb_bytes,
        "tiers": tiers,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
