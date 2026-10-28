"""Which registry rows are housing licences, read from business_type.

BBL's BUSINESSACTIVITY becomes business_type, so a housing licence is
recognisable without a new column. scripts/bbl_activity.py builds its lanes
from the same set.
"""
import pandas as pd

HOUSING_ACTIVITIES = frozenset({
    'Apartment',
    'Bed and Breakfast',
    'Boarding House',
    'Cooperative Association',
    'Hotel',
    'Inn And Motel',
    'Inn and Motel',
    'One Family Rental',
    'Rooming House',
    'Short Term Rental',
    'Short Term Vacation Rental Exemption',
    'Two Family Rental',
    'Vacation Rental',
})


def storefront_rows(reference_df: pd.DataFrame) -> pd.DataFrame:
    """The rows that are not housing licences.

    A registry with no business_type column, or one made only of housing,
    comes back whole, so fixtures and the residential lane keep their counts.
    """
    if "business_type" not in reference_df.columns:
        return reference_df
    housing = reference_df["business_type"].fillna("").astype(str).str.strip().isin(HOUSING_ACTIVITIES)
    if housing.all():
        return reference_df
    return reference_df[~housing]
