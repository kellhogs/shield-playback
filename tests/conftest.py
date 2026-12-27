import pytest, sys, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield
