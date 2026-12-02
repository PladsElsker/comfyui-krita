from typing import cast

from krita import Document, Window
from PyQt5.QtCore import Qt, pyqtBoundSignal, pyqtSignal
from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from comfyui.extension.models import Node, NodeDirection, UiNodeState
from comfyui.extension.ui.nodes.comfyui_node import ComfyUiNode
from comfyui.extension.ui.nodes.node_factory import NodeFactory

NodeKey = tuple[str, str, str | None]


class NodeListWidget(QScrollArea):
    node_state_changed = cast("pyqtBoundSignal", pyqtSignal(object))
    snapshot_upload_requested = cast("pyqtBoundSignal", pyqtSignal(object, object, bytes))

    def __init__(self) -> None:
        super().__init__()

        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(4, 0, 4, 0)

        self.container = QWidget()
        self.container.setLayout(self.main_layout)

        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setFrameShadow(QScrollArea.Shadow.Plain)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(self.container)

        self.node_widgets: list[ComfyUiNode] = []
        self.previous_node_states: dict[NodeKey, UiNodeState] = {}

    def update_from_comfyui(self, nodes: list[Node], window: Window, document: Document, document_id: str) -> None:
        comfyui_node_mapping = {self._get_node_key(node, document_id): node for node in nodes}
        current_node_mapping = {self._get_node_key(node_widget): node_widget for node_widget in self.node_widgets}

        incoming_keys = comfyui_node_mapping.keys()
        existing_keys = current_node_mapping.keys()

        to_delete_keys = existing_keys - incoming_keys
        to_create_keys = incoming_keys - existing_keys

        for cached_key in list(self.previous_node_states):
            if cached_key[2] != document_id or cached_key in incoming_keys:
                continue

            previous_state = self.previous_node_states.pop(cached_key)
            self.node_state_changed.emit(
                {
                    "deleted": True,
                    "document_id": previous_state.document_id,
                    "id": previous_state.id,
                    "type": previous_state.type,
                }
            )

        self._clear_main_layout()

        for to_delete_key in to_delete_keys:
            widget: ComfyUiNode = current_node_mapping[to_delete_key]

            if isinstance(widget, ComfyUiNode):
                # Remove the row from the layout and hide it before cleanup:
                # picker cancellation can synchronously update action controls.
                widget.hide()
                widget.cleanup()

                # QWidget.deleteLater() is deferred. Detach the obsolete row now
                # so no old child control can keep its previous docker geometry.
                widget.setParent(None)
                widget.deleteLater()
                self.node_widgets.remove(widget)

        for to_create_key in to_create_keys:
            to_create = comfyui_node_mapping[to_create_key]
            node_widget = NodeFactory.create(self, to_create, window, document, document_id)
            node_widget.state_changed.connect(self._register_node_state)
            snapshot_ready = getattr(node_widget, "snapshot_ready", None)
            if snapshot_ready is not None:
                snapshot_ready.connect(
                    lambda state, image_data, widget=node_widget: self._queue_snapshot_upload(
                        widget,
                        state,
                        image_data,
                    )
                )
            self.node_widgets.append(node_widget)

            if to_create_key in self.previous_node_states:
                previous_node_state = self.previous_node_states[to_create_key]
                node_widget.apply(previous_node_state)
                self._register_node_state(previous_node_state)
            else:
                initialize_state = getattr(node_widget, "initialize_state", None)
                if callable(initialize_state):
                    initialize_state()

        self._fill_main_layout()

    def _clear_main_layout(self) -> None:
        while self.main_layout.count() > 0:
            item = self.main_layout.takeAt(0)

            if item is not None:
                layout_widget: QWidget = item.widget()

                if layout_widget is not None and not isinstance(layout_widget, ComfyUiNode):
                    # Remove decorative siblings from hit testing immediately.
                    # deleteLater() does not hide a widget, so a stale group title
                    # or separator can remain above a rebuilt node row temporarily.
                    layout_widget.hide()
                    layout_widget.deleteLater()

    def _fill_main_layout(self) -> None:
        input_mode: NodeDirection = "input"
        output_mode: NodeDirection = "output"

        input_node_widgets = [node_widget for node_widget in self.node_widgets if node_widget.direction == input_mode]
        output_node_widgets = [node_widget for node_widget in self.node_widgets if node_widget.direction == output_mode]

        self._add_node_group(input_node_widgets, "TO COMFYUI (INPUTS)")
        self._add_node_group(output_node_widgets, "FROM COMFYUI (OUTPUTS)")

        self.main_layout.addStretch(1)

    def _add_node_group(self, nodes: list[ComfyUiNode], title: str) -> None:
        if len(nodes) > 0:
            self.main_layout.addWidget(GroupTitle(title))

        for i, node_widget in enumerate(nodes):
            self.main_layout.addWidget(node_widget)
            # Node rows are reused across layout rebuilds while group titles and
            # separators are recreated. Keep the interactive row above them.
            node_widget.raise_()
            if i < len(nodes) - 1:
                self._add_separator()

    def _add_separator(self) -> None:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: rgba(0, 0, 0, 20); border: none;")
        self.main_layout.addWidget(line)

    def _queue_snapshot_upload(self, widget: ComfyUiNode, state: UiNodeState, image_data: bytes) -> None:
        # Keep the accepted state locally while the matching image bytes are
        # uploaded. Do not publish the state to ComfyUI until the atomic upload
        # has stored both together.
        self.previous_node_states[self._get_node_key(state)] = state
        self.snapshot_upload_requested.emit(widget, state, image_data)

    def _register_node_state(self, state: UiNodeState) -> None:
        self.previous_node_states[self._get_node_key(state)] = state
        self.node_state_changed.emit({"deleted": False, "state": state})

    def _get_node_key(self, node: Node | ComfyUiNode | UiNodeState, document_id: str | None = None) -> NodeKey:
        if document_id is None and not hasattr(node, "document_id"):
            message = "Unable to create a valid node key without a document id"
            raise ValueError(message)

        return (node.id, node.type, document_id if document_id is not None else getattr(node, "document_id", None))


class GroupTitle(QLabel):
    def __init__(self, group_name: str) -> None:
        super().__init__(group_name)
        self.setContentsMargins(0, 4, 0, 0)

        font = self.font()
        font.setBold(True)
        self.setFont(font)
        palette = self.palette()
        disabled_color = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
        self.setStyleSheet(f"color: {disabled_color.name()};")
