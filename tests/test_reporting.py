import pytest

from backend.reporting import generate_experiment_report


VALID_EXPERIMENT = {
    "name": "Cooling run",
    "payload": {
        "initial_temp": 90,
        "ambient_temp": 25,
        "k": 0.08,
        "duration": 60,
        "points": 121,
        "time_unit": "minutes",
    },
}


def test_pdf_report_is_generated_from_validated_model_inputs():
    report = generate_experiment_report([VALID_EXPERIMENT])

    assert report.startswith(b"%PDF-")
    assert report.rstrip().endswith(b"%%EOF")
    assert len(report) > 2500


def test_pdf_report_supports_multiple_runs_and_unicode_names():
    report = generate_experiment_report(
        [
            VALID_EXPERIMENT,
            {
                "name": "Heating run — cold sample",
                "payload": {
                    **VALID_EXPERIMENT["payload"],
                    "initial_temp": 5,
                },
            },
        ]
    )

    assert report.startswith(b"%PDF-")
    assert report.rstrip().endswith(b"%%EOF")
    assert len(report) > 4000


@pytest.mark.parametrize(
    "experiments",
    [
        [],
        [{"name": "", "payload": VALID_EXPERIMENT["payload"]}],
        [{"name": "Missing configuration"}],
        [{"name": "Invalid configuration", "payload": {**VALID_EXPERIMENT["payload"], "k": 0}}],
        [{"name": "Invalid record", "payload": None}],
    ],
)
def test_pdf_report_rejects_missing_or_invalid_experiment_data(experiments):
    with pytest.raises(ValueError):
        generate_experiment_report(experiments)
