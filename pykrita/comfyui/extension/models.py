from typing import Any, Literal

from pydantic import BaseModel, model_validator

NodeDirection = Literal["input", "output"]


class StatusRequest(BaseModel):
    status: dict[str, Any]
    sid: str


class Node(BaseModel):
    id: str
    type: str
    name: str
    direction: NodeDirection


class UpdateWorkflowsRequest(BaseModel):
    name: str
    workflows: dict[str, list[Node]]


class UpdateDocumentsRequest(BaseModel):
    documents: list[str]
    previous_mappings: dict[str, str]


class DocumentMappingResponse(BaseModel):
    mapping: dict[str, str]


class FlatLayerToken(BaseModel):
    quuid: Any | None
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

    def __hash__(self) -> int:
        q = str(self.quuid if self.quuid is not None else "")
        return hash(q + self.type)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, FlatLayerToken):
            return False

        return self.type == other.type and str(self.quuid) == str(other.quuid)


class UiNodeState(BaseModel):
    id: str
    type: str
    document_id: str


class SaveImageState(UiNodeState):
    path: list[FlatLayerToken]

    @property
    def has_insertion_position(self) -> bool:
        markers = [index for index, token in enumerate(self.path) if token.type == "insertion"]
        if len(markers) != 1 or markers[0] == 0:
            return False
        return self.path[markers[0] - 1].type in {"layer", "group_end"}


class LoadImageState(UiNodeState):
    layer_ids: list[str]
    layer_names: list[str]
    snapshot_revision: str
    selection_generation: int = 0
    snapshot_pending: bool = False
    placeholder: bool = False


KritaLayerType = Literal[
    "paintlayer",
    "vectorlayer",
    "grouplayer",
    "filelayer",
    "filterlayer",
    "filllayer",
    "clonelayer",
    "transformmask",
    "referenceimageslayer",
    "transparencymask",
    "filtermask",
    "selectionmask",
    "colorizemask",
]


class LayerCreateNotification(BaseModel):
    transfer_id: str
    state: SaveImageState
    batch_index: int = 0
    batch_size: int = 1
