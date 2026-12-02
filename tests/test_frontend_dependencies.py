# ruff: noqa: S101
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from dotenv import load_dotenv
from playwright.sync_api import Page
from pydantic import BaseModel, RootModel, ValidationError

parent_path = Path(__file__).resolve().parent
env_file = ".test.gh.env" if os.getenv("GITHUB_ACTIONS") else ".test.env"


load_dotenv(parent_path / env_file)


SI3_AMOUNT_OF_KRITA_NODES = 3
SI3_AMOUNT_OF_INTERNAL_KRITA_NODES = 3
SI3_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP = 3
SI3_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP = 1
SI3_TOTAL_AMOUNT_OF_NODES = 4

SI4_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP = 2
SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BANNER = 2
SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BADABOOM = 2

SI5R_AMOUNT_OF_KRITA_NODES = 5


class Node(BaseModel):
    id: str
    type: str
    name: str


class DocumentIdsNodeMap(RootModel[dict[str, list[Node]]]):
    pass


def test__given_default_page_loaded__when_css_selecting_workflow_tabs_container__then_workflow_tabs_container_exists(default_page: Page) -> None:
    workflow_tabs_container = default_page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return Array.from(document.querySelectorAll(workflow_actions_module.COMFY_TABS_CONTAINER_SELECTOR));
        }
        """,
    )
    assert len(workflow_tabs_container) > 0, "workflow-tabs-container missing"


def test__given_default_page_loaded__when_css_selecting_active_workflow_tab__then_active_workflow_tab_exists(default_page: Page) -> None:
    active_workflow_tab = default_page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return Array.from(document.querySelectorAll(workflow_actions_module.COMFY_ACTIVE_TAB_SELECTOR));
        }
        """,
    )
    assert len(active_workflow_tab) > 0, "active workflow tab not found"


def test__given_default_page_loaded__when_get_active_tab_name__then_active_tab_name_is_not_none(default_page: Page) -> None:
    tab_name = default_page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getActiveTabName();
        }
        """,
    )
    assert tab_name is not None, "active workflow tab not found"


def test__given_default_page_loaded__when_get_app_graph__then_app_graph_is_not_none(default_page: Page) -> None:
    app_graph = default_page.evaluate(
        """
        async () => {
            const app = (await import('../../../scripts/app.js')).app;
            return app.graph !== undefined && app.graph !== null;
        }
        """,
    )
    assert app_graph is True, "app.graph is not defined"


def test__given_default_page_loaded__when_get_app_graph_nodes__then_app_graph_nodes_are_not_none(default_page: Page) -> None:
    app_graph = default_page.evaluate(
        """
        async () => {
            const app = (await import('../../../scripts/app.js')).app;
            return Array.isArray(app.graph?.nodes);
        }
        """,
    )
    assert app_graph is True, "app.graph.nodes is not defined"


def test__given_si1_workflow__when_serialize_node__then_serialized_node_is_not_none(si1_workflow: Page) -> None:
    app_graph = si1_workflow.evaluate(
        """
        async () => {
            const app = (await import('../../../scripts/app.js')).app;
            return app.graph.nodes[0].serialize();
        }
        """,
    )
    assert app_graph is not None, "app.graph.serialized().nodes is not defined"


def test__given_si1_workflow__when_generate_active_krita_nodes__then_1_node_is_returned(si1_workflow: Page) -> None:
    custom_krita_nodes = si1_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.generateActiveKritaNodes();
        }
        """,
    )
    assert len(custom_krita_nodes) == 1, "the amount of nodes parsed should be 1"


def test__given_si3_workflow__when_generate_active_krita_nodes__then_3_nodes_are_returned(si3_workflow: Page) -> None:
    custom_krita_nodes = si3_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.generateActiveKritaNodes();
        }
        """,
    )
    assert len(custom_krita_nodes) == SI3_AMOUNT_OF_KRITA_NODES, f"the amount of nodes parsed should be {SI3_AMOUNT_OF_KRITA_NODES}"


def test__given_si1_workflow__when_get_internal_krita_nodes__then_1_node_is_returned(si1_workflow: Page) -> None:
    internal_krita_nodes = si1_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getInternalKritaNodes().length;
        }
        """,
    )
    assert internal_krita_nodes == 1, "expected exactly 1 internal krita node for si1 workflow"


def test__given_si3_workflow__when_get_internal_krita_nodes__then_3_nodes_are_returned(si3_workflow: Page) -> None:
    internal_krita_nodes = si3_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getInternalKritaNodes().length;
        }
        """,
    )
    assert (
        internal_krita_nodes == SI3_AMOUNT_OF_INTERNAL_KRITA_NODES
    ), f"expected exactly {SI3_AMOUNT_OF_INTERNAL_KRITA_NODES} internal krita nodes for si3 workflow"


def test__given_si3_workflow__when_get_document_ids_node_map__then_map_contains_expected_structure(si3_workflow: Page) -> None:
    document_map = si3_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert (
            len(document_map.root.keys()) == SI3_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP
        ), f"expected {SI3_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP} document id"
        assert (
            len(next(iter(document_map.root.values()))) == SI3_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP
        ), f"expected {SI3_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP} nodes"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")


def test__given_si4_workflow__when_get_document_ids_node_map__then_map_contains_expected_structure(si4_workflow: Page) -> None:
    page = si4_workflow
    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert (
            len(document_map.root.keys()) == SI4_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP
        ), f"expected {SI4_AMOUNT_OF_DOCUMENT_IDS_IN_DOCUMENT_ID_MAP} document ids"
        assert all(
            document_id in document_map.root for document_id in ["banner", "badaboom"]
        ), "expected document ids 'banner' and 'badaboom' in the map"

        assert (
            len(document_map.root["banner"]) == SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BANNER
        ), f"expected {SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BANNER} nodes in 'banner'"
        assert (
            len(document_map.root["badaboom"]) == SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BADABOOM
        ), f"expected {SI4_AMOUNT_OF_NODES_IN_DOCUMENT_ID_MAP_UNDER_BADABOOM} nodes in 'badaboom'"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")


def test__given_si4_workflow__when_modify_documents__then_document_ids_are_modified(si4_workflow: Page, set_document_ids_func: Callable) -> None:
    page = si4_workflow
    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(
            document_id in document_map.root for document_id in ["banner", "badaboom"]
        ), "expected document ids 'banner' and 'badaboom' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")

    set_document_ids_func([])

    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(document_id in document_map.root for document_id in ["null"]), "expected document id 'null' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")

    set_document_ids_func(["candy"])

    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(document_id in document_map.root for document_id in ["candy"]), "expected document id 'candy' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")


def test__given_si5r_workflow__when_generate_active_krita_nodes__then_5_nodes_are_returned(si5r_workflow: Page) -> None:
    page = si5r_workflow

    nodes = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.generateActiveKritaNodes();
        }
        """,
    )
    assert len(nodes) == SI5R_AMOUNT_OF_KRITA_NODES, f"the amount of node pairs parsed should be {SI5R_AMOUNT_OF_KRITA_NODES}"


def test__given_si5r_workflow__when_modify_documents__then_document_ids_are_modified(si5r_workflow: Page, set_document_ids_func: Callable) -> None:
    page = si5r_workflow
    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(document_id in document_map.root for document_id in ["banner"]), "expected document id 'banner' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")

    set_document_ids_func([])

    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(document_id in document_map.root for document_id in ["null"]), "expected document id 'null' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")

    set_document_ids_func(["candy"])

    document_map = page.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            return workflow_actions_module.getDocumentIdsNodeMap();
        }
        """,
    )

    try:
        document_map = DocumentIdsNodeMap.model_validate(document_map)
        assert all(document_id in document_map.root for document_id in ["candy"]), "expected document id 'candy' in the map"
    except ValidationError:
        pytest.fail("getDocumentIdsNodeMap() returned a bad model")


def test__given_krita_output_node__when_krita_state_updates__then_metadata_widget_is_updated(si1_workflow: Page) -> None:
    updated_state = si1_workflow.evaluate(
        """
        async () => {
            const workflow_actions_module = await import('/extensions/comfyui-krita/workflow_actions.js');
            const node = workflow_actions_module.getInternalKritaNodes()[0];
            const document_widget = node.widgets.find(w => w.label === "document");
            const metadata_widget = node.widgets.find(w => w.label === "_meta-15347");

            document_widget.value = "krita-document-1";
            const state = {
                id: String(node.id),
                type: "KritaSaveImage-15347",
                document_id: "krita-document-1",
                path: [
                    { quuid: null, type: "insertion" }
                ]
            };

            workflow_actions_module.applyKritaNodeState(state);
            return JSON.parse(metadata_widget.value);
        }
        """,
    )

    assert updated_state["document_id"] == "krita-document-1"
    assert updated_state["path"] == [{"quuid": None, "type": "insertion"}]


def test__given_nested_subgraph__when_get_internal_krita_nodes__then_nested_node_is_found(
    default_page: Page,
) -> None:
    node_ids = default_page.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const nestedGraph = { nodes: [] };
            const nestedKritaNode = { id: 42, type: "KritaSaveImage-15347" };
            nestedGraph.nodes.push(nestedKritaNode);
            const rootGraph = {
                nodes: [
                    { id: 1, type: "Reroute", subgraph: nestedGraph },
                    { id: 2, type: "Reroute", subgraph: nestedGraph },
                ]
            };
            nestedGraph.nodes.push({ id: 3, type: "Reroute", subgraph: nestedGraph });
            return workflow.getInternalKritaNodes(rootGraph).map(node => node.id);
        }
        """,
    )
    assert node_ids == [42], "nested Krita nodes should be found exactly once"


def test__given_nested_subgraph__when_fix_krita_node_ui__then_nested_metadata_widget_is_hidden(
    default_page: Page,
) -> None:
    metadata_widget = default_page.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const metadataWidget = { label: "_meta-15347", hidden: false };
            const nestedNode = {
                type: "KritaSaveImage-15347",
                inputs: [{ name: "_meta-15347" }, { name: "document" }],
                widgets: [metadataWidget],
            };
            workflow.fixKritaNodeUi({
                type: "Reroute",
                subgraph: { nodes: [nestedNode] },
            });
            return {
                hidden: metadataWidget.hidden,
                remainingInputs: nestedNode.inputs.length,
            };
        }
        """,
    )
    assert metadata_widget == {"hidden": True, "remainingInputs": 0}


def test__given_krita_document_names__when_updating_document_widget_values__then_dynamic_combo_contains_selected_document(
    si1_workflow: Page,
) -> None:
    dropdown_state = si1_workflow.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const node = workflow.getInternalKritaNodes()[0];
            await workflow.updateDocumentWidgetValues(["Unnamed"]);
            const dropdown = node.widgets.find(widget => widget.label === "document");
            return {
                options: dropdown.options.values,
                value: dropdown.value,
            };
        }
        """,
    )
    assert dropdown_state == {"options": ["Unnamed"], "value": "Unnamed"}


def test__given_krita_node__when_hiding_metadata_widget__then_widget_remains_serializable_but_not_visible(
    default_page: Page,
) -> None:
    metadata_state = default_page.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const metadataWidget = {
                name: "_meta-15347",
                value: '{"document_id":"Unnamed"}',
                hidden: false,
                options: {},
            };
            const node = {
                type: "KritaSaveImage-15347",
                inputs: [{ name: "_meta-15347" }, { name: "document" }],
                widgets: [metadataWidget],
                setDirtyCanvas() {},
            };
            workflow.fixKritaNodeUi(node);
            return {
                hidden: metadataWidget.hidden,
                optionsHidden: metadataWidget.options.hidden,
                value: metadataWidget.value,
                remainingInputs: node.inputs.length,
            };
        }
        """,
    )
    assert metadata_state == {
        "hidden": True,
        "optionsHidden": True,
        "value": '{"document_id":"Unnamed"}',
        "remainingInputs": 0,
    }


def test__given_krita_output_node__when_metadata_input_is_created__then_metadata_widget_is_hidden(si1_workflow: Page) -> None:
    metadata_state = si1_workflow.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const node = workflow.getInternalKritaNodes()[0];
            const widget = node.widgets.find(
                item => item.name === "_meta-15347" || item.label === "_meta-15347"
            );
            return {
                found: Boolean(widget),
                hidden: widget?.hidden ?? false,
                optionsHidden: widget?.options?.hidden ?? false,
            };
        }
        """,
    )
    assert metadata_state == {
        "found": True,
        "hidden": True,
        "optionsHidden": True,
    }


def test__given_krita_load_image_node__when_fix_krita_node_ui__then_document_and_metadata_widgets_are_hidden(
    default_page: Page,
) -> None:
    node_ui = default_page.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const metadataWidget = {
                name: "_meta-15347",
                label: "_meta-15347",
                value: '{"document_id":"document-1"}',
                hidden: false,
                options: {},
            };
            const node = {
                id: 90,
                type: "KritaLoadImage-15347",
                inputs: [{ name: "_meta-15347" }, { name: "document" }],
                widgets: [
                    { name: "document", label: "document", value: "document-1" },
                    metadataWidget,
                ],
                setDirtyCanvas() {},
            };

            workflow.fixKritaNodeUi(node);
            return {
                isRegistered: workflow.KRITA_CUSTOM_IO_NODE_TYPES.includes(node.type),
                hidden: metadataWidget.hidden,
                optionsHidden: metadataWidget.options.hidden,
                remainingInputs: node.inputs.length,
                metadataValue: metadataWidget.value,
            };
        }
        """,
    )
    assert node_ui == {
        "isRegistered": True,
        "hidden": True,
        "optionsHidden": True,
        "remainingInputs": 0,
        "metadataValue": '{"document_id":"document-1"}',
    }


def test__given_krita_load_image_node__when_state_updates__then_input_metadata_widget_is_updated(
    default_page: Page,
) -> None:
    updated_state = default_page.evaluate(
        """
        async () => {
            const { app } = await import('../../../scripts/app.js');
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const node = {
                id: 99001,
                graph: app.graph,
                type: "KritaLoadImage-15347",
                inputs: [],
                widgets: [
                    { name: "document", label: "document", value: "document-1" },
                    { name: "_meta-15347", label: "_meta-15347", value: "" },
                ],
                setDirtyCanvas() {},
            };
            app.graph.nodes.push(node);

            workflow.applyKritaNodeState({
                id: String(99001),
                type: "KritaLoadImage-15347",
                document_id: "document-1",
                layer_ids: ["layer-1", "layer-2"],
                layer_names: ["Background", "Line Art"],
                snapshot_revision: "revision-1",
            });

            const value = JSON.parse(node.widgets[1].value);
            app.graph.nodes.splice(app.graph.nodes.indexOf(node), 1);
            return value;
        }
        """,
    )
    assert updated_state == {
        "id": "99001",
        "type": "KritaLoadImage-15347",
        "document_id": "document-1",
        "snapshot_revision": "revision-1",
    }


def test__given_load_image_node__when_node_is_created__then_both_krita_dropdowns_use_the_same_document_ids(
    default_page: Page,
) -> None:
    dropdown_states = default_page.evaluate(
        """
        async () => {
            const { app } = await import('../../../scripts/app.js');
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const nodeTypes = ["KritaSaveImage-15347", "KritaLoadImage-15347"];
            const nodes = nodeTypes.map((type, index) => ({
                id: 70001 + index,
                type,
                inputs: [],
                widgets: [
                    {
                        name: "document",
                        label: "document",
                        value: null,
                        options: { values: [] },
                    },
                    {
                        name: "_meta-15347",
                        label: "_meta-15347",
                        value: "",
                        options: {},
                    },
                ],
                setDirtyCanvas() {},
            }));
            app.graph.nodes.push(...nodes);

            workflow.api.get = async () => ({
                documents: ["document-1", "document-2"],
            });
            await workflow.extension.nodeCreated(nodes[1]);

            const result = nodes.map(node => {
                const dropdown = node.widgets[0];
                return {
                    type: node.type,
                    options: dropdown.options.values,
                    value: dropdown.value,
                };
            });
            app.graph.nodes.splice(
                app.graph.nodes.length - nodes.length,
                nodes.length,
            );
            return result;
        }
        """,
    )
    assert dropdown_states == [
        {
            "type": "KritaSaveImage-15347",
            "options": ["document-1", "document-2"],
            "value": "document-1",
        },
        {
            "type": "KritaLoadImage-15347",
            "options": ["document-1", "document-2"],
            "value": "document-1",
        },
    ]


def test__given_non_krita_node__when_fix_krita_node_ui__then_document_and_metadata_widgets_are_untouched(
    default_page: Page,
) -> None:
    node_ui = default_page.evaluate(
        """
        async () => {
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const metadataWidget = {
                name: "_meta-15347",
                label: "_meta-15347",
                hidden: false,
                options: {},
            };
            const node = {
                type: "SomeOtherNode",
                inputs: [{ name: "_meta-15347" }, { name: "document" }],
                widgets: [
                    { name: "document", label: "document", value: "document-1" },
                    metadataWidget,
                ],
                setDirtyCanvas() {},
            };

            workflow.fixKritaNodeUi(node);
            return {
                hidden: metadataWidget.hidden,
                remainingInputs: node.inputs.length,
            };
        }
        """,
    )
    assert node_ui == {"hidden": False, "remainingInputs": 2}


def test__given_identical_load_image_revision__when_selection_metadata_changes__then_execution_input_is_unchanged(
    default_page: Page,
) -> None:
    result = default_page.evaluate(
        """
        async () => {
            const { app } = await import('../../../scripts/app.js');
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            let graphChanges = 0;
            const originalGraphChange = app.graph.change?.bind(app.graph);
            app.graph.change = () => { graphChanges += 1; };
            const node = {
                id: 99002,
                graph: app.graph,
                type: "KritaLoadImage-15347",
                inputs: [],
                widgets: [
                    { name: "document", label: "document", value: "document-1" },
                    { name: "_meta-15347", label: "_meta-15347", value: "" },
                ],
                setDirtyCanvas() {},
            };
            app.graph.nodes.push(node);

            workflow.applyKritaNodeState({
                id: String(node.id),
                type: node.type,
                document_id: "document-1",
                layer_ids: ["layer-1"],
                layer_names: ["Original name"],
                snapshot_revision: "same-pixels",
            });
            const firstValue = node.widgets[1].value;
            const firstChanges = graphChanges;

            workflow.applyKritaNodeState({
                id: String(node.id),
                type: node.type,
                document_id: "document-1",
                layer_ids: ["layer-2"],
                layer_names: ["Renamed or different layer"],
                snapshot_revision: "same-pixels",
            });

            const result = {
                value: JSON.parse(node.widgets[1].value),
                firstValue: JSON.parse(firstValue),
                firstChanges,
                finalChanges: graphChanges,
            };
            app.graph.nodes.splice(app.graph.nodes.indexOf(node), 1);
            if(originalGraphChange) app.graph.change = originalGraphChange;
            return result;
        }
        """,
    )

    assert result["value"] == {
        "id": "99002",
        "type": "KritaLoadImage-15347",
        "document_id": "document-1",
        "snapshot_revision": "same-pixels",
    }
    assert result["firstValue"] == result["value"]
    assert result["finalChanges"] == result["firstChanges"]


def test__given_nested_graph_nodes_with_same_local_id__when_resolving_krita_node_locators__then_ids_are_graph_scoped(
    default_page: Page,
) -> None:
    locator_ids = default_page.evaluate(
        """
        async () => {
            const { app } = await import('../../../scripts/app.js');
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const pinia = document.getElementById("vue-app")
                ?.__vue_app__?.config?.globalProperties?.$pinia;
            const workflowStore = pinia?._s?.get?.("workflow");
            if(!workflowStore) throw new Error("ComfyUI workflow store is unavailable");

            const original = workflowStore.nodeToNodeLocatorId;
            workflowStore.nodeToNodeLocatorId = node => (
                node.graph === app.graph
                    ? String(node.id)
                    : `${node.graph.id}:${node.id}`
            );
            try {
                return [
                    workflow.getComfyNodeLocatorId({ id: 42, graph: { id: "subgraph-a" } }),
                    workflow.getComfyNodeLocatorId({ id: 42, graph: { id: "subgraph-b" } }),
                    workflow.getComfyNodeLocatorId({ id: 42, graph: app.graph }),
                ];
            }
            finally {
                workflowStore.nodeToNodeLocatorId = original;
            }
        }
        """,
    )
    assert locator_ids == ["subgraph-a:42", "subgraph-b:42", "42"]


def test__given_krita_load_image_node__when_websocket_snapshot_update_arrives__then_comfyui_preview_store_is_updated(
    default_page: Page,
) -> None:
    preview_state = default_page.evaluate(
        """
        async () => {
            const { app } = await import('../../../scripts/app.js');
            const workflow = await import('/extensions/comfyui-krita/workflow_actions.js');
            const nodeOutputStore = document.getElementById("vue-app")
                ?.__vue_app__?.config?.globalProperties?.$pinia?._s?.get?.("nodeOutput");
            if(typeof nodeOutputStore?.setNodePreviewsByLocatorId !== "function") {
                throw new Error("ComfyUI node preview store is unavailable");
            }

            const originalFetch = window.fetch;
            const originalSetPreviews = nodeOutputStore.setNodePreviewsByLocatorId;
            const previewUpdates = [];
            const fetchUrls = [];
            let objectUrl = null;
            const node = {
                id: 99153,
                graph: app.graph,
                type: "KritaLoadImage-15347",
                inputs: [],
                widgets: [
                    { name: "document", label: "document", value: "preview-test-document" },
                    { name: "_meta-15347", label: "_meta-15347", value: "" },
                ],
                onDrawBackground() {},
                setDirtyCanvas() {},
            };
            app.graph.nodes.push(node);

            nodeOutputStore.setNodePreviewsByLocatorId = function(locatorId, previews) {
                previewUpdates.push({ locatorId, previews: [...previews] });
                return originalSetPreviews.call(this, locatorId, previews);
            };
            window.fetch = async (input, options) => {
                const url = String(input);
                fetchUrls.push(url);
                if(url.includes("/warmup")) {
                    return new Response("{}", { status: 200 });
                }
                if(url.includes("/view?")) {
                    return new Response(new Blob(["preview-pixels"], { type: "image/png" }), {
                        status: 200,
                        headers: { "Content-Type": "image/png" },
                    });
                }
                throw new Error("Unexpected fetch in preview integration test: " + url);
            };

            try {
                workflow.setupAdditionalWebsocketRoutes();
                // Initialize the workflow module's ComfyUI HTTP base URL.
                await workflow.api.get("/warmup");

                const state = {
                    id: String(node.id),
                    type: node.type,
                    document_id: "preview-test-document",
                    layer_ids: ["group-1"],
                    layer_names: ["Nested group"],
                    snapshot_revision: "nested-child-revision",
                    selection_generation: 3,
                    snapshot_pending: false,
                    placeholder: false,
                };
                app.api.socket.dispatchEvent(new MessageEvent("message", {
                    data: JSON.stringify({
                        type: "krita::nodes::update",
                        data: {
                            deleted: false,
                            state,
                            preview: {
                                filename: "nested-group-preview.png",
                                subfolder: "",
                                type: "temp",
                            },
                        },
                    }),
                }));

                for(let attempt = 0; attempt < 100 && previewUpdates.length === 0; attempt++) {
                    await new Promise(resolve => setTimeout(resolve, 0));
                }

                const locatorId = workflow.getComfyNodeLocatorId(node);
                objectUrl = node._kritaLoadImagePreviewUrl ?? null;
                return {
                    previewUpdates: previewUpdates.map(update => ({
                        locatorId: update.locatorId,
                        previewCount: update.previews.length,
                        usesObjectUrl: update.previews[0] === objectUrl,
                    })),
                    locatorId,
                    fetchedPreview: fetchUrls.some(url => url.includes("/view?")),
                    revision: JSON.parse(node.widgets[1].value).snapshot_revision,
                    objectUrlCreated: typeof objectUrl === "string" && objectUrl.startsWith("blob:"),
                };
            }
            finally {
                if(objectUrl) {
                    originalSetPreviews.call(nodeOutputStore, String(node.id), []);
                    URL.revokeObjectURL(objectUrl);
                }
                nodeOutputStore.setNodePreviewsByLocatorId = originalSetPreviews;
                window.fetch = originalFetch;
                app.graph.nodes.splice(app.graph.nodes.indexOf(node), 1);
            }
        }
        """,
    )

    assert preview_state == {
        "previewUpdates": [
            {
                "locatorId": "99153",
                "previewCount": 1,
                "usesObjectUrl": True,
            },
        ],
        "locatorId": "99153",
        "fetchedPreview": True,
        "revision": "nested-child-revision",
        "objectUrlCreated": True,
    }
