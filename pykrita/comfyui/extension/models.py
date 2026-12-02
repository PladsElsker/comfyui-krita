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


def _migrate_legacy_save_image_state(value: object) -> object:
    """Convert legacy target-based snapshots into structural insertion positions."""
    if not isinstance(value, dict):
        return value

    state = dict(value)
    direction = state.pop("insert_direction", "above")
    state.pop("layer_name", None)
    path = state.get("path")
    if not isinstance(path, list):
        return state

    marker_indices = [
        index
        for index, token in enumerate(path)
        if isinstance(token, dict) and token.get("type") == "target"
    ]
    if len(marker_indices) != 1:
        return state

    marker_index = marker_indices[0]
    marker = path[marker_index]
    anchor_id = marker.get("quuid")
    insertion_marker = {"quuid": None, "type": "insertion"}

    if anchor_id is None:
        state["path"] = [insertion_marker]
        return state

    if direction == "above":
        migrated_path = list(path)
        migrated_path[marker_index] = insertion_marker
        state["path"] = migrated_path
        return state

    if direction != "below":
        state["path"] = [insertion_marker]
        return state

    path_without_marker = [token for index, token in enumerate(path) if index != marker_index]
    anchor_index = next(
        (
            index
            for index, token in enumerate(path_without_marker)
            if isinstance(token, dict)
            and str(token.get("quuid")) == str(anchor_id)
            and token.get("type") in {"layer", "group_start"}
        ),
        None,
    )
    if anchor_index is None:
        state["path"] = [insertion_marker]
        return state

    anchor = path_without_marker[anchor_index]
    if anchor.get("type") == "group_start":
        group_end_index = next(
            (
                index
                for index in range(anchor_index + 1, len(path_without_marker))
                if isinstance(path_without_marker[index], dict)
                and path_without_marker[index].get("type") == "group_end"
                and str(path_without_marker[index].get("quuid")) == str(anchor_id)
            ),
            None,
        )
        if group_end_index is None:
            state["path"] = [insertion_marker]
            return state
        insertion_index = group_end_index + 1
    else:
        insertion_index = anchor_index + 1

    path_without_marker.insert(insertion_index, insertion_marker)
    state["path"] = path_without_marker
    return state


class FlatLayerToken(BaseModel):
    quuid: Any | None
    type: Literal["layer", "group_start", "group_end", "insertion"]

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
