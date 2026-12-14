"""Streamlit dashboard for ThermoLab."""

from copy import deepcopy
import json
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots
from pydantic import ValidationError

from backend.math_engine import (
    classify_temperature_state,
    derivative_at_time,
    simulate,
    temperature_at_time,
)
from backend.reporting import generate_experiment_report
from backend.schemas import CompareRequest, SimulationRequest
from backend.services import run_experiment_matrix


st.set_page_config(
    page_title="ThermoLab | Temperature simulator",
    page_icon=":material/device_thermostat:",
    layout="wide",
    initial_sidebar_state="expanded",
)

TIME_UNITS = ("seconds", "minutes", "hours")
TIME_TO_MINUTES = {"seconds": 1 / 60, "minutes": 1.0, "hours": 60.0}
TIME_SINGULAR = {"seconds": "second", "minutes": "minute", "hours": "hour"}
NAV_ICONS = {
    "Home": "home",
    "Simulator": "thermostat",
    "Mathematics": "functions",
    "Experiments": "science",
    "About": "info",
}
DEFAULT_INPUTS = {
    "input_initial_temp": 90.0,
    "input_ambient_temp": 25.0,
    "input_k": 0.08,
    "input_duration": 60.0,
    "input_time_unit": "minutes",
    "input_points": 121,
}
PRESET_SCENARIOS = [
    {
        "name": "Hot drink cooling",
        "initial_temp": 90.0,
        "ambient_temp": 25.0,
        "k": 0.08,
        "duration": 60.0,
        "time_unit": "minutes",
        "points": 121,
    },
    {
        "name": "Cold object warming",
        "initial_temp": 5.0,
        "ambient_temp": 25.0,
        "k": 0.08,
        "duration": 60.0,
        "time_unit": "minutes",
        "points": 121,
    },
    {
        "name": "Small temperature difference",
        "initial_temp": 35.0,
        "ambient_temp": 25.0,
        "k": 0.04,
        "duration": 60.0,
        "time_unit": "minutes",
        "points": 121,
    },
    {
        "name": "Exact equilibrium",
        "initial_temp": 25.0,
        "ambient_temp": 25.0,
        "k": 0.08,
        "duration": 60.0,
        "time_unit": "minutes",
        "points": 121,
    },
]

VIRTUAL_STARTER_DESIGN = [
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
    {
        "Scenario": "Fast cooling",
        "Initial T0 (°C)": 90.0,
        "Surrounding Ts (°C)": 25.0,
        "k": 0.2,
        "Duration": 60.0,
    },
]

ANALYSIS_MODULES = (
    "Overview",
    "Limits",
    "Continuity",
    "Derivatives",
    "Concept explorer",
    "Applications",
)

ANALYSIS_DEFAULTS = {
    "analysis_initial_temp": 90.0,
    "analysis_ambient_temp": 25.0,
    "analysis_k": 0.08,
    "analysis_duration": 60.0,
    "analysis_time_unit": "minutes",
}

APPLICATION_PRESETS = {
    "Hot beverage cooling": {
        "description": "A freshly poured drink cools toward room temperature.",
        "initial_temp": 90.0,
        "ambient_temp": 22.0,
        "k": 0.07,
        "duration": 60.0,
    },
    "Cooked food cooling": {
        "description": "Cooked food cools in a room; food safety requires measured temperatures and suitable guidance, not this idealized model alone.",
        "initial_temp": 75.0,
        "ambient_temp": 20.0,
        "k": 0.025,
        "duration": 120.0,
    },
    "Room temperature adjustment": {
        "description": "Room air approaches a fixed thermostat setpoint in a simplified constant-rate model.",
        "initial_temp": 16.0,
        "ambient_temp": 21.0,
        "k": 0.08,
        "duration": 60.0,
    },
    "Industrial component cooling": {
        "description": "A warm component cools in a controlled environment; real systems need material-specific calibration.",
        "initial_temp": 180.0,
        "ambient_temp": 25.0,
        "k": 0.035,
        "duration": 120.0,
    },
    "Laboratory sample warming": {
        "description": "A chilled sample warms toward a controlled lab environment during a teaching experiment.",
        "initial_temp": 4.0,
        "ambient_temp": 22.0,
        "k": 0.04,
        "duration": 60.0,
    },
}

ANALYSIS_CONCEPTS = {
    "Exponential functions": {
        "definition": "An exponential function changes by a constant multiplicative factor over equal time intervals.",
        "expression": r"e^{-kt},\qquad k>0",
        "connection": "The exponential factor scales the initial temperature difference in Newton's model.",
        "interpretation": "A larger k makes this factor decay more quickly, so the object adjusts faster.",
    },
    "Limits": {
        "definition": "A limit describes the value a function approaches as its input grows or approaches a point.",
        "expression": r"\lim_{t\to\infty}T(t)=T_s",
        "connection": "As time increases, the decaying exponential contribution vanishes and the model approaches Ts.",
        "interpretation": "The surrounding temperature is the long-term equilibrium value.",
    },
    "Continuity": {
        "definition": "A function is continuous at a point when nearby inputs produce outputs arbitrarily close to its value there.",
        "expression": r"\forall\epsilon>0\ \exists\delta>0:\ |t-a|<\delta\Rightarrow|T(t)-T(a)|<\epsilon",
        "connection": "The exponential is continuous, and sums and scalar multiples preserve continuity, so T is continuous.",
        "interpretation": "The idealized temperature changes without a jump at any finite time.",
    },
    "Derivatives": {
        "definition": "The derivative is the limit of average rates of change over smaller intervals.",
        "expression": r"T'(t)=-k(T_0-T_s)e^{-kt}",
        "connection": "Differentiating the model gives the instantaneous temperature rate.",
        "interpretation": "Its sign gives the direction of change and its magnitude gives the speed.",
    },
    "Instantaneous rate": {
        "definition": "The instantaneous rate is the slope of the temperature curve at one selected time.",
        "expression": r"\frac{dT}{dt}=T'(t)\quad\text{in }^\circ\mathrm C/\text{time unit}",
        "connection": "The derivative is proportional to the remaining gap from the surroundings.",
        "interpretation": "As the temperature gap shrinks, the slope magnitude tends toward zero.",
    },
    "Equilibrium": {
        "definition": "Thermal equilibrium occurs when the object's temperature equals the surrounding temperature.",
        "expression": r"T_0=T_s\Rightarrow T(t)=T_s,\quad T'(t)=0",
        "connection": "The exact-equilibrium case has zero temperature difference at every time.",
        "interpretation": "If the initial temperatures differ, the model approaches equilibrium asymptotically.",
    },
    "Horizontal asymptote": {
        "definition": "A horizontal asymptote is a horizontal line approached by a function as its input tends to infinity.",
        "expression": r"T=T_s\quad\text{as }t\to\infty",
        "connection": "The object's temperature curve approaches the constant surrounding-temperature line.",
        "interpretation": "The graph nears Ts without crossing it in exact non-equilibrium arithmetic.",
    },
}


@st.cache_data(max_entries=20, show_spinner=False)
def _cached_experiment_report(serialized_experiments: str) -> bytes:
    return generate_experiment_report(json.loads(serialized_experiments))


def experiment_report_data(experiments: list[dict]) -> bytes:
    """Cache generated PDFs by their validated experiment names and inputs."""
    serialized = json.dumps(experiments, sort_keys=True, separators=(",", ":"))
    return _cached_experiment_report(serialized)


def report_filename(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip()).strip("-").lower()
    return f"thermolab-{slug or 'experiment'}-report.pdf"


st.html(
    """
    <style>
    .block-container { max-width: 1500px; padding-top: 1.7rem; padding-bottom: 3rem; }
    .thermo-hero {
      padding: 2rem 2.2rem; border-radius: 22px; color: #edf8fa; margin-bottom: .8rem;
      min-height: 232px; display: flex; flex-direction: column; justify-content: center;
      background: linear-gradient(125deg, #10283a 0%, #12384a 58%, #0e5558 100%);
      border: 1px solid rgba(115, 208, 206, .2);
      box-shadow: 0 16px 42px rgba(0, 0, 0, .22);
    }
    .thermo-hero h1 { color: #f2fbfc; font-size: clamp(2rem, 4vw, 2.8rem); margin: .25rem 0 .55rem; }
    .thermo-hero p { color: #c6dce4; margin: 0; max-width: 700px; font-size: 1rem; line-height: 1.65; }
    .thermo-eyebrow { color: #8de0d1; font-size: .73rem; font-weight: 750; letter-spacing: .14em; }
    .page-heading { padding: .3rem 0 1rem; }
    .section-kicker { color: #58c8c0; font-size: .72rem; font-weight: 750; letter-spacing: .12em; text-transform: uppercase; }
    .page-heading h2 { color: #e6f0f3; margin: .22rem 0 .3rem; font-size: clamp(1.55rem, 2.8vw, 2rem); }
    .page-heading p { color: #a7bbc6; margin: 0; max-width: 850px; line-height: 1.55; }
    .brand-lockup { display: flex; align-items: center; gap: .75rem; margin: .15rem 0 .7rem; }
    .brand-mark {
      display: grid; place-items: center; width: 2.5rem; height: 2.5rem; border-radius: .8rem;
      color: #f4ffff; font: 800 1.15rem/1 Arial, sans-serif;
      background: linear-gradient(140deg, #159c9a, #17476a);
      box-shadow: 0 6px 18px rgba(22, 156, 154, .22);
    }
    .brand-name { color: #e6f0f3; font-size: 1.15rem; font-weight: 800; letter-spacing: -.02em; }
    .brand-caption { color: #9ab0bd; font-size: .62rem; font-weight: 700; letter-spacing: .12em; }
    .thermo-footer { border-top: 1px solid #294354; margin-top: 2.4rem; padding-top: 1rem; color: #9ab0bd; font-size: .84rem; }
    @media (max-width: 700px) {
      .block-container { padding: 1rem 1rem 2rem; }
      .thermo-hero { min-height: 190px; padding: 1.5rem; border-radius: 18px; }
      .page-heading { padding-bottom: .65rem; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { scroll-behavior: auto !important; transition-duration: .01ms !important; }
    }
    </style>
    """
)


def _validation_message(error: ValidationError) -> str:
    """Return concise field-specific details for invalid simulation input."""
    return "; ".join(
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
        for item in error.errors()
    )


def simulate_locally(payload: dict) -> dict:
    """Validate a simulation request and run the shared mathematical engine."""
    try:
        request = SimulationRequest.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(_validation_message(exc)) from exc
    return simulate(**request.model_dump())


def compare_locally(payload: dict) -> dict:
    """Validate a comparison request and calculate each case with the shared engine."""
    try:
        request = CompareRequest.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(_validation_message(exc)) from exc
    return {
        "results": [
            simulate(**scenario.model_dump())
            for scenario in request.scenarios
        ]
    }


def reset_simulation() -> None:
    """Restore simulator controls and clear the active result."""
    for key, value in DEFAULT_INPUTS.items():
        st.session_state[key] = value
    st.session_state.result = None
    st.session_state.last_inputs = None


def clear_experiments() -> None:
    """Clear saved scenarios and their latest comparison."""
    st.session_state.experiments = []
    st.session_state.comparison = None


def reset_virtual_design() -> None:
    """Restore the starter matrix and clear the previous virtual experiment."""
    st.session_state.virtual_design_source = pd.DataFrame(
        [dict(row) for row in VIRTUAL_STARTER_DESIGN]
    )
    st.session_state.virtual_design_version += 1
    st.session_state.virtual_results = None


def clear_virtual_results() -> None:
    """Clear results when the experiment design changes."""
    st.session_state.virtual_results = None


def navigate_to(page: str) -> None:
    st.session_state.page = page


def make_chart(title: str, x_title: str, y_title: str) -> go.Figure:
    """Create a consistently styled responsive Plotly figure."""
    figure = go.Figure()
    figure.update_layout(
        title=dict(text=title, font=dict(size=17, color="#E6F0F3")),
        height=390,
        margin=dict(l=18, r=18, t=55, b=24),
        paper_bgcolor="#102332",
        plot_bgcolor="#0D1D29",
        font=dict(family="Arial, sans-serif", color="#B5C9D2"),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            y=1.12,
            x=0,
            font=dict(color="#D9E7EC"),
            bgcolor="rgba(16, 35, 50, .72)",
        ),
        xaxis_title=x_title,
        yaxis_title=y_title,
        hoverlabel=dict(
            bgcolor="#173245",
            bordercolor="#376174",
            font=dict(color="#F3FAFC"),
        ),
    )
    figure.update_xaxes(
        showgrid=True,
        gridcolor="#203747",
        zeroline=False,
        linecolor="#456071",
        title_font_color="#C5D7DF",
        tickfont_color="#A7BBC6",
    )
    figure.update_yaxes(
        showgrid=True,
        gridcolor="#203747",
        zeroline=False,
        linecolor="#456071",
        title_font_color="#C5D7DF",
        tickfont_color="#A7BBC6",
    )
    return figure


def get_live_status(
    initial_temp: float,
    ambient_temp: float,
    temperature: float,
) -> tuple[str, str, str, str]:
    """Describe cooling, heating, equilibrium, or convergence at a live time."""
    state = classify_temperature_state(initial_temp, ambient_temp, temperature)
    if state == "equilibrium":
        return (
            "Equilibrium",
            "green",
            ":material/check_circle:",
            "The object is at thermal equilibrium.",
        )
    if state == "approaching_equilibrium":
        return (
            "Approaching Equilibrium",
            "blue",
            ":material/hub:",
            "The remaining temperature difference is within 5% of the initial gap.",
        )
    if state == "cooling":
        return (
            "Cooling",
            "blue",
            ":material/south:",
            "The object is warmer than the surroundings.",
        )
    return (
        "Heating",
        "orange",
        ":material/north:",
        "The object is colder than the surroundings.",
    )


def apply_live_preset(initial_temp: float, ambient_temp: float, k: float, duration: float) -> None:
    """Update live explorer controls to a named preset."""
    st.session_state.live_initial_temp = initial_temp
    st.session_state.live_ambient_temp = ambient_temp
    st.session_state.live_k = k
    st.session_state.live_duration = duration
    st.session_state.live_time = 0.0


def show_hero() -> None:
    st.markdown(
        """
        <div class="thermo-hero">
          <div class="thermo-eyebrow">VIRTUAL THERMAL LAB · MATH 303</div>
          <h1>Model heat. Measure change.</h1>
          <p>Explore Newton's law of cooling and heating through responsive simulations,
          controlled virtual experiments, and clear mathematical insight.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def show_section_heading(eyebrow: str, title: str, description: str) -> None:
    """Render a consistent title block for each workspace section."""
    st.markdown(
        f"""
        <div class="page-heading">
          <div class="section-kicker">{eyebrow}</div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def show_home() -> None:
    hero, model = st.columns([1.05, 0.95], gap="large")
    with hero:
        with st.container(border=True):
            show_hero()
            with st.container(horizontal=True):
                st.button(
                    "Open live simulator",
                    type="primary",
                    icon=":material/play_arrow:",
                    key="home_open",
                    on_click=navigate_to,
                    args=("Simulator",),
                )
                st.button(
                    "Enter virtual lab",
                    icon=":material/science:",
                    key="home_lab_open",
                    on_click=navigate_to,
                    args=("Experiments",),
                )
    with model:
        with st.container(border=True):
            st.markdown('<div class="section-kicker">THERMAL RESPONSE</div>', unsafe_allow_html=True)
            st.subheader("One model, two directions")
            cooling = simulate(90, 25, 0.08, 60, points=121, time_unit="minutes")
            heating = simulate(5, 25, 0.08, 60, points=121, time_unit="minutes")
            preview_chart = make_chart(
                "Cooling and heating toward equilibrium",
                "Elapsed time (minutes)",
                "Temperature (°C)",
            )
            preview_chart.update_layout(
                height=300,
                margin=dict(l=12, r=12, t=48, b=20),
                legend=dict(y=1.08),
            )
            preview_chart.add_trace(
                go.Scatter(
                    x=cooling["time"],
                    y=cooling["temperature"],
                    mode="lines",
                    name="Hot object · cooling",
                    line=dict(color="#42C7C4", width=3),
                    hovertemplate="%{x:.2f} min<br>%{y:.2f} °C<extra>Cooling</extra>",
                )
            )
            preview_chart.add_trace(
                go.Scatter(
                    x=heating["time"],
                    y=heating["temperature"],
                    mode="lines",
                    name="Cold object · heating",
                    line=dict(color="#F2AD62", width=3),
                    hovertemplate="%{x:.2f} min<br>%{y:.2f} °C<extra>Heating</extra>",
                )
            )
            preview_chart.add_trace(
                go.Scatter(
                    x=cooling["time"],
                    y=[cooling["ambient_temperature"]] * len(cooling["time"]),
                    mode="lines",
                    name="Surrounding · 25°C",
                    line=dict(color="#9CB2C0", width=1.5, dash="dash"),
                    hovertemplate="%{x:.2f} min<br>%{y:.2f} °C<extra>Surrounding</extra>",
                )
            )
            st.plotly_chart(
                preview_chart,
                width="stretch",
                config={"responsive": True, "displayModeBar": False},
                alt="Simulated hot and cold objects converge toward a 25 degree Celsius surrounding temperature",
            )
            st.write(
                "For a fixed surrounding temperature, both warm and cool objects "
                "approach equilibrium exponentially."
            )
            st.latex(r"T(t)=T_s+(T_0-T_s)e^{-kt}")

    show_section_heading(
        "Scientific workspace",
        "From thermal change to mathematical insight",
        "Set conditions, run reproducible virtual experiments, and connect each curve to the underlying analysis.",
    )
    features = st.columns(3)
    feature_content = [
        (
            "Run a simulation",
            "Set initial and ambient conditions, choose a rate and time scale, then calculate the full temperature profile.",
            ":material/tune:",
        ),
        (
            "Study the mathematics",
            "Interpret the derivative, continuity, exponential decay, and the limit at thermal equilibrium.",
            ":material/functions:",
        ),
        (
            "Visualize and compare",
            "Compare scenario trajectories and rate profiles, then export the calculated samples as CSV.",
            ":material/monitoring:",
        ),
    ]
    for column, (title, description, icon) in zip(features, feature_content):
        with column:
            with st.container(border=True):
                st.subheader(title, icon=icon)
                st.write(description)

    show_section_heading(
        "Two directions, one model",
        "Cooling and heating",
        "The sign of the initial temperature difference determines the direction of change.",
    )
    processes = st.columns(2)
    with processes[0]:
        with st.container(border=True):
            st.subheader("Cooling", icon=":material/south:")
            st.latex(r"T_0>T_s\quad\Longrightarrow\quad T'(t)<0")
            st.write("A hotter object releases heat and its temperature decreases toward the surroundings.")
    with processes[1]:
        with st.container(border=True):
            st.subheader("Heating", icon=":material/north:")
            st.latex(r"T_0<T_s\quad\Longrightarrow\quad T'(t)>0")
            st.write("A colder object gains heat and its temperature increases toward the surroundings.")

    show_section_heading(
        "Project purpose",
        "A virtual laboratory for learning",
        "ThermoLab turns a classical differential-equation solution into an experiment students can inspect and vary.",
    )
    info_columns = st.columns(3)
    with info_columns[0]:
        with st.container(border=True):
            st.subheader("Learning objectives", icon=":material/school:")
            st.markdown(
                "- Interpret temperature as a continuous function of time.\n"
                "- Relate the derivative to instantaneous change.\n"
                "- Observe convergence to the surrounding-temperature limit."
            )
    with info_columns[1]:
        with st.container(border=True):
            st.subheader("Real-world context", icon=":material/device_thermostat:")
            st.write(
                "The idealized model helps reason about hot drinks cooling, "
                "objects warming in a room, and how material or airflow changes "
                "can appear through the rate constant."
            )
    with info_columns[2]:
        with st.container(border=True):
            st.subheader("Built for exploration", icon=":material/biotech:")
            st.write(
                "Streamlit provides the interactive workspace, Plotly renders "
                "the calculated curves, and one shared NumPy engine powers the "
                "dashboard and FastAPI service."
            )


def current_payload() -> dict:
    return {
        "initial_temp": st.session_state.input_initial_temp,
        "ambient_temp": st.session_state.input_ambient_temp,
        "k": st.session_state.input_k,
        "duration": st.session_state.input_duration,
        "time_unit": st.session_state.input_time_unit,
        "points": st.session_state.input_points,
    }


def render_results(result: dict, payload: dict) -> None:
    time_unit = result["time_unit"]
    unit_label = TIME_SINGULAR[time_unit]
    mode_display = {
        "cooling": ("Cooling", "blue", ":material/south:"),
        "heating": ("Heating", "orange", ":material/north:"),
        "equilibrium": ("Thermal equilibrium", "green", ":material/check_circle:"),
    }
    mode_explanations = {
        "cooling": "The object starts warmer than its surroundings and cools toward the ambient temperature.",
        "heating": "The object starts colder than its surroundings and warms toward the ambient temperature.",
        "equilibrium": "The object and surroundings start at the same temperature, so the temperature remains constant.",
    }
    mode_name, mode_color, mode_icon = mode_display[result["mode"]]
    show_section_heading(
        "Simulation output",
        f"{mode_name} profile",
        "Read the key values first, then inspect how temperature and its rate evolve over time.",
    )
    with st.container(horizontal=True):
        st.badge(mode_name, color=mode_color, icon=mode_icon)
        st.caption(mode_explanations[result["mode"]])
    st.caption(
        "Temperatures are in °C. The rate constant is expressed per "
        f"{unit_label}; changing the time unit changes its meaning, not its value."
    )

    metric_columns = st.columns(3)
    metric_columns[0].metric("Initial temperature", f"{result['initial_temperature']:.3f} °C", border=True)
    metric_columns[1].metric("Final temperature", f"{result['final_temperature']:.3f} °C", border=True)
    metric_columns[2].metric("Surrounding temperature", f"{result['ambient_temperature']:.3f} °C", border=True)
    rate_columns = st.columns(3)
    rate_columns[0].metric(
        "Initial temperature gap",
        f"{result['initial_temperature_difference']:.3f} °C",
        border=True,
    )
    rate_columns[1].metric(
        "Initial rate",
        f"{result['initial_rate']:.4f} °C/{unit_label}",
        border=True,
    )
    rate_columns[2].metric(
        "Final rate",
        f"{result['final_rate']:.4f} °C/{unit_label}",
        border=True,
    )

    temperature_chart = make_chart(
        "Temperature vs. time",
        f"Elapsed time ({time_unit})",
        "Temperature (°C)",
    )
    temperature_chart.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature"],
            mode="lines",
            name="Object temperature",
            line=dict(color="#42C7C4", width=3),
            hovertemplate=(
                f"%{{x:.3f}} {time_unit}<br>%{{y:.3f}} °C"
                "<extra>%{fullData.name}</extra>"
            ),
        )
    )
    temperature_chart.add_trace(
        go.Scatter(
            x=result["time"],
            y=[result["ambient_temperature"]] * len(result["time"]),
            mode="lines",
            name="Surrounding temperature",
            line=dict(color="#F2AD62", width=2, dash="dash"),
            hovertemplate=(
                f"%{{x:.3f}} {time_unit}<br>%{{y:.3f}} °C"
                "<extra>%{fullData.name}</extra>"
            ),
        )
    )
    rate_chart = make_chart(
        "Instantaneous rate of temperature change",
        f"Elapsed time ({time_unit})",
        f"Rate (°C/{unit_label})",
    )
    rate_chart.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["rate_of_change"],
            mode="lines",
            name="T'(t)",
            line=dict(color="#7F9CFF", width=3),
            hovertemplate=(
                f"%{{x:.3f}} {time_unit}<br>%{{y:.4f}} °C/{unit_label}"
                "<extra>%{fullData.name}</extra>"
            ),
        )
    )
    difference_chart = make_chart(
        "Temperature difference from surroundings",
        f"Elapsed time ({time_unit})",
        "T(t) − Ts (°C)",
    )
    difference_chart.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature_difference"],
            mode="lines",
            name="T(t) − Ts",
            line=dict(color="#d28a3d", width=3),
            fill="tozeroy",
            fillcolor="rgba(210,138,61,.08)",
            hovertemplate=(
                f"%{{x:.3f}} {time_unit}<br>%{{y:.3f}} °C"
                "<extra>%{fullData.name}</extra>"
            ),
        )
    )

    temperature_tab, rate_tab, difference_tab = st.tabs(
        ["Temperature", "Rate of change", "Temperature difference"]
    )
    with temperature_tab:
        st.plotly_chart(
            temperature_chart,
            width="stretch",
            config={"responsive": True},
            key="temperature_chart",
            alt="Calculated object temperature approaches the surrounding temperature over time",
        )
    with rate_tab:
        st.plotly_chart(
            rate_chart,
            width="stretch",
            config={"responsive": True},
            key="rate_chart",
            alt="Instantaneous temperature rate decreases in magnitude toward zero over time",
        )
    with difference_tab:
        st.plotly_chart(
            difference_chart,
            width="stretch",
            config={"responsive": True},
            key="difference_chart",
            alt="Temperature difference from surroundings approaches zero over time",
        )

    show_section_heading(
        "Data export",
        "Simulation samples",
        "Review the complete time series or download these values for further analysis.",
    )
    table = pd.DataFrame(
        {
            f"Time ({time_unit})": result["time"],
            "Temperature (°C)": result["temperature"],
            "Difference from surroundings (°C)": result["temperature_difference"],
            f"Rate (°C/{unit_label})": result["rate_of_change"],
        }
    )
    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        alt="Full simulation time series with temperature and rate values",
    )
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.download_button(
            "Download simulation data (CSV)",
            data=table.to_csv(index=False).encode("utf-8"),
            file_name="thermolab_simulation.csv",
            mime="text/csv",
            icon=":material/download:",
            key="download_simulation_csv",
        )
        st.session_state.setdefault("simulator_report_name", "Temperature experiment")
        report_name = st.text_input(
            "Experiment name for PDF report",
            key="simulator_report_name",
            max_chars=80,
        )
        if report_name.strip():
            pdf_data = experiment_report_data(
                [{"name": report_name.strip(), "payload": payload}]
            )
            st.download_button(
                "Download PDF report",
                data=pdf_data,
                file_name=report_filename(report_name),
                mime="application/pdf",
                icon=":material/picture_as_pdf:",
                key="download_simulation_pdf",
            )
        else:
            st.caption("Enter an experiment name to enable its PDF report.")

    if st.button(
        "Save scenario for comparison",
        icon=":material/bookmark_add:",
        key="save_scenario",
    ):
        experiment_number = len(st.session_state.experiments) + 1
        st.session_state.experiments.append(
            {
                "name": f"Saved experiment {experiment_number}",
                "payload": deepcopy(payload),
                "result": deepcopy(result),
            }
        )
        st.success("Scenario saved. Open Experiments to compare it.")


def show_simulator() -> None:
    show_section_heading(
        "Interactive model",
        "Temperature simulator",
        "Set the thermal conditions and observe cooling, heating, or equilibrium under Newton's law.",
    )

    live_defaults = {
        "live_initial_temp": 90.0,
        "live_ambient_temp": 25.0,
        "live_k": 0.08,
        "live_duration": 60.0,
        "live_time": 0.0,
        "live_points": 121,
    }
    for key, value in live_defaults.items():
        st.session_state.setdefault(key, value)

    show_section_heading(
        "Live parameter explorer",
        "Interactive temperature dashboard",
        "Adjust the model and time directly. Every metric and curve is calculated from the current controls.",
    )

    preset_columns = st.columns(4)
    live_presets = [
        ("Hot object cooling", 90.0, 25.0, 0.08, 60.0),
        ("Cold object warming", 5.0, 25.0, 0.08, 60.0),
        ("Near equilibrium", 35.0, 25.0, 0.04, 60.0),
        ("Exact equilibrium", 25.0, 25.0, 0.08, 60.0),
    ]
    for column, (name, initial, ambient, k, duration) in zip(preset_columns, live_presets):
        column.button(
            name,
            key=f"live_preset_{name.lower().replace(' ', '_')}",
            on_click=apply_live_preset,
            args=(initial, ambient, k, duration),
            width="stretch",
        )

    with st.container(border=True):
        parameter_columns = st.columns(4)
        with parameter_columns[0]:
            st.slider(
                "Initial temperature T0 (°C)",
                -273.15,
                10000.0,
                step=0.5,
                key="live_initial_temp",
            )
        with parameter_columns[1]:
            st.slider(
                "Surrounding temperature Ts (°C)",
                -273.15,
                10000.0,
                step=0.5,
                key="live_ambient_temp",
            )
        with parameter_columns[2]:
            st.slider(
                "Cooling/heating constant k",
                0.0001,
                10.0,
                step=0.0001,
                format="%.4f",
                key="live_k",
            )
        with parameter_columns[3]:
            st.slider(
                "Simulation duration (minutes)",
                0.001,
                100000.0,
                step=0.1,
                key="live_duration",
            )

    live_initial = st.session_state.live_initial_temp
    live_ambient = st.session_state.live_ambient_temp
    live_k = st.session_state.live_k
    live_duration = st.session_state.live_duration
    live_time = min(st.session_state.live_time, live_duration)
    st.session_state.live_time = live_time

    live_time, live_points = st.columns([3, 1])
    with live_time:
        st.slider(
            "Explore elapsed time (minutes)",
            0.0,
            live_duration,
            step=min(0.1, live_duration),
            key="live_time",
        )
    with live_points:
        st.number_input(
            "Curve resolution",
            min_value=2,
            max_value=1001,
            step=1,
            key="live_points",
        )

    live_result = simulate(
        initial_temp=live_initial,
        ambient_temp=live_ambient,
        k=live_k,
        duration=live_duration,
        points=st.session_state.live_points,
        time_unit="minutes",
    )
    live_temperature = temperature_at_time(
        live_initial,
        live_ambient,
        live_k,
        st.session_state.live_time,
    )
    live_rate = derivative_at_time(
        live_initial,
        live_ambient,
        live_k,
        st.session_state.live_time,
    )
    live_difference = live_temperature - live_ambient
    status_name, status_color, status_icon, status_description = get_live_status(
        live_initial,
        live_ambient,
        live_temperature,
    )

    with st.container(horizontal=True, vertical_alignment="center"):
        st.metric("Object temperature", f"{live_temperature:.3f} °C", border=True)
        st.metric("Surrounding temperature", f"{live_ambient:.3f} °C", border=True)
        st.metric("Temperature difference", f"{live_difference:.3f} °C", border=True)
        st.metric("Instantaneous rate", f"{live_rate:.4f} °C/min", border=True)
        with st.container(border=True):
            st.markdown("**Simulation status**")
            st.badge(status_name, color=status_color, icon=status_icon)

    st.caption(status_description)

    live_chart = make_chart(
        "Live temperature model",
        "Elapsed time (minutes)",
        "Temperature (°C)",
    )
    live_chart.add_trace(
        go.Scatter(
            x=live_result["time"],
            y=live_result["temperature"],
            mode="lines",
            name="Object temperature",
            line=dict(color="#42C7C4", width=3),
        )
    )
    live_chart.add_trace(
        go.Scatter(
            x=live_result["time"],
            y=[live_ambient] * len(live_result["time"]),
            mode="lines",
            name="Surrounding temperature",
            line=dict(color="#F2AD62", width=2, dash="dash"),
        )
    )
    live_chart.add_trace(
        go.Scatter(
            x=[st.session_state.live_time],
            y=[live_temperature],
            mode="markers",
            name="Current state",
            marker=dict(color="#E6F0F3", size=11, line=dict(color="#42C7C4", width=2)),
            hovertemplate="%{x:.3f} min<br>%{y:.3f} °C<extra>Current state</extra>",
        )
    )
    st.plotly_chart(
        live_chart,
        width="stretch",
        config={"responsive": True},
        key="live_temperature_chart",
        alt="Live simulated temperature curve with the current time and surrounding temperature marked",
    )

    for key, value in DEFAULT_INPUTS.items():
        st.session_state.setdefault(key, value)
    st.session_state.setdefault("result", None)
    st.session_state.setdefault("last_inputs", None)
    st.session_state.setdefault("experiments", [])

    with st.form("simulation_form"):
        with st.container(border=True):
            st.subheader("Thermal conditions", icon=":material/device_thermostat:")
            temperature_columns = st.columns(2)
            with temperature_columns[0]:
                st.number_input(
                    "Initial object temperature (°C)",
                    min_value=-273.15,
                    max_value=10000.0,
                    step=1.0,
                    key="input_initial_temp",
                    help="The object's uniform temperature at time t = 0.",
                )
            with temperature_columns[1]:
                st.number_input(
                    "Surrounding temperature (°C)",
                    min_value=-273.15,
                    max_value=10000.0,
                    step=1.0,
                    key="input_ambient_temp",
                    help="Assumed constant throughout the experiment.",
                )

        with st.container(border=True):
            st.subheader("Simulation settings", icon=":material/settings:")
            setting_columns = st.columns(3)
            with setting_columns[0]:
                st.number_input(
                    "Rate constant, k",
                    min_value=0.0001,
                    max_value=10.0,
                    step=0.01,
                    format="%.4f",
                    key="input_k",
                    help="Must be positive and measured per selected time unit.",
                )
            with setting_columns[1]:
                st.number_input(
                    "Simulation duration",
                    min_value=0.001,
                    max_value=100000.0,
                    step=5.0,
                    key="input_duration",
                    help="How long to simulate, in the selected time unit.",
                )
                st.selectbox("Time unit", TIME_UNITS, key="input_time_unit")
            with setting_columns[2]:
                st.slider(
                    "Graph resolution (sample points)",
                    min_value=2,
                    max_value=1001,
                    step=1,
                    key="input_points",
                    help="More points make smoother plots and a larger data export.",
                )

        st.caption(
            "Keep units consistent: k is per selected time unit (for example, "
            "min⁻¹ when time is measured in minutes). Changing the time unit does "
            "not automatically convert k."
        )
        run_column, reset_column, _ = st.columns([1.25, 1.25, 3])
        with run_column:
            run = st.form_submit_button(
                "Run simulation",
                type="primary",
                icon=":material/play_arrow:",
                key="run_simulation",
            )
        with reset_column:
            st.form_submit_button(
                "Reset simulator",
                icon=":material/restart_alt:",
                on_click=reset_simulation,
            )

    selected_payload = current_payload()
    if run:
        try:
            with st.spinner("Calculating the temperature profile..."):
                result = simulate_locally(selected_payload)
            st.session_state.result = result
            st.session_state.last_inputs = selected_payload
        except ValueError as exc:
            st.error(f"Invalid simulation input: {exc}")

    result = st.session_state.result
    status_inputs = st.session_state.last_inputs if result else selected_payload
    status_mode = (
        "cooling" if status_inputs["initial_temp"] > status_inputs["ambient_temp"]
        else "heating" if status_inputs["initial_temp"] < status_inputs["ambient_temp"]
        else "equilibrium"
    )
    status_details = {
        "cooling": ("Cooling", "blue", ":material/south:", "The object is warmer than the surroundings."),
        "heating": ("Heating", "orange", ":material/north:", "The object is colder than the surroundings."),
        "equilibrium": ("Thermal equilibrium", "green", ":material/check_circle:", "Object and surrounding temperatures are equal."),
    }
    status_name, status_color, status_icon, status_description = status_details[status_mode]
    with st.container(horizontal=True, border=True):
        st.badge(status_name, color=status_color, icon=status_icon)
        st.caption(
            f"{status_description} "
            f"Showing {'the latest successful run' if result else 'the selected conditions'}."
        )

    if result is None:
        st.info("Run the simulation to calculate the temperature and rate profiles.")
        return
    render_results(result, st.session_state.last_inputs or selected_payload)


def _analysis_model_controls() -> dict:
    for key, value in ANALYSIS_DEFAULTS.items():
        st.session_state.setdefault(key, value)
    with st.container(border=True):
        st.markdown("**Shared model parameters**")
        controls = st.columns(4)
        controls[0].number_input(
            "Initial temperature T0 (°C)",
            min_value=-273.15,
            max_value=10000.0,
            step=1.0,
            key="analysis_initial_temp",
            persist_state="session",
        )
        controls[1].number_input(
            "Surrounding temperature Ts (°C)",
            min_value=-273.15,
            max_value=10000.0,
            step=1.0,
            key="analysis_ambient_temp",
            persist_state="session",
        )
        controls[2].number_input(
            "Rate constant k",
            min_value=0.0001,
            max_value=10.0,
            step=0.01,
            format="%.4f",
            key="analysis_k",
            persist_state="session",
        )
        controls[3].number_input(
            "Time horizon",
            min_value=1.0,
            max_value=100000.0,
            step=5.0,
            key="analysis_duration",
            persist_state="session",
        )
        st.selectbox(
            "Time unit",
            TIME_UNITS,
            key="analysis_time_unit",
            persist_state="session",
        )

    return {
        "initial_temp": st.session_state.analysis_initial_temp,
        "ambient_temp": st.session_state.analysis_ambient_temp,
        "k": st.session_state.analysis_k,
        "duration": st.session_state.analysis_duration,
        "time_unit": st.session_state.analysis_time_unit,
        "points": 241,
    }


def _render_limit_explorer(model: dict, result: dict) -> None:
    show_section_heading(
        "Interactive limit visualizer",
        "Approaching thermal equilibrium",
        "Follow the calculated temperature gap as elapsed time grows; the surrounding temperature is the limiting value.",
    )
    duration = model["duration"]
    st.session_state.setdefault("limit_selected_time", duration / 2)
    st.session_state.limit_selected_time = min(
        max(0.0, st.session_state.limit_selected_time),
        duration,
    )
    selected_time = st.slider(
        "Selected time",
        min_value=0.0,
        max_value=duration,
        step=max(duration / 500, 0.001),
        key="limit_selected_time",
        persist_state="session",
    )
    selected_temperature = temperature_at_time(
        model["initial_temp"],
        model["ambient_temp"],
        model["k"],
        selected_time,
    )
    selected_gap = selected_temperature - model["ambient_temp"]
    unit = model["time_unit"]
    unit_label = TIME_SINGULAR[unit]

    with st.container(horizontal=True):
        st.metric("T(t)", f"{selected_temperature:.4f} °C", border=True)
        st.metric("Limit Ts", f"{model['ambient_temp']:.4f} °C", border=True)
        st.metric("Signed difference T(t) − Ts", f"{selected_gap:+.4f} °C", border=True)

    figure = make_chart(
        "Temperature approaching its limit",
        f"Elapsed time ({unit})",
        "Temperature (°C)",
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature"],
            mode="lines",
            name="T(t)",
            line=dict(color="#42C7C4", width=3),
            hovertemplate=f"%{{x:.2f}} {unit}<br>%{{y:.4f}} °C<extra>T(t)</extra>",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=[model["ambient_temp"]] * len(result["time"]),
            mode="lines",
            name="Limiting value Ts",
            line=dict(color="#F2AD62", width=2, dash="dash"),
        )
    )
    figure.add_trace(
        go.Scatter(
            x=[selected_time],
            y=[selected_temperature],
            mode="markers",
            name="Selected time",
            marker=dict(color="#F2AD62", size=11, line=dict(color="#102332", width=2)),
            hovertemplate=f"%{{x:.3f}} {unit}<br>%{{y:.4f}} °C<extra>Selected time</extra>",
        )
    )
    st.plotly_chart(
        figure,
        width="stretch",
        config={"responsive": True},
        key="limit_visualizer_chart",
        alt="Calculated temperature curve approaches a horizontal surrounding-temperature asymptote",
    )

    sample_times = sorted({0.0, selected_time, duration, duration * 2, duration * 5})
    sample_rows = []
    for time_value in sample_times:
        temperature = temperature_at_time(
            model["initial_temp"],
            model["ambient_temp"],
            model["k"],
            time_value,
        )
        sample_rows.append(
            {
                f"Time ({unit})": time_value,
                "Temperature (°C)": temperature,
                "Signed difference from Ts (°C)": temperature - model["ambient_temp"],
                "Absolute gap (°C)": abs(temperature - model["ambient_temp"]),
            }
        )
    st.dataframe(
        pd.DataFrame(sample_rows),
        hide_index=True,
        width="stretch",
        alt="Calculated temperatures and remaining differences at increasing times",
    )
    st.latex(r"\lim_{t\to\infty}T(t)=T_s")
    st.write(
        f"Because k is positive, −kt decreases without bound and e^(−kt) approaches zero. "
        f"The temperature difference therefore approaches zero, so T(t) approaches Ts. "
        f"The table reports calculated values in °C at increasing times; its {unit_label} "
        "samples illustrate the limit but do not replace the proof."
    )


def _render_continuity_explorer(model: dict, result: dict) -> None:
    show_section_heading(
        "Continuity explorer",
        "Inspect a neighborhood of a time point",
        "Choose a point, a neighborhood width δ, and a temperature tolerance ε to compare nearby model values.",
    )
    duration = model["duration"]
    delta_max = duration / 3
    st.session_state.setdefault("continuity_delta", min(2.0, delta_max / 2))
    st.session_state.continuity_delta = min(
        max(0.001, st.session_state.continuity_delta),
        delta_max,
    )
    delta = st.session_state.continuity_delta
    time_min = delta
    time_max = duration - delta
    st.session_state.setdefault("continuity_point", duration / 2)
    st.session_state.continuity_point = min(
        max(time_min, st.session_state.continuity_point),
        time_max,
    )
    control_columns = st.columns(3)
    delta = control_columns[0].number_input(
        "Neighborhood width δ",
        min_value=0.001,
        max_value=delta_max,
        step=max(delta_max / 50, 0.001),
        key="continuity_delta",
        persist_state="session",
    )
    time_min, time_max = delta, duration - delta
    st.session_state.continuity_point = min(
        max(time_min, st.session_state.continuity_point),
        time_max,
    )
    point = control_columns[1].slider(
        "Point a",
        min_value=time_min,
        max_value=time_max,
        step=max(duration / 500, 0.001),
        key="continuity_point",
        persist_state="session",
    )
    epsilon = control_columns[2].number_input(
        "Temperature tolerance ε (°C)",
        min_value=0.0001,
        max_value=10000.0,
        step=0.1,
        key="continuity_epsilon",
        persist_state="session",
    )

    times = (point - delta, point, point + delta)
    temperatures = [
        temperature_at_time(
            model["initial_temp"],
            model["ambient_temp"],
            model["k"],
            time_value,
        )
        for time_value in times
    ]
    changes = [abs(value - temperatures[1]) for value in (temperatures[0], temperatures[2])]
    maximum_change = max(changes)
    unit = model["time_unit"]

    figure = make_chart(
        "Temperature values in a δ-neighborhood",
        f"Elapsed time ({unit})",
        "Temperature (°C)",
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature"],
            mode="lines",
            name="T(t)",
            line=dict(color="#42C7C4", width=3),
        )
    )
    figure.add_trace(
        go.Scatter(
            x=times,
            y=temperatures,
            mode="markers+lines",
            name="a and a ± δ",
            line=dict(color="#F2AD62", width=1.5, dash="dot"),
            marker=dict(color="#F2AD62", size=10),
            hovertemplate=f"%{{x:.3f}} {unit}<br>%{{y:.4f}} °C<extra>Neighborhood sample</extra>",
        )
    )
    st.plotly_chart(
        figure,
        width="stretch",
        config={"responsive": True},
        key="continuity_visualizer_chart",
        alt="Temperature values at a selected point and its two nearby times",
    )
    st.metric("Largest sampled change from T(a)", f"{maximum_change:.6f} °C", border=True)
    if maximum_change < epsilon:
        st.badge("Sampled changes are within ε", color="green", icon=":material/check_circle:")
    else:
        st.badge("Sampled changes exceed ε", color="orange", icon=":material/info:")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    f"Time ({unit})": time_value,
                    "Temperature (°C)": temperature,
                    "Absolute change from T(a) (°C)": abs(temperature - temperatures[1]),
                }
                for time_value, temperature in zip(times, temperatures)
            ]
        ),
        hide_index=True,
        width="stretch",
        alt="Calculated temperature values at the selected point and neighborhood endpoints",
    )
    st.latex(
        r"\forall\epsilon>0\ \exists\delta>0:"
        r"|t-a|<\delta\Rightarrow|T(t)-T(a)|<\epsilon"
    )
    st.write(
        "The exponential function is continuous for every real input, so this model is "
        "continuous at every finite time. The selected values illustrate the definition; "
        "a graph or a finite set of samples alone does not prove continuity."
    )


def _render_derivative_explorer(model: dict, result: dict) -> None:
    show_section_heading(
        "Derivative visualizer",
        "Temperature and instantaneous rate",
        "The aligned time marker shows the object temperature and the slope of its curve at the same instant.",
    )
    duration = model["duration"]
    st.session_state.setdefault("derivative_selected_time", duration / 2)
    st.session_state.derivative_selected_time = min(
        max(0.0, st.session_state.derivative_selected_time),
        duration,
    )
    selected_time = st.slider(
        "Select time for slope inspection",
        min_value=0.0,
        max_value=duration,
        step=max(duration / 500, 0.001),
        key="derivative_selected_time",
        persist_state="session",
    )
    selected_temperature = temperature_at_time(
        model["initial_temp"],
        model["ambient_temp"],
        model["k"],
        selected_time,
    )
    selected_rate = derivative_at_time(
        model["initial_temp"],
        model["ambient_temp"],
        model["k"],
        selected_time,
    )
    unit = model["time_unit"]
    unit_label = TIME_SINGULAR[unit]
    with st.container(horizontal=True):
        st.metric("Temperature at selected time", f"{selected_temperature:.4f} °C", border=True)
        st.metric("Instantaneous rate T'(t)", f"{selected_rate:+.5f} °C/{unit_label}", border=True)
        st.metric(
            "Difference from surroundings",
            f"{selected_temperature - model['ambient_temp']:+.4f} °C",
            border=True,
        )

    figure = make_subplots(specs=[[{"secondary_y": True}]])
    figure.update_layout(make_chart(
        "Temperature and derivative on synchronized axes",
        f"Elapsed time ({unit})",
        "Temperature (°C)",
    ).layout.to_plotly_json())
    figure.update_layout(height=440)
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature"],
            mode="lines",
            name="Temperature T(t)",
            line=dict(color="#42C7C4", width=3),
            hovertemplate=f"%{{x:.2f}} {unit}<br>%{{y:.4f}} °C<extra>T(t)</extra>",
        ),
        secondary_y=False,
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["rate_of_change"],
            mode="lines",
            name="Derivative T'(t)",
            line=dict(color="#F2AD62", width=2.5),
            hovertemplate=f"%{{x:.2f}} {unit}<br>%{{y:.5f}} °C/{unit_label}<extra>T'(t)</extra>",
        ),
        secondary_y=True,
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=[model["ambient_temp"]] * len(result["time"]),
            mode="lines",
            name="Surrounding temperature Ts",
            line=dict(color="#9CB2C0", width=1.5, dash="dash"),
        ),
        secondary_y=False,
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=[0.0] * len(result["time"]),
            mode="lines",
            name="Zero rate",
            line=dict(color="#8397A3", width=1, dash="dot"),
        ),
        secondary_y=True,
    )
    figure.add_trace(
        go.Scatter(
            x=[selected_time],
            y=[selected_temperature],
            mode="markers",
            name="Selected temperature",
            marker=dict(color="#42C7C4", size=10, line=dict(color="#0D1D29", width=2)),
        ),
        secondary_y=False,
    )
    figure.add_trace(
        go.Scatter(
            x=[selected_time],
            y=[selected_rate],
            mode="markers",
            name="Selected derivative",
            marker=dict(color="#F2AD62", size=10, line=dict(color="#0D1D29", width=2)),
        ),
        secondary_y=True,
    )
    figure.add_vline(
        x=selected_time,
        line_color="#D4E1E6",
        line_dash="dot",
        line_width=1,
    )
    figure.update_xaxes(title_text=f"Elapsed time ({unit})", gridcolor="#203747")
    figure.update_yaxes(
        title_text="Temperature (°C)",
        secondary_y=False,
        gridcolor="#203747",
        title_font_color="#42C7C4",
    )
    figure.update_yaxes(
        title_text=f"Rate (°C/{unit_label})",
        secondary_y=True,
        showgrid=False,
        title_font_color="#F2AD62",
        tickfont_color="#F2AD62",
    )
    st.plotly_chart(
        figure,
        width="stretch",
        config={"responsive": True},
        key="derivative_visualizer_chart",
        alt="Temperature and derivative share a time axis with selected temperature and slope markers",
    )

    if model["initial_temp"] == model["ambient_temp"]:
        interpretation = (
            "This is exact equilibrium: T'(t) is zero for every time."
        )
    elif selected_rate < 0:
        interpretation = (
            "The negative derivative means the object is cooling. Its magnitude "
            "decreases as the temperature difference shrinks."
        )
    elif selected_rate > 0:
        interpretation = (
            "The positive derivative means the object is heating. Its magnitude "
            "decreases as the temperature difference shrinks."
        )
    else:
        interpretation = (
            "The computed rate rounds to zero at this time. For a non-equilibrium "
            "model, the exact derivative approaches zero asymptotically."
        )
    st.latex(r"T'(t)=-k(T_0-T_s)e^{-kt}")
    st.write(
        interpretation
        + " The derivative is the instantaneous slope of the temperature curve; "
        "both markers use the same selected time."
    )


def _render_concept_explorer() -> None:
    show_section_heading(
        "Mathematical concept explorer",
        "Connect the model to Real Analysis",
        "Explore definitions, expressions, and physical interpretations for the model's central mathematical ideas.",
    )
    concept = st.selectbox(
        "Choose a concept",
        list(ANALYSIS_CONCEPTS),
        key="analysis_concept",
        persist_state="session",
    )
    details = ANALYSIS_CONCEPTS[concept]
    with st.container(border=True):
        st.subheader(concept)
        st.write(f"**Definition:** {details['definition']}")
        st.latex(details["expression"])
        st.write(f"**Connection to Newton's law:** {details['connection']}")
        st.write(f"**Practical interpretation:** {details['interpretation']}")
    st.caption(
        "The Limit, Continuity, and Derivatives modules above provide calculated "
        "visual demonstrations; the formal explanations do not rely on a graph alone."
    )


def _apply_application_preset() -> None:
    preset = APPLICATION_PRESETS[st.session_state.application_scenario]
    st.session_state.application_initial_temp = preset["initial_temp"]
    st.session_state.application_ambient_temp = preset["ambient_temp"]
    st.session_state.application_k = preset["k"]
    st.session_state.application_duration = preset["duration"]


def _render_application_explorer() -> None:
    show_section_heading(
        "Real-world applications",
        "Apply the model to familiar systems",
        "Choose an educational scenario, adjust its conditions, and simulate its idealized temperature response.",
    )
    first_scenario = next(iter(APPLICATION_PRESETS))
    st.session_state.setdefault("application_scenario", first_scenario)
    first_preset = APPLICATION_PRESETS[first_scenario]
    st.session_state.setdefault("application_initial_temp", first_preset["initial_temp"])
    st.session_state.setdefault("application_ambient_temp", first_preset["ambient_temp"])
    st.session_state.setdefault("application_k", first_preset["k"])
    st.session_state.setdefault("application_duration", first_preset["duration"])
    scenario = st.selectbox(
        "Application scenario",
        list(APPLICATION_PRESETS),
        key="application_scenario",
        on_change=_apply_application_preset,
        persist_state="session",
    )
    st.write(APPLICATION_PRESETS[scenario]["description"])
    controls = st.columns(4)
    controls[0].number_input(
        "Initial temperature T0 (°C)",
        min_value=-273.15,
        max_value=10000.0,
        step=1.0,
        key="application_initial_temp",
        persist_state="session",
    )
    controls[1].number_input(
        "Surrounding temperature Ts (°C)",
        min_value=-273.15,
        max_value=10000.0,
        step=1.0,
        key="application_ambient_temp",
        persist_state="session",
    )
    controls[2].number_input(
        "Rate constant k (min⁻¹)",
        min_value=0.0001,
        max_value=10.0,
        step=0.01,
        format="%.4f",
        key="application_k",
        persist_state="session",
    )
    controls[3].number_input(
        "Duration (minutes)",
        min_value=1.0,
        max_value=100000.0,
        step=5.0,
        key="application_duration",
        persist_state="session",
    )
    payload = {
        "initial_temp": st.session_state.application_initial_temp,
        "ambient_temp": st.session_state.application_ambient_temp,
        "k": st.session_state.application_k,
        "duration": st.session_state.application_duration,
        "time_unit": "minutes",
        "points": 241,
    }
    result = simulate_locally(payload)
    with st.container(horizontal=True):
        st.metric("Mode", result["mode"].capitalize(), border=True)
        st.metric("Initial temperature", f"{result['initial_temperature']:.3f} °C", border=True)
        st.metric("Final temperature", f"{result['final_temperature']:.3f} °C", border=True)
        st.metric("Surrounding temperature", f"{result['ambient_temperature']:.3f} °C", border=True)
    figure = make_chart(
        f"{scenario}: calculated temperature response",
        "Elapsed time (minutes)",
        "Temperature (°C)",
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=result["temperature"],
            mode="lines",
            name="Object or room temperature",
            line=dict(color="#42C7C4", width=3),
        )
    )
    figure.add_trace(
        go.Scatter(
            x=result["time"],
            y=[result["ambient_temperature"]] * len(result["time"]),
            mode="lines",
            name="Surrounding / target temperature",
            line=dict(color="#F2AD62", width=2, dash="dash"),
        )
    )
    st.plotly_chart(
        figure,
        width="stretch",
        config={"responsive": True},
        key="application_simulation_chart",
        alt=f"Calculated temperature response for the {scenario.lower()} application",
    )
    st.caption(
        f"The model uses k = {result['cooling_constant']:.4f} min⁻¹. A larger k "
        "means faster adjustment for the same temperature gap."
    )
    st.warning(
        "These preset values are illustrative model inputs, not measured or calibrated "
        "data. Real systems may have changing surroundings, nonuniform temperature, "
        "airflow, material effects, or safety requirements."
    )


def show_mathematics() -> None:
    show_section_heading(
        "MATH 303 · REAL ANALYSIS I",
        "The mathematics behind the model",
        "Explore the limit, continuity, derivative, and real-world meaning of Newton's cooling and heating law.",
    )
    with st.container(border=True):
        st.subheader("Newton's law of cooling and heating")
        st.latex(r"\frac{dT}{dt}=-k(T-T_s)")
        st.latex(r"T(t)=T_s+(T_0-T_s)e^{-kt}")
        st.write(
            "$T_0$ is the initial object temperature, $T_s$ is the constant "
            "surrounding temperature, $t$ is elapsed time, and $k>0$ is the "
            "rate constant per selected time unit."
        )

    model = _analysis_model_controls()
    result = simulate_locally(model)
    st.caption(
        f"All demonstrations use the shared mathematical engine. Here, k is per "
        f"{TIME_SINGULAR[model['time_unit']]}; changing the unit does not convert k."
    )
    module = st.segmented_control(
        "Learning module",
        ANALYSIS_MODULES,
        default="Overview",
        key="math_module",
        selection_mode="single",
        persist_state="session",
    )
    if module == "Limits":
        _render_limit_explorer(model, result)
    elif module == "Continuity":
        _render_continuity_explorer(model, result)
    elif module == "Derivatives":
        _render_derivative_explorer(model, result)
    elif module == "Concept explorer":
        _render_concept_explorer()
    elif module == "Applications":
        _render_application_explorer()
    else:
        left, right = st.columns(2)
        with left:
            with st.container(border=True):
                st.subheader("Derivative and direction")
                st.latex(r"T'(t)=-k(T_0-T_s)e^{-kt}")
                st.write(
                    "Because k and e^(−kt) are positive, the derivative's sign is "
                    "opposite the initial difference: a warmer object cools, a colder "
                    "object heats, and exact equality gives a constant equilibrium."
                )
        with right:
            with st.container(border=True):
                st.subheader("Continuity and differentiability")
                st.write(
                    "The exponential function is continuous and differentiable for "
                    "all real inputs. Sums and scalar multiples preserve these "
                    "properties, so T(t) is continuous and differentiable at every "
                    "finite time."
                )
                st.latex(r"T(0)=T_0,\qquad T'(0)=-k(T_0-T_s)")
        with st.container(border=True):
            st.subheader("Limit and asymptotic equilibrium")
            st.latex(
                r"\lim_{t\to\infty}T(t)"
                r"=T_s+(T_0-T_s)\lim_{t\to\infty}e^{-kt}=T_s"
            )
            st.write(
                "For k>0, e^(−kt) tends to zero as time grows. A non-equilibrium "
                "temperature therefore approaches the surrounding value asymptotically."
            )
        with st.container(border=True):
            st.subheader("Sampled sequences")
            st.write(
                "At equally spaced times t_n=nΔt, the temperature difference is a "
                "geometric sequence with ratio e^(−kΔt), strictly between zero and one."
            )
            st.latex(
                r"T(t_n)-T_s=(T_0-T_s)\left(e^{-k\Delta t}\right)^n"
                r"\longrightarrow 0"
            )


def show_virtual_experiment_lab() -> None:
    """Render the editable, validated multi-scenario virtual laboratory."""
    st.session_state.setdefault("experiments", [])
    st.session_state.setdefault(
        "virtual_design_source",
        pd.DataFrame([dict(row) for row in VIRTUAL_STARTER_DESIGN]),
    )
    st.session_state.setdefault("virtual_design_version", 0)
    st.session_state.setdefault("virtual_time_unit", "minutes")
    st.session_state.setdefault("virtual_results", None)

    show_section_heading(
        "Virtual experiment laboratory",
        "Design a controlled experiment",
        "Edit the trial matrix to vary starting conditions, surrounding temperature, rate constant, or duration. "
        "All trials share one time unit so their trajectories and rates are directly comparable.",
    )
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.selectbox(
            "Shared time unit",
            TIME_UNITS,
            key="virtual_time_unit",
            on_change=clear_virtual_results,
            help="The rate constant k is interpreted per selected time unit for every trial.",
        )
        st.button(
            "Restore starter matrix",
            icon=":material/restart_alt:",
            key="restore_virtual_design",
            on_click=reset_virtual_design,
        )
        st.caption("Use 2–10 uniquely named trials. Add or remove rows in the table.")

    editor_key = f"virtual_design_editor_{st.session_state.virtual_design_version}"
    edited_design = st.data_editor(
        st.session_state.virtual_design_source,
        key=editor_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        height=270,
        on_change=clear_virtual_results,
        column_config={
            "Scenario": st.column_config.TextColumn(
                "Trial name",
                required=True,
                pinned=True,
                help="A unique label used in the chart and results.",
            ),
            "Initial T0 (°C)": st.column_config.NumberColumn(
                "Initial T0 (°C)",
                min_value=-273.15,
                max_value=10000.0,
                step=0.1,
                format="%.2f",
                required=True,
            ),
            "Surrounding Ts (°C)": st.column_config.NumberColumn(
                "Surrounding Ts (°C)",
                min_value=-273.15,
                max_value=10000.0,
                step=0.1,
                format="%.2f",
                required=True,
            ),
            "k": st.column_config.NumberColumn(
                "k (per selected unit)",
                min_value=0.0001,
                max_value=10.0,
                step=0.0001,
                format="%.4f",
                required=True,
            ),
            "Duration": st.column_config.NumberColumn(
                "Duration (selected unit)",
                min_value=0.001,
                max_value=100000.0,
                step=0.1,
                format="%.2f",
                required=True,
            ),
        },
        alt="Editable virtual experiment matrix for initial and surrounding temperatures, rate constant, and duration",
    )
    st.caption(
        "For fair rate comparisons, all trial rate constants use the selected unit "
        f"({TIME_SINGULAR[st.session_state.virtual_time_unit]}⁻¹). "
        "The model and API enforce the same physical input limits."
    )

    run_clicked = st.button(
        "Run virtual experiment",
        type="primary",
        icon=":material/science:",
        key="run_virtual_experiment",
    )
    if run_clicked:
        try:
            with st.spinner("Calculating each trial with the shared temperature model..."):
                st.session_state.virtual_results = run_experiment_matrix(
                    edited_design.to_dict(orient="records"),
                    st.session_state.virtual_time_unit,
                )
        except ValidationError as exc:
            st.session_state.virtual_results = None
            st.error(f"Experiment design is invalid: {_validation_message(exc)}")
        except ValueError as exc:
            st.session_state.virtual_results = None
            st.error(f"Experiment design is invalid: {exc}")

    virtual_results = st.session_state.virtual_results
    if not virtual_results:
        st.info("Edit the starter trials or add rows, then run the virtual experiment.")
        return

    results = virtual_results["results"]
    names = virtual_results["names"]
    time_unit = st.session_state.virtual_time_unit
    unit_label = TIME_SINGULAR[time_unit]

    with st.container(horizontal=True):
        st.metric("Trials calculated", len(results), border=True)
        st.metric(
            "Highest initial rate",
            f"{max(abs(result['initial_rate']) for result in results):.4f} °C/{unit_label}",
            border=True,
        )
        st.metric(
            "Largest final gap",
            f"{max(abs(result['final_temperature'] - result['ambient_temperature']) for result in results):.3f} °C",
            border=True,
        )

    temperature_chart = make_chart(
        "Temperature trajectories",
        f"Elapsed time ({time_unit})",
        "Temperature (°C)",
    )
    rate_chart = make_chart(
        "Instantaneous rates by trial",
        f"Elapsed time ({time_unit})",
        f"Rate (°C/{unit_label})",
    )
    colors = ["#42C7C4", "#F2AD62", "#7F9CFF", "#D77FB0", "#78C79A", "#C89A65"]
    summary_rows = []
    sample_rows = []
    for index, (name, result, payload) in enumerate(
        zip(names, results, virtual_results["payloads"])
    ):
        color = colors[index % len(colors)]
        temperature_chart.add_trace(
            go.Scatter(
                x=result["time"],
                y=result["temperature"],
                mode="lines",
                name=name,
                line=dict(color=color, width=2.8),
                hovertemplate=(
                    f"%{{x:.3f}} {time_unit}<br>%{{y:.3f}} °C"
                    "<extra>%{fullData.name}</extra>"
                ),
            )
        )
        temperature_chart.add_trace(
            go.Scatter(
                x=result["time"],
                y=[result["ambient_temperature"]] * len(result["time"]),
                mode="lines",
                name=f"{name} · surroundings",
                line=dict(color=color, width=1.2, dash="dot"),
                opacity=0.7,
                hovertemplate=(
                    f"%{{x:.3f}} {time_unit}<br>%{{y:.3f}} °C"
                    "<extra>%{fullData.name}</extra>"
                ),
            )
        )
        rate_chart.add_trace(
            go.Scatter(
                x=result["time"],
                y=result["rate_of_change"],
                mode="lines",
                name=name,
                line=dict(color=color, width=2.8),
                hovertemplate=(
                    f"%{{x:.3f}} {time_unit}<br>%{{y:.4f}} °C/{unit_label}"
                    "<extra>%{fullData.name}</extra>"
                ),
            )
        )
        summary_rows.append(
            {
                "Trial": name,
                "Mode": result["mode"].capitalize(),
                "Initial temperature (°C)": result["initial_temperature"],
                "Surrounding temperature (°C)": result["ambient_temperature"],
                "k (per selected unit)": result["cooling_constant"],
                "Final temperature (°C)": result["final_temperature"],
                "Final gap (°C)": result["final_temperature"] - result["ambient_temperature"],
                f"Initial rate (°C/{unit_label})": result["initial_rate"],
                f"Final rate (°C/{unit_label})": result["final_rate"],
            }
        )
        sample_rows.extend(
            {
                "Trial": name,
                f"Time ({time_unit})": time,
                "Temperature (°C)": temperature,
                "Difference from surroundings (°C)": difference,
                f"Rate (°C/{unit_label})": rate,
            }
            for time, temperature, difference, rate in zip(
                result["time"],
                result["temperature"],
                result["temperature_difference"],
                result["rate_of_change"],
            )
        )

    temperature_tab, rate_tab = st.tabs(["Temperature profiles", "Rate profiles"])
    with temperature_tab:
        st.plotly_chart(
            temperature_chart,
            width="stretch",
            config={"responsive": True},
            key="virtual_temperature_chart",
            alt="Calculated trial temperatures approach their corresponding surrounding temperatures",
        )
        st.caption("Dotted lines show each trial's surrounding temperature.")
    with rate_tab:
        st.plotly_chart(
            rate_chart,
            width="stretch",
            config={"responsive": True},
            key="virtual_rate_chart",
            alt="Calculated instantaneous temperature rates for each virtual experiment",
        )

    st.subheader("Trial results")
    st.dataframe(
        pd.DataFrame(summary_rows),
        width="stretch",
        hide_index=True,
        alt="Calculated final temperatures, gaps, rates, and modes for each virtual trial",
    )

    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.download_button(
            "Download calculated samples",
            data=pd.DataFrame(sample_rows).to_csv(index=False).encode("utf-8"),
            file_name="thermolab_virtual_experiment.csv",
            mime="text/csv",
            icon=":material/download:",
            key="download_virtual_experiment",
        )
        report_items = [
            {"name": name, "payload": payload}
            for name, payload in zip(names, virtual_results["payloads"])
        ]
        st.download_button(
            "Download PDF report",
            data=experiment_report_data(report_items),
            file_name=report_filename("virtual-experiments"),
            mime="application/pdf",
            icon=":material/picture_as_pdf:",
            key="download_virtual_experiment_pdf",
        )
        save_clicked = st.button(
            "Save trials to scenario comparison",
            icon=":material/bookmark_add:",
            key="save_virtual_experiment",
        )
    if save_clicked:
        for name, payload, result in zip(
            names,
            virtual_results["payloads"],
            results,
        ):
            st.session_state.experiments.append(
                {
                    "name": name,
                    "payload": deepcopy(payload),
                    "result": deepcopy(result),
                }
            )
        st.success(f"Saved {len(results)} trials. They are available in scenario comparison below.")


def show_experiments() -> None:
    show_section_heading(
        "Scenario lab",
        "Experiments and comparison",
        "Build reproducible runs, compare measured model outputs, and inspect how a selected parameter changes the response.",
    )
    st.session_state.setdefault("experiments", [])
    st.session_state.setdefault("comparison", None)
    show_virtual_experiment_lab()

    show_section_heading(
        "Cooling constant explorer",
        "Compare the effect of k",
        "Hold the initial and surrounding temperatures constant, then compare three positive rate constants.",
    )
    comparison_defaults = {
        "comparison_initial_temp": 90.0,
        "comparison_ambient_temp": 25.0,
        "comparison_duration": 60.0,
        "comparison_k_one": 0.02,
        "comparison_k_two": 0.08,
        "comparison_k_three": 0.20,
    }
    for key, value in comparison_defaults.items():
        st.session_state.setdefault(key, value)

    condition_columns = st.columns(3)
    condition_columns[0].number_input(
        "Initial T0 (°C)",
        min_value=-273.15,
        max_value=10000.0,
        step=1.0,
        key="comparison_initial_temp",
    )
    condition_columns[1].number_input(
        "Surrounding Ts (°C)",
        min_value=-273.15,
        max_value=10000.0,
        step=1.0,
        key="comparison_ambient_temp",
    )
    condition_columns[2].number_input(
        "Duration (minutes)",
        min_value=0.001,
        max_value=100000.0,
        step=5.0,
        key="comparison_duration",
    )
    k_columns = st.columns(3)
    k_columns[0].number_input(
        "Smaller k (min^-1)",
        min_value=0.0001,
        max_value=10.0,
        step=0.01,
        format="%.4f",
        key="comparison_k_one",
    )
    k_columns[1].number_input(
        "Medium k (min^-1)",
        min_value=0.0001,
        max_value=10.0,
        step=0.01,
        format="%.4f",
        key="comparison_k_two",
    )
    k_columns[2].number_input(
        "Larger k (min^-1)",
        min_value=0.0001,
        max_value=10.0,
        step=0.01,
        format="%.4f",
        key="comparison_k_three",
    )

    k_values = [
        st.session_state.comparison_k_one,
        st.session_state.comparison_k_two,
        st.session_state.comparison_k_three,
    ]
    k_results = [
        simulate(
            initial_temp=st.session_state.comparison_initial_temp,
            ambient_temp=st.session_state.comparison_ambient_temp,
            k=k,
            duration=st.session_state.comparison_duration,
            points=121,
            time_unit="minutes",
        )
        for k in k_values
    ]
    k_chart = make_chart(
        "Temperature adjustment for three k values",
        "Elapsed time (minutes)",
        "Temperature (°C)",
    )
    k_colors = ["#42C7C4", "#7F9CFF", "#F2AD62"]
    k_rows = []
    for k, k_result, color in zip(k_values, k_results, k_colors):
        k_chart.add_trace(
            go.Scatter(
                x=k_result["time"],
                y=k_result["temperature"],
                mode="lines",
                name=f"k = {k:.4f}",
                line=dict(color=color, width=3),
                hovertemplate="%{x:.3f} min<br>%{y:.3f} °C<extra>k = " + f"{k:.4f}</extra>",
            )
        )
        k_rows.append(
            {
                "k (min^-1)": k,
                "Final temperature (°C)": k_result["final_temperature"],
                "Initial rate (°C/min)": k_result["initial_rate"],
                "Final rate (°C/min)": k_result["final_rate"],
            }
        )
    k_chart.add_hline(
        y=st.session_state.comparison_ambient_temp,
        line_width=1,
        line_dash="dash",
        line_color="#F2AD62",
        annotation_text="Surrounding temperature",
        annotation_position="bottom right",
    )
    st.plotly_chart(
        k_chart,
        width="stretch",
        config={"responsive": True},
        key="k_comparison_chart",
        alt="Three calculated temperature curves show faster adjustment for larger cooling constants",
    )
    st.dataframe(
        pd.DataFrame(k_rows),
        width="stretch",
        hide_index=True,
        alt="Final temperatures and rates for three cooling constants",
    )
    st.info(
        "A larger k produces a steeper initial rate and faster adjustment toward the "
        "surrounding temperature. A smaller k produces slower convergence."
    )

    show_section_heading(
        "Saved and required scenarios",
        "Scenario comparison",
        "Select and compare the standard laboratory scenarios or saved simulator runs.",
    )
    st.session_state.setdefault("experiments", [])
    st.session_state.setdefault("comparison", None)
    selected_payloads = []
    selected_names = []

    scenario_columns = st.columns(4)
    for index, (column, scenario) in enumerate(zip(scenario_columns, PRESET_SCENARIOS)):
        with column:
            with st.container(border=True):
                initial = scenario["initial_temp"]
                ambient = scenario["ambient_temp"]
                if initial > ambient:
                    mode_name, mode_color, mode_icon = "Cooling", "blue", ":material/south:"
                elif initial < ambient:
                    mode_name, mode_color, mode_icon = "Heating", "orange", ":material/north:"
                else:
                    mode_name, mode_color, mode_icon = "Equilibrium", "green", ":material/check_circle:"
                st.subheader(scenario["name"])
                st.badge(mode_name, color=mode_color, icon=mode_icon)
                st.markdown(f"**{initial:g}°C** → **{ambient:g}°C**")
                st.caption(
                    f"k = {scenario['k']:g} min⁻¹ · "
                    f"{scenario['duration']:g} minutes"
                )
                checked = st.checkbox(
                    "Include in comparison",
                    value=True,
                    key=f"preset_scenario_{index}",
                )
                if checked:
                    selected_payloads.append(
                        {key: value for key, value in scenario.items() if key != "name"}
                    )
                    selected_names.append(scenario["name"])

    if st.session_state.experiments:
        show_section_heading(
            "Saved from the simulator",
            "Custom scenarios",
            "Choose saved runs to compare alongside the required experiments.",
        )
        for start in range(0, len(st.session_state.experiments), 3):
            batch = st.session_state.experiments[start : start + 3]
            saved_columns = st.columns(len(batch))
            for offset, (column, experiment) in enumerate(zip(saved_columns, batch)):
                index = start + offset
                with column:
                    with st.container(border=True):
                        payload = experiment["payload"]
                        result = experiment["result"]
                        st.subheader(experiment["name"])
                        st.badge(
                            result["mode"].capitalize(),
                            color={"cooling": "blue", "heating": "orange", "equilibrium": "green"}[
                                result["mode"]
                            ],
                        )
                        st.markdown(
                            f"**{payload['initial_temp']:g}°C** → "
                            f"**{payload['ambient_temp']:g}°C**"
                        )
                        st.caption(
                            f"k = {payload['k']:g} per {TIME_SINGULAR[payload['time_unit']]} · "
                            f"{payload['duration']:g} {payload['time_unit']}"
                        )
                        checked = st.checkbox(
                            "Include in comparison",
                            value=True,
                            key=f"saved_scenario_{index}",
                        )
                        if checked:
                            selected_payloads.append(payload)
                            selected_names.append(experiment["name"])
    else:
        st.caption("Save a simulation to add a custom experiment.")

    controls = st.columns([1.2, 1.2, 3])
    compare_clicked = controls[0].button(
        "Compare selected",
        type="primary",
        icon=":material/compare_arrows:",
        key="compare_selected",
    )
    controls[1].button(
        "Reset experiments",
        icon=":material/delete_sweep:",
        on_click=clear_experiments,
        key="reset_experiments",
    )

    if compare_clicked:
        if len(selected_payloads) < 2:
            st.warning("Select at least two scenarios to compare.")
        elif len(selected_payloads) > 10:
            st.warning("Select no more than 10 scenarios for one comparison.")
        else:
            try:
                with st.spinner("Comparing scenarios..."):
                    response = compare_locally({"scenarios": selected_payloads})
                st.session_state.comparison = {
                    "names": selected_names,
                    "results": response["results"],
                }
            except ValueError as exc:
                st.error(f"Invalid comparison input: {exc}")

    comparison = st.session_state.comparison
    if comparison:
        show_section_heading(
            "Comparison results",
            "Temperature trajectories",
            "Time is normalized to minutes in the comparison chart; the original rate units remain in the table.",
        )
        results = comparison["results"]
        figure = make_chart(
            "Scenario temperature comparison",
            "Elapsed time (minutes)",
            "Temperature (°C)",
        )
        colors = ["#42C7C4", "#F2AD62", "#7F9CFF", "#D77FB0", "#78C79A", "#C89A65"]
        rows = []
        for index, (name, result) in enumerate(zip(comparison["names"], results)):
            scale = TIME_TO_MINUTES[result["time_unit"]]
            figure.add_trace(
                go.Scatter(
                    x=[time * scale for time in result["time"]],
                    y=result["temperature"],
                    mode="lines",
                    name=name,
                    line=dict(color=colors[index % len(colors)], width=2.5),
                    hovertemplate="%{x:.3f} min<br>%{y:.3f}°C<extra>%{fullData.name}</extra>",
                )
            )
            rows.append(
                {
                    "Scenario": name,
                    "Mode": result["mode"].capitalize(),
                    "Initial temperature (°C)": result["initial_temperature"],
                    "Ambient temperature (°C)": result["ambient_temperature"],
                    "Final temperature (°C)": result["final_temperature"],
                    "Initial rate (°C / selected unit)": result["initial_rate"],
                    "Rate unit": result["time_unit"],
                }
            )
        st.plotly_chart(
            figure,
            width="stretch",
            config={"responsive": True},
            key="comparison_chart",
            alt="Selected scenario temperature trajectories compared over elapsed time",
        )
        st.dataframe(
            pd.DataFrame(rows),
            width="stretch",
            hide_index=True,
            alt="Summary table comparing selected temperature scenarios",
        )


def show_about() -> None:
    show_section_heading(
        "Project overview",
        "About ThermoLab",
        "An educational digital laboratory connecting a thermal model to mathematical analysis.",
    )
    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader("Objectives and method")
            st.markdown(
                """
                - Explore cooling, heating, and thermal equilibrium.
                - Relate an exponential solution to its differential equation.
                - Interpret derivatives as instantaneous rates.
                - Observe convergence to the ambient-temperature limit.
                - Compare scenarios by changing initial conditions and $k$.
                """
            )
    with right:
        with st.container(border=True):
            st.subheader("Technology")
            st.markdown(
                """
                - **Frontend:** Streamlit, Plotly, custom CSS
                - **Backend:** FastAPI and Pydantic
                - **Calculations:** NumPy
                - **Tables and CSV exports:** Pandas
                - **PDF experiment reports:** ReportLab
                - **Testing:** Pytest
                """
            )
    with st.container(border=True):
        st.subheader("Assumptions and limitations")
        st.markdown(
            """
            - Surrounding temperature and the positive rate constant remain fixed.
            - The object is treated as having a uniform temperature at every instant.
            - Heat exchange follows the idealized Newton cooling/heating law.
            - Real airflow, evaporation, material properties, and changing ambient
              conditions can alter measured temperatures.
            - Results are for education, not thermal-engineering decisions.
            """
        )
        st.caption(
            "Time and k must use consistent units. The app does not convert k "
            "when the selected time unit changes."
        )


def show_footer() -> None:
    st.markdown(
        """
        <div class="thermo-footer">
          ThermoLab · MATH 303 Real Analysis I · Streamlit, FastAPI, NumPy and Plotly
          <br>Educational model only; real thermal systems may differ from Newton's idealized law.
        </div>
        """,
        unsafe_allow_html=True,
    )


with st.sidebar:
    st.markdown(
        """
        <div class="brand-lockup">
          <div class="brand-mark">T</div>
          <div>
            <div class="brand-name">ThermoLab</div>
            <div class="brand-caption">SIMULATION STUDIO</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("MATH 303 · Real Analysis I")
    st.radio(
        "Workspace",
        ["Home", "Simulator", "Mathematics", "Experiments", "About"],
        format_func=lambda page: f":material/{NAV_ICONS[page]}: {page}",
        key="page",
        label_visibility="collapsed",
    )
    st.markdown("---")
    st.caption("Calculations run locally in the app.")

page = st.session_state.page
if page == "Home":
    show_home()
elif page == "Simulator":
    show_simulator()
elif page == "Mathematics":
    show_mathematics()
elif page == "Experiments":
    show_experiments()
else:
    show_about()

show_footer()
