from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

LengthUnit = Literal["meter", "centimeter", "millimeter"]
UpAxis = Literal["Y", "Z"]
Handedness = Literal["right", "left"]


class CoordinateConventionSpec(BaseModel):
    """Canonical coordinate frame and physical units specification."""

    model_config = ConfigDict(frozen=True)

    handedness: Handedness = "right"
    up_axis: UpAxis = Field(default="Y", alias="upAxis")
    forward_axis: Literal["-Z", "+Z", "+Y", "-Y"] = Field(default="-Z", alias="forwardAxis")
    linear_unit: LengthUnit = Field(default="meter", alias="linearUnit")
    angular_unit: Literal["radian"] = Field(default="radian", alias="angularUnit")
    quaternion_order: Literal["xyzw"] = Field(default="xyzw", alias="quaternionOrder")


DEFAULT_COORDINATE_CONVENTION = CoordinateConventionSpec()


class Vector3(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class Quaternion(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    w: float = 1.0


class Transform3D(BaseModel):
    """3D local/parent transform using meters and unit quaternion [x, y, z, w]."""

    translation: Vector3 = Field(default_factory=Vector3)
    rotation: Quaternion = Field(default_factory=Quaternion)
    scale: Vector3 = Field(default_factory=lambda: Vector3(x=1.0, y=1.0, z=1.0))


class BoundingBox3D(BaseModel):
    min: Vector3
    max: Vector3
