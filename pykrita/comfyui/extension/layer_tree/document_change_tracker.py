from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, ClassVar

from PyQt5.QtCore import QAbstractItemModel, QEvent, QObject, QTimer, Qt
from PyQt5.QtWidgets import QAbstractButton, QApplication, QTreeView, QWidget

if TYPE_CHECKING:
    from collections.abc import Callable
    from krita import Document, Window

CHANGE_DEBOUNCE_MS = 450
_CANVAS_WIDGET_TYPES = {"KisOpenGLCanvas2", "KisQPainterCanvas"}
_CONTENT_TOOL_WIDGET_TYPES = {"QMenu", "QMenuBar", "QToolBar"}
_LAYER_TREE_MODEL_SIGNALS = (
    "rowsInserted",
    "rowsRemoved",
    "rowsMoved",
    "layoutChanged",
    "modelReset",
    "dataChanged",
)
_INPUT_EVENTS = {
    QEvent.Type.MouseButtonRelease,
    QEvent.Type.TabletRelease,
    QEvent.Type.TouchEnd,
    QEvent.Type.KeyRelease,
    QEvent.Type.Shortcut,
    QEvent.Type.Drop,
}


class DocumentChangeTracker(QObject):
    _instance: ClassVar[DocumentChangeTracker | None] = None

    @classmethod
    def instance(cls) -> DocumentChangeTracker:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    """Coalesce content input and layer-tree mutations into per-document notifications.

    Krita's public Python Notifier has no image-content-changed signal. Canvas
    input is therefore observed centrally, while the Layers Docker model
    provides authoritative notifications for hierarchy and layer-property
    changes. Integration-owned mutations can explicitly invalidate a document.
    """

    def __init__(self) -> None:
        super().__init__()
        self._callbacks: dict[int, dict[int, tuple[Window, Callable[[], None]]]] = {}
        self._documents: dict[int, Document] = {}
        self._timers: dict[int, QTimer] = {}
        self._window_watchers: dict[
            int,
            tuple[
                Window,
                QAbstractItemModel | None,
                Callable[..., None],
                Callable[..., None] | None,
            ],
        ] = {}
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def watch(
        self,
        document: Document,
        window: Window,
        owner: object,
        callback: Callable[[], None],
    ) -> None:
        key = id(document)
        self._documents[key] = document
        self._callbacks.setdefault(key, {})[id(owner)] = (window, callback)
        if key not in self._timers:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(CHANGE_DEBOUNCE_MS)
            timer.timeout.connect(lambda document_key=key: self._notify(document_key))
            self._timers[key] = timer

        self._ensure_tree_model_watch(window)

    def unwatch(self, document: Document, owner: object) -> None:
        key = id(document)
        callbacks = self._callbacks.get(key)
        if callbacks is None:
            return
        callbacks.pop(id(owner), None)
        if callbacks:
            return

        self._callbacks.pop(key, None)
        self._documents.pop(key, None)
        timer = self._timers.pop(key, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

        active_windows = {
            id(window)
            for document_callbacks in self._callbacks.values()
            for window, _callback in document_callbacks.values()
        }
        for window_key in tuple(self._window_watchers):
            if window_key not in active_windows:
                self._disconnect_window_watch(window_key)

    def notify_document_changed(self, document: Document) -> None:
        """Schedule a refresh after a mutation performed by the integration itself."""
        for document_key, watched_document in tuple(self._documents.items()):
            try:
                if watched_document is document or watched_document == document:
                    timer = self._timers.get(document_key)
                    if timer is not None:
                        timer.start()
            except RuntimeError:
                continue

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() not in _INPUT_EVENTS:
            return super().eventFilter(watched, event)
        if self._is_integration_dialog(watched):
            return super().eventFilter(watched, event)
        is_content_input = True if event.type() == QEvent.Type.Shortcut else self._is_content_input_widget(watched, event)
        if not is_content_input:
            return super().eventFilter(watched, event)

        for document_key, callbacks in self._callbacks.items():
            document = self._documents.get(document_key)
            if document is None:
                continue
            for window, _callback in tuple(callbacks.values()):
                try:
                    view = window.activeView()
                    if view is not None and view.document() == document:
                        timer = self._timers.get(document_key)
                        if timer is not None:
                            timer.start()
                        break
                except RuntimeError:
                    continue
        return super().eventFilter(watched, event)

    def _ensure_tree_model_watch(self, window: Window) -> None:
        window_key = id(window)
        watcher = self._window_watchers.get(window_key)
        if watcher is None:
            active_view_slot = lambda *_args, watched_window=window: self._on_active_view_changed(watched_window)
            watcher = (window, None, active_view_slot, None)
            self._window_watchers[window_key] = watcher
            try:
                window.activeViewChanged.connect(active_view_slot)
            except RuntimeError:
                self._window_watchers.pop(window_key, None)
                return

        layer_view = self._find_layer_view(window)
        try:
            model = layer_view.model() if layer_view is not None else None
        except RuntimeError:
            model = None

        _watched_window, previous_model, active_view_slot, previous_model_slot = watcher
        if model is previous_model:
            return

        self._disconnect_model_watch(previous_model, previous_model_slot)
        model_slot = None
        if model is not None:
            model_slot = lambda *_args, watched_window=window: self._on_tree_model_changed(watched_window)
            for signal_name in _LAYER_TREE_MODEL_SIGNALS:
                getattr(model, signal_name).connect(model_slot)

        self._window_watchers[window_key] = (window, model, active_view_slot, model_slot)

    def _on_active_view_changed(self, window: Window) -> None:
        self._ensure_tree_model_watch(window)

    def _on_tree_model_changed(self, window: Window) -> None:
        # Wait until Krita has completed the model mutation and updated the
        # active view before resolving which document owns the change.
        QTimer.singleShot(0, lambda watched_window=window: self._notify_active_window_document(watched_window))

    def _notify_active_window_document(self, window: Window) -> None:
        try:
            view = window.activeView()
            document = view.document() if view is not None else None
        except RuntimeError:
            return

        if document is not None:
            self.notify_document_changed(document)

    @staticmethod
    def _find_layer_view(window: Window) -> QTreeView | None:
        try:
            for docker in window.dockers():
                layer_view = docker.findChild(QTreeView, "listLayers")
                if layer_view is not None:
                    return layer_view
        except RuntimeError:
            return None
        return None

    def _disconnect_window_watch(self, window_key: int) -> None:
        watcher = self._window_watchers.pop(window_key, None)
        if watcher is None:
            return
        window, model, active_view_slot, model_slot = watcher
        self._disconnect_model_watch(model, model_slot)
        with suppress(TypeError, RuntimeError):
            window.activeViewChanged.disconnect(active_view_slot)

    @staticmethod
    def _disconnect_model_watch(
        model: QAbstractItemModel | None,
        model_slot: Callable[..., None] | None,
    ) -> None:
        if model is None or model_slot is None:
            return
        with suppress(TypeError, RuntimeError):
            for signal_name in _LAYER_TREE_MODEL_SIGNALS:
                getattr(model, signal_name).disconnect(model_slot)

    @staticmethod
    def _is_integration_dialog(watched: QObject) -> bool:
        current = watched
        while current is not None:
            if isinstance(current, QWidget):
                if current.objectName() in {"LayerSelectionDialog", "comfyui_docker"}:
                    return True
                current = current.parentWidget()
            else:
                current = current.parent()
        return False

    @staticmethod
    def _is_content_input_widget(watched: QObject, event: QEvent) -> bool:
        current = watched
        is_layer_name_editor = False
        is_layer_row_button = False
        while current is not None:
            if isinstance(current, QWidget):
                try:
                    class_name = current.metaObject().className()
                except RuntimeError:
                    return False
                is_layer_name_editor = is_layer_name_editor or class_name == "QLineEdit"
                is_layer_row_button = is_layer_row_button or isinstance(current, QAbstractButton)
                if class_name in _CANVAS_WIDGET_TYPES or class_name in _CONTENT_TOOL_WIDGET_TYPES:
                    return True
                if current.objectName() == "listLayers":
                    if is_layer_name_editor or is_layer_row_button or event.type() == QEvent.Type.Drop:
                        return True
                    if event.type() == QEvent.Type.KeyRelease:
                        return event.key() in {Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_F2}
                    return False
                current = current.parentWidget()
            else:
                current = current.parent()
        return False

    def _notify(self, document_key: int) -> None:
        for window, callback in tuple(self._callbacks.get(document_key, {}).values()):
            document = self._documents.get(document_key)
            try:
                view = window.activeView()
                if document is not None and view is not None and view.document() == document:
                    callback()
            except RuntimeError:
                continue


def document_change_tracker() -> DocumentChangeTracker:
    return DocumentChangeTracker.instance()
