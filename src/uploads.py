"""Reading an uploaded complaints file."""

from io import BytesIO

import pandas as pd


def read_uploaded_csv(payload: bytes, source_name: str, **kwargs) -> pd.DataFrame:
    """Read an uploaded CSV, tolerating the cp1252 export habit of Excel on
    Windows (curly quotes, accented Latin-1 characters) that plain utf-8
    can't decode. Raises a ValueError naming the file instead of letting a
    UnicodeDecodeError reach the Streamlit page.

    Every cell is text and a blank cell is "", so complaint ID 00123 stays
    00123 rather than becoming the number 123.
    """
    kwargs.setdefault("dtype", str)
    kwargs.setdefault("keep_default_na", False)
    try:
        return pd.read_csv(BytesIO(payload), encoding="utf-8", **kwargs)
    except UnicodeDecodeError:
        try:
            return pd.read_csv(BytesIO(payload), encoding="cp1252", **kwargs)
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"{source_name} isn't in a text encoding this tool can read "
                "(tried UTF-8 and Windows-1252). Re-save it as a UTF-8 CSV "
                "and upload it again."
            ) from exc
