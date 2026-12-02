import logging
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal, cast

from krita import Document, Node
from pydantic import BaseModel

from ..models import FlatLayerToken, KritaLayerType

LOGGER = logging.getLogger(__name__)


class LayerUtils:
    @staticmethod
    def flatten_tree(roots: list[Node]) -> list[Node]:
        remaining = list(reversed(roots))
        flat_list = []

        while len(remaining) > 0:
            node = remaining.pop()

            if node is None:
                continue

            flat_list.append(node)
            node_type = cast("KritaLayerType", node.type())
            if node_type == "grouplayer":
                children = [n for n in reversed(node.childNodes()) if isinstance(n, Node)]
                remaining += children

        return flat_list

    @classmethod
    def to_flat_tokens(cls, roots: list[Node]) -> list[FlatLayerToken]:
        result: list[FlatLayerToken] = []

        for node in roots:
            if node is None:
                continue

            node_children = node.childNodes()
            is_parent = cast("KritaLayerType", node.type()) == "grouplayer"
            if is_parent:
                result.append(FlatLayerToken(quuid=node.uniqueId(), type="group_start"))
                result += cls.to_flat_tokens(node_children)
                result.append(FlatLayerToken(quuid=node.uniqueId(), type="group_end"))
            else:
                result.append(FlatLayerToken(quuid=node.uniqueId(), type="layer"))

        return result

    @staticmethod
    def insertion_position_indices(tokens: list[FlatLayerToken]) -> dict[str, int]:
        """Map every insertable layer/group UUID to the token index immediately above it."""
        group_ends = {str(token.quuid): index for index, token in enumerate(tokens) if token.type == "group_end"}
        positions: dict[str, int] = {}
        for index, token in enumerate(tokens):
            if token.quuid is None:
                continue
            node_id = str(token.quuid)
            if token.type == "layer":
                positions[node_id] = index + 1
            elif token.type == "group_start":
                group_end = group_ends.get(node_id)
                if group_end is None:
                    message = f"Could not find the closing token for group {node_id}"
                    raise ValueError(message)
                # A group is an anchor in its parent's list, so place the marker
                # after its complete subtree rather than inside the group.
                positions[node_id] = group_end + 1
        return positions

    @classmethod
    def capture_insertion_position(
        cls,
        document: Document,
        anchor: Node,
    ) -> list[FlatLayerToken]:
        tokens = cls.to_flat_tokens(document.topLevelNodes())
        position_index = cls.insertion_position_indices(tokens).get(str(anchor.uniqueId()))
        if position_index is None:
            message = f"Layer {anchor.uniqueId()} is not present in the layer snapshot"
            raise ValueError(message)
        tokens.insert(position_index, FlatLayerToken(quuid=None, type="insertion"))
        return tokens

    @classmethod
    def capture_insertion_position_after_node(
        cls,
        document: Document,
        node: Node,
    ) -> list[FlatLayerToken] | None:
        """Capture the gap visually above an inserted layer."""
        tokens = cls.to_flat_tokens(document.topLevelNodes())
        node_id = str(node.uniqueId())
        node_index = next(
            (
                index
                for index, token in enumerate(tokens)
                if token.type == "layer" and token.quuid is not None and str(token.quuid) == node_id
            ),
            None,
        )
        if node_index is None:
            return None

        tokens.insert(node_index + 1, FlatLayerToken(quuid=None, type="insertion"))
        return cls.rebase_position(document, tokens)

    @staticmethod
    def _insertion_marker_index(path: list[FlatLayerToken]) -> int:
        marker_indices = [index for index, token in enumerate(path) if token.type == "insertion"]
        if len(marker_indices) != 1:
            message = f"Expected one insertion marker, found {len(marker_indices)}"
            raise ValueError(message)
        marker_index = marker_indices[0]
        if path[marker_index].quuid is not None:
            message = "An insertion marker must not reference a Krita layer"
            raise ValueError(message)
        return marker_index

    @staticmethod
    def _expand_legacy_empty_groups(
        path: list[FlatLayerToken],
        current_tokens: list[FlatLayerToken],
    ) -> list[FlatLayerToken]:
        """Expand formerly empty groups in old snapshots to their current boundaries."""
        group_ranges: dict[str, tuple[int, int]] = {}
        group_starts: dict[str, int] = {}
        for index, token in enumerate(current_tokens):
            if token.quuid is None:
                continue
            node_id = str(token.quuid)
            if token.type == "group_start":
                group_starts[node_id] = index
            elif token.type == "group_end" and node_id in group_starts:
                group_ranges[node_id] = (group_starts[node_id], index)

        expanded: list[FlatLayerToken] = []
        for token in path:
            node_id = str(token.quuid) if token.quuid is not None else None
            group_range = group_ranges.get(node_id) if token.type == "layer" else None
            if group_range is None:
                expanded.append(token)
                continue
            start, end = group_range
            expanded.extend(current_tokens[start : end + 1])
        return expanded

    @staticmethod
    def marker_parent_id(
        tokens: list[FlatLayerToken],
        marker_index: int,
    ) -> tuple[bool, str | None]:
        """Return the enclosing group for the marker, validating group boundaries."""
        parents: list[str] = []
        for token in tokens[:marker_index]:
            node_id = str(token.quuid) if token.quuid is not None else None
            if token.type == "group_start":
                if node_id is None:
                    return False, None
                parents.append(node_id)
            elif token.type == "group_end":
                if not parents or parents[-1] != node_id:
                    return False, None
                parents.pop()
        return True, parents[-1] if parents else None

    @classmethod
    def _rebase_insertion_position(
        cls,
        path: list[FlatLayerToken],
        current_tokens: list[FlatLayerToken],
    ) -> tuple[list[FlatLayerToken], FlatLayerToken | None, FlatLayerToken | None] | None:
        cls._insertion_marker_index(path)
        # A marker by itself is the explicit Not set state, not a position
        # that should be rebased into the document root.
        if len(path) == 1:
            return None

        rebased_path = cls._expand_legacy_empty_groups(path, current_tokens)
        rebased, parent_token, sibling_token = cls.rebase(rebased_path, current_tokens)
        # In Krita's bottom-to-top token order, the token immediately before
        # the marker identifies the sibling below the insertion position.
        # No sibling means the marker is at the end of that sibling list.
        if sibling_token is None or sibling_token.type not in {"layer", "group_end"} or sibling_token.quuid is None:
            return None

        marker_index = cls._insertion_marker_index(rebased)
        valid_parent, actual_parent_id = cls.marker_parent_id(rebased, marker_index)
        expected_parent_id = str(parent_token.quuid) if parent_token is not None and parent_token.quuid is not None else None
        if not valid_parent or actual_parent_id != expected_parent_id:
            return None
        if parent_token is not None and parent_token.type != "group_start":
            return None

        return rebased, parent_token, sibling_token

    @classmethod
    def rebase_position(
        cls,
        document: Document,
        path: list[FlatLayerToken],
    ) -> list[FlatLayerToken] | None:
        """Rebase a saved insertion position; return None if it now ends a sibling list."""
        current_tokens = cls.to_flat_tokens(document.topLevelNodes())
        details = cls._rebase_insertion_position(path, current_tokens)
        return details[0] if details is not None else None

    @staticmethod
    def _root_insertion_path(document: Document) -> "LayerRelativePath | None":
        root = document.rootNode()
        if root is None:
            return None
        return LayerRelativePath(parent=root, sibling=None)

    @staticmethod
    def _try_add_child(parent: Node, node: Node, sibling: Node | None) -> bool:
        try:
            inserted = parent.addChildNode(node, sibling)
        except Exception:
            LOGGER.exception("Krita rejected a generated layer insertion attempt")
            return node.parentNode() is not None
        return bool(inserted) or node.parentNode() is not None

    @classmethod
    def _insert_at_root(cls, document: Document, node: Node) -> bool:
        root_path = cls._root_insertion_path(document)
        return root_path is not None and cls._try_add_child(root_path.parent, node, None)

    @classmethod
    def insert_node(cls, document: Document, node: Node, path: list[FlatLayerToken]) -> None:
        relative_path = cls.rebase_path(document, path)
        if relative_path is not None and cls._try_add_child(relative_path.parent, node, relative_path.sibling):
            return

        if relative_path is not None and relative_path.sibling is not None:
            LOGGER.warning("Krita rejected the saved insertion position; retrying at the document root")

        if cls._insert_at_root(document, node):
            return

        message = "Krita rejected the generated layer insertion at its saved position and document root"
        raise RuntimeError(message)

    @classmethod
    def rebase_path(cls, document: "Document", path: list[FlatLayerToken]) -> "LayerRelativePath | None":
        root_path = cls._root_insertion_path(document)
        if root_path is None:
            return None

        try:
            roots = document.topLevelNodes()
            current_tokens = cls.to_flat_tokens(roots)
            details = cls._rebase_insertion_position(path, current_tokens)
            if details is None:
                LOGGER.warning("The saved insertion position is no longer valid; inserting the generated layer at the document root")
                return root_path

            _rebased, parent_token, sibling_token = details
            all_layers = cls.flatten_tree(roots)

            if parent_token is None:
                parent = document.rootNode()
            else:
                parent = next(
                    (layer for layer in all_layers if str(layer.uniqueId()) == str(parent_token.quuid)),
                    None,
                )

            sibling = next(
                (layer for layer in all_layers if str(layer.uniqueId()) == str(sibling_token.quuid)),
                None,
            )
            if parent is None or sibling is None:
                LOGGER.warning("The saved insertion parent or sibling could not be resolved; inserting at the document root")
                return root_path

            sibling_parent = sibling.parentNode()
            if sibling_parent is None or str(sibling_parent.uniqueId()) != str(parent.uniqueId()):
                LOGGER.warning("The saved insertion sibling moved to a different parent; inserting at the document root")
                return root_path

            return LayerRelativePath(parent=parent, sibling=sibling)
        except Exception:
            LOGGER.exception("Could not rebase the saved insertion position; inserting the generated layer at the document root")
            return root_path

    @classmethod
    def rebase(  # noqa: C901, PLR0912
        cls,
        out_of_date: list[FlatLayerToken],
        up_to_date: list[FlatLayerToken],
    ) -> tuple[list[FlatLayerToken], FlatLayerToken | None, FlatLayerToken | None]:
        if len([token for token in out_of_date if token.type == "insertion"]) != 1:
            message = "The out of date branch must contain exactly one insertion marker"
            raise ValueError(message)

        token_index, marker = next((i, token) for i, token in enumerate(out_of_date) if token.type == "insertion")
        if marker.quuid is not None:
            message = "An insertion marker must not reference a Krita layer"
            raise ValueError(message)

        if any(token.type == "insertion" for token in up_to_date):
            message = "The up to date branch must not contain an insertion marker"
            raise ValueError(message)

        out_of_date_no_token = [token for token in out_of_date if token.type != "insertion"]

        matcher = SequenceMatcher(None, out_of_date_no_token, up_to_date)
        actions: list[FlatTokenAction] = []

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "replace":
                src_slice = out_of_date_no_token[i1:i2]
                dest_slice = up_to_date[j1:j2]

                common_len = min(len(src_slice), len(dest_slice))

                for k in range(common_len):
                    actions.append(FlatTokenAction(type="replace", token=dest_slice[k], index=i1 + k))

                if len(src_slice) > len(dest_slice):
                    for k in range(common_len, len(src_slice)):
                        actions.append(FlatTokenAction(type="delete", token=src_slice[k], index=i1 + k))

                elif len(dest_slice) > len(src_slice):
                    insertion_start = i1 + common_len
                    for k in range(common_len, len(dest_slice)):
                        actions.append(FlatTokenAction(type="create", token=dest_slice[k], index=insertion_start))

            elif tag == "delete":
                for k in range(i1, i2):
                    actions.append(FlatTokenAction(type="delete", token=out_of_date_no_token[k], index=k))

            elif tag == "insert":
                for k in range(j1, j2):
                    actions.append(FlatTokenAction(type="create", token=up_to_date[k], index=i1))

        rebased, token_index = cls._apply_actions(actions, out_of_date, token_index)

        parent = None
        parent_index = token_index
        level = 0
        while parent_index > 0:
            parent_index -= 1
            if rebased[parent_index].type == "group_start":
                level += 1
            elif rebased[parent_index].type == "group_end":
                level -= 1

            if level > 0:
                parent = rebased[parent_index]
                break

        sibling = None
        sibling_index = token_index - 1

        if sibling_index >= 0 and rebased[sibling_index].type != "group_start":
            sibling = rebased[sibling_index]

        return rebased, parent, sibling

    @staticmethod
    def _apply_actions(actions: list["FlatTokenAction"], tokens: list[FlatLayerToken], token_index: int) -> tuple[list[FlatLayerToken], int]:
        tokens = list(tokens)
        shift = 0

        for action in actions:
            current_action_index = action.index + shift

            if action.type == "replace":
                if current_action_index < token_index:
                    tokens[current_action_index] = action.token
                else:
                    tokens[current_action_index + 1] = action.token

                continue

            if current_action_index < token_index:
                if action.type == "create":
                    tokens.insert(current_action_index, action.token)
                    token_index += 1
                    shift += 1
                elif action.type == "delete":
                    tokens.pop(current_action_index)
                    token_index -= 1
                    shift -= 1
            else:
                actual_insertion_point = current_action_index + 1

                if action.type == "create":
                    tokens.insert(actual_insertion_point, action.token)
                    shift += 1
                elif action.type == "delete":
                    tokens.pop(actual_insertion_point)
                    shift -= 1

        return tokens, token_index


class FlatTokenAction(BaseModel):
    type: Literal["create", "delete", "replace"]
    token: FlatLayerToken
    index: int


@dataclass
class LayerRelativePath:
    parent: Node
    sibling: Node | None
