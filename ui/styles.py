"""Stylesheet and confidence colours for the reviewer app.

`tests/test_app_legibility.py` parses CUSTOM_CSS and CONFIDENCE_STYLE, so a
colour or size change here is checked against WCAG contrast before it ships.
"""


CONFIDENCE_STYLE = {
    "HIGH": ("#1e6b3c", "Strong match — safe to accept in bulk."),
    "MEDIUM": ("#8a6300", "Probable match — quick human glance recommended."),
    "REVIEW": ("#a15c00", "Ambiguous — human should decide before use."),
    "NO_MATCH": ("#9c2626", "No confident candidate found."),
}


CUSTOM_CSS = """
<style>
/* Secondary text is a solid colour, never an opacity. Streamlit draws every
   caption at opacity 0.6 of the text colour, which lands at 4.32:1 on the page
   and 4.15:1 on the sidebar; WCAG 1.4.3 asks for 4.5:1. This grey holds above
   5.9:1 on both grounds and stays visibly lighter than the body text.
   tests/test_app_legibility.py composites these values and fails below 4.5:1. */
:root {
    --oag-text-secondary: #555B62;
}

html, body, [class*="css"] {
    font-family: -apple-system, "Helvetica Neue", Arial, sans-serif;
}

/* --- Reading text -------------------------------------------------------
   Paragraphs, captions and alerts: 1.5 line height, and a measure capped at
   75 characters so a wide evidence pane does not stretch a sentence across
   ~95. Radio options and widget labels are Streamlit "labels" and so render
   at 0.875rem; they carry the content the reviewer chooses between, so they
   are raised to body size. */
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li {
    line-height: 1.5;
    max-width: 75ch;
}

div[data-testid="stCaptionContainer"] {
    opacity: 1;
    color: var(--oag-text-secondary);
    font-size: 0.875rem;
    line-height: 1.5;
    max-width: 75ch;
}

div[data-testid="stAlertContainer"] {
    line-height: 1.5;
    max-width: 75ch;
}

/* The one-line hint above the two panes. A caption would take the 75ch cap
   and wrap onto a second line, which on a 720px viewport pushes Confirm 22px
   under the fold (measured at 1280x720); this spans the full width instead. */
.bucket-blurb {
    color: var(--oag-text-secondary);
    font-size: 0.875rem;
    line-height: 1.5;
}

[data-testid="stRadioOption"] [data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] {
    font-size: 1rem;
}

.muted {
    color: var(--oag-text-secondary);
}

.confidence-badge {
    display: inline-block;
    padding: 0.3rem 0.85rem;
    border-radius: 6px;
    font-size: 1.3rem;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: 0.02em;
}

.confidence-description {
    font-size: 0.9375rem;
    line-height: 1.5;
    max-width: 75ch;
    color: var(--oag-text-secondary);
    margin-top: 0.4rem;
    margin-bottom: 1.1rem;
}

.field-label {
    font-size: 0.875rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.1rem;
}

.field-value {
    font-size: 1rem;
    font-weight: 500;
    margin-bottom: 0.9rem;
}

/* .alt-row and .sugg-row were identical, so the two lists read as equal
   weight. They are not: see the note in single_lookup. Weight is carried by
   size and by the secondary text colour, plus a neutral rule. */
.alt-row {
    font-size: 0.9375rem;
    line-height: 1.5;
    max-width: 75ch;
    color: var(--oag-text-secondary);
    margin-bottom: 0.2rem;
}

.sugg-row {
    font-size: 1rem;
    line-height: 1.5;
    max-width: 75ch;
    margin-bottom: 0.5rem;
    border-left: 2px solid rgba(128, 128, 128, 0.35);
    padding-left: 0.6rem;
}

.entered-card {
    border-left: 3px solid rgba(128, 128, 128, 0.45);
    padding: 0.15rem 0 0.15rem 0.9rem;
    margin-bottom: 1rem;
}

.entered-name {
    font-size: 1.45rem;
    font-weight: 700;
    line-height: 1.25;
}

.entered-address {
    font-size: 1.05rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

.bucket-heading {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--oag-text-secondary);
}

/* --- Two-pane review layout -------------------------------------------
   The decision rail is the right-hand column of the review pane. It carries
   an empty marker div so this rule can find that one column without styling
   every other st.columns block on the page (metrics, nav, search results).

   align-self keeps the column at its own content height instead of being
   stretched to match the evidence column; a stretched flex item is exactly
   as tall as its containing block and so has nowhere to travel, which is
   the usual reason position:sticky silently does nothing inside Streamlit. */
[data-testid="stColumn"]:has(.decision-rail-marker) {
    position: sticky;
    top: 0.75rem;
    align-self: flex-start;
}

/* --- Side-by-side pickers ---------------------------------------------
   Name matches on the left, the address-aware branches on the right -- but
   only where the pane can hold both. Measured at a 1121px viewport: the
   evidence pane is 409px, so each half lands at 188px, narrower than a single
   option label renders. Under the breakpoint the two groups stack, branches
   first, which is where they sat before they became selectable.

   Keyed off an empty marker emitted immediately before the columns and
   matched as an adjacent sibling. The obvious rule -- :has(.picker-split-marker)
   on the block itself -- also matches the outer evidence/rail row, which
   contains the marker several levels deeper, and wrapping that row drops the
   sticky decision rail below the evidence.

   The query reads the viewport, so a collapsed sidebar buys ~300px that this
   rule cannot see: it stacks a little earlier than it strictly has to. */
@media (max-width: 1280px) {
    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"],
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] {
        flex-wrap: wrap;
    }

    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 100%;
    }

    [data-testid="stElementContainer"]:has(.picker-split-marker) + * [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child,
    [data-testid="stElementContainer"]:has(.picker-split-marker) + [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {
        order: -1;
    }
}

.rail-card {
    border: 1px solid rgba(128, 128, 128, 0.28);
    border-radius: 10px;
    padding: 0.7rem 0.85rem;
    margin-bottom: 0.5rem;
}

/* Streamlit's default rule spends ~2rem above and below each divider. Two of
   them sit above the decision, which was enough on a 720px viewport to push
   Confirm under the fold at the top of the page. */
[data-testid="stMain"] hr {
    margin-top: 0.7rem;
    margin-bottom: 0.7rem;
}

/* The pick the reviewer is about to commit. Given a heavier border than the
   complaint card above it because it is the one thing on screen that a
   mis-click would get wrong. */
.rail-card--active {
    /* Tracks primaryColor in .streamlit/config.toml. Stated at an opacity
       that carries on both grounds: the earlier pale blue vanished against a
       light background, and this card is the one the reviewer checks before
       committing. */
    border-color: rgba(31, 111, 178, 0.7);
    border-left-width: 3px;
}

.rail-card--empty {
    border-style: dashed;
}

.rail-label {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.3rem;
}

.rail-name {
    font-size: 1.02rem;
    font-weight: 650;
    line-height: 1.3;
    word-break: break-word;
}

.rail-address {
    font-size: 0.9375rem;
    color: var(--oag-text-secondary);
    margin-top: 0.15rem;
    line-height: 1.5;
    word-break: break-word;
}

.rail-position {
    font-size: 0.875rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--oag-text-secondary);
    margin-bottom: 0.35rem;
}

/* --- Compact metric strip ---------------------------------------------
   Three st.metric blocks cost ~100px of vertical space near the top of a
   page whose real problem is height. Same three numbers, one line. */
.metric-strip {
    display: flex;
    gap: 2.1rem;
    align-items: baseline;
    flex-wrap: wrap;
    margin-bottom: 0.55rem;
}

.metric-item {
    display: flex;
    align-items: baseline;
    gap: 0.4rem;
}

.metric-value {
    font-size: 1.45rem;
    font-weight: 700;
    line-height: 1;
}

.metric-label {
    font-size: 0.9375rem;
    color: var(--oag-text-secondary);
}

/* Header chrome is trimmed so the decision clears the fold on a 720px
   viewport. Streamlit's default h1 and container padding together cost about
   100px at the top of a page whose whole problem is vertical budget. */
/* Streamlit's header is 60px and absolutely positioned, so it overlays the
   block container rather than displacing it: padding below ~3.75rem slides
   the page title underneath the toolbar. This clears it and no more --
   the default 6rem spends 96px on a page whose problem is vertical budget. */
[data-testid="stMainBlockContainer"] {
    padding-top: 4.2rem;
}

[data-testid="stMain"] h1 {
    font-size: 1.95rem;
    padding-top: 0;
    padding-bottom: 0.3rem;
    line-height: 1.2;
}
</style>
"""
