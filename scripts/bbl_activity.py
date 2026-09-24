"""Shared BBL activity classification, reviewed against July/September 2026.

Subtype disappeared in September. Unknown activities stop the build; blank
activities are explicitly quarantined from both lanes with a row-count warning.
CATEGORYSERVICETYPE is a diagnostic cross-check, never a classification input.
"""
import warnings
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

NONHOUSING_ACTIVITIES = frozenset({
    'Ambulance',
    'Asbestos Abatement Business',
    'Asbestos Business',
    'Athletic Exhibition',
    'Auction Sale',
    'Auction Sale DPW MPD',
    'Auction Sales',
    'Auction Sales (DC)',
    'Auction Sales Temporary',
    'Auctioneer',
    'Auctioneer (DC)',
    'Auctioneer DC',
    'Auctioneer Temporary',
    'Auto Rental',
    'Auto Wash',
    'Automobile Repossessor',
    'Automobile Repossessor - Bus',
    'Automobile Repossessor - Business',
    'Bakery',
    'Barber Chair',
    'Barber Shop',
    'Beauty Booth',
    'Beauty Shop',
    'Beauty Shop (Braiding)',
    'Beauty Shop (Electrology)',
    'Beauty Shop (Esthetics)',
    'Beauty Shop (Nails)',
    'Beauty Shop Braiding',
    'Beauty Shop Electrology',
    'Beauty Shop Esthetics',
    'Beauty Shop Nails',
    'Billiard Parlor',
    'Bowling Alley',
    'Bulk Fuel Above Ground Tank',
    'Bulk Fuel Storage Plant',
    'Candy Manufacturer',
    'Candy Manufacturing',
    'Carnival and Fair',
    'Caterers',
    'Charitable Exempt',
    'Charitable Solicitation',
    'Cigarette Retail',
    'Cigarette Sales (Retail)',
    'Cigarette Sales (Wholesale)',
    'Cigarette Wholesale',
    'Circus',
    'Commission Merchant Food',
    'Consumer Goods (Auto Repair)',
    'Consumer Goods (Elect Repair)',
    'Consumer Goods (Electronic Repair)',
    'Delicatessen',
    'Detective Agency',
    'Driving School',
    'Dry Cleaner',
    'Dry Cleaners',
    'Employer Paid Personnel Serv',
    'Employer Paid Personnel Service',
    'Employer-Paid Personnel Service',
    'Employment Agency',
    'Employment Counseling',
    "Farmer's Market Manager License",
    'Firework Sales (Temporary)',
    'Fireworks Sales',
    'Fireworks Sales (Retail)',
    'Fireworks Sales (Wholesale)',
    'Fireworks Sales Temp',
    'Fireworks Wholesale',
    'Flammable Materials Sales',
    'Food Products',
    'Food Vending Machine',
    'Funeral Establishment',
    'Gasoline Dealer',
    'Gen Contr-Construction Mngr',
    'Gen Contr/Construction Mngr',
    'General Business',
    'General Business Licenses',
    'General Contractor/Construction Manager (A, B, C,',
    'Grocery Store',
    'Health Spa',
    'Health Spa Sales',
    'Home Improvement Contractor',
    'Home Improvement Salesman',
    'Home Improvement Salesperson',
    'Horse Drawn Carriage Trade',
    'Horse-Drawn Carriage',
    'Ice Cream Manufacture',
    'Ice Cream Manufacturer',
    'Kerosene',
    'Kerosene Sales',
    'Marine Food Product (Retail)',
    'Marine Food Product (Wholesale)',
    'Marine Food Product Wholesale',
    'Marine Food Retail',
    'Massage Establishment',
    'Mattress Sale',
    'Mattress Sales',
    'Mattress Storage',
    'Mechanical Amusement Machine',
    'Mobile Delicatessen',
    'Motion Picture Theatre',
    'Motor Vehicle Dealer',
    'Motor Vehicle Reinsp. Station',
    'Motor Vehicle Reinspector',
    'Motor Vehicle Salesman',
    'Motor Vehicle Salesperson',
    'Movie Theater',
    'Moving And Storage',
    'Moving and Storage',
    'New and Used Tire Dealer',
    'Outdoor Signs',
    'Parking Facility',
    'Parking Facility Attendant',
    'Patent Medicine',
    'Pawnbroker',
    'Pawnbrokers',
    'Pesticide Applicator',
    'Pesticide Operator',
    'Pesticide Public Applicator',
    'Pesticide Public Operator',
    'Pet Shop',
    'Power Laundry',
    'Public Hall',
    'Public School Cafeteria',
    'Pyroxylin',
    'Restaurant',
    'School Cafeteria',
    'School Cafeteria (DC)',
    'Secondhand Dealer (Class A)',
    'Secondhand Dealer (Class B)',
    'Secondhand Dealer (Class C)',
    'Secondhand Dealers (A)',
    'Secondhand Dealers (B)',
    'Secondhand Dealers (C)',
    'Secondhand Dealers (Temp)',
    'Security Agency',
    'Security Agency (Firm)',
    'Security Agent (Person)',
    'Security Alarm Agent',
    'Security Alarm Dealer',
    'Skating Rink',
    'Solicitor',
    'Solid Waste Collection',
    'Solid Waste Collector',
    'Solid Waste Facility',
    'Solid Waste Vehicle',
    'Solvent Sales',
    'Special Event',
    'Special Events',
    'Street Vending Business',
    'Swimming Pool',
    'Swimming Pool (DC)',
    'Swimming Pool DC',
    'Theater (Live)',
    'Tour Guide',
    'Tow Truck',
    'Tow Truck Business',
    'Tow Truck Storage Lot',
    'Used Car Buyer Seller',
    'Used Car Lot',
    'Used Car Seller Only',
    'Valet Parking',
    'Varsol Sales',
})

def classify_activities(activities: pd.Series, *, strict: bool = True) -> pd.Series:
    """Return housing/storefront/quarantine; reject unreviewed nonblank values.

    `strict=False` quarantines unreviewed activities instead of raising. Only a
    probe build sets it: an unreviewed activity must never reach the shipped
    registry as an unexamined storefront.
    """
    values = activities.fillna("").str.strip()
    unknown = sorted(set(values) - HOUSING_ACTIVITIES - NONHOUSING_ACTIVITIES - {""})
    if unknown and strict:
        raise ValueError(f"Unclassified BUSINESSACTIVITY values: {unknown}")
    blank = values.eq("")
    if blank.any():
        warnings.warn(
            f"Quarantined {int(blank.sum())} rows with blank BUSINESSACTIVITY from both lanes",
            UserWarning, stacklevel=2,
        )
    result = pd.Series("storefront", index=values.index)
    result.loc[values.isin(HOUSING_ACTIVITIES)] = "housing"
    result.loc[blank] = "quarantine"
    if unknown:
        unreviewed = values.isin(unknown)
        warnings.warn(
            f"Quarantined {int(unreviewed.sum())} rows across {len(unknown)} "
            f"unreviewed BUSINESSACTIVITY values: {unknown[:10]}",
            UserWarning, stacklevel=2,
        )
        result.loc[unreviewed] = "quarantine"
    return result


#: The shipped registry's status filter. Widening it is an experiment, never a
#: default: ROADMAP item 3 measured the cost on 2026-07-28 and again on
#: 2026-09-17 (EVAL_ARCHIVE.md), and accuracy fell monotonically as the registry grew.
DEFAULT_STATUSES = ("Active",)


def active_business_lanes(frame: pd.DataFrame, statuses=DEFAULT_STATUSES) -> pd.Series:
    """Classify only eligible licences; irrelevant inactive rows cannot block a build.

    `statuses` widens the LICENSESTATUS filter for measurement runs. Callers that
    pass anything other than DEFAULT_STATUSES are building a probe registry, not
    the shipped one.
    """
    wanted = frozenset(s.strip() for s in statuses)
    eligible = (frame["LICENSESTATUS"].str.strip().isin(wanted)
                & frame["LICENSETYPE"].str.strip().eq("Business License"))
    result = pd.Series("ineligible", index=frame.index)
    result.loc[eligible] = classify_activities(
        frame.loc[eligible, "BUSINESSACTIVITY"], strict=(wanted == frozenset(DEFAULT_STATUSES))
    )
    return result
