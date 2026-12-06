"""Launch the same NXT processing graph from Qt or Python."""

from pathlib import Path
from nxt.session import Session

GRAPHS = Path(__file__).with_name("graphs")


def run(**settings):
    parameters = {f"/ProcessPhotos.{key}": repr(value) if isinstance(value, bool) else str(value)
                  for key, value in settings.items()}
    session = Session()
    try:
        runtime = session.execute_graph(str(GRAPHS / "ProcessPhotos.nxt"),
                                        start="/ProcessPhotos", parameters=parameters)
        return runtime.cache_layer.lookup("/").batch.report()
    finally:
        session.close()
