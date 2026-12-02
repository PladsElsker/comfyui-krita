from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from PyQt5.QtCore import QEvent, QModelIndex, Qt, QTimer
from PyQt5.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QStyledItemDelegate,
    QStyle,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import FlatLayerToken
from .utils import LayerUtils

if TYPE_CHECKING:
    from krita import Document, Node


SelectionMode = Literal["single", "multiple"]

SELECTABLE_LAYER_TYPES = {
    "paintlayer",
    "vectorlayer",
    "grouplayer",
    "filelayer",
    "filterlayer",
    "filllayer",
    "clonelayer",
    "referenceimageslayer",
}

THUMBNAIL_SIZE = 28


def iter_layer_nodes(parent: Node) -> list[Node]:
    """Return every descendant in Krita's bottom-to-top model order."""
    nodes: list[Node] = []
    for child in parent.childNodes():
        nodes.append(child)
        nodes.extend(iter_layer_nodes(child))
    return nodes


def normalize_selected_layer_nodes(parent: Node, selected_ids: set[str]) -> list[Node]:
    """Keep selected ancestors and omit any selected descendants they already include."""
    selected_nodes: list[Node] = []
    for layer in iter_layer_nodes(parent):
        layer_id = str(layer.uniqueId())
        if layer_id not in selected_ids:
            continue

        ancestor = layer.parentNode()
        while ancestor is not None:
            if str(ancestor.uniqueId()) in selected_ids:
                break
            ancestor = ancestor.parentNode()
        else:
            selected_nodes.append(layer)

    return selected_nodes


class LayerSelectionDialog(QDialog):
    """Shared hierarchy browser used by the Save Image and Load Image edit modes."""

    def __init__(
        self,
        document: Document,
        *,
        mode: SelectionMode,
        selected_ids: list[str] | None = None,
        allow_empty: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("LayerSelectionDialog")
        self.document = document
        self.mode = mode
        self._selected_ids = set(selected_ids or [])
        self._original_selected_ids: tuple[str, ...] = ()
        self.allow_empty = allow_empty
        self._items_by_id: dict[str, QTreeWidgetItem] = {}

        self.setWindowTitle("Select Krita layer" if mode == "single" else "Select Krita layers")
        self.setMinimumSize(480, 540)
        self.resize(560, 680)

        layout = QVBoxLayout(self)
        description = QLabel(
            (
                "Choose the layer where generated images will be inserted."
                if mode == "single"
                else "Choose the layers to composite and send to ComfyUI."
            ),
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Filter layers…")
        self.search_input.textChanged.connect(self._filter_items)
        self.search_input.setEnabled(False)
        layout.addWidget(self.search_input)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QPixmap(THUMBNAIL_SIZE, THUMBNAIL_SIZE).size())
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection if mode == "single" else QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.tree.itemDoubleClicked.connect(self._accept_on_double_click)
        self.tree.itemSelectionChanged.connect(self._update_ok_button)
        layout.addWidget(self.tree, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._pending_nodes = list(self.document.topLevelNodes())
        self._population_timer = QTimer(self)
        self._population_timer.setSingleShot(True)
        self._population_timer.timeout.connect(self._populate_chunk)
        self._population_complete = False
        self._ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok_button.setEnabled(False)
        self._population_timer.start(0)

    def _normalized_nodes(self, selected_ids: set[str]) -> list[Node]:
        return normalize_selected_layer_nodes(self.document.rootNode(), selected_ids)

    def selected_nodes(self) -> list[Node]:
        selected_ids = {node_id for item in self.tree.selectedItems() if (node_id := item.data(0, Qt.ItemDataRole.UserRole)) is not None}
        return self._normalized_nodes(selected_ids)

    def _update_ok_button(self) -> None:
        if not self._population_complete:
            self._ok_button.setEnabled(False)
            return

        has_selection = bool(self.selected_nodes()) or self.allow_empty
        self._ok_button.setEnabled(self._selection_has_changed() and has_selection)

    def accept(self) -> None:
        if not self._population_complete or not self._selection_has_changed():
            return

        if not self.selected_nodes() and not self.allow_empty:
            self.search_input.setPlaceholderText("Select a layer to continue")
            self.tree.setFocus()
            return

        super().accept()

    def _selection_has_changed(self) -> bool:
        current_ids = tuple(str(node.uniqueId()) for node in self.selected_nodes())
        return current_ids != self._original_selected_ids

    def _populate_chunk(self) -> None:
        # Bound work per event-loop turn so opening a large document does not
        # monopolize Krita's GUI thread while thumbnails are generated.
        for _ in range(min(32, len(self._pending_nodes))):
            node = self._pending_nodes.pop()
            parent_node = node.parentNode()
            if parent_node is None or parent_node.uniqueId() == self.document.rootNode().uniqueId():
                parent_item = self.tree.invisibleRootItem()
            else:
                parent_item = self._items_by_id.get(str(parent_node.uniqueId()))
            if parent_item is None:
                continue
            self._add_node(node, parent_item)
            self._pending_nodes.extend(node.childNodes())

        if self._pending_nodes:
            self._population_timer.start(0)
            return

        self._restore_selection()
        self._original_selected_ids = tuple(str(node.uniqueId()) for node in self.selected_nodes())
        self._population_complete = True
        self._ok_button.setEnabled(False)
        self.search_input.setEnabled(True)
        self._update_ok_button()

    def reject(self) -> None:
        self._population_timer.stop()
        super().reject()

    def _add_node(self, node: Node, parent_item: QTreeWidgetItem) -> None:
        node_id = str(node.uniqueId())
        item = QTreeWidgetItem(parent_item)
        item.setText(0, node.name())
        item.setData(0, Qt.ItemDataRole.UserRole, node_id)
        item.setToolTip(0, f"{node.name()} — {node.type()}")
        item.setIcon(0, self._thumbnail_icon(node))
        selectable = node.type() in SELECTABLE_LAYER_TYPES
        if not selectable:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        self._items_by_id[node_id] = item

        if node.type() == "grouplayer":
            try:
                item.setExpanded(not node.collapsed())
            except RuntimeError:
                item.setExpanded(False)

    @staticmethod
    def _thumbnail_icon(node: Node) -> QIcon:
        try:
            thumbnail = node.thumbnail(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
            if thumbnail is not None and not thumbnail.isNull():
                return QIcon(QPixmap.fromImage(thumbnail))
        except (RuntimeError, TypeError):
            pass
        try:
            return node.icon()
        except (AttributeError, RuntimeError):
            return QIcon()

    def _restore_selection(self) -> None:
        normalized_ids = {str(node.uniqueId()) for node in self._normalized_nodes(self._selected_ids)}
        for node_id in normalized_ids:
            item = self._items_by_id.get(node_id)
            if item is None or not item.flags() & Qt.ItemFlag.ItemIsSelectable:
                continue

            item.setSelected(True)
            parent_item = item.parent()
            while parent_item is not None:
                parent_item.setExpanded(True)
                parent_item = parent_item.parent()

    def _filter_items(self, text: str) -> None:
        query = text.casefold().strip()

        def update_visibility(item: QTreeWidgetItem) -> bool:
            child_matches = False
            for index in range(item.childCount()):
                child_matches = update_visibility(item.child(index)) or child_matches
            own_match = query in item.text(0).casefold()
            visible = not query or own_match or child_matches
            item.setHidden(not visible)
            if query and child_matches:
                item.setExpanded(True)
            return visible

        root = self.tree.invisibleRootItem()
        for index in range(root.childCount()):
            update_visibility(root.child(index))

    def _accept_on_double_click(self, _item: QTreeWidgetItem, _column: int) -> None:
        if self._population_complete and self.selected_nodes():
            self.accept()


LAYER_NODE_ROLE = Qt.ItemDataRole.UserRole + 2


class InsertionLineDelegate(QStyledItemDelegate):
    """Draw insertion feedback as a blue line on a layer row boundary."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preview_line: tuple[str, str] | None = None
        self._selected_line: tuple[str, str] | None = None

    def set_preview_line(self, line: tuple[str, str] | None) -> None:
        if self._preview_line == line:
            return
        self._preview_line = line
        self._update_viewport()

    def set_selected_line(self, line: tuple[str, str] | None) -> None:
        if self._selected_line == line:
            return
        self._selected_line = line
        self._update_viewport()

    def _update_viewport(self) -> None:
        if self.parent() is not None:
            self.parent().viewport().update()

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        paint_option = QStyleOptionViewItem(option)
        paint_option.state &= ~(QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
        super().paint(painter, paint_option, index)

        node_id = index.data(LAYER_NODE_ROLE)
        if node_id is None:
            return

        node_id = str(node_id)
        painter.save()
        color = option.palette.color(QPalette.ColorRole.Highlight)

        lines: list[tuple[tuple[str, str], int]] = []
        if self._preview_line is not None and self._preview_line != self._selected_line:
            lines.append((self._preview_line, 2))
        if self._selected_line is not None:
            lines.append((self._selected_line, 3))
        elif self._preview_line is not None:
            lines.append((self._preview_line, 2))

        for target, width in lines:
            if target[0] != node_id:
                continue

            side = target[1]
            y = option.rect.top() + 1 if side == "above" else option.rect.bottom() - 1
            painter.setPen(QPen(color, width))
            painter.drawLine(option.rect.left() + 2, y, option.rect.right() - 2, y)

        painter.restore()


def _position_from_path(
    selected_path: list[FlatLayerToken] | None,
    tokens: list[FlatLayerToken],
    above_positions: dict[str, int],
    below_positions: dict[str, int],
) -> tuple[str, str] | None:
    if not selected_path:
        return None
    marker_indices = [index for index, token in enumerate(selected_path) if token.type == "insertion"]
    if len(marker_indices) != 1:
        return None
    marker_index = marker_indices[0]
    snapshot = [token for token in selected_path if token.type != "insertion"]
    if snapshot != tokens:
        return None

    for positions, side in ((above_positions, "above"), (below_positions, "below")):
        match = next((node_id for node_id, index in positions.items() if index == marker_index), None)
        if match is not None:
            return match, side
    return None


class InsertionPositionDialog(QDialog):
    """Choose a gap above or below a layer, without appending to a sibling list."""

    def __init__(
        self,
        document: Document,
        *,
        selected_path: list[FlatLayerToken] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InsertionPositionDialog")
        self.document = document
        self._tokens = LayerUtils.to_flat_tokens(document.topLevelNodes())
        self._above_position_indices = LayerUtils.insertion_position_indices(self._tokens)
        self._below_position_indices = {
            str(token.quuid): index for index, token in enumerate(self._tokens) if token.quuid is not None and token.type in {"layer", "group_start"}
        }
        self._items_by_id: dict[str, QTreeWidgetItem] = {}
        self._group_ids: set[str] = set()
        self._selected_position = _position_from_path(
            selected_path,
            self._tokens,
            self._above_position_indices,
            self._below_position_indices,
        )

        self.setWindowTitle("Choose insertion position")
        self.setMinimumSize(480, 540)
        self.resize(560, 680)

        layout = QVBoxLayout(self)
        description = QLabel(
            "Hover over the upper half of a layer to insert above it, or the lower half to insert below it.",
            self,
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Filter layers…")
        self.search_input.textChanged.connect(self._filter_items)
        self.search_input.setEnabled(False)
        layout.addWidget(self.search_input)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QPixmap(THUMBNAIL_SIZE, THUMBNAIL_SIZE).size())
        self.tree.setUniformRowHeights(True)
        self.tree.setMouseTracking(True)
        self.tree.viewport().setMouseTracking(True)
        self.tree.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)  # noqa: FBT003
        self.tree.viewport().installEventFilter(self)
        self._line_delegate = InsertionLineDelegate(self.tree)
        self.tree.setItemDelegateForColumn(0, self._line_delegate)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        layout.addWidget(self.tree, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._pending_nodes = list(self.document.topLevelNodes())
        self._population_timer = QTimer(self)
        self._population_timer.setSingleShot(True)
        self._population_timer.timeout.connect(self._populate_chunk)
        self._population_complete = False
        self._ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok_button.setEnabled(False)
        self._population_timer.start(0)

    def _position_index(self, node_id: str, side: str) -> int | None:
        index = self._above_position_indices.get(node_id) if side == "above" else self._below_position_indices.get(node_id)

        if index is None or not self._is_valid_gap_index(index):
            return None
        return index

    def _is_valid_gap_index(self, index: int) -> bool:
        if index <= 0 or index > len(self._tokens):
            return False

        previous = self._tokens[index - 1]
        if previous.type not in {"layer", "group_end"}:
            return False

        valid_parent, _parent_id = LayerUtils.marker_parent_id(self._tokens, index)
        return valid_parent

    def selected_path(self) -> list[FlatLayerToken] | None:
        if self._selected_position is None:
            return None

        node_id, side = self._selected_position
        position_index = self._position_index(node_id, side)
        if position_index is None:
            return None

        path = list(self._tokens)
        path.insert(position_index, FlatLayerToken(quuid=None, type="insertion"))
        return path

    def accept(self) -> None:
        if not self._population_complete:
            return
        if self.selected_path() is None:
            self.search_input.setPlaceholderText("Choose a valid gap between layers")
            self.tree.setFocus()
            return
        super().accept()

    def reject(self) -> None:
        self._population_timer.stop()
        super().reject()

    def _populate_chunk(self) -> None:
        for _ in range(min(32, len(self._pending_nodes))):
            node = self._pending_nodes.pop()
            parent_node = node.parentNode()
            if parent_node is None or parent_node.uniqueId() == self.document.rootNode().uniqueId():
                parent_item = self.tree.invisibleRootItem()
            else:
                parent_item = self._items_by_id.get(str(parent_node.uniqueId()))
            if parent_item is None:
                continue
            self._add_node(node, parent_item)
            if node.type() == "grouplayer":
                self._pending_nodes.extend(node.childNodes())

        if self._pending_nodes:
            self._population_timer.start(0)
            return

        self._restore_selection()
        self._population_complete = True
        self._ok_button.setEnabled(self._selected_position is not None)
        self.search_input.setEnabled(True)

    def _add_node(self, node: Node, parent_item: QTreeWidgetItem) -> None:
        node_id = str(node.uniqueId())
        node_item = QTreeWidgetItem(parent_item)
        node_item.setText(0, node.name())
        node_item.setToolTip(0, f"{node.name()} — hover top/bottom to choose an insertion gap")
        node_item.setIcon(0, self._thumbnail_icon(node))
        node_item.setData(0, Qt.ItemDataRole.UserRole, node_id)
        node_item.setData(0, LAYER_NODE_ROLE, node_id)
        node_item.setFlags(node_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        self._items_by_id[node_id] = node_item

        if node.type() == "grouplayer":
            self._group_ids.add(node_id)
            try:
                node_item.setExpanded(not node.collapsed())
            except RuntimeError:
                node_item.setExpanded(False)

    def _last_visible_descendant_id(self, node_id: str) -> str:
        item = self._items_by_id[node_id]
        while item.isExpanded() and item.childCount() > 0:
            visible_children = [item.child(index) for index in range(item.childCount() - 1, -1, -1) if not item.child(index).isHidden()]
            if not visible_children:
                break
            item = visible_children[0]

        descendant_id = item.data(0, LAYER_NODE_ROLE)
        return str(descendant_id) if descendant_id is not None else node_id

    def _line_for_position(self, node_id: str, side: str) -> tuple[str, str]:
        if side == "below" and node_id in self._group_ids:
            node_id = self._last_visible_descendant_id(node_id)

        if side == "below":
            item = self._items_by_id.get(node_id)
            next_item = self.tree.itemBelow(item) if item is not None else None
            if next_item is not None:
                next_node_id = next_item.data(0, LAYER_NODE_ROLE)
                if next_node_id is not None:
                    return str(next_node_id), "above"

        return node_id, side

    def _target_at(self, point: object) -> tuple[str, str, int] | None:
        item = self.tree.itemAt(point)
        if item is None:
            return None

        node_id = item.data(0, LAYER_NODE_ROLE)
        if node_id is None:
            return None
        node_id = str(node_id)

        if self._is_group_branch_hit(item, point):
            return None

        item_rect = self.tree.visualItemRect(item)
        if item_rect.isEmpty():
            return None
        side = "above" if point.y() < item_rect.center().y() else "below"
        position_index = self._position_index(node_id, side)
        if position_index is None:
            return None
        return node_id, side, position_index

    def _is_group_branch_hit(self, item: QTreeWidgetItem, point: object) -> bool:
        if item.childCount() == 0:
            return False

        depth = 0
        parent = item.parent()
        while parent is not None and parent is not self.tree.invisibleRootItem():
            depth += 1
            parent = parent.parent()

        branch_left = depth * self.tree.indentation()
        branch_right = branch_left + self.tree.indentation()
        return branch_left <= point.x() < branch_right

    def eventFilter(self, watched: object, event: QEvent) -> bool:  # noqa: N802
        if watched is self.tree.viewport():
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if self._target_at(event.pos()) is not None:
                    return True
            elif event.type() == QEvent.Type.Leave:
                self._line_delegate.set_preview_line(None)
            elif event.type() == QEvent.Type.MouseMove:
                target = self._target_at(event.pos())
                line = self._line_for_position(target[0], target[1]) if target is not None else None
                self._line_delegate.set_preview_line(line)
            elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                target = self._target_at(event.pos())
                if target is None:
                    return False

                self._selected_position = (target[0], target[1])
                self._line_delegate.set_selected_line(self._line_for_position(*self._selected_position))
                self._line_delegate.set_preview_line(None)
                self._ok_button.setEnabled(self.selected_path() is not None)
                return True

        return super().eventFilter(watched, event)

    def _restore_selection(self) -> None:
        if self._selected_position is None:
            return
        node_id, side = self._selected_position
        if self._position_index(node_id, side) is None or node_id not in self._items_by_id:
            self._selected_position = None
            return

        self._line_delegate.set_selected_line(self._line_for_position(node_id, side))
        parent_item = self._items_by_id[node_id].parent()
        while parent_item is not None:
            parent_item.setExpanded(True)
            parent_item = parent_item.parent()

    @staticmethod
    def _thumbnail_icon(node: Node) -> QIcon:
        try:
            thumbnail = node.thumbnail(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
            if thumbnail is not None and not thumbnail.isNull():
                return QIcon(QPixmap.fromImage(thumbnail))
        except (RuntimeError, TypeError):
            pass
        try:
            return node.icon()
        except (AttributeError, RuntimeError):
            return QIcon()

    def _filter_items(self, text: str) -> None:
        query = text.casefold().strip()

        def update_visibility(item: QTreeWidgetItem) -> bool:
            child_matches = False
            for index in range(item.childCount()):
                child_matches = update_visibility(item.child(index)) or child_matches
            own_match = query in item.text(0).casefold()
            visible = not query or own_match or child_matches
            item.setHidden(not visible)
            if query and child_matches:
                item.setExpanded(True)
            return visible

        root = self.tree.invisibleRootItem()
        for index in range(root.childCount()):
            update_visibility(root.child(index))


def select_insertion_position(
    document: Document,
    *,
    selected_path: list[FlatLayerToken] | None = None,
    parent: QWidget | None = None,
) -> list[FlatLayerToken] | None:
    dialog = InsertionPositionDialog(
        document,
        selected_path=selected_path,
        parent=parent,
    )
    if dialog.exec_() != QDialog.DialogCode.Accepted:
        return None
    return dialog.selected_path()


def select_layers(
    document: Document,
    *,
    mode: SelectionMode,
    selected_ids: list[str] | None = None,
    allow_empty: bool = False,
    parent: QWidget | None = None,
) -> list[Node] | None:
    dialog = LayerSelectionDialog(
        document,
        mode=mode,
        selected_ids=selected_ids,
        allow_empty=allow_empty,
        parent=parent,
    )
    if dialog.exec_() != QDialog.DialogCode.Accepted:
        return None
    return dialog.selected_nodes()
