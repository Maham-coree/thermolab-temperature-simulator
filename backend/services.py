"""Application services shared by the API endpoints."""

from backend.math_engine import simulate
from backend.schemas import CompareRequest, SimulationRequest


def run_simulation(request: SimulationRequest) -> dict:
    """Translate a validated API request into a mathematical result."""
    return simulate(
        initial_temp=request.initial_temp,
        ambient_temp=request.ambient_temp,
        k=request.k,
        duration=request.duration,
        points=request.points,
        time_unit=request.time_unit,
    )


def compare_simulations(scenarios: list[SimulationRequest]) -> dict:
    """Calculate a collection of independently configured scenarios."""
    return {"results": [run_simulation(scenario) for scenario in scenarios]}


def run_experiment_matrix(rows: list[dict], time_unit: str) -> dict:
    """Validate and run a named, user-designed matrix of thermal scenarios."""
    names = []
    scenarios = []
    seen_names = set()
    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Scenario row {row_number} must be a mapping of trial inputs.")
        name = row.get("Scenario")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Scenario name is required in row {row_number}.")
        normalized_name = name.strip()
        if len(normalized_name) > 80:
            raise ValueError(f"Scenario name in row {row_number} must be 80 characters or fewer.")
        if normalized_name.casefold() in seen_names:
            raise ValueError(f"Scenario names must be unique: {normalized_name}.")
        seen_names.add(normalized_name.casefold())
        names.append(normalized_name)
        scenarios.append(
            {
                "initial_temp": row.get("Initial T0 (°C)"),
                "ambient_temp": row.get("Surrounding Ts (°C)"),
                "k": row.get("k"),
                "duration": row.get("Duration"),
                "time_unit": time_unit,
                "points": 121,
            }
        )

    request = CompareRequest.model_validate({"scenarios": scenarios})
    return {
        "names": names,
        "payloads": [scenario.model_dump() for scenario in request.scenarios],
        "results": compare_simulations(request.scenarios)["results"],
    }
