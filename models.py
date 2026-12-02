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


class FlatLayerToken(BaseModel):
    quuid: str | None
    type: Literal["layer", "group_start", "group_end", "insertion", "target"]

    @model_validator(mode="before")
    @classmethod
    def migrate_target_marker(cls, value: object) -> object:
        if not isinstance(value, dict) or value.get("type") != "target":
            return value
        migrated = dict(value)
        migrated["type"] = "insertion"
        migrated["quuid"] = None
        return migrated


class SaveImageState(BaseModel):
    id: str
    type: Literal["KritaSaveImage-15347"]
    document_id: str
    path: list[FlatLayerToken]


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
