"""Activity governs both lanes even when subtype is absent or contradictory."""
import pandas as pd
import pytest
from scripts import build_reference_from_bbl as storefront
from scripts import build_residential_reference as residential


def source(tmp_path, activities, *, subtype=None):
    rows = []
    for i, activity in enumerate(activities):
        row = dict(CUSTOMERNUMBER=str(1000 + i),
                   LICENSESTATUS='Active', LICENSETYPE='Business License',
                   BUSINESSACTIVITY=activity, ENTITYNAME=f'Example {i}',
                   ENTITYTRADENAME=f'Example {i}',
                   PREMISEADDRESS=f'{100+i} Main St NW, Washington, DC, 20001')
        if subtype is not None:
            row['LICENSESUBTYPE'] = subtype
        rows.append(row)
    path = tmp_path / 'bbl.csv'
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


@pytest.mark.parametrize('builder', ['storefront', 'residential'])
def test_activity_splits_lanes_without_subtype(tmp_path, builder):
    path = source(tmp_path, ['Apartment', 'Restaurant', 'Hotel', 'General Business'])
    if builder == 'storefront':
        result = storefront.load_bbl_storefronts(path)
        assert result.registered_name.tolist() == ['Example 1', 'Example 3']
        assert result.business_type.tolist() == ['Restaurant', 'General Business']
    else:
        result, stats = residential.build_residential_reference(path)
        assert result.party_name.tolist() == ['Example 0', 'Example 2']
        assert stats['active_housing_license_rows'] == 2


@pytest.mark.parametrize('builder', ['storefront', 'residential'])
def test_unknown_activity_stops_build_and_names_value(tmp_path, builder):
    path = source(tmp_path, ['New Unreviewed Rental'], subtype='General Business')
    build = storefront.load_bbl_storefronts if builder == 'storefront' else residential.build_residential_reference
    with pytest.raises(ValueError, match='New Unreviewed Rental'):
        build(path)


@pytest.mark.parametrize('builder', ['storefront', 'residential'])
def test_blank_activity_is_reported_and_in_neither_lane(tmp_path, builder):
    path = source(tmp_path, ['', 'Apartment', 'Restaurant'], subtype='Housing: Residential')
    build = storefront.load_bbl_storefronts if builder == 'storefront' else residential.build_residential_reference
    with pytest.warns(UserWarning, match='1.*blank BUSINESSACTIVITY'):
        result = build(path)
    frame = result if builder == 'storefront' else result[0]
    assert len(frame) == 1


@pytest.mark.parametrize('parse', [storefront.parse_premise_address, residential.parse_premise_address])
def test_july_zip_plus_four_control(parse):
    """Intentional old-code passing control; housing work does not change parsing."""
    assert parse('100 Main St NW, Washington, DC, 20001-1234') == ('100 Main St NW', 'Washington', 'DC', '20001')


@pytest.mark.parametrize('parse', [storefront.parse_premise_address, residential.parse_premise_address])
def test_september_country_suffix_preserves_zip_and_unit(parse):
    """September adds a country token; retain the existing ZIP and unit parser."""
    july = '100 Main St NW, Apt 2, Washington, DC, 20001-1234'
    expected = parse(july)
    assert expected is not None
    assert parse(july + ', USA') == expected
    assert parse('100 Main St NW, Washington, DC, 200019, USA') is None
    assert parse('100 Main St NW, Washington, DC, 20001, CANADA') is None
