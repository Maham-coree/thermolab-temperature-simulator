from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_real_analysis_modules_render_without_errors():
    app = AppTest.from_file(str(APP_PATH)).run(timeout=60)
    app.radio(key="page").set_value("Mathematics").run(timeout=60)

    for module, has_chart in [
        ("Limits", True),
        ("Continuity", True),
        ("Derivatives", True),
        ("Concept explorer", False),
        ("Applications", True),
        ("Overview", False),
    ]:
        app.segmented_control(key="math_module").set_value(module).run(timeout=60)

        assert not app.exception
        assert bool(app.get("plotly_chart")) is has_chart
