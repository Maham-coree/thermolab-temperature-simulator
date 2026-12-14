"""PDF reporting for validated ThermoLab simulations."""

from __future__ import annotations

from html import escape
from io import BytesIO

from pydantic import ValidationError
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.math_engine import simulate
from backend.schemas import SimulationRequest


NAVY = colors.HexColor("#10283A")
TEAL = colors.HexColor("#117D7D")
AMBER = colors.HexColor("#C27827")
INK = colors.HexColor("#243746")
MUTED = colors.HexColor("#627783")
GRID = colors.HexColor("#D9E3E8")


def _pdf_text(value: str) -> str:
    """Escape Paragraph markup and replace characters unavailable in built-in fonts."""
    return escape(value.encode("cp1252", errors="replace").decode("cp1252"))


def _validation_details(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
        for item in error.errors()
    )


def _temperature_chart(result: dict) -> Drawing:
    """Draw a print-friendly vector chart from the calculated temperature series."""
    drawing = Drawing(500, 230)
    left, right, bottom, top = 58, 485, 42, 196
    temperatures = result["temperature"]
    times = result["time"]
    ambient = result["ambient_temperature"]
    minimum = min(min(temperatures), ambient)
    maximum = max(max(temperatures), ambient)
    padding = max((maximum - minimum) * 0.1, 0.5)
    y_min, y_max = minimum - padding, maximum + padding
    x_min, x_max = times[0], times[-1]

    drawing.add(Rect(0, 0, 500, 230, fillColor=colors.white, strokeColor=GRID))
    for index in range(5):
        fraction = index / 4
        y_value = y_min + (y_max - y_min) * fraction
        y_position = bottom + (top - bottom) * fraction
        drawing.add(
            Line(left, y_position, right, y_position, strokeColor=GRID, strokeWidth=0.6)
        )
        drawing.add(
            String(
                left - 7,
                y_position - 3,
                f"{y_value:.1f}",
                textAnchor="end",
                fontName="Helvetica",
                fontSize=8,
                fillColor=MUTED,
            )
        )

    for index in range(5):
        fraction = index / 4
        time_value = x_min + (x_max - x_min) * fraction
        x_position = left + (right - left) * fraction
        drawing.add(
            Line(x_position, bottom, x_position, top, strokeColor=GRID, strokeWidth=0.4)
        )
        drawing.add(
            String(
                x_position,
                bottom - 14,
                f"{time_value:.2f}",
                textAnchor="middle",
                fontName="Helvetica",
                fontSize=8,
                fillColor=MUTED,
            )
        )

    def map_y(value: float) -> float:
        return bottom + (value - y_min) / (y_max - y_min) * (top - bottom)

    def map_x(value: float) -> float:
        return left + (value - x_min) / (x_max - x_min) * (right - left)

    ambient_y = map_y(ambient)
    drawing.add(
        Line(
            left,
            ambient_y,
            right,
            ambient_y,
            strokeColor=AMBER,
            strokeWidth=1.5,
            strokeDashArray=[4, 3],
        )
    )
    points = []
    for time_value, temperature in zip(times, temperatures):
        points.extend((map_x(time_value), map_y(temperature)))
    drawing.add(
        PolyLine(points, strokeColor=TEAL, strokeWidth=2.2, strokeLineJoin=1)
    )
    drawing.add(
        Line(left, bottom, right, bottom, strokeColor=NAVY, strokeWidth=0.8)
    )
    drawing.add(
        Line(left, bottom, left, top, strokeColor=NAVY, strokeWidth=0.8)
    )
    drawing.add(
        String(270, 10, f"Elapsed time ({result['time_unit']})", textAnchor="middle",
               fontName="Helvetica", fontSize=9, fillColor=INK)
    )
    drawing.add(
        String(60, 213, "Object temperature", fontName="Helvetica", fontSize=8,
               fillColor=TEAL)
    )
    drawing.add(
        Line(48, 216, 58, 216, strokeColor=TEAL, strokeWidth=2.2)
    )
    drawing.add(
        String(178, 213, "Surrounding temperature", fontName="Helvetica", fontSize=8,
               fillColor=AMBER)
    )
    drawing.add(
        Line(166, 216, 176, 216, strokeColor=AMBER, strokeWidth=1.5,
             strokeDashArray=[4, 3])
    )
    drawing.add(
        String(16, 110, "°C", fontName="Helvetica", fontSize=8, fillColor=INK)
    )
    return drawing


def generate_experiment_report(experiments: list[dict]) -> bytes:
    """Create a multi-page PDF report from named, validated simulation inputs."""
    if not isinstance(experiments, list) or not 1 <= len(experiments) <= 10:
        raise ValueError("A report requires between 1 and 10 experiments.")

    validated = []
    for index, experiment in enumerate(experiments, start=1):
        if not isinstance(experiment, dict):
            raise ValueError(f"Experiment {index} must be a mapping.")
        name = experiment.get("name")
        payload = experiment.get("payload")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Experiment {index} must have a nonempty name.")
        if len(name.strip()) > 120:
            raise ValueError(f"Experiment {index} name must be 120 characters or fewer.")
        if not isinstance(payload, dict):
            raise ValueError(f"Experiment {index} must include a simulation configuration.")
        try:
            request = SimulationRequest.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(
                f"Experiment {index} has invalid configuration: {_validation_details(exc)}"
            ) from exc
        result = simulate(**request.model_dump())
        validated.append((name.strip(), request, result))

    buffer = BytesIO()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ThermoLabTitle",
        parent=styles["Title"],
        textColor=NAVY,
        fontName="Helvetica-Bold",
        fontSize=21,
        leading=25,
        alignment=TA_CENTER,
        spaceAfter=8,
    )
    subtitle_style = ParagraphStyle(
        "ThermoLabSubtitle",
        parent=styles["Heading2"],
        textColor=TEAL,
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=18,
        spaceAfter=9,
    )
    body_style = ParagraphStyle(
        "ThermoLabBody",
        parent=styles["BodyText"],
        textColor=INK,
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        spaceAfter=7,
    )
    section_style = ParagraphStyle(
        "ThermoLabSection",
        parent=styles["Heading3"],
        textColor=NAVY,
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        spaceBefore=8,
        spaceAfter=5,
    )
    story = []

    for index, (name, request, result) in enumerate(validated):
        if index:
            story.append(PageBreak())
        if index == 0:
            story.append(Paragraph("ThermoLab experiment report", title_style))
        story.append(Paragraph(f"Experiment: {_pdf_text(name)}", subtitle_style))
        story.append(
            Paragraph(
                "Newton's law of cooling and heating: "
                "T(t) = Ts + (T0 - Ts)e^(-kt)",
                body_style,
            )
        )

        unit = request.time_unit
        unit_label = {"seconds": "second", "minutes": "minute", "hours": "hour"}[unit]
        configuration = [
            ["Configuration", "Value"],
            ["Initial temperature, T0", f"{request.initial_temp:.3f} °C"],
            ["Surrounding temperature, Ts", f"{request.ambient_temp:.3f} °C"],
            ["Rate constant, k", f"{request.k:.5f} per {unit}"],
            ["Duration", f"{request.duration:.3f} {unit}"],
            ["Samples", str(request.points)],
        ]
        results = [
            ["Calculated result", "Value"],
            ["Mode", result["mode"].capitalize()],
            ["Initial temperature", f"{result['initial_temperature']:.3f} °C"],
            ["Final temperature", f"{result['final_temperature']:.3f} °C"],
            [
                "Final difference from surroundings",
                f"{result['final_temperature'] - result['ambient_temperature']:.4f} °C",
            ],
            ["Initial rate of change", f"{result['initial_rate']:.5f} °C/{unit_label}"],
            ["Final rate of change", f"{result['final_rate']:.5f} °C/{unit_label}"],
        ]
        for table_data in (configuration, results):
            table = Table(table_data, colWidths=[3.05 * inch, 3.35 * inch], hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                        ("TEXTCOLOR", (0, 1), (-1, -1), INK),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("LEADING", (0, 0), (-1, -1), 12),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F6F8")]),
                        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.extend([table, Spacer(1, 8)])

        if result["mode"] == "cooling":
            observation = (
                "The object starts warmer than its surroundings. Its temperature "
                "decreases toward Ts, and its rate is negative."
            )
            conclusion = (
                "This run follows the cooling branch of Newton's model. The "
                "surrounding temperature is the horizontal asymptote."
            )
        elif result["mode"] == "heating":
            observation = (
                "The object starts colder than its surroundings. Its temperature "
                "increases toward Ts, and its rate is positive."
            )
            conclusion = (
                "This run follows the heating branch of Newton's model. The "
                "surrounding temperature is the horizontal asymptote."
            )
        else:
            observation = (
                "The initial and surrounding temperatures are equal. The model "
                "therefore remains at equilibrium with zero rate."
            )
            conclusion = "The object is at exact thermal equilibrium throughout this run."

        story.extend(
            [
                Paragraph("Mathematical observations", section_style),
                Paragraph(_pdf_text(observation), body_style),
                _temperature_chart(result),
                Paragraph("Conclusion", section_style),
                Paragraph(escape(conclusion), body_style),
                Paragraph(
                    "Educational model: constant surroundings and a constant rate "
                    "coefficient are assumed; results are calculated predictions, "
                    "not physical measurements.",
                    ParagraphStyle(
                        "ThermoLabNote",
                        parent=body_style,
                        textColor=MUTED,
                        fontSize=8,
                        leading=11,
                    ),
                ),
            ]
        )

    def draw_page_footer(canvas, document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(GRID)
        canvas.line(document.leftMargin, 0.55 * inch, letter[0] - document.rightMargin, 0.55 * inch)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(document.leftMargin, 0.38 * inch, "ThermoLab · Scientific simulation report")
        canvas.drawRightString(letter[0] - document.rightMargin, 0.38 * inch, f"Page {document.page}")
        canvas.restoreState()

    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.75 * inch,
        title="ThermoLab experiment report",
        author="ThermoLab",
    )
    document.build(story, onFirstPage=draw_page_footer, onLaterPages=draw_page_footer)
    return buffer.getvalue()
