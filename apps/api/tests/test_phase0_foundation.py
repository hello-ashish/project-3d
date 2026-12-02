from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, select

from app.api.v1.endpoints.scenes import _restore_node_from_snapshot, _snapshot_node, _to_node_schema
from app.db.models import AssetDefinitionModel, ProjectModel, SceneModel, SceneNodeModel, UserModel
from app.db.session import check_database_health, get_session_factory
from stark_shared_types import AssetDefinitionSpec


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase0_asset_definition_and_scene_node_instance_compatibility() -> None:
    slug = f"test.wall.{uuid.uuid4().hex[:8]}"
    email = f"phase0-{uuid.uuid4()}@example.com"
    project_id = uuid.uuid4()
    scene_id = uuid.uuid4()
    def_id = uuid.uuid4()
    node_id = uuid.uuid4()

    with get_session_factory()() as db:
        try:
            user = UserModel(
                email=email,
                display_name="Phase0 Auditor",
                password_hash="not-used",
                is_active=True,
            )
            db.add(user)
            db.flush()

            project = ProjectModel(
                id=project_id,
                owner_id=user.id,
                name="Phase0 Audit Project",
                category="building",
                unit_system="meter",
            )
            db.add(project)
            db.flush()

            scene = SceneModel(
                id=scene_id,
                project_id=project.id,
                name="Primary Scene",
            )
            db.add(scene)
            db.flush()

            asset_def = AssetDefinitionModel(
                id=def_id,
                slug=slug,
                name="Parametric Wall",
                source_kind="parametric",
                category="architectural",
                subcategory="walls",
                geometry_type="parametric",
                version=1,
                parameter_schema=[
                    {
                        "key": "width",
                        "label": "Width",
                        "fieldType": "number",
                        "defaultValue": 3.0,
                        "minValue": 0.2,
                        "maxValue": 50.0,
                        "step": 0.05,
                        "unit": "m",
                        "affectsGeometry": True,
                    }
                ],
                default_parameters={"width": 3.0, "height": 2.8, "thickness": 0.25},
                default_material={"material": "painted_wall"},
                license_info={"licenseId": "STARK-BuiltIn-1.0", "commercialAllowed": True},
                tags=["wall"],
            )
            db.add(asset_def)
            db.flush()

            spec = AssetDefinitionSpec.model_validate(
                {
                    "id": asset_def.id,
                    "slug": asset_def.slug,
                    "name": asset_def.name,
                    "sourceKind": asset_def.source_kind,
                    "category": asset_def.category,
                    "subcategory": asset_def.subcategory,
                    "geometryType": asset_def.geometry_type,
                    "version": asset_def.version,
                    "parameterSchema": asset_def.parameter_schema,
                    "defaultParameters": asset_def.default_parameters,
                    "defaultMaterial": asset_def.default_material,
                    "licenseInfo": asset_def.license_info,
                    "isPublic": asset_def.is_public,
                    "tags": asset_def.tags,
                    "createdAt": asset_def.created_at,
                    "updatedAt": asset_def.updated_at,
                }
            )
            assert spec.slug == slug

            node = SceneNodeModel(
                id=node_id,
                scene_id=scene.id,
                name="North Wall Instance",
                node_type="mesh",
                asset_definition_id=asset_def.id,
                asset_version=1,
                geometry_type="parametric",
                parametric_config={"width": 4.2, "height": 2.8, "thickness": 0.25},
                material_overrides={"material": "stone"},
                instance_properties={"snapToGrid": True},
            )
            db.add(node)
            db.flush()

            schema_node = _to_node_schema(node)
            assert schema_node.asset_definition_id == asset_def.id
            assert schema_node.asset_version == 1
            assert schema_node.geometry_type == "parametric"
            assert schema_node.parametric_config["width"] == 4.2
            assert schema_node.material_overrides["material"] == "stone"
            assert schema_node.instance_properties["snapToGrid"] is True

            # Verify Undo/Redo snapshot & restore preserve all Phase 0 instance fields
            snap = _snapshot_node(node)
            db.execute(delete(SceneNodeModel).where(SceneNodeModel.id == node_id))
            db.flush()
            restored = _restore_node_from_snapshot(db, snap)
            db.flush()
            assert restored.asset_definition_id == asset_def.id
            assert restored.parametric_config == {"width": 4.2, "height": 2.8, "thickness": 0.25}
            assert restored.material_overrides == {"material": "stone"}
        finally:
            db.rollback()
            db.execute(delete(AssetDefinitionModel).where(AssetDefinitionModel.slug == slug))
            db.execute(delete(SceneModel).where(SceneModel.project_id == project_id))
            db.execute(delete(UserModel).where(UserModel.email == email))
            db.commit()
