"""Render helpers shared by the three reviewer modes.

Each helper draws one piece of evidence or one control and holds no decision
logic; the queue and matching logic stay in src/. Every value interpolated
into HTML goes through `_safe()` first.
"""

import json
import re
from html import escape

import pandas as pd
import streamlit as st

from src import intake as intake_mod
from src import llm_review
from src.aliases import install_reviewer_aliases
from src.expired_lane import EXPIRED_MISS_CONFIDENCE, search_expired
from src.pipeline import NUM_ALTERNATES
from src.plain_labels import plain_evidence, plain_role, plain_source
from src.residential import candidates_from_json
from src.review import branch_suggestions
from ui.data import (
    REFERENCE_PATH,
    llm_shadow_summary,
    load_expired_reference_cached,
    review_context,
    review_service,
    reviewer_alias_store,
)
from ui.styles import CONFIDENCE_STYLE


# Every helper below styles its output with unsafe_allow_html, so each value
# interpolated into that markup goes through _safe() first. Complaint text is
# whatever a member of the public typed into a form: a name holding "<" or "&"
# would otherwise render wrong or disappear, and a name holding a tag would be
# interpreted as markup. Registry values get the same treatment — the reviewer
# needs to see the string as it actually is, not as a browser reinterprets it.
def _safe(value) -> str:
    return escape(str(value))


def require_reviewer(reviewer: str, action: str = "Confirm") -> bool:
    """True when a reviewer name is entered. When it is not, says so directly
    under the disabled button, so the button is never unexplained. Call it
    after drawing the button it explains."""
    if reviewer:
        return True
    st.markdown(
        f'<div class="disabled-reason">Enter your reviewer name to {_safe(action).lower()}.</div>',
        unsafe_allow_html=True,
    )
    return False


def render_confidence_badge(confidence: str):
    color, description = CONFIDENCE_STYLE.get(confidence, ("#555555", ""))
    st.markdown(
        f'<span class="confidence-badge" style="background-color:{color}">{_safe(confidence)}</span>'
        f'<div class="confidence-description">{_safe(description)}</div>',
        unsafe_allow_html=True,
    )


def render_field(label: str, value):
    shown = value if value is not None and pd.notna(value) and str(value).strip() else "—"
    st.markdown(
        f'<div class="field-label">{_safe(label)}</div>'
        f'<div class="field-value">{_safe(shown)}</div>',
        unsafe_allow_html=True,
    )


def render_entered(row):
    name = row.get("entered_business_name") or "(no name given)"
    address = row.get("entered_address") or "(no address given)"
    # st.html rather than st.markdown: Markdown would turn the h2 into one of
    # Streamlit's anchored headings, with a link icon beside the name.
    st.html(
        f'<div class="entered-card"><h2 class="entered-name">{_safe(name)}</h2>'
        f'<div class="entered-address">{_safe(address)}</div></div>'
    )


#: File types the upload boxes accept; src/intake.py reads all of them.
UPLOAD_TYPES = ["csv", "tsv", "txt", "xlsx", "xlsm", "xls", "xlsb", "ods", "json"]

_FIELD_LABELS = {intake_mod.NAME: "Business name", intake_mod.ADDRESS: "Address",
                 intake_mod.ID: "Complaint ID"}


def _describe_mapping(mapping: dict) -> str:
    parts = []
    for key in (intake_mod.NAME, intake_mod.ADDRESS, intake_mod.ID):
        source = mapping.get(key)
        if source:
            cols = source if isinstance(source, list) else [source]
            parts.append(f"**{_FIELD_LABELS[key]}** ← " + " + ".join(f"“{_safe(c)}”" for c in cols))
    return " · ".join(parts)


def _mapping_form(found, columns: list, key_prefix: str):
    """The reviewer's own mapping, pre-filled with what the headers suggested.
    Returns a mapping once confirmed, else None."""
    current = found.mapping

    def index_of(value, options):
        return options.index(value) if value in options else 0

    name_col = st.selectbox("Which column holds the business name?", columns,
                            index=index_of(current.get(intake_mod.NAME), columns),
                            key=f"{key_prefix}_name_col")
    suggested_address = current.get(intake_mod.ADDRESS) or []
    compose = st.checkbox("The address is split across more than one column",
                          value=len(suggested_address) > 1, key=f"{key_prefix}_compose")
    if compose:
        address_cols = st.multiselect("Which columns make up the address, in the order they should be joined?",
                                      columns, default=[c for c in suggested_address if c in columns],
                                      key=f"{key_prefix}_address_cols_multi")
    else:
        single = st.selectbox("Which column holds the address?", columns,
                              index=index_of(suggested_address[0] if suggested_address else None, columns),
                              key=f"{key_prefix}_address_col_single")
        address_cols = [single] if single else []
    id_options = ["(none)"] + columns
    id_col = st.selectbox("Which column holds the complaint ID? (optional)", id_options,
                          index=index_of(current.get(intake_mod.ID), id_options),
                          key=f"{key_prefix}_id_col")
    if not st.button("Use this mapping", key=f"{key_prefix}_apply"):
        return None
    if not address_cols:
        st.error("Pick at least one address column.")
        return None
    mapping = {intake_mod.NAME: name_col, intake_mod.ADDRESS: list(address_cols)}
    if id_col != "(none)":
        mapping[intake_mod.ID] = id_col
    return mapping


def render_column_mapping_ui(payload: bytes, source_name: str, key_prefix: str):
    """Read any upload through src/intake.py and return the complaints as CSV
    bytes, or None while the reviewer still has to say which column is which.

    A file whose headers name its columns, or whose headers match a mapping
    confirmed before, goes straight through with a one-line summary and a way
    to change it. Otherwise the reviewer maps the columns, pre-filled with
    whatever the headers suggested, and the mapping is remembered for the next
    file with the same headers. Presentation only; src/intake.py decides.
    Raises ValueError (IntakeError) with a reviewer-facing message for a file
    that cannot be read.
    """
    profiles = intake_mod.MappingProfiles(review_service().store)
    sheet_key = f"{key_prefix}_sheet"
    found = intake_mod.read_upload(payload, source_name, profiles, sheet=st.session_state.get(sheet_key))
    if found.sheet not in found.sheets:
        found = intake_mod.read_upload(payload, source_name, profiles)
    if len(found.sheets) > 1:
        st.selectbox("Sheet", found.sheets, index=found.sheets.index(found.sheet), key=sheet_key)

    confirmed_key = f"{key_prefix}_confirmed_mapping"
    upload_id = (source_name, hash(payload), found.sheet)
    confirmed = st.session_state.get(confirmed_key)
    mapping = confirmed[1] if confirmed and confirmed[0] == upload_id else None

    if mapping is None and found.complete:
        mapping = found.mapping
        origin = "a mapping you confirmed before" if found.mapping_source == "profile" else "the file's headers"
        st.caption(f"Columns read from {origin}: {_describe_mapping(mapping)}"
                   + (f" · header on row {found.header_row + 1}" if found.header_row else ""))
        with st.expander("Change the column mapping"):
            changed = _mapping_form(found, found.columns, key_prefix)
        if changed:
            mapping = changed
    elif mapping is None:
        st.warning(
            f"**{_safe(source_name)}** doesn't name its business-name and address columns in a way "
            "this tool recognizes. Say which column is which below; the choice is remembered for the "
            "next file with the same headers."
        )
        mapping = _mapping_form(found, found.columns, key_prefix)
        if mapping is None:
            return None

    if mapping is not found.mapping or found.mapping_source != "profile":
        profiles.save(found.columns, mapping)
    st.session_state[confirmed_key] = (upload_id, mapping)
    frame, report = intake_mod.apply_mapping(found, mapping)
    notes = []
    if report["rows_dropped_blank"]:
        notes.append(f"{report['rows_dropped_blank']} row(s) with no name or address skipped")
    if report["placeholders_cleared"]:
        notes.append(f"{report['placeholders_cleared']} placeholder value(s) such as “N/A” read as blank")
    if report["duplicate_ids"]:
        notes.append(f"{len(report['duplicate_ids'])} complaint ID(s) used more than once")
    st.caption(f"Read {report['rows_kept']} complaint(s)" + ("; " + "; ".join(notes) if notes else "") + ".")
    if frame.empty:
        raise intake_mod.IntakeError(f"{source_name} has no rows with a business name or an address.")
    return intake_mod.to_csv_bytes(frame)


def render_taught_nicknames_sidebar() -> None:
    """List the reviewer-taught nicknames, with a way to take one back.

    A feedback loop a reviewer cannot inspect or undo is one they have to
    trust blind. Deleting an entry here removes it from the store and from the
    installed overlay, which changes the store's fingerprint and so re-runs the
    open batch without it -- the same path teaching one takes, in reverse.
    """
    store = reviewer_alias_store()
    toast = st.session_state.pop("alias_toast", None)
    if toast:
        st.sidebar.success(toast)
    if not len(store):
        return
    st.sidebar.divider()
    with st.sidebar.expander(f"Nicknames you taught ({len(store)})", expanded=False):
        for entry in sorted(store.entries(), key=lambda e: e.alias.lower()):
            st.markdown(f"**{_safe(entry.alias)}** → {_safe(entry.canonical)}")
            byline = " · ".join(
                part for part in (entry.reviewer, entry.created_at[:10]) if part
            )
            if byline:
                st.caption(byline)
            if st.button("Remove", key=f"alias-rm-{entry.alias}", width="stretch"):
                store.remove(entry.alias)
                install_reviewer_aliases(store.as_table())
                st.session_state.alias_toast = f"Removed “{entry.alias}”."
                st.rerun()


def render_alternates(latest: dict):
    rows = []
    for i in range(2, NUM_ALTERNATES + 1):
        name = latest.get(f"alt_name_{i}")
        score = latest.get(f"alt_score_{i}")
        address = latest.get(f"alt_address_{i}")
        if name and pd.notna(name):
            rows.append((name, score, address))

    if not rows:
        return

    st.markdown('<div class="field-label">Other possible matches</div>', unsafe_allow_html=True)
    for name, score, address in rows:
        address_text = address if address and pd.notna(address) else "no address on file"
        st.markdown(
            f'<div class="alt-row">{_safe(name)} ({_safe(address_text)}) — '
            f'match score {_safe(score)}</div>',
            unsafe_allow_html=True,
        )


def _format_suggestion_reason(reason: str) -> str:
    """Escape a suggestion's reason text, bolding the direction-conflict clause.

    The audit didn't justify red or an icon for a direction conflict — just
    enough visual weight that a reviewer notices it. `reason` is built by
    src/suggestions.py's `_reason_text` as "; "-joined clauses, so splitting
    on that separator reliably isolates the "direction conflict: ..." clause
    without touching the rest of the sentence.
    """
    segments = reason.split("; ")
    formatted = []
    for segment in segments:
        safe = _safe(segment)
        if segment.startswith("direction conflict:"):
            formatted.append(f"<strong>{safe}</strong>")
        else:
            formatted.append(safe)
    return "; ".join(formatted)


def render_suggestions(row, show_heading: bool = True):
    """Address-aware brand-family branches (src/suggestions.py via
    src.review.branch_suggestions), for REVIEW rows only.

    Deliberately separate from render_alternates: these are address-ranked
    branches of the same brand, not name-similarity runner-ups, so they keep
    their own list rather than joining the candidate ranking.

    This is the single-lookup rendering. The review queue no longer calls it:
    there the same branches are a picker of their own beside the name matches
    (decision_controls), so the reviewer commits one by clicking it instead of
    reading it here and re-finding it in the other list.
    """
    suggestions = branch_suggestions(row)
    if not suggestions:
        return

    if show_heading:
        st.markdown(
            '<div class="field-label">Address-aware reviewer suggestions</div>',
            unsafe_allow_html=True,
        )
    for i, suggestion in enumerate(suggestions, start=1):
        address = suggestion.address or "no address on file"
        reason_html = _format_suggestion_reason(suggestion.reason)
        st.markdown(
            f'<div class="sugg-row">#{i}: {_safe(suggestion.name)} — {_safe(address)}'
            f'<br>{reason_html}</div>',
            unsafe_allow_html=True,
        )
        if suggestion.entity_id:
            st.caption(f"Registry ID: {suggestion.entity_id}")


def render_address_leads(latest: dict):
    """Show businesses on record at the entered address when name matching found none.

    This is the reverse-address (sub-tenant) fallback surfacing: a shop
    licensed under its parent's name ("Café Riggs" → "Riggs Washington DC")
    is absent by its public name but present at its address.
    """
    lead = latest.get("address_registered_businesses")
    if not lead or not pd.notna(lead):
        return
    st.markdown(
        '<div class="field-label">Registered at this address</div>', unsafe_allow_html=True
    )
    st.markdown(
        f'<div class="alt-row">{_safe(lead)} — possible parent/sub-tenant; '
        f'confirm before use</div>',
        unsafe_allow_html=True,
    )


def render_expired_lane(latest: dict, key: str = "single"):
    """Offer a reviewer-triggered search of expired licences.

    Deliberately a button rather than an automatic cascade. Pass one searches
    active licences and its result stands on its own; widening the search is a
    decision the reviewer makes and can see they made. Nothing here rewrites the
    row -- the lane reports, exactly like the residential leads below it.

    Placed between the active-lane evidence and the rental-registry evidence so
    the screen reads in the order the search widens: trading businesses, then
    businesses that have closed, then the housing sources.
    """
    if str(latest.get("confidence", "")) not in EXPIRED_MISS_CONFIDENCE:
        return
    expired_df = load_expired_reference_cached()
    if expired_df is None:
        return

    # The result is stored with the entry it was searched for and shown only
    # for that entry, so a search never leaks onto the next lookup in the panel.
    state_key = f"expired_result_{key}"
    entry = (latest.get("entered_business_name", ""), latest.get("entered_address", ""))
    st.markdown(
        '<div class="field-label">Expired licences</div>', unsafe_allow_html=True
    )
    if st.button("Search expired licences", key=f"expired-btn-{key}"):
        with st.spinner("Searching expired licences…"):
            # No DataFrame passed: search_expired reuses its file-keyed index
            # cache, which a passed DataFrame would bypass.
            st.session_state[state_key] = (entry, search_expired(*entry))

    stored = st.session_state.get(state_key)
    found = stored[1] if stored is not None and stored[0] == entry else None
    if found is None:
        st.caption(
            f"{len(expired_df):,} closed or lapsed licences from the same DC export. "
            "The tool searches them only when you ask."
        )
        return

    if found["name"]:
        st.markdown(
            f'<div class="alt-row"><b>{_safe(found["name"])}</b> — '
            f'{_safe(found["address"] or "")} · {found["confidence"]} '
            f'(expired licence, capped)</div>',
            unsafe_allow_html=True,
        )
    for sugg in found["suggestions"]:
        st.markdown(
            f'<div class="alt-row">{_safe(sugg["name"])} — {_safe(sugg["address"] or "")}'
            f'<br><span class="muted">{_safe(sugg["reason"] or "")}</span></div>',
            unsafe_allow_html=True,
        )
    for business in found["address_businesses"]:
        st.markdown(
            f'<div class="alt-row">{_safe(business)} — expired licence recorded at '
            f'this address</div>',
            unsafe_allow_html=True,
        )
    if not found["name"] and not found["suggestions"] and not found["address_businesses"]:
        st.caption("No expired licence matched this name or address either.")
    else:
        st.caption(
            "An expired licence shows a business once traded here, not that it trades "
            "here now. Confirm before use."
        )


def _markdown_text(text: str) -> str:
    """`text` on one line with the characters Streamlit's markdown acts on
    escaped, so model-written text shows as typed."""
    return re.sub(r"([\\`*_\[\]<>#|~$:])", r"\\\1", " ".join(text.split()))


def render_ai_suggestion(row, reference_df, key: str, batch_id=None, reviewer=""):
    """Offer a reviewer-requested AI suggestion for one row.

    A button, like the expired-licence search: nothing leaves the machine
    unless the reviewer asks, the answer never selects a candidate, and nothing
    is recorded from it (ARCHITECTURE.md D9). Shown only when an OpenRouter key
    is configured, OAG_ALLOW_EXTERNAL_AI=1 allows sending, and the row is not
    HIGH. A pick the model is unsure of reads as "leans toward" rather than
    being hidden: on the shadow run's rows with a known answer, every such pick was correct (docs/llm_shadow/FINDINGS.md).

    Given a `batch_id` (batch review; a single lookup has none), an answered
    suggestion carries Helpful / Wrong buttons whose verdict the service
    stores. The verdict is evidence about the AI and changes no decision.
    """
    if not llm_review.ai_button_enabled():
        return
    if str(row.get("confidence", "")).upper() == "HIGH":
        return

    # Stored with the entry it was asked for, so an answer never leaks onto
    # the next row or the next lookup.
    state_key = f"ai_suggestion_{key}"
    entry = (str(row.get("entered_business_name", "")), str(row.get("entered_address", "")))
    st.markdown('<div class="field-label">AI suggestion</div>', unsafe_allow_html=True)
    if st.button("Ask AI for a suggestion", key=f"ai-btn-{key}"):
        with st.spinner("Asking the AI…"):
            record = llm_review.suggest_for_row(
                row,
                reference_df,
                context=review_context(REFERENCE_PATH),
                snapshot=llm_review.snapshot_id(REFERENCE_PATH),
            )
        st.session_state[state_key] = (entry, record)

    stored = st.session_state.get(state_key)
    record = stored[1] if stored is not None and stored[0] == entry else None
    if record is None:
        st.caption(
            "Sends the entered business name and address, and the candidates "
            "shown here, to an outside AI model. Private individuals' names "
            "are withheld. Not sent unless you ask."
        )
        return

    shown = llm_review.suggestion_display(record)
    if shown["kind"] == "suggests":
        st.success(shown["headline"])
    elif shown["kind"] == "leans":
        st.warning(shown["headline"])
    elif shown["kind"] == "none":
        st.info(shown["headline"])
    else:
        st.caption(shown["headline"])
        return
    track_record = llm_review.track_record_text(
        llm_shadow_summary(),
        str(record.get("llm_model", "")),
        str(record.get("llm_prompt_version", "")),
        str(record.get("llm_lane", "")),
    )
    if track_record:
        st.caption(track_record)
    # One list, so Against reads at the weight of For.
    if shown["details"]:
        st.markdown("\n".join(f"- {_markdown_text(line)}" for line in shown["details"]))
    st.caption(
        f"A suggestion from {record.get('llm_model', 'the AI')}. It selects "
        "nothing; check it against the evidence before you decide."
    )
    if batch_id is not None:
        render_ai_feedback(batch_id, str(row["row_key"]), record, reviewer, key)


def render_ai_feedback(batch_id: str, row_key: str, record: dict, reviewer: str, key: str):
    """Helpful / Wrong buttons under an answered AI suggestion. A press stores
    the verdict through the service and replaces this reviewer's earlier one;
    the line below the buttons names the stored verdict."""
    service = review_service()
    verdicts = (("helpful", "Helpful"), ("wrong", "Wrong"))
    st.caption("Was this suggestion useful? Your answer is kept to judge the AI; it changes no decision.")
    columns = st.columns(len(verdicts))
    pressed = None
    for column, (verdict, label) in zip(columns, verdicts):
        with column:
            if st.button(label, key=f"ai-fb-{verdict}-{key}", width="stretch"):
                pressed = verdict
    try:
        if pressed is not None:
            service.record_ai_feedback(batch_id, row_key, pressed, record, reviewer)
        stored = service.ai_feedback(batch_id, row_key, reviewer)
    except (KeyError, ValueError) as error:
        st.error(f"Could not record that: {error}")
        return
    if stored is not None:
        st.caption(f"Recorded: you marked this suggestion {dict(verdicts)[stored['verdict']]}.")


_PROPERTY_KEY_LABELS = {"mar": "MAR address ID", "ssl": "SSL parcel", "address": "Address key"}


def render_property_key(latest: dict):
    """Show the property this complaint resolved to (D7: the property is the result)."""
    property_id = str(latest.get("property_id") or "")
    if not property_id:
        return
    kind = _PROPERTY_KEY_LABELS.get(str(latest.get("property_key_kind") or ""), "Property")
    value = property_id.split(":", 1)[-1]
    st.markdown(
        f'<div class="sugg-row">Property: {_safe(kind)} {_safe(value)}</div>',
        unsafe_allow_html=True,
    )


def render_residential_address_leads(latest: dict):
    """Show residential-source parties at this address for a storefront miss.

    Same treatment as render_address_leads above for the common case: the
    storefront lane still owns the row's decision (it did not resolve to a
    landlord/tenant name, so it was never handed to the residential lane),
    this just surfaces what the address itself holds in the rent registry so
    the reviewer isn't blind to it. See attach_residential_evidence's
    address_leads comment for why the entered name can miss this and the
    address still finds it.

    One exception: when attach_residential_evidence found a top candidate
    whose name plausibly matched what was typed, it already bumped this row
    to MEDIUM and swapped in that candidate's name/address as the suggestion
    (residential_reclassified True). The caption below says so instead of
    the generic "confirm before use" framing, since here the tool is
    asserting a match, not just listing what's on file.
    """
    try:
        candidates = candidates_from_json(latest.get("residential_address_leads", ""))
    except (TypeError, ValueError):
        candidates = []
    if not candidates:
        return
    reclassified = str(latest.get("residential_reclassified", "")).lower() == "true"
    st.markdown(
        '<div class="field-label">Rental registry records at this address</div>',
        unsafe_allow_html=True,
    )
    render_property_key(latest)
    if reclassified:
        st.caption(
            "The top record's name matched closely enough to promote this to "
            "MEDIUM and suggest it above. The others listed here did not."
        )
    else:
        st.caption(
            "The entered name didn't route this to the residential lane, but the "
            "address is on file there. Confirm before use."
        )
    for candidate in candidates:
        role = plain_role(candidate.party_role, capitalize=True)
        st.markdown(
            f'<div class="sugg-row">{_safe(candidate.party_name)} — {_safe(role)}'
            f'<br>{_safe(candidate.premise_address)}</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"{plain_source(candidate.source)} · record {candidate.source_record_id} · "
            f"{plain_evidence(candidate.evidence_tier)}"
        )


_CONTACT_FIELD_LABELS = [
    ("registered_agent", "Registered agent"),
    ("business_owner", "Business owner / principal"),
    ("contact_name", "Contact name"),
    ("contact_phone", "Contact phone"),
    ("contact_email", "Contact email"),
    ("billing_entity", "Billing entity"),
    ("billing_address", "Billing address"),
]


def render_contact_info(entity_id: str, contact_df):
    """Registered-agent / point-of-contact fields for a HIGH or MEDIUM match.

    Sourced from data/reference/dc_businesses_contacts.csv
    (scripts/build_contact_reference.py), not the main reference file --
    some of these fields are a real person's name (a sole proprietor's
    BUSINESSOWNERFIRSTNAME/LASTNAME or DSLBD's CONTACTNAME), the same
    category of exposure the residential lane already flags for property
    owners. Shown only for entity ids the reviewer already has a confident
    match on, and only the fields that source actually had.
    """
    if not entity_id or not pd.notna(entity_id):
        return
    match = contact_df[contact_df["entity_id"] == entity_id]
    if match.empty:
        return
    record = match.iloc[0]
    present = [(label, record[key]) for key, label in _CONTACT_FIELD_LABELS if record.get(key)]
    if not present:
        return
    st.markdown(
        '<div class="field-label">Registered agent / point of contact</div>',
        unsafe_allow_html=True,
    )
    for label, value in present:
        st.markdown(
            f'<div class="sugg-row">{_safe(label)}: {_safe(value)}</div>',
            unsafe_allow_html=True,
        )
    st.caption(f"{plain_source(record['source'])} · record for entity {entity_id}")


def residential_empty_reason(row) -> str:
    """Explain an empty residential result instead of blaming the source.

    Three different causes produce no parties, and the reviewer used to be
    told the same thing for all three: that nothing matched and the property
    is a manual research item. For an address typed without its quadrant that
    is false twice over -- the source does hold the building, and the reason
    it was not returned is a decision this tool made, not a gap in the data.
    Naming the quadrant-bearing forms turns a dead end into one more word to
    type. MEASURED 2026-09-13: 24,857 quadrant-less address forms reach a
    quadrant-bearing key this way, against the 33 that
    ``src/residential.py::_drop_unsafe_quadrantless_keys`` withheld.

    The forms are offered as an address to re-type, never as a lead. Two
    quadrants of one street number are two different buildings, which is the
    whole reason the lookup declined to pick one.
    """
    raw = row.get("residential_quadrant_alternatives", "")
    alternatives = [form for form in str(raw or "").split("; ") if form]
    if not alternatives:
        return (
            "No party in the local residential source matched this property. "
            "This remains a manual research item."
        )
    if len(alternatives) == 1:
        return (
            f"No quadrant was given. The residential source holds this address "
            f"only as **{alternatives[0]}**. Add the quadrant and search again "
            f"— without one, a street number can name two different buildings, "
            f"so this tool returns nothing rather than guess."
        )
    listed = ", ".join(f"**{form}**" for form in alternatives[:-1])
    return (
        f"No quadrant was given. The residential source holds this address as "
        f"{listed} and **{alternatives[-1]}** — different buildings. Add the "
        f"quadrant and search again; this tool returns nothing rather than "
        f"guess between them."
    )


def render_residential_records(latest: dict):
    """Render property-scoped parties and their distinct legal roles."""
    if str(latest.get("residential_routed", "")).lower() != "true":
        return
    try:
        candidates = candidates_from_json(latest.get("residential_candidates", ""))
    except (TypeError, ValueError):
        candidates = []
    st.markdown(
        '<div class="field-label">Residential property records</div>',
        unsafe_allow_html=True,
    )
    if not candidates:
        st.caption(residential_empty_reason(latest))
        return
    render_property_key(latest)
    if latest.get("resolution_notes") == "residential_party_match":
        st.caption(
            "The entered name names one company on file at this property, so "
            "it is suggested above at MEDIUM. Confirm its role before use."
        )
    for candidate in candidates:
        role = plain_role(candidate.party_role, capitalize=True)
        score = (
            f" · entered-name score {candidate.name_score:.0f}"
            if candidate.name_score is not None
            else ""
        )
        st.markdown(
            f'<div class="sugg-row">{_safe(candidate.party_name)} — {_safe(role)}'
            f'<br>{_safe(candidate.premise_address)}</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"{plain_source(candidate.source)} · record {candidate.source_record_id} · "
            f"{plain_evidence(candidate.evidence_tier)}{score}"
        )


def render_unified_candidates(row) -> None:
    """List the unified-search candidates for a row, read-only.

    Draws nothing unless OAG_UNIFIED_SEARCH is on and the row carries the
    `unified_candidates` column. The list offers no select buttons: it is a
    place to look, not a way to record a decision.
    """
    from src.unified_search import unified_search_enabled

    if not unified_search_enabled():
        return
    try:
        candidates = json.loads(str(row.get("unified_candidates") or "[]"))
    except (TypeError, ValueError):
        candidates = []
    with st.expander("Other places this could be"):
        if not candidates:
            st.caption("The unified search found nothing else for this row.")
            return
        for cand in candidates:
            evidence = [cand.get("explanation") or ""]
            evidence += [f"Blocked: {v}" for v in cand.get("vetoes") or []]
            evidence += [f"Caution: {c}" for c in cand.get("cautions") or []]
            evidence = " ".join(str(e) for e in evidence if e)
            st.markdown(
                f"**{_safe(cand.get('lane', ''))}** · {_safe(cand.get('name', ''))}  \n"
                f"{_safe(cand.get('address', ''))}  \n"
                f"{_safe(evidence)}"
            )
