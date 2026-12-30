import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.skipif(os.getenv("TEST_POSTGRES") != "1", reason="requires migrated PostGIS")
def test_postgis_and_checkpoint_runtime():
    from langgraph.graph import END, START, StateGraph
    from sqlalchemy import inspect
    from typing_extensions import TypedDict

    from app.intelligence.runtime import compile_graph

    class State(TypedDict):
        value: int

    with TestClient(create_app(Settings(mode="postgres"))) as client:
        assert client.get("/api/health/ready").status_code == 200
        assert {"teams", "incidents", "checkpoints"} <= set(
            inspect(client.app.state.db.engine).get_table_names()
        )
        builder = StateGraph(State)
        builder.add_node("increment", lambda state: {"value": state["value"] + 1})
        builder.add_edge(START, "increment")
        builder.add_edge("increment", END)
        with compile_graph(builder) as graph:
            config = {"configurable": {"thread_id": "foundation-integration-test"}}
            assert graph.invoke({"value": 1}, config)["value"] == 2
            assert graph.get_state(config).values["value"] == 2
