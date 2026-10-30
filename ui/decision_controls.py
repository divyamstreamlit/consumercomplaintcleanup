"""The decision panel for one queued row in "Review a batch".

Evidence on the left, decision on the right, and the right pane sticky (see
CUSTOM_CSS) so Confirm stays in view while the candidate list scrolls.
"""

from datetime import datetime, timezone

import streamlit as st

from src.aliases import expand_business_alias, install_reviewer_aliases
from src.clean_names import normalize_name
from src.config import demo_mode
from src.plain_labels import plain_role, plain_source, plain_text
from src.residential import candidates_from_json
from src.review import (
    ACTION_ACCEPT,
    ACTION_CORRECT,
    ACTION_DISCARD,
    ACTION_LABELS,
    ACTION_UNRESOLVED,
    BUCKET_CONFIRM,
    BUCKET_DISCARD,
    BUCKET_LABELS,
    Decision,
    branch_suggestions,
    candidates_for_row,
    explain_row,
    text_leads,
)
from src.reviewer_aliases import ReviewerAliasError
from ui.components import (
    _safe,
    render_ai_suggestion,
    render_entered,
    render_expired_lane,
    render_unified_candidates,
    require_reviewer,
    residential_empty_reason,
)
from ui.data import REFERENCE_PATH, review_context, reviewer_alias_store, search_registry


def nickname_teaching_enabled() -> bool:
    """Off in demo mode. src/aliases.py holds taught nicknames process-wide,
    so on a shared public server one visitor's nickname would reach another
    visitor's run."""
    return not demo_mode()


def decision_controls(row, reference_df, store, reviewer, cursor=0, queue_len=1):
    """The decision panel for one queued row, as two panes.

    The left pane carries the evidence, the right pane carries the decision,
    and the right pane is sticky (see CUSTOM_CSS). Before this split the page
    ran to roughly 2100px for a single row: the reviewer scrolled past the
    complaint to reach Confirm, so the decision was made from memory of a
    business name that had left the screen. Everything needed to commit --
    what the complaint said, what will be recorded, and the buttons -- now
    stays in view while the candidate list scrolls beside it.
    """
    key = row["row_key"]
    existing = store.get(key)
    context = review_context(REFERENCE_PATH)
    candidates = candidates_for_row(row, reference_df, context)
    residential_routed = str(row.get("residential_routed", "")).lower() == "true"
    try:
        residential_candidates = candidates_from_json(row.get("residential_candidates", ""))
    except (TypeError, ValueError):
        residential_candidates = []
    if residential_routed:
        # Housing relationships never enter the storefront candidate space.
        # A co-located shop cannot become the respondent to a tenant complaint.
        candidates = []
    # The decision log records what the reviewer was shown (step 3 labels).
    store.show(key, residential_candidates if residential_routed else candidates)

    # CUSTOM_CSS sets the rail to 320px and the gap to 24px above a tablet
    # width; the ratio is what applies below it.
    evidence, rail = st.columns([2.3, 1], gap="medium")

    with evidence:
        # Empty by design: CUSTOM_CSS keys the evidence card on this marker.
        st.markdown('<div class="evidence-pane-marker"></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="bucket-heading">{BUCKET_LABELS[row["review_bucket"]]}</div>', unsafe_allow_html=True)
        render_entered(row)
        callout_title = (
            "Why this was held back"
            if row["review_bucket"] == BUCKET_CONFIRM
            else "Why this needs a person"
        )
        st.info(
            f"**{callout_title}**  \n{explain_row(row, context)}",
            icon=":material/info:",
        )

        for lead in text_leads(row):
            st.caption(lead)

        NONE_LABEL = "None of these — let me search"
        options = [c.entity_id for c in candidates] + ["__none__"]
        by_id = {c.entity_id: c for c in candidates}
        restored = existing.entity_id if existing is not None else ""

        # Address-aware branches were display-only until now: the reviewer read
        # them in an expander and then re-picked the same business by hand from
        # the name list. They are the strongest signal these rows carry, so they
        # get their own picker beside the name matches instead of a paragraph
        # above them. A branch with no registry ID cannot be recorded as a
        # resolution, so it stays text rather than becoming a dead option.
        branches = branch_suggestions(row)
        suggestions = [s for s in branches if s.entity_id]
        unpickable = [s for s in branches if not s.entity_id]

        def label_for(option):
            if option == "__none__":
                return NONE_LABEL
            candidate = by_id[option]
            return f"{candidate.name} — {candidate.address or 'no address on file'}"

        # Match score moves out of the option label and under it: side by side
        # each list gets half the pane, and the old one-line label ran 520px
        # against a 190px column.
        def caption_for(option):
            return "" if option == "__none__" else by_id[option].detail

        sugg_options = [f"sugg-{i}" for i in range(1, len(suggestions) + 1)]
        sugg_by_option = dict(zip(sugg_options, suggestions))

        def sugg_label_for(option):
            suggestion = sugg_by_option[option]
            return f"{suggestion.name} — {suggestion.address or 'no address on file'}"

        name_key = f"choice-{key}"
        sugg_key = f"suggpick-{key}"

        # One decision, two radio groups: whichever the reviewer touches last
        # wins and the other empties on the same rerun. A sibling widget's key
        # written inside an on_change callback is applied before that rerun
        # renders the sibling, so the two groups cannot disagree about the pick.
        def clear_suggestion_pick():
            if st.session_state.get(name_key) is not None:
                st.session_state[sugg_key] = None

        def clear_name_pick():
            if st.session_state.get(sugg_key) is not None:
                st.session_state[name_key] = None

        residential_pick = None
        residential_by_option = {}
        if residential_routed:
            chosen = None
            sugg_pick = None
            if residential_candidates:
                residential_options = [
                    f"residential-{position}"
                    for position in range(len(residential_candidates))
                ]
                residential_by_option = dict(
                    zip(residential_options, residential_candidates)
                )

                def residential_label(option):
                    candidate = residential_by_option[option]
                    role = plain_role(candidate.party_role)
                    return f"{candidate.party_name} — {role}"

                def residential_caption(option):
                    candidate = residential_by_option[option]
                    validity = " to ".join(
                        value or "open"
                        for value in (candidate.valid_from, candidate.valid_to)
                    )
                    score = (
                        f"; entered-name score {candidate.name_score:.0f}"
                        if candidate.name_score is not None
                        else ""
                    )
                    return (
                        f"{plain_source(candidate.source)}; record {candidate.source_record_id}; "
                        f"valid {validity}{score}"
                    )

                restored_option = next(
                    (
                        option
                        for option, candidate in residential_by_option.items()
                        if candidate.party_id == restored
                        and candidate.party_role == getattr(existing, "party_role", "")
                    ),
                    None,
                )
                residential_pick = st.radio(
                    "Residential property records",
                    residential_options,
                    index=(
                        residential_options.index(restored_option)
                        if restored_option is not None
                        else None
                    ),
                    format_func=residential_label,
                    captions=[
                        residential_caption(option)
                        for option in residential_options
                    ],
                    key=f"residential-pick-{key}",
                )
                st.caption(
                    "These records are scoped to this property. Roles are kept "
                    "separate, and nothing is selected automatically."
                )
            else:
                st.warning(residential_empty_reason(row))
        elif suggestions:
            # Nothing is pre-selected while both groups are on screen: a default
            # pick in either one reads as an answer the tool already has, and the
            # reason this row is queued is that it does not. A pick the reviewer
            # made earlier is still restored -- that is their answer, not ours.
            name_index = options.index(restored) if restored in by_id else None
            sugg_index = next(
                (i for i, s in enumerate(suggestions) if s.entity_id == restored), None
            )
            # Empty marker for the responsive rule in CUSTOM_CSS, which finds
            # the split by adjacent sibling; see the note there for why it is
            # emitted beside the columns rather than inside one.
            st.markdown('<div class="picker-split-marker"></div>', unsafe_allow_html=True)
            names_pane, sugg_pane = st.columns(2, gap="medium")
            with names_pane:
                chosen = st.radio(
                    "Name match" if candidates else "No name matches found",
                    options,
                    index=name_index,
                    format_func=label_for,
                    captions=[caption_for(option) for option in options],
                    key=name_key,
                    on_change=clear_suggestion_pick,
                )
            with sugg_pane:
                sugg_pick = st.radio(
                    "Address-aware suggestion",
                    sugg_options,
                    index=sugg_index,
                    format_func=sugg_label_for,
                    captions=[sugg_by_option[option].reason for option in sugg_options],
                    key=sugg_key,
                    on_change=clear_name_pick,
                )
                for suggestion in unpickable:
                    st.caption(
                        f"{suggestion.name} — {suggestion.address or 'no address on file'} "
                        "(no registry ID on file, so it cannot be recorded here)"
                    )
        else:
            sugg_pick = None
            default_index = 0
            if restored in by_id:
                default_index = options.index(restored)
            elif not candidates:
                default_index = len(options) - 1

            if candidates:
                chosen = st.radio(
                    "Which business is this?",
                    options,
                    index=default_index,
                    format_func=label_for,
                    captions=[caption_for(option) for option in options],
                    key=name_key,
                )
            else:
                st.write("The tool found no candidates for this complaint.")
                chosen = "__none__"

        searched_id = ""
        searched_name = ""
        searched_address = ""
        if chosen == "__none__":
            name_col, address_col = st.columns(2)
            query = name_col.text_input(
                "Search the registry by name", key=f"search-{key}",
                placeholder="e.g. Compass Coffee",
            )
            address_query = address_col.text_input(
                "or by address", key=f"search-address-{key}",
                placeholder="e.g. 1535 7th St NW",
            )
            if query or address_query:
                hits = search_registry(query, address_query)
                if hits:
                    labels = {
                        entity_id: f"{name} — {address or 'no address on file'}"
                        for entity_id, name, address, _score in hits
                    }
                    picked = st.radio(
                        "Search results",
                        ["__skip__"] + list(labels),
                        format_func=lambda o: "None of these either" if o == "__skip__" else labels[o],
                        key=f"searchpick-{key}",
                    )
                    if picked != "__skip__":
                        searched_id = picked
                        match = next(h for h in hits if h[0] == picked)
                        searched_name, searched_address = match[1], match[2]
                else:
                    st.caption("Nothing in the registry comes close.")

        # The same reviewer-triggered expired-licence search single lookup
        # offers (ARCHITECTURE.md D8). Storefront rows only: a closed shop
        # licence is never a tenant's landlord. Its result is a lead to read,
        # not an option to record.
        if not residential_routed:
            render_expired_lane(row, key=f"queue-{key}")

        # After the evidence and the options, so the reviewer has read both
        # before the AI's answer.
        render_ai_suggestion(
            row, reference_df, key=f"queue-{key}",
            batch_id=getattr(store, "batch_id", None), reviewer=reviewer,
        )

        render_unified_candidates(row)

        with st.expander("What the tool wrote for this row"):
            st.dataframe(row.to_frame().T, hide_index=True, width="stretch")

    # Four ways in, one answer out. Residential parties retain their role and
    # provenance rather than being flattened into a storefront registry row.
    selected_role = ""
    selected_source = ""
    selected_source_record_id = ""
    selected_control_group_id = ""
    if residential_pick is not None:
        picked_residential = residential_by_option[residential_pick]
        selected_id = picked_residential.party_id
        selected_name = picked_residential.party_name
        selected_address = picked_residential.premise_address
        selected_role = picked_residential.party_role
        selected_source = picked_residential.source
        selected_source_record_id = picked_residential.source_record_id
        selected_control_group_id = picked_residential.control_group_id
    elif sugg_pick is not None:
        picked_suggestion = sugg_by_option[sugg_pick]
        selected_id = picked_suggestion.entity_id
        selected_name = picked_suggestion.name
        selected_address = picked_suggestion.address
    elif chosen == "__none__":
        selected_id, selected_name, selected_address = searched_id, searched_name, searched_address
    elif chosen is None:
        selected_id, selected_name, selected_address = "", "", ""
    else:
        selected_id = chosen
        selected_name = by_id[chosen].name
        selected_address = by_id[chosen].address

    with rail:
        # Empty by design: the sticky rule keys on this marker to find the
        # decision column and leave every other column alone.
        st.markdown('<div class="decision-rail-marker"></div>', unsafe_allow_html=True)

        st.markdown(
            f'<div class="rail-position">Row {cursor + 1} of {queue_len}</div>',
            unsafe_allow_html=True,
        )
        nav_prev, nav_next = st.columns(2)
        with nav_prev:
            if st.button("‹ Prev", disabled=cursor == 0, key=f"prev-{key}", width="stretch"):
                st.session_state.cursor = cursor - 1
                st.rerun()
        with nav_next:
            if st.button("Next ›", disabled=cursor >= queue_len - 1, key=f"next-{key}", width="stretch"):
                st.session_state.cursor = cursor + 1
                st.rerun()

        # The complaint, repeated here. This is the point of the whole pane:
        # the evidence column is long enough to scroll the complaint off the
        # top, and it is what the decision is about. The card labels are h3,
        # the section level under the complaint's h2; st.html rather than
        # st.markdown keeps Streamlit's anchor link off them.
        st.html(
            '<div class="rail-card">'
            '<h3 class="rail-label">Complaint says</h3>'
            f'<div class="rail-name">{_safe(row.get("entered_business_name") or "(no name given)")}</div>'
            f'<div class="rail-address">{_safe(row.get("entered_address") or "(no address given)")}</div>'
            "</div>",
        )

        # What Confirm would write, spelled out next to the button. The old
        # layout carried this by naming the business in the button label; the
        # rail is too narrow for a long name to survive that, so the card does
        # the same job with room to render the address as well.
        # A row decided earlier says so here, at the top of the rail, with its
        # Undo beside it. Below the buttons it fell under the fold, and the
        # empty "Will record" card read as though the row were undecided.
        if existing is not None:
            recorded_name = (
                f'<div class="rail-name">{_safe(existing.name)}</div>' if existing.name else ""
            )
            recorded_address = (
                f'<div class="rail-address">{_safe(existing.address)}</div>' if existing.address else ""
            )
            replacing = (
                '<div class="rail-address">Pick and confirm below to replace it.</div>'
                if selected_id
                else ""
            )
            st.html(
                '<div class="rail-card rail-card--recorded">'
                '<h3 class="rail-label">Recorded</h3>'
                f'<div class="rail-name">{_safe(ACTION_LABELS[existing.action])}</div>'
                f"{recorded_name}{recorded_address}{replacing}"
                "</div>",
            )
            if st.button("Undo this decision", key=f"undo-{key}", width="stretch"):
                store.clear(key)
                st.rerun()

        if selected_id:
            role_line = (
                f'<div class="rail-address">{_safe(plain_role(selected_role, capitalize=True))}</div>'
                if selected_role
                else ""
            )
            st.html(
                '<div class="rail-card rail-card--active">'
                '<h3 class="rail-label">Will record</h3>'
                f'<div class="rail-name">{_safe(selected_name)}</div>'
                f"{role_line}"
                f'<div class="rail-address">{_safe(selected_address or "no address on file")}</div>'
                "</div>",
            )
        elif existing is None:
            st.html(
                '<div class="rail-card rail-card--empty">'
                '<h3 class="rail-label">Will record</h3>'
                '<div class="rail-address">Nothing picked yet.</div>'
                "</div>",
            )

        note = st.text_input(
            "Note (optional)",
            value=existing.note if existing else "",
            key=f"note-{key}",
            placeholder="Anything the next person should know",
        )

        # Every decision button needs a reviewer name, because the store writes
        # it on the row and the audit log. require_reviewer says why under
        # Confirm when it is blank.
        named = bool(reviewer)
        disabled = not selected_id or not named
        label = "Confirm" if selected_id else "Confirm (pick one first)"
        buttons = st.container(key="decision-buttons")
        if buttons.button(label, type="primary", disabled=disabled, key=f"confirm-{key}", width="stretch"):
            # A branch pick is the reviewer supplying the answer on a row the
            # tool left blank -- same standing as a search hit, so: correct.
            action = ACTION_CORRECT if residential_pick is not None or sugg_pick is not None or chosen == "__none__" or (
                candidates and by_id.get(chosen) and by_id[chosen].source not in ("withheld", "matched")
            ) else ACTION_ACCEPT
            store.record(
                Decision(
                    row_key=key,
                    action=action,
                    entity_id=selected_id,
                    name=selected_name,
                    address=selected_address,
                    party_role=selected_role,
                    evidence_source=selected_source,
                    source_record_id=selected_source_record_id,
                    control_group_id=selected_control_group_id,
                    note=note,
                    reviewer=reviewer,
                )
            )
            advance()
            st.rerun()
        with buttons:
            require_reviewer(reviewer)

        none_action = (
            ACTION_UNRESOLVED
            if residential_routed
            else (
                ACTION_DISCARD
                if row["review_bucket"] == BUCKET_DISCARD
                else ACTION_UNRESOLVED
            )
        )
        if residential_routed:
            none_label = "No responsible party found"
        else:
            none_label = "Dismiss — not a business" if none_action == ACTION_DISCARD else "No match in registry"
        if buttons.button(none_label, key=f"nomatch-{key}", disabled=not named, width="stretch"):
            store.record(
                Decision(row_key=key, action=none_action, note=note, reviewer=reviewer)
            )
            advance()
            st.rerun()

        if buttons.button("Skip", key=f"skip-{key}", width="stretch"):
            advance()
            st.rerun()

        # Teach the nickname. Offered only where it can pay: the reviewer has
        # named an entity, and the tool did not already get there from what
        # was typed. An alias records a *name*, never the entity_id -- an
        # entity_id override would skip the fuzzy match and both address nets
        # that make a wrong alias safe to accept (src/reviewer_aliases.py).
        entered_name = plain_text(row.get("entered_business_name"))
        already_expanded = (
            expand_business_alias(entered_name) != entered_name if entered_name else False
        )
        if (nickname_teaching_enabled() and selected_id and entered_name and selected_name
                and not already_expanded):
            if normalize_name(entered_name) != normalize_name(selected_name):
                with st.expander("Teach this nickname", expanded=False):
                    st.caption(
                        "Next time someone types this nickname the tool will look "
                        "up the full name instead. It still has to match the "
                        "registry and agree with the address, so a wrong entry "
                        "here sends the row to review rather than resolving it."
                    )
                    alias_text = st.text_input(
                        "When a complaint says",
                        value=entered_name,
                        key=f"alias-from-{key}",
                        help="Matched on the opening words, so trim this to just "
                        "the nickname — a branch or street left on the end "
                        "narrows it to complaints that spell it the same way.",
                    )
                    canonical_text = st.text_input(
                        "look up",
                        value=selected_name,
                        key=f"alias-to-{key}",
                    )
                    if st.button("Save nickname", key=f"alias-save-{key}", width="stretch"):
                        try:
                            alias_store = reviewer_alias_store()
                            alias_store.add(
                                alias_text,
                                canonical_text,
                                reviewer=reviewer,
                                note=note,
                                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                source_row_key=key,
                            )
                        except ReviewerAliasError as error:
                            st.warning(str(error))
                        else:
                            # Install before the rerun so the re-run pipeline
                            # (whose cache key just changed with the store's
                            # fingerprint) sees the new entry on this pass.
                            install_reviewer_aliases(alias_store.as_table())
                            st.session_state.alias_toast = (
                                f"Saved: “{alias_text}” now looks up “{canonical_text}”."
                            )
                            st.rerun()

def advance():
    st.session_state.cursor = st.session_state.get("cursor", 0) + 1
