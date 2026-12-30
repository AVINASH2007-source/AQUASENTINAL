"""Managed, persistent LangGraph runtime. Graph definitions belong to their owners."""

from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import StateGraph
from psycopg.conninfo import make_conninfo

from app.core.config import database_url


def _connection_string() -> str:
    url = database_url()
    return make_conninfo(
        host=url.host, port=url.port, user=url.username, password=url.password,
        dbname=url.database, connect_timeout=5,
    )


def initialize_checkpoints() -> None:
    with PostgresSaver.from_conn_string(_connection_string()) as saver:
        saver.setup()


@contextmanager
def compile_graph(builder: StateGraph):
    """Invoke inside the context with a unique configurable.thread_id per workflow."""
    with PostgresSaver.from_conn_string(_connection_string()) as saver:
        yield builder.compile(checkpointer=saver)


if __name__ == "__main__":
    initialize_checkpoints()
