from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Node(BaseModel):
    id: str
    type: str
    name: str
    direction: Literal["input", "output"] | None = None


class UpdateWorkflowsRequest(BaseModel):
    name: str
    workflows: dict[str, list[Node]]

    @classmethod
    def default(cls) -> "UpdateWorkflowsRequest":
        return cls(name="", workflows={})


class UpdateKritaDocumentsRequest(BaseModel):
    sid: str
    documents: list[str]
    previous_mappings: dict[str, str] = Field(default_factory=dict)


class DocumentMappingResponse(BaseModel):
    mapping: dict[str, str]


class KritaDocuments(BaseModel):
    documents: list[str]


def _migrate_legacy_save_image_state(value: object) -> object:
    """Convert the legacy target marker in place without changing its saved gap."""
    if not isinstance(value, dict):
        return value

    state = dict(value)
    state.pop("insert_direction", None)
    state.pop("layer_name", None)
    path = state.get("path")
    if not isinstance(path, list):
        return state

    marker_indices = [index for index, token in enumerate(path) if isinstance(token, dict) and token.get("type") == "target"]
    if len(marker_indices) != 1:
        return state

    marker_index = marker_indices[0]
    migrated_path = list(path)
    migrated_path[marker_index] = {"quuid": None, "type": "insertion"}

    # A marker at the beginning of Krita's bottom-to-top token sequence has
    # no sibling below it. Treat this legacy slot as Not set.
    if marker_index == 0:
        state["path"] = [{"quuid": None, "type": "insertion"}]
        return state

    previous = migrated_path[marker_index - 1]
    if not isinstance(previous, dict) or previous.get("type") not in {"layer", "group_end"} or previous.get("quuid") is None:
        state["path"] = [{"quuid": None, "type": "insertion"}]
        return state

    state["path"] = migrated_path
    return state


class FlatLayerToken(BaseModel):
    quuid: str | None
    type: Literal["layer", "group_start", "group_end", "insertion"]


class SaveImageState(BaseModel):
    id: str
    type: Literal["KritaSaveImage-15347"]
    document_id: str
    path: list[FlatLayerToken]

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_target_state(cls, value: object) -> object:
        return _migrate_legacy_save_image_state(value)

    @model_validator(mode="after")
    def validate_insertion_marker(self) -> "SaveImageState":
        marker_indices = [index for index, token in enumerate(self.path) if token.type == "insertion"]
        if len(marker_indices) != 1:
            message = "Save Image state must contain exactly one insertion marker"
            raise ValueError(message)
        marker_index = marker_indices[0]
        if self.path[marker_index].quuid is not None:
            message = "The insertion marker must not reference a Krita layer"
            raise ValueError(message)
        if marker_index == 0:
            if len(self.path) != 1:
                message = "An unset insertion position cannot contain layer tokens"
                raise ValueError(message)
            return self
        anchor = self.path[marker_index - 1]
        if anchor.type not in {"layer", "group_end"} or anchor.quuid is None:
            message = "The insertion marker must follow an existing layer or group boundary"
            raise ValueError(message)
        return self

    @property
    def has_insertion_position(self) -> bool:
        marker_indices = [index for index, token in enumerate(self.path) if token.type == "insertion"]
        if len(marker_indices) != 1 or marker_indices[0] == 0:
            return False
        anchor = self.path[marker_indices[0] - 1]
        return anchor.type in {"layer", "group_end"} and anchor.quuid is not None


class LoadImageState(BaseModel):
    id: str
    type: Literal["KritaLoadImage-15347"]
    document_id: str
    layer_ids: list[str] = Field(default_factory=list)
    layer_names: list[str] = Field(default_factory=list)
    snapshot_revision: str = ""
    selection_generation: int = 0
    snapshot_pending: bool = False
    placeholder: bool = False


class LoadImageExecutionState(BaseModel):
    id: str
    type: Literal["KritaLoadImage-15347"]
    document_id: str
    snapshot_revision: str = ""


KritaNodeState = SaveImageState | LoadImageState


class KritaNodeStateUpdate(BaseModel):
    deleted: bool = False
    state: KritaNodeState | None = None
    document_id: str | None = None
    id: str | None = None
    type: str | None = None


class LayerCreateNotification(BaseModel):
    transfer_id: str
    state: SaveImageState
    batch_index: int = 0
    batch_size: int = 1
