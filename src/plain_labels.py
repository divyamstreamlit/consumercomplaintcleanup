"""Plain-English labels for the housing and contact evidence a reviewer reads.

Pure text helpers with no Streamlit import, shared by the reviewer app, the
residential evidence step (src/residential_evidence.py) and anything else that
names a record source or a party role in words.
"""

import pandas as pd

from src import llm_review


def plain_text(value) -> str:
    """A cell's text, with pandas' missing values read as empty rather than "nan".

    src/review.py's `_text` does the same for the review module; this copy is
    public so the reviewer UI can share it without importing a private name.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


_ROLE_LABELS = {
    "property_owner": "property owner",
    "property_manager": "property manager",
    "registered_agent": "registered agent",
    "housing_licensee": "housing business licensee",
    "owner": "owner of record",
    "unit_owner": "condominium unit owner",
}

# Source tags that reach the reviewer as stored in the contact reference
# (data/reference/dc_businesses_contacts.csv). The residential tags are glossed
# by llm_review.SOURCE_GLOSS, so the app and the AI prompt name them alike.
_CONTACT_SOURCE_LABELS = {
    "BBL": "DC business licence record",
    "DSLBD": "DC Department of Small and Local Business Development record",
}


def plain_role(role, capitalize: bool = False) -> str:
    """A housing party's role in words: "property_owner" reads "property owner".

    Roles outside the known set fall back to the stored tag with underscores
    read as spaces, so a new role still reads as words rather than as a code.
    """
    text = plain_text(role)
    label = _ROLE_LABELS.get(text, text.replace("_", " "))
    return label[:1].upper() + label[1:] if capitalize else label


def plain_source(source) -> str:
    """The record source in words: "dc_otr_itspe" reads "DC Office of Tax and
    Revenue owner of record". An unknown tag is shown as stored."""
    text = plain_text(source)
    return llm_review.SOURCE_GLOSS.get(text) or _CONTACT_SOURCE_LABELS.get(text, text)


def plain_evidence(tier) -> str:
    """An evidence tier as a phrase: "strong" reads "strong evidence"."""
    text = plain_text(tier).lower()
    return f"{text} evidence" if text else ""
