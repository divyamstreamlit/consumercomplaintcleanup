"""Stylesheet and confidence colours for the reviewer app.

The look is Option B ("Docket"), specified in docs/design/OPTION_B_HANDOFF.md:
a public-sector style based on the US Web Design System. Every colour, size and
space below is one of that brief's tokens; a new screen reuses them rather than
inventing its own.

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
/* --- Tokens -------------------------------------------------------------
   Contrast is against white unless stated. The control border is 4.5:1, so
   every control edge clears the 3:1 of WCAG 1.4.11; the container border is
   2.2:1 and so only ever outlines a decorative card, never a control.
   Secondary text is a solid colour, never an opacity: Streamlit draws every
   caption at opacity 0.6 of the text colour, which lands under 4.5:1 on the
   sidebar. The muted grey holds 6.7:1 on white and 5.9:1 on the sidebar.
   tests/test_app_legibility.py composites these values and fails below 4.5:1. */
:root {
    --oag-text: #1B1B1B;
    --oag-text-secondary: #565C65;
    --oag-primary: #005EA2;
    --oag-blue-dark: #1A4480;
    --oag-navy: #162E51;
    --oag-alert-red: #B50909;
    --oag-success: #008817;
    --oag-surface: #F0F0F0;
    --oag-control-border: #71767A;
    --oag-container-border: #A9AEB1;
    --oag-header-subtitle: #DFE1E2;
    --oag-disabled-fill: #E0E0E0;
    --oag-disabled-text: #454545;
    --oag-font: "Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    /* Header (16 + 36 + 16). */
    --oag-masthead-height: 68px;
    --oag-focus-ring: 3px solid #162E51;
}

html, body, [class*="css"] {
    font-family: var(--oag-font);
}

/* --- Header -------------------------------------------------------
   Drawn by app.py and pinned across the full window, above the sidebar as
   well as the page. The app body starts below them. */
.oag-masthead {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 999992;
    font-family: var(--oag-font);
}

.oag-header {
    background: var(--oag-navy);
    color: #FFFFFF;
    padding: 16px 48px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 24px;
}

.oag-title {
    font-size: 1.5rem;
    font-weight: 700;
    line-height: 1.5;
    color: #FFFFFF;
    margin: 0;
    padding: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.oag-reviewer {
    font-size: 1rem;
    line-height: 1.5;
    color: var(--oag-header-subtitle);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

[data-testid="stAppViewContainer"] {
    top: var(--oag-masthead-height);
}

/* Streamlit sizes the main column to 100dvh; below the masthead that would
   run 68px past the window and scroll the whole app under the header. */
[data-testid="stAppViewContainer"] > div:has(> [data-testid="stMain"]),
[data-testid="stMain"] {
    height: calc(100dvh - var(--oag-masthead-height));
}

/* Streamlit's own header holds only the sidebar re-open control and the
   running indicator here (toolbarMode = "minimal"); it no longer needs a
   60px white band across the page. */
[data-testid="stHeader"] {
    background: transparent;
    height: 2.5rem;
    pointer-events: none;
}

[data-testid="stHeader"] * {
    pointer-events: auto;
}

/* With the sidebar collapsed, its re-open button sits in the navy header's
   left gutter rather than over the first line of the page. */
@media (min-width: 768px) {
    /* The button's z-index only counts inside stHeader, so the header itself
       must rise above the masthead (999992). It is transparent and passes
       clicks through, so nothing else on the masthead is covered. */
    [data-testid="stHeader"] {
        z-index: 999993;
    }

    [data-testid="stExpandSidebarButton"] {
        position: fixed;
        /* Centred in the 68px band: (68 - 28px button) / 2. */
        top: 20px;
        left: 10px;
        z-index: 999993;
        color: #FFFFFF;
    }

    [data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"] {
        color: #FFFFFF;
    }
}

/* The element containers that hold the stylesheet and the masthead render
   nothing in the flow, so they give back the gap they would leave. */
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] .oag-masthead),
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] .oag-a11y-hook),
[data-testid="stElementContainer"]:has(style) {
    margin-bottom: -1.5rem;
}

/* Below a tablet width the masthead scrolls with the page instead of
   pinning: a wrapped title would not fit the fixed height above. */
@media (max-width: 767px) {
    .oag-masthead {
        position: static;
        margin: -1.5rem -16px 1.5rem;
    }

    [data-testid="stAppViewContainer"] {
        top: 0;
    }

    [data-testid="stAppViewContainer"] > div:has(> [data-testid="stMain"]),
    [data-testid="stMain"] {
        height: 100dvh;
    }

    /* The re-open button stays pinned at the top here, so it gets back a
       white band of its own and the page starts below it. */
    [data-testid="stHeader"] {
        background: #FFFFFF;
        height: 60px;
    }

    .oag-header {
        padding-left: 16px;
        padding-right: 16px;
        white-space: normal;
        flex-wrap: wrap;
    }

    .oag-title {
        white-space: normal;
    }
}

/* --- Page and sidebar -------------------------------------------------- */
[data-testid="stMainBlockContainer"] {
    padding: 24px 48px 48px;
}

[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
    gap: 1.5rem;
}

@media (max-width: 767px) {
    [data-testid="stMainBlockContainer"] {
        padding-top: 84px;
        padding-left: 16px;
        padding-right: 16px;
    }
}

/* The page keeps the width it has beside the open sidebar. With the sidebar
   closed it centres in the window; opening the sidebar then fills the space
   on the left. */
@media (min-width: 768px) {
    [data-testid="stMainBlockContainer"] {
        max-width: calc(100vw - 320px);
        margin: 0 auto;
    }
}

/* Open only: a forced width on the closed sidebar would keep 320px of empty
   space beside the page after Streamlit slides it off-screen. */
@media (min-width: 768px) {
    [data-testid="stSidebar"][aria-expanded="true"] {
        width: 320px !important;
        min-width: 320px !important;
        max-width: 320px !important;
    }
}

[data-testid="stSidebarContent"] {
    padding: 0 24px;
}

/* Streamlit's sidebar header is a 60px band holding only the collapse
   button. It shrinks to the 24px top padding, and the button keeps its
   place in the top-right corner, clear of the first label. */
[data-testid="stSidebarHeader"] {
    height: 24px;
    min-height: 24px;
    margin-bottom: 0;
    padding: 0;
    position: relative;
}

[data-testid="stSidebarCollapseButton"] {
    position: absolute;
    top: 4px;
    right: -16px;
}

[data-testid="stSidebarUserContent"] {
    padding: 0 0 24px;
}

[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] {
    gap: 1.5rem;
}

/* The complaints-file picker reads as one Upload button: the label and the
   hint are drawn above it (ui/review_batch.py), so Streamlit's dropzone frame
   and its own size line would only repeat them. Dropping a file on the
   button still works. */
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
    padding: 0;
    background: transparent;
    border: none;
    display: block;
}

[data-testid="stSidebar"] [data-testid="stFileUploaderDropzoneInstructions"],
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button [data-testid="stIconMaterial"] {
    display: none;
}

[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] > span,
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button {
    display: block;
    width: 100%;
}

[data-testid="stSidebar"] hr {
    margin: 0;
    border: none;
    border-top: 1px solid var(--oag-container-border);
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
   and wrap onto a second line; this spans the full width instead. */
.bucket-blurb {
    color: var(--oag-text-secondary);
    font-size: 0.875rem;
    line-height: 1.5;
}

/* Streamlit pulls every Markdown block up 1rem to cancel its paragraph's
   bottom margin. The HTML blocks this app draws hold divs, not paragraphs,
   so for them the pull is an overlap with whatever comes next. */
[data-testid="stMarkdownContainer"]:has(> div) {
    margin-bottom: 0;
}

[data-testid="stRadioOption"] [data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] {
    font-size: 1rem;
}

[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] p {
    font-weight: 600;
}

/* Streamlit sets inline code at 0.75em, which is 10.5px inside a caption;
   no text on the page goes below 14px. */
[data-testid="stMarkdownContainer"] code,
div[data-testid="stCaptionContainer"] code {
    font-size: 0.875rem;
}

.muted {
    color: var(--oag-text-secondary);
}

/* A field's label and hint drawn above a widget whose own label is hidden,
   so the hint can sit between the label and the control. */
.field-heading {
    font-size: 1rem;
    font-weight: 600;
    line-height: 1.5;
    color: var(--oag-text);
}

.field-hint {
    font-size: 0.875rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
    margin-top: 0.25rem;
}

/* Error text under a field. The cross carries the meaning as well as the
   red, so colour is never the only cue. 7.0:1 on white, 6.1:1 on the
   sidebar. */
.field-error {
    font-size: 0.875rem;
    font-weight: 600;
    line-height: 1.5;
    color: var(--oag-alert-red);
    margin-top: -1rem;
}

/* Why a disabled button is disabled, directly under it. */
.disabled-reason {
    font-size: 0.875rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

.confidence-badge {
    display: inline-block;
    padding: 0.3rem 0.85rem;
    border-radius: 2px;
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
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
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
    border-left: 2px solid var(--oag-container-border);
    padding-left: 0.6rem;
}

/* The complaint under review: its name is the page's h2. */
.entered-card {
    margin-bottom: 0;
}

.entered-name {
    font-family: var(--oag-font);
    font-size: 1.75rem;
    font-weight: 700;
    line-height: 1.5;
    color: var(--oag-text);
    margin: 0;
    padding: 0;
}

.entered-address {
    font-size: 1rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

/* Eyebrow over the evidence pane. 9.6:1 on white. */
.bucket-heading {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    line-height: 1.5;
    color: var(--oag-blue-dark);
}

/* --- Controls -----------------------------------------------------------
   Buttons and inputs 44px tall, expanders 48px, radios and the checkbox
   20px, every corner 2px. The focus ring is 3px navy outside the control on
   every one of them, including on the grey sidebar (11.9:1 there). */
[data-testid="stMain"] button[data-testid^="stBaseButton"],
[data-testid="stSidebar"] button[data-testid^="stBaseButton"] {
    min-height: 44px;
    border-radius: 2px;
    font-weight: 600;
}

button[data-testid="stBaseButton-secondary"] {
    background: #FFFFFF;
    color: var(--oag-text);
    border: 1px solid var(--oag-control-border);
}

button[data-testid="stBaseButton-secondary"]:hover {
    background: #FFFFFF;
    color: var(--oag-text);
    border-color: var(--oag-text);
}

button[data-testid="stBaseButton-primary"] {
    background: var(--oag-primary);
    border: 1px solid var(--oag-primary);
    color: #FFFFFF;
}

/* Focus adds the ring and leaves the fill alone; Streamlit's own focus
   style darkens it to a third blue the design does not have. */
button[data-testid="stBaseButton-primary"]:focus,
button[data-testid="stBaseButton-primary"]:active {
    background: var(--oag-primary);
    border-color: var(--oag-primary);
    color: #FFFFFF;
}

button[data-testid="stBaseButton-secondary"]:focus,
button[data-testid="stBaseButton-secondary"]:active {
    background: #FFFFFF;
    color: var(--oag-text);
}

button[data-testid="stBaseButton-primary"]:hover {
    background: var(--oag-blue-dark);
    border-color: var(--oag-blue-dark);
    color: #FFFFFF;
}

button[data-testid^="stBaseButton"]:disabled,
button[data-testid^="stBaseButton"]:disabled:hover {
    background: var(--oag-disabled-fill);
    border-color: var(--oag-disabled-fill);
    color: var(--oag-disabled-text);
    opacity: 1;
}

button[data-testid^="stBaseButton"]:disabled p {
    color: var(--oag-disabled-text);
}

/* The expander header and the sidebar's open and close buttons are named
   with their test ids because Streamlit's own rules for them, class
   selectors, remove the outline. */
button:focus-visible,
button[data-testid^="stBaseButton"]:focus-visible,
summary:focus-visible,
[data-testid="stExpander"] summary:focus-visible,
[data-testid="stExpandSidebarButton"]:focus-visible,
[data-testid="stSidebarCollapseButton"] button:focus-visible,
a:focus-visible {
    outline: var(--oag-focus-ring);
    outline-offset: 2px;
    box-shadow: none;
}

/* Streamlit makes the page body a tab stop so the keyboard can scroll it;
   it gets the same ring, drawn inside its edge. */
[data-testid="stMain"]:focus-visible {
    outline: var(--oag-focus-ring);
    outline-offset: -3px;
}

[data-testid="stTextInputRootElement"],
[data-testid="stTextAreaRootElement"],
[data-testid="stNumberInputContainer"],
[data-testid="stSelectbox"] [role="group"] {
    min-height: 44px;
    background: #FFFFFF;
    border: 1px solid var(--oag-control-border);
    border-radius: 2px;
}

[data-testid="stTextInputRootElement"] input,
[data-testid="stSelectbox"] [role="group"] input {
    background: #FFFFFF;
}

[data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stTextAreaRootElement"]:focus-within,
[data-testid="stNumberInputContainer"]:focus-within,
[data-testid="stSelectbox"] [role="group"]:focus-within {
    outline: var(--oag-focus-ring);
    outline-offset: 2px;
    border-color: var(--oag-control-border);
}

/* The reviewer-name field in its error state: app.py draws the message under
   it only while a queue is open and the name is blank. */
[data-testid="stSidebar"]:has(.field-error) .st-key-reviewer_name [data-testid="stTextInputRootElement"] {
    border: 2px solid var(--oag-alert-red);
}

/* A form is a decorative grouping, not a control, so it takes the lighter
   container border. */
[data-testid="stForm"] {
    border: 1px solid var(--oag-container-border);
    border-radius: 2px;
    padding: 24px;
}

[data-testid="stExpander"] details {
    border: 1px solid var(--oag-control-border);
    border-radius: 2px;
    background: #FFFFFF;
}

[data-testid="stExpander"] summary {
    min-height: 48px;
    padding-top: 0;
    padding-bottom: 0;
    display: flex;
    align-items: center;
    border-radius: 2px;
}

[data-testid="stExpander"] summary p {
    font-size: 1rem;
}

/* Radio circle and checkbox box, located by structure: the first child of
   the option's first row (a second row, when present, holds the caption). */
[data-testid="stRadioOption"] > div > div:first-child > div:first-child,
[data-testid="stCheckbox"] label > div:first-of-type {
    width: 20px;
    height: 20px;
    min-width: 20px;
    border-radius: 2px;
}

[data-testid="stRadioOption"] > div > div:first-child > div:first-child {
    border-radius: 50%;
}

[data-testid="stRadioOption"]:has(input:focus-visible) > div > div:first-child > div:first-child,
[data-testid="stCheckbox"] label:has(input:focus-visible) > div:first-of-type {
    outline: var(--oag-focus-ring);
    outline-offset: 2px;
}

/* --- Alerts -------------------------------------------------------------
   Icon, bold title and one line of text, edged in the line colour of its
   kind; theme keys in .streamlit/config.toml set the text and tint. */
div[data-testid="stAlertContainer"] {
    border-radius: 2px;
    border: 1px solid transparent;
}

div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {
    border-color: #99DEEA;
}

div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {
    border-color: #ECF3EC;
}

div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {
    border-color: #E6C84B;
}

div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {
    border-color: #E0A794;
}

/* --- Summary boxes and progress ---------------------------------------- */
.metric-strip {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 24px;
}

.metric-item {
    border: 1px solid var(--oag-container-border);
    border-radius: 2px;
    padding: 16px 24px;
    background: #FFFFFF;
}

.metric-value {
    display: block;
    font-size: 2rem;
    font-weight: 700;
    line-height: 1.5;
    color: var(--oag-blue-dark);
}

.metric-item--alert .metric-value {
    color: var(--oag-alert-red);
}

.metric-label {
    display: block;
    font-size: 0.875rem;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

@media (max-width: 479px) {
    .metric-strip {
        grid-template-columns: 1fr;
        gap: 8px;
    }
}

[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {
    font-size: 0.875rem;
    font-weight: 600;
}

[data-testid="stProgressBarTrack"] {
    height: 12px;
    border: 1px solid var(--oag-control-border);
    border-radius: 2px;
    background: #FFFFFF;
}

[data-testid="stProgressBarTrack"] > div {
    height: 100%;
    border-radius: 0;
    background: var(--oag-primary);
}

/* The two stacked expanders sit 8px apart, inside a block of their own;
   so do the shortcut line and its checkbox. */
.st-key-queue-panels,
.st-key-shortcut {
    gap: 8px;
}

/* --- Two-pane review layout -------------------------------------------
   Evidence on the left, the decision on the right, each a card, and the two
   cards always equal in height. Each column carries an empty marker div so
   these rules find the two panes without styling every other st.columns
   block on the page (nav, held merges, search results).

   Equal height and a sticky decision pane need different things of the
   column: the card must stretch to its row, and a sticky element needs room
   to travel. So the column stretches and carries the card, and the block
   inside it is what sticks. */
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .decision-rail-marker) {
    gap: 24px;
    align-items: stretch;
}

[data-testid="stColumn"]:has(.decision-rail-marker),
[data-testid="stColumn"]:has(.evidence-pane-marker) {
    border: 1px solid var(--oag-container-border);
    border-radius: 2px;
    background: #FFFFFF;
    padding: 24px;
}

[data-testid="stColumn"]:has(.evidence-pane-marker) > [data-testid="stVerticalBlock"] {
    gap: 1.5rem;
}

[data-testid="stColumn"]:has(.decision-rail-marker) > [data-testid="stVerticalBlock"] {
    position: sticky;
    top: 24px;
    gap: 1rem;
}

/* The page body is a size container, so the two panes respond to the room
   they actually have: an open sidebar takes 320px the viewport width does
   not show. */
[data-testid="stMainBlockContainer"] {
    container-type: inline-size;
}

/* Side by side while the evidence keeps at least 400px beside the 320px
   rail and the 24px gap. */
@container (min-width: 744px) {
    [data-testid="stColumn"]:has(.decision-rail-marker) {
        flex: 0 0 320px;
        max-width: 320px;
    }

    [data-testid="stColumn"]:has(.evidence-pane-marker) {
        flex: 1 1 0;
        min-width: 0;
    }
}

/* Narrower than that -- a 1440px window at 200% zoom, or 1024px with the
   sidebar open -- the decision pane drops below the evidence at full width
   instead of squeezing it. It no longer sticks: below the evidence there is
   nothing left for it to stay beside. */
@container (max-width: 743px) {
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .decision-rail-marker) {
        flex-wrap: wrap;
    }

    [data-testid="stColumn"]:has(.decision-rail-marker),
    [data-testid="stColumn"]:has(.evidence-pane-marker) {
        flex: 1 1 100%;
        max-width: 100%;
    }

    [data-testid="stColumn"]:has(.decision-rail-marker) > [data-testid="stVerticalBlock"] {
        position: static;
    }
}

/* The empty markers render nothing, so they take no gap either. */
[data-testid="stElementContainer"]:has(.decision-rail-marker),
[data-testid="stElementContainer"]:has(.evidence-pane-marker) {
    display: none;
}

/* Candidate group headings: 14 bold, muted, uppercase. */
[data-testid="stColumn"]:has(.evidence-pane-marker) [data-testid="stRadio"] > [data-testid="stWidgetLabel"] p {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--oag-text-secondary);
}

/* The picked candidate reads semibold, so the pick has a cue besides the
   filled circle. */
[data-testid="stRadioOption"]:has(input:checked) [data-testid="stMarkdownContainer"] p {
    font-weight: 600;
}

/* --- Side-by-side pickers ---------------------------------------------
   Name matches on the left, the address-aware branches on the right -- but
   only where the pane can hold both. Under the breakpoint the two groups
   stack, branches first.

   Keyed off an empty marker emitted immediately before the columns and
   matched as an adjacent sibling. The obvious rule -- :has(.picker-split-marker)
   on the block itself -- also matches the outer evidence/rail row, which
   contains the marker several levels deeper.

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

/* --- Decision pane cards ------------------------------------------------ */
.rail-card {
    border: 1px solid var(--oag-container-border);
    border-radius: 2px;
    padding: 12px 16px;
    background: #FFFFFF;
}

/* The pick the reviewer is about to commit, edged in the primary colour
   because it is the one thing on screen a mis-click would get wrong. */
.rail-card--active {
    border: 2px solid var(--oag-primary);
}

.rail-card--active .rail-label {
    color: var(--oag-blue-dark);
}

/* A decision already on the row, edged green so it reads as done. */
.rail-card--recorded {
    border: 2px solid var(--oag-success);
}

.rail-card--empty {
    border-style: dashed;
    border-color: var(--oag-control-border);
}

.rail-label {
    font-family: var(--oag-font);
    padding: 0;
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    line-height: 1.5;
    color: var(--oag-text-secondary);
    margin: 0 0 0.25rem;
}

.rail-name {
    font-size: 1rem;
    font-weight: 600;
    line-height: 1.5;
    word-break: break-word;
}

.rail-address {
    font-size: 0.875rem;
    color: var(--oag-text-secondary);
    margin-top: 0.25rem;
    line-height: 1.5;
    word-break: break-word;
}

.rail-position {
    font-size: 0.875rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    line-height: 1.5;
    color: var(--oag-text-secondary);
}

/* Confirm, the no-match button and Skip stack 8px apart. */
.st-key-decision-buttons {
    gap: 8px;
}

[data-testid="stMain"] hr {
    margin: 0;
    border: none;
    border-top: 1px solid var(--oag-container-border);
}
</style>
"""


# Streamlit draws its icons (the expander chevron, alert icons, the upload
# glyph, the sidebar's open and close buttons) as Material Symbols ligatures:
# the icon is literal text such as "keyboard_arrow_right", and a screen reader
# announces it before every expander's label. CSS cannot take text out of the
# accessibility tree, so this marks each icon aria-hidden as Streamlit draws
# it. A button whose only content is an icon would then have no name, so it
# gets one: the sidebar buttons by purpose, any other from the icon's words.
# Inline, so it adds no outside request.
ICON_ARIA_SCRIPT = """
<div class="oag-a11y-hook"></div>
<script>
(() => {
    if (window.__oagIconObserver) return;
    const NAMES = {
        stExpandSidebarButton: "Open sidebar",
        "stBaseButton-headerNoPadding": "Close sidebar",
    };
    const fix = () => {
        document
            .querySelectorAll('[data-testid="stIconMaterial"]:not([aria-hidden])')
            .forEach((icon) => {
                const control = icon.closest("button, summary, a, [role=button]");
                if (control && !control.getAttribute("aria-label")) {
                    const rest = control.textContent.replace(icon.textContent, "").trim();
                    if (!rest) {
                        const name = NAMES[control.dataset.testid]
                            || icon.textContent.replace(/_/g, " ").trim();
                        control.setAttribute("aria-label", name);
                    }
                }
                icon.setAttribute("aria-hidden", "true");
            });
    };
    fix();
    window.__oagIconObserver = new MutationObserver(fix);
    window.__oagIconObserver.observe(document.body, { childList: true, subtree: true });
})();
</script>
"""
