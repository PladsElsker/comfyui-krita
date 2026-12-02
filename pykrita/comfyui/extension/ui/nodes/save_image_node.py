import logging
from typing import ClassVar, cast

from krita import DockWidget, Document, Node as KritaNode, Window
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPalette

from comfyui.extension.layer_tree.document_change_tracker import document_change_tracker
from comfyui.extension.layer_tree.selection_modal import select_insertion_position
from comfyui.extension.layer_tree.utils import LayerUtils
from comfyui.extension.models import FlatLayerToken, Node, SaveImageState, UiNodeState
from comfyui.extension.ui.icons import SAVE_ICON
from comfyui.extension.ui.micro.buttons import TargetEditButton

from .comfyui_node import ComfyUiNode

LOGGER = logging.getLogger(__name__)


class SaveImageNode(ComfyUiNode):
    type: ClassVar[str] = "KritaSaveImage-15347"

    def __init__(self, docker: DockWidget, node: Node, window: Window, document: Document, document_id: str) -> None:
        super().__init__(docker, node, SAVE_ICON, document_id)
        self.setObjectName("SaveImageNode")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, on=True)
        self.window = window
        self.document = document
        self.insertion_path: list[FlatLayerToken] = []
        self._modal_active = False
        self._change_tracker = document_change_tracker()

        self.set_title_text(node.name)
        self._update_position_info(is_set=False)
        self._configure_position_edit_style()

        self.position_button = TargetEditButton()
        self.position_button.setToolTip("Choose insertion position")
        self.position_button.clicked.connect(self._toggle_position_editing)
        self.set_action_buttons([self.position_button])

        self._change_tracker.watch(document, window, self, self._on_document_changed)

    @staticmethod
    def _not_set_path() -> list[FlatLayerToken]:
        return [FlatLayerToken(quuid=None, type="insertion")]

    @staticmethod
    def _path_has_marker(path: list[FlatLayerToken]) -> bool:
        return sum(token.type == "insertion" for token in path) == 1

    @classmethod
    def _path_is_configured(cls, path: list[FlatLayerToken]) -> bool:
        if not cls._path_has_marker(path):
            return False
        marker_index = next(index for index, token in enumerate(path) if token.type == "insertion")
        if marker_index == 0 or path[marker_index].quuid is not None:
            return False
        anchor = path[marker_index - 1]
        return anchor.type in {"layer", "group_end"} and anchor.quuid is not None

    def initialize_state(self) -> None:
        if self.insertion_path:
            return
        self.insertion_path = self._not_set_path()
        self._update_position_info(is_set=False)
        self._consolidate_state()

    def cleanup(self) -> None:
        self._change_tracker.unwatch(self.document, self)
        self._set_position_editing_feedback(editing=False)

    def apply(self, node_state: UiNodeState) -> None:
        state = cast("SaveImageState", node_state)
        incoming_path = list(state.path)
        configured = self._path_is_configured(incoming_path)
        if configured:
            try:
                rebased_path = LayerUtils.rebase_position(self.document, incoming_path)
            except (RuntimeError, ValueError):
                LOGGER.exception("Could not rebase the synchronized Save Image insertion position")
                rebased_path = None
            incoming_path = self._not_set_path() if rebased_path is None else rebased_path
        else:
            incoming_path = self._not_set_path()

        # NodeListWidget registers this same state object immediately after apply().
        # Normalize it in place so the cached state cannot overwrite the rebased path.
        state.path = incoming_path
        self.insertion_path = incoming_path
        self._update_position_info(is_set=self._path_is_configured(self.insertion_path))

    def _toggle_position_editing(self, _checked: bool) -> None:
        if self._modal_active:
            return

        self._modal_active = True
        self._set_position_editing_feedback(editing=True)
        try:
            selected_path = select_insertion_position(
                self.document,
                selected_path=self.insertion_path if self._path_is_configured(self.insertion_path) else None,
                parent=self,
            )
            if selected_path is not None:
                self._set_insertion_position(selected_path)
        finally:
            self._modal_active = False
            self._set_position_editing_feedback(editing=False)

    def _set_insertion_position(self, path: list[FlatLayerToken]) -> None:
        try:
            rebased_path = LayerUtils.rebase_position(self.document, path)
        except (RuntimeError, ValueError):
            LOGGER.exception("Could not validate the selected Save Image insertion position")
            rebased_path = None

        self.insertion_path = rebased_path if rebased_path is not None else self._not_set_path()
        self._update_position_info(is_set=rebased_path is not None)
        self._consolidate_state()

    def _on_document_changed(self) -> None:
        if self._modal_active or not self._path_is_configured(self.insertion_path):
            return

        try:
            rebased_path = LayerUtils.rebase_position(self.document, self.insertion_path)
        except (RuntimeError, ValueError):
            LOGGER.exception("Could not rebase the Save Image insertion position after a document change")
            rebased_path = None

        if rebased_path is None:
            self.insertion_path = self._not_set_path()
            self._update_position_info(is_set=False)
            self._consolidate_state()
            return

        if rebased_path != self.insertion_path:
            self.insertion_path = rebased_path
            self._update_position_info(is_set=True)
            self._consolidate_state()

    def _configure_position_edit_style(self) -> None:
        highlight = self.palette().color(QPalette.ColorRole.Highlight)
        background = QColor(highlight)
        background.setAlpha(24)
        self.setStyleSheet(
            'QWidget#SaveImageNode[positionEditing="true"] {'
            f"border: 1px solid {highlight.name()};"
            "border-radius: 5px;"
            f"background-color: rgba({background.red()}, {background.green()}, {background.blue()}, {background.alpha()});"
            "}"
        )
        self.setProperty("positionEditing", False)  # noqa: FBT003

    def _set_position_editing_feedback(self, *, editing: bool) -> None:
        self.position_button.set_editing(editing)
        self.setProperty("positionEditing", editing)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _update_position_info(self, *, is_set: bool) -> None:
        if is_set:
            disabled_color = self.layer_info_text.palette().color(QPalette.ColorGroup.Normal, QPalette.ColorRole.Highlight)
            self.layer_info_text.setStyleSheet(f"color: {disabled_color.name()};")
            self.set_info_text("Insertion position set")
        else:
            highlight = self.palette().color(QPalette.ColorRole.BrightText)
            self.layer_info_text.setStyleSheet(f"color: {highlight.name()}; font-weight: bold;")
            self.set_info_text("Insertion position: Not set")

    def insert_image_node(self, image_node: KritaNode, path: list[FlatLayerToken]) -> None:
        """Insert a generated image at the rebased structural position captured by its prompt."""
        LayerUtils.insert_node(self.document, image_node, path)

    def on_image_inserted(self, request_path: list[FlatLayerToken], image_node: KritaNode) -> None:
        """Keep the live insertion gap above an image created by this node's request."""
        if not self._path_is_configured(self.insertion_path):
            return

        try:
            request_position = LayerUtils.rebase_position(self.document, request_path)
            active_position = LayerUtils.rebase_position(self.document, self.insertion_path)
        except (RuntimeError, ValueError):
            LOGGER.exception("Could not compare the active and completed Save Image insertion positions")
            return

        # Do not overwrite a new position the user selected while the request
        # was running. Only advance the node when it still targets this request's gap.
        if request_position is None or active_position != request_position:
            return

        marker_index = next(index for index, token in enumerate(request_position) if token.type == "insertion")
        following_token = (
            request_position[marker_index + 1]
            if marker_index + 1 < len(request_position)
            else None
        )
        if following_token is None or following_token.type != "layer" or str(following_token.quuid) != str(image_node.uniqueId()):
            return

        try:
            next_position = LayerUtils.capture_insertion_position_after_node(self.document, image_node)
        except (RuntimeError, ValueError):
            LOGGER.exception("Could not move the Save Image insertion position above the generated image")
            return

        if next_position is None or next_position == self.insertion_path:
            return

        self.insertion_path = next_position
        self._update_position_info(is_set=True)
        self._consolidate_state()

    def _consolidate_state(self) -> None:
        if not self.insertion_path:
            return

        state = SaveImageState(
            id=self.id,
            type=self.type,
            document_id=self.document_id,
            path=self.insertion_path,
        )
        self.state_changed.emit(state)
