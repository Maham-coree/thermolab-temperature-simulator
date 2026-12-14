from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_virtual_experiment_page_runs_starter_trials_and_renders_outputs():
    app = AppTest.from_file(str(APP_PATH)).run(timeout=45)
    app.radio(key="page").set_value("Experiments").run(timeout=45)

    app.button(key="run_virtual_experiment").click().run(timeout=45)

    assert not app.exception
    results = app.session_state["virtual_results"]
    assert results["names"] == ["Hot object", "Cold object", "Fast cooling"]
    assert len(results["results"]) == 3
    assert len(app.dataframe[0].value) == 3
    assert any(
        button.label == "Download calculated samples"
        for button in app.get("download_button")
    )
    assert any(
        button.label == "Download PDF report"
        for button in app.get("download_button")
    )

    app.button(key="save_virtual_experiment").click().run(timeout=45)

    assert not app.exception
    assert len(app.session_state["experiments"]) == 3

    app.radio(key="page").set_value("Simulator").run(timeout=45)
    app.button(key="run_simulation").click().run(timeout=45)

    assert not app.exception
    assert any(
        button.label == "Download PDF report"
        for button in app.get("download_button")
    )
