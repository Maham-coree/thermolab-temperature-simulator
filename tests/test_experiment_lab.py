import math

import pytest
from pydantic import ValidationError

from backend.services import run_experiment_matrix


STARTER_ROWS = [
    {
        "Scenario": "Hot object",
        "Initial T0 (°C)": 90.0,
        "Surrounding Ts (°C)": 25.0,
        "k": 0.02,
        "Duration": 60.0,
    },
    {
        "Scenario": "Cold object",
        "Initial T0 (°C)": 5.0,
        "Surrounding Ts (°C)": 25.0,
        "k": 0.08,
        "Duration": 60.0,
    },
]


def test_experiment_matrix_runs_named_trials_through_shared_model():
    result = run_experiment_matrix(STARTER_ROWS, "minutes")

    assert result["names"] == ["Hot object", "Cold object"]
    assert [scenario["time_unit"] for scenario in result["payloads"]] == [
        "minutes",
        "minutes",
    ]
    assert [scenario["mode"] for scenario in result["results"]] == [
        "cooling",
        "heating",
    ]
    assert math.isclose(
        result["results"][0]["final_temperature"],
        25 + 65 * math.exp(-0.02 * 60),
        rel_tol=1e-12,
    )


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        ([], ValidationError),
        (STARTER_ROWS[:1], ValidationError),
        ([{**row, "Scenario": ""} for row in STARTER_ROWS], ValueError),
        (
            [STARTER_ROWS[0], {**STARTER_ROWS[1], "Scenario": "hot OBJECT"}],
            ValueError,
        ),
        ([{**row, "Scenario": "x" * 81} for row in STARTER_ROWS], ValueError),
        ([{**row, "k": 0} for row in STARTER_ROWS], ValidationError),
    ],
)
def test_experiment_matrix_rejects_invalid_designs(rows, error):
    with pytest.raises(error):
        run_experiment_matrix(rows, "minutes")


def test_experiment_matrix_enforces_comparison_size_limit():
    rows = [
        {**STARTER_ROWS[0], "Scenario": f"Trial {index}"}
        for index in range(11)
    ]

    with pytest.raises(ValidationError):
        run_experiment_matrix(rows, "minutes")


def test_experiment_matrix_rejects_invalid_time_unit_and_malformed_rows():
    with pytest.raises(ValidationError):
        run_experiment_matrix(STARTER_ROWS, "days")
    with pytest.raises(ValueError, match="mapping"):
        run_experiment_matrix([STARTER_ROWS[0], None], "minutes")
