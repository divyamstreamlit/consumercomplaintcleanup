"""Legibility guard for the reviewer app: colour contrast, type size, measure.

The numbers come from app.CUSTOM_CSS and .streamlit/config.toml, composited the
way a browser composites them (a colour at an opacity over the ground beneath
it), then held to WCAG 2.2 SC 1.4.3: 4.5:1 for normal text.

Streamlit draws every caption at opacity 0.6 of the text colour unless the page
says otherwise, so a caption rule that stops declaring `opacity: 1` is treated
as the 0.6 default, not as no opacity.
"""

import re
import tomllib
from pathlib import Path

import pytest

import app

CONFIG_PATH = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"
MIN_CONTRAST = 4.5
STREAMLIT_CAPTION_OPACITY = 0.6  # theme.opacities.secondary, MEASURED in the 1.60 bundle

# Classes and Streamlit elements whose text the reviewer reads, with the
# selector CUSTOM_CSS uses for each.
TEXT_SELECTORS = [
    'div[data-testid="stCaptionContainer"]',
    ".confidence-description",
    ".field-label",
    ".field-value",
    ".muted",
    ".alt-row",
    ".sugg-row",
    ".entered-name",
    ".entered-address",
    ".bucket-heading",
    ".bucket-blurb",
    ".rail-label",
    ".rail-name",
    ".rail-address",
    ".rail-position",
    ".metric-label",
    ".field-heading",
    ".field-hint",
    ".field-error",
    ".disabled-reason",
]

# Text drawn on the navy header bar rather than on the page or sidebar.
HEADER_TEXT_SELECTORS = [".oag-title", ".oag-reviewer"]


# --- colour arithmetic ------------------------------------------------------


def parse_colour(value: str) -> tuple[float, float, float, float]:
    """#rgb, #rrggbb or rgba(r, g, b, a) as (r, g, b, alpha), channels 0-255."""
    value = value.strip().lower()
    if value.startswith("#"):
        digits = value[1:]
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return (*(int(digits[i : i + 2], 16) for i in (0, 2, 4)), 1.0)
    match = re.fullmatch(r"rgba?\(([^)]*)\)", value)
    assert match, f"unparsed colour {value!r}"
    parts = [p.strip() for p in match.group(1).split(",")]
    alpha = float(parts[3]) if len(parts) > 3 else 1.0
    return (float(parts[0]), float(parts[1]), float(parts[2]), alpha)


def over(foreground, background):
    """`foreground` (r, g, b, alpha) composited over an opaque `background`."""
    r, g, b, alpha = foreground
    return tuple(alpha * f + (1 - alpha) * k for f, k in zip((r, g, b), background[:3]))


def luminance(rgb) -> float:
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# --- reading the stylesheet ---------------------------------------------------


def css_rules() -> dict[str, dict[str, str]]:
    """Declarations per selector in app.CUSTOM_CSS, later rules overriding
    earlier ones. Rules inside @media blocks are read too; only selectors this
    test asks for are looked up."""
    text = re.sub(r"/\*.*?\*/", "", app.CUSTOM_CSS, flags=re.S)
    text = re.sub(r"</?style>", "", text)
    rules: dict[str, dict[str, str]] = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
        declarations = {}
        for declaration in body.split(";"):
            if ":" in declaration:
                prop, _, value = declaration.partition(":")
                declarations[prop.strip().lower()] = value.strip()
        for selector in selectors.split(","):
            rules.setdefault(selector.strip(), {}).update(declarations)
    return rules


def css_variables(rules) -> dict[str, str]:
    return {
        name: value
        for name, value in rules.get(":root", {}).items()
        if name.startswith("--")
    }


def resolve(value: str, variables: dict[str, str]) -> str:
    match = re.fullmatch(r"var\((--[\w-]+)\)", value.strip())
    return variables[match.group(1)] if match else value


@pytest.fixture(scope="module")
def theme():
    with open(CONFIG_PATH, "rb") as handle:
        return tomllib.load(handle)["theme"]


@pytest.fixture(scope="module")
def rules():
    return css_rules()


def effective_text(selector, rules, theme):
    """(colour, opacity) the browser applies to text matched by `selector`."""
    declared = rules[selector]
    variables = css_variables(rules)
    colour = parse_colour(resolve(declared.get("color", theme["textColor"]), variables))
    if "opacity" in declared:
        opacity = float(declared["opacity"])
    elif selector.startswith('div[data-testid="stCaptionContainer"]'):
        opacity = STREAMLIT_CAPTION_OPACITY
    else:
        opacity = 1.0
    return colour, opacity


def grounds(theme):
    return {
        "page": parse_colour(theme["backgroundColor"]),
        "sidebar": parse_colour(theme["secondaryBackgroundColor"]),
    }


# --- contrast -------------------------------------------------------------------


@pytest.mark.parametrize("selector", TEXT_SELECTORS)
@pytest.mark.parametrize("ground", ["page", "sidebar"])
def test_text_style_meets_aa_contrast(selector, ground, rules, theme):
    background = grounds(theme)[ground]
    colour, opacity = effective_text(selector, rules, theme)
    painted = over((*colour[:3], colour[3] * opacity), background)
    ratio = contrast(painted, background)
    assert ratio >= MIN_CONTRAST, (
        f"{selector} on the {ground}: {ratio:.2f}:1 "
        f"(colour {colour}, opacity {opacity}); needs {MIN_CONTRAST}:1"
    )


def test_caption_rule_overrides_streamlits_default_opacity(rules):
    """Without an explicit opacity the 0.6 default applies, which fails on the
    sidebar; the rule must state its own."""
    declared = rules['div[data-testid="stCaptionContainer"]']
    assert "opacity" in declared
    assert float(declared["opacity"]) == 1.0


def test_no_text_rule_fades_its_text_with_opacity(rules):
    for selector in TEXT_SELECTORS:
        assert float(rules[selector].get("opacity", 1)) == 1.0, selector


def test_streamlit_default_caption_would_fail(theme):
    """The measured Streamlit default really is below the bar on at least one
    ground of the current theme (with Option B's colours, the sidebar). If this
    stops holding, the opacity override above is no longer doing anything."""
    text = parse_colour(theme["textColor"])
    ratios = []
    for background in grounds(theme).values():
        painted = over((*text[:3], STREAMLIT_CAPTION_OPACITY), background)
        ratios.append(contrast(painted, background))
    assert min(ratios) < MIN_CONTRAST


@pytest.mark.parametrize("kind", ["green", "blue", "yellow", "red"])
def test_alert_text_meets_aa_on_its_tint(kind, theme):
    text = parse_colour(theme[f"{kind}TextColor"])
    tint = parse_colour(theme[f"{kind}BackgroundColor"])
    assert tint[3] == 1.0, "tints are solid so they read the same on both grounds"
    ratio = contrast(text[:3], tint[:3])
    assert ratio >= MIN_CONTRAST, f"{kind} alert: {ratio:.2f}:1"


@pytest.mark.parametrize("key", ["linkColor", "greenTextColor"])
@pytest.mark.parametrize("ground", ["page", "sidebar"])
def test_link_and_inline_code_colours_meet_aa(key, ground, theme):
    """linkColor colours links and greenTextColor inline code; code sits on
    the midpoint of the page and sidebar grounds."""
    page, sidebar = grounds(theme)["page"], grounds(theme)["sidebar"]
    background = page if ground == "page" else sidebar
    if key == "greenTextColor":
        background = tuple((p + s) / 2 for p, s in zip(page[:3], sidebar[:3]))
    text = parse_colour(theme[key])
    assert contrast(text[:3], background) >= MIN_CONTRAST


def test_stylesheet_has_no_banner_strip():
    """The owner removed the grey "OAG internal tool" strip above the header,
    so the masthead is the header alone: 16 + 36 + 16 px."""
    assert ".oag-banner" not in app.CUSTOM_CSS
    assert "--oag-masthead-height: 68px;" in app.CUSTOM_CSS


def test_masthead_markup_has_no_banner_strip(monkeypatch):
    drawn = []
    monkeypatch.setattr(app.st, "html", drawn.append)
    app.render_masthead("A Reviewer")
    assert "oag-banner" not in drawn[0]
    assert "OAG internal tool" not in drawn[0]
    assert "Reviewer: A Reviewer" in drawn[0]


@pytest.mark.parametrize("selector", HEADER_TEXT_SELECTORS)
def test_header_text_meets_aa_on_navy(selector, rules):
    """The title and the reviewer's name sit on the navy header bar."""
    variables = css_variables(rules)
    navy = parse_colour(resolve(rules[".oag-header"]["background"], variables))
    colour = parse_colour(resolve(rules[selector]["color"], variables))
    assert contrast(colour[:3], navy[:3]) >= MIN_CONTRAST


def test_control_border_meets_non_text_contrast(rules, theme):
    """WCAG 1.4.11 asks 3:1 of a control's edge, on both grounds."""
    border = parse_colour(resolve(rules[":root"]["--oag-control-border"], css_variables(rules)))
    assert parse_colour(theme["borderColor"])[:3] == border[:3]
    for background in grounds(theme).values():
        assert contrast(border[:3], background) >= 3.0


def test_focus_ring_meets_non_text_contrast(rules, theme):
    """The 3px navy ring must stand out on the page and on the grey sidebar."""
    ring = rules[":root"]["--oag-focus-ring"].split()[-1]
    for background in grounds(theme).values():
        assert contrast(parse_colour(ring)[:3], background) >= 3.0


def test_body_text_meets_aa(theme):
    text = parse_colour(theme["textColor"])
    for background in grounds(theme).values():
        assert contrast(text[:3], background) >= MIN_CONTRAST


@pytest.mark.parametrize("level", sorted(app.CONFIDENCE_STYLE))
def test_confidence_badge_text_meets_aa(level):
    """The badge is white text on the level's colour (render_confidence_badge)."""
    colour = parse_colour(app.CONFIDENCE_STYLE[level][0])
    assert contrast((255, 255, 255), colour[:3]) >= MIN_CONTRAST


# --- type and measure -----------------------------------------------------------


def rem(value: str) -> float:
    assert value.endswith("rem"), value
    return float(value[:-3])


def test_base_font_size_is_at_least_16px(theme):
    assert theme["baseFontSize"] >= 16


def test_no_text_class_is_below_14px(rules, theme):
    base = theme["baseFontSize"]
    for selector, declared in rules.items():
        if "font-size" in declared and selector.startswith((".", "div[", "[data-testid")):
            size = rem(declared["font-size"]) * base
            if selector in (".confidence-badge", ".entered-name", ".rail-name", ".metric-value"):
                continue  # headline-sized elements, all above body size
            assert size >= 14, f"{selector}: {size}px"


@pytest.mark.parametrize(
    "selector",
    [
        'div[data-testid="stCaptionContainer"]',
        'div[data-testid="stAlertContainer"]',
        '[data-testid="stMarkdownContainer"] p',
        ".confidence-description",
        ".alt-row",
        ".sugg-row",
    ],
)
def test_prose_has_line_height_and_measure(selector, rules):
    declared = rules[selector]
    assert float(declared["line-height"]) >= 1.5
    assert declared["max-width"] == "75ch"


# --- plain-language labels --------------------------------------------------------


@pytest.mark.parametrize(
    "role, expected",
    [
        ("property_owner", "property owner"),
        ("property_manager", "property manager"),
        ("registered_agent", "registered agent"),
        ("housing_licensee", "housing business licensee"),
        ("owner", "owner of record"),
        ("unit_owner", "condominium unit owner"),
        ("some_new_role", "some new role"),
        ("", ""),
        (None, ""),
    ],
)
def test_plain_role(role, expected):
    assert app.plain_role(role) == expected


def test_plain_role_capitalizes_for_a_standalone_line():
    assert app.plain_role("property_owner", capitalize=True) == "Property owner"
    assert app.plain_role("", capitalize=True) == ""


@pytest.mark.parametrize(
    "source, expected",
    [
        ("dc_otr_itspe", "DC Office of Tax and Revenue owner of record"),
        ("RENTREGISTRY", "DHCD Rent Registry filing"),
        ("DC Basic Business License (BBL)", "DC business licence record"),
        ("BBL", "DC business licence record"),
        ("DSLBD", "DC Department of Small and Local Business Development record"),
        ("some_other_feed", "some_other_feed"),
        ("", ""),
        (None, ""),
    ],
)
def test_plain_source(source, expected):
    assert app.plain_source(source) == expected


@pytest.mark.parametrize(
    "tier, expected",
    [("strong", "strong evidence"), ("LEAD", "lead evidence"), ("", ""), (None, "")],
)
def test_plain_evidence(tier, expected):
    assert app.plain_evidence(tier) == expected


def test_every_stored_housing_role_and_source_has_a_label():
    """The roles and sources in the three residential reference files at the
    time of writing, so a gloss is not silently missing for one of them."""
    for role in (
        "owner",
        "unit_owner",
        "property_owner",
        "registered_agent",
        "property_manager",
        "housing_licensee",
    ):
        assert "_" not in app.plain_role(role)
    for source in ("dc_otr_itspe", "RENTREGISTRY", "DC Basic Business License (BBL)"):
        assert app.plain_source(source) != source
