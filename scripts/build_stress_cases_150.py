import re

import pandas as pd
from collections import defaultdict

# Street-suffix variants, long form first. `perturb_address` takes whichever
# direction fires, so a row perturbs whether the registry spelled the suffix out
# or abbreviated it -- the registry does both (`1629 K ST NW` alongside
# `300 NEW JERSEY AVENUE NW`).
STREET_VARIANTS = [(r"\bSTREET\b", "ST"), (r"\bST\b", "Street")]
AVENUE_VARIANTS = [(r"\bAVENUE\b", "AVE"), (r"\bAVE\b", "Avenue")]
STREET_DOT_VARIANTS = [(r"\bSTREET\b", "St."), (r"\bST\b", "St.")]
QUADRANT_NW_VARIANTS = [(r"\bNORTHWEST\b", "NW"), (r"\bNW\b", "Northwest")]
SUFFIX_VARIANTS = STREET_VARIANTS + AVENUE_VARIANTS


def perturb_address(addr, variants):
    """Rewrite the first street token that matches, in whichever direction fits.

    A bare `str.replace("ST", "Street")` rewrites the substring, so
    `19 O STREET SW` became `19 O StreetREET SW` -- 10 rows of the v1 set were
    corrupted that way and tested nothing a consumer would ever type. Anchoring
    on word boundaries alone is not enough either: it silently no-ops on the
    addresses that already spell the suffix out, which produced 4 more rows that
    matched the registry byte-for-byte while labelled MEDIUM.

    Trying both directions and taking the first hit fixes both. A row with no
    matching suffix at all still comes out verbatim; that is harmless here
    because every section using this helper is labelled HIGH.
    """
    for pattern, replacement in variants:
        new = re.sub(pattern, replacement, addr, count=1, flags=re.IGNORECASE)
        if new != addr:
            return new
    return addr

ref_df = pd.read_csv('data/reference/dc_businesses.csv')
by_id = {r['entity_id']: r for _, r in ref_df.iterrows()}

cases = []

def add_case(cid, name, addr, expected_id, conf, cat):
    if expected_id:
        assert expected_id in by_id, f"Invalid entity ID {expected_id} in {cid}"
    cases.append({
        'case_id': cid,
        'entered_name': name,
        'entered_address': addr,
        'expected_entity_id': expected_id if expected_id else '',
        'expected_confidence': conf,
        'category': cat
    })

# --- No band quota. Each row carries what the system *should* output for it,
# not a band the set was trying to fill. The v1 quota of 40 MEDIUM is where most
# of this set's disagreements came from: MEDIUM is reachable by only three narrow
# routes, so a quota that size manufactured rows demanding a verdict the design
# does not produce. The thin MEDIUM population that remains is a real finding
# about the pipeline, not a defect in the set. See
# docs/tasks/STRESS_SET_DECISIONS.md. ---

# Section 1: High-Density Commercial Towers (30 rows)
# 1629 K St NW (Top building: 245 businesses)
k_st_bldgs = ref_df[ref_df['address_line1'].str.contains(r'^1629\s+K\s+ST\s+NW', case=False, regex=True, na=False)]
# 6 HIGH: Distinctive corporate tenant with full address
for i, (_, r) in enumerate(k_st_bldgs.iloc[:6].iterrows(), start=1):
    add_case(f"S10{i:02d}", r['registered_name'], "1629 K St NW", r['entity_id'], "HIGH", "commercial_tower_distinctive_high")

# 6 MEDIUM: Distinctive tenant with minor street typo
for i, (_, r) in enumerate(k_st_bldgs.iloc[6:12].iterrows(), start=7):
    # A suite the registry does not record is neutral -- directory suite coverage
    # is irregular (2,331 of 18,048 rows carry one; 37 of the 245 at 1629 K ST NW).
    # S1009 is the exception: its registry row records STE 300, so an entered
    # Suite 400 is a real contradiction and stays MEDIUM.
    conf = "MEDIUM" if f"S10{i:02d}" == "S1009" else "HIGH"
    add_case(f"S10{i:02d}", r['registered_name'], "1629 K Street Northwest Suite 400", r['entity_id'], conf, "commercial_tower_suite_noise")

# 6 REVIEW: Ambiguous / generic tenant names at 1629 K St NW without suite number
for i, (_, r) in enumerate(k_st_bldgs.iloc[12:18].iterrows(), start=13):
    tok = r['registered_name'].split()[0]
    add_case(f"S10{i:02d}", f"{tok} Consulting Group", "1629 K St NW", "", "REVIEW", "commercial_tower_dense_ambiguous_review")

# 80 M St SE (52 businesses) - 4 HIGH, 2 MEDIUM, 2 REVIEW
m_st_se = ref_df[ref_df['address_line1'].str.contains(r'^80\s+M\s+ST\s+SE', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(m_st_se.iloc[:4].iterrows(), start=19):
    add_case(f"S10{i:02d}", r['registered_name'], "80 M St SE", r['entity_id'], "HIGH", "commercial_tower_se_high")
for i, (_, r) in enumerate(m_st_se.iloc[4:6].iterrows(), start=23):
    add_case(f"S10{i:02d}", r['registered_name'].lower(), "80 M Street Southeast", r['entity_id'], "HIGH", "commercial_tower_se_address_variant")
for i, (_, r) in enumerate(m_st_se.iloc[6:8].iterrows(), start=25):
    tok = r['registered_name'].split()[0]
    add_case(f"S10{i:02d}", f"{tok} Associates", "80 M St SE", "", "REVIEW", "commercial_tower_se_review")

# 1140 3rd St NE (49 businesses) - 2 HIGH, 2 MEDIUM
third_ne = ref_df[ref_df['address_line1'].str.contains(r'^1140\s+3RD\s+ST\s+NE', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(third_ne.iloc[:2].iterrows(), start=27):
    add_case(f"S10{i:02d}", r['registered_name'], "1140 3rd St NE", r['entity_id'], "HIGH", "commercial_tower_ne_high")
for i, (_, r) in enumerate(third_ne.iloc[2:4].iterrows(), start=29):
    add_case(f"S10{i:02d}", r['registered_name'], "1140 3rd Street Northeast", r['entity_id'], "HIGH", "commercial_tower_ne_address_variant")

print(f"Commercial Towers: {len(cases)} rows.")

# Section 2: Equal 4-Quadrant Balance (36 rows: SE, SW, NE, NW)
# SW Businesses (10 rows: 4 HIGH, 4 MEDIUM, 2 REVIEW)
sw_df = ref_df[ref_df['address_line1'].str.contains(r'\bSW\b', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(sw_df.iloc[:4].iterrows(), start=31):
    add_case(f"S10{i:02d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "geographic_sw_high")
for i, (_, r) in enumerate(sw_df.iloc[4:8].iterrows(), start=35):
    add_case(f"S10{i:02d}", r['registered_name'], perturb_address(r['address_line1'], STREET_VARIANTS), r['entity_id'], "HIGH", "geographic_sw_address_variant")
for i, (_, r) in enumerate(sw_df.iloc[8:10].iterrows(), start=39):
    add_case(f"S10{i:02d}", r['registered_name'].split()[0], "Southwest DC", "", "REVIEW", "geographic_sw_review")

# SE Businesses (10 rows: 4 HIGH, 4 MEDIUM, 2 REVIEW)
se_df = ref_df[ref_df['address_line1'].str.contains(r'\bSE\b', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(se_df.iloc[:4].iterrows(), start=41):
    add_case(f"S10{i:02d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "geographic_se_high")
for i, (_, r) in enumerate(se_df.iloc[4:8].iterrows(), start=45):
    add_case(f"S10{i:02d}", r['registered_name'], perturb_address(r['address_line1'], AVENUE_VARIANTS), r['entity_id'], "HIGH", "geographic_se_address_variant")
for i, (_, r) in enumerate(se_df.iloc[8:10].iterrows(), start=49):
    add_case(f"S10{i:02d}", r['registered_name'].split()[0], "Southeast DC", "", "REVIEW", "geographic_se_review")

# NE Businesses (10 rows: 4 HIGH, 4 MEDIUM, 2 REVIEW)
ne_df = ref_df[ref_df['address_line1'].str.contains(r'\bNE\b', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(ne_df.iloc[:4].iterrows(), start=51):
    add_case(f"S10{i:02d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "geographic_ne_high")
for i, (_, r) in enumerate(ne_df.iloc[4:8].iterrows(), start=55):
    add_case(f"S10{i:02d}", r['registered_name'], perturb_address(r['address_line1'], STREET_DOT_VARIANTS), r['entity_id'], "HIGH", "geographic_ne_address_variant")
for i, (_, r) in enumerate(ne_df.iloc[8:10].iterrows(), start=59):
    add_case(f"S10{i:02d}", r['registered_name'].split()[0], "Northeast DC", "", "REVIEW", "geographic_ne_review")

# NW Businesses (6 rows: 3 HIGH, 3 MEDIUM)
nw_df = ref_df[ref_df['address_line1'].str.contains(r'\bNW\b', case=False, regex=True, na=False)]
for i, (_, r) in enumerate(nw_df.iloc[100:103].iterrows(), start=61):
    add_case(f"S10{i:02d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "geographic_nw_high")
for i, (_, r) in enumerate(nw_df.iloc[103:106].iterrows(), start=64):
    add_case(f"S10{i:02d}", r['registered_name'], perturb_address(r['address_line1'], QUADRANT_NW_VARIANTS), r['entity_id'], "HIGH", "geographic_nw_address_variant")

print(f"Geographic + Commercial: {len(cases)} rows.")

# Section 3: Multilingual & Minority-Owned Storefronts (24 rows: 8 HIGH, 10 MEDIUM, 6 REVIEW)
multi_patterns = ['taqueria', 'mercado', 'injer', 'habesha', 'ethiopian', 'lavanderia', 'pupuseria', 'caribe', 'thai', 'pho', 'cantina', 'bodega', 'afro', 'jamaica', 'salvadore']
multi_df = ref_df[ref_df['registered_name'].str.contains('|'.join(multi_patterns), case=False, regex=True, na=False)]

# 8 HIGH: Distinctive ethnic storefront with clean address
for i, (_, r) in enumerate(multi_df.iloc[:8].iterrows(), start=67):
    add_case(f"S10{i:02d}" if i < 100 else f"S{i:03d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "multilingual_minority_high")

# 10 MEDIUM: Conversational phrasing or minor address error
for i, (_, r) in enumerate(multi_df.iloc[8:18].iterrows(), start=75):
    add_case(f"S10{i:02d}" if i < 100 else f"S{i:03d}", "the " + r['registered_name'].lower(), r['address_line1'], r['entity_id'], "HIGH", "multilingual_conversational_name")

# 6 REVIEW: Bare ethnic trade words with missing address
for i, (_, r) in enumerate(multi_df.iloc[18:24].iterrows(), start=85):
    # A bare trade word plus a neighbourhood is not a safe link to any business.
    # S1086 ("HI") and S1088 ("ETHIOPIAN") are category words with several
    # indistinguishable candidates and no street address, so they are NO_MATCH;
    # the remaining four carry enough name to be worth a human look.
    cid = f"S10{i:02d}" if i < 100 else f"S{i:03d}"
    add_case(cid, r['registered_name'].split()[0], "Columbia Heights / Adams Morgan", "",
             "NO_MATCH" if cid in ("S1086", "S1088") else "REVIEW", "multilingual_bare_trade_word")

print(f"After Multilingual: {len(cases)} rows.")

# Section 4: Multi-Storefront Retail Chains (30 rows: 8 HIGH, 7 MEDIUM, 15 REVIEW)
chains = ['CVS', 'STARBUCKS', 'SWEETGREEN', 'TATTE', 'CHIPOTLE', 'GIANT', 'SAFEWAY', 'POTBELLY', 'DUNKIN', 'SUBWAY']
chain_df = ref_df[ref_df['registered_name'].str.contains(r'\b(' + '|'.join(chains) + r')\b', case=False, regex=True, na=False)]

# 8 HIGH: Multi-location chain with exact address
for i, (_, r) in enumerate(chain_df.iloc[:8].iterrows(), start=91):
    add_case(f"S10{i:02d}" if i < 100 else f"S{i:03d}", r['registered_name'], r['address_line1'], r['entity_id'], "HIGH", "chain_exact_address_high")

# 7 MEDIUM: Chain with minor street suffix/typo
for i, (_, r) in enumerate(chain_df.iloc[8:15].iterrows(), start=99):
    addr_var = perturb_address(r['address_line1'], SUFFIX_VARIANTS)
    add_case(f"S{i:03d}", r['registered_name'], addr_var, r['entity_id'], "HIGH", "chain_address_variant")

# 15 REVIEW: Unnumbered chain complaints with missing/bare address
chain_names = ['CVS Pharmacy', 'Starbucks Coffee', 'Sweetgreen', 'Tatte Bakery', 'Chipotle Mexican Grill',
               'Giant Food', 'Safeway Grocery', 'Potbelly Sandwich', 'Dunkin Donuts', 'Subway',
               'CVS Store', 'Starbucks Store', 'Tatte Cafe', 'Sweetgreen Salads', 'Chipotle']
for i, cname in enumerate(chain_names, start=106):
    add_case(f"S{i:03d}", cname, "Washington DC", "", "REVIEW", "chain_bare_brand_no_address_review")

print(f"After Chains: {len(cases)} rows.")

# Section 5: Same-Premise Dual License Pairs (10 rows: 6 HIGH, 4 REVIEW)
# Find pairs of distinct businesses at the exact same physical address
addr_groups = ref_df.groupby('address_line1').filter(lambda g: len(g) >= 2)
seen_addrs = set()
dual_cases = []
for addr, group in addr_groups.groupby('address_line1'):
    if len(group) == 2 and addr not in seen_addrs:
        seen_addrs.add(addr)
        dual_cases.append((group.iloc[0], group.iloc[1]))
        if len(dual_cases) >= 5:
            break

# 6 HIGH: Target specific distinct business at shared premise with exact name
for idx, (r1, r2) in enumerate(dual_cases[:3], start=121):
    # An exact name at a shared premise should resolve HIGH -- unless the shared
    # address is unusable. S121/S124 sit at the registry string "0 SE", which
    # carries no house number and no street, so the pipeline cannot corroborate
    # the premise and REVIEW is the correct output, not a defect.
    conf = "HIGH" if len(str(r1['address_line1']).split()) >= 3 else "REVIEW"
    add_case(f"S{idx:03d}", r1['registered_name'], r1['address_line1'], r1['entity_id'], conf, "dual_license_distinct")
    add_case(f"S{idx+3:03d}", r2['registered_name'], r2['address_line1'], r2['entity_id'], conf, "dual_license_distinct")

# 4 REVIEW: Address given with generic word matching both entities
for idx, (r1, r2) in enumerate(dual_cases[3:5], start=127):
    add_case(f"S{idx:03d}", "The Management Group", r1['address_line1'], "", "REVIEW", "dual_license_ambiguous_tie_review")
    add_case(f"S{idx+2:03d}", "Commercial Enterprises", r2['address_line1'], "", "REVIEW", "dual_license_ambiguous_tie_review")

print(f"After Dual Licenses: {len(cases)} rows.")

# Section 6: True Negatives / NO_MATCH (20 rows: All NO_MATCH)
no_match_data = [
    # 8 Residential rental housing CTR complaints excluded from registry
    ("Park Crest Apartments LLC", "2075 Park Rd NW Apt 402", "no_match_residential_rental_housing_excluded"),
    ("Woodner Apartments Tenant Mgmt", "4801 16th St NW", "no_match_residential_rental_housing_excluded"),
    ("Colchester Residential Leasing", "1435 N St NW Unit 12", "no_match_residential_rental_housing_excluded"),
    ("Unlicensed Private Landlord Rental", "1200 Florida Ave NE Apt 3", "no_match_residential_rental_housing_excluded"),
    ("Capitol Hill Residential Flat 301", "300 Constitution Ave NE", "no_match_residential_rental_housing_excluded"),
    ("Columbia Heights Tenant Property", "1400 Irving St NW Apt 501", "no_match_residential_rental_housing_excluded"),
    ("Dupont Circle Apartment Rentals", "1500 20th St NW Unit 4B", "no_match_residential_rental_housing_excluded"),
    ("Anacostia Residential Housing LLC", "2100 Martin Luther King Jr Ave SE", "no_match_residential_rental_housing_excluded"),
    # 8 Out-of-District Virginia & Maryland businesses
    ("Fairfax Towing & Recovery Inc", "8400 Lee Hwy, Fairfax VA", "no_match_out_of_district_virginia"),
    ("Arlington Law Associates PC", "2111 Wilson Blvd, Arlington VA", "no_match_out_of_district_virginia"),
    ("Alexandria Seafood Market", "100 King St, Alexandria VA", "no_match_out_of_district_virginia"),
    ("McLean Financial Advisory LLC", "1400 Old Chain Bridge Rd, McLean VA", "no_match_out_of_district_virginia"),
    ("Silver Spring Auto Body Shop", "8120 Georgia Ave, Silver Spring MD", "no_match_out_of_district_maryland"),
    ("Bethesda Bagels MD Branch", "4819 Bethesda Ave, Bethesda MD", "no_match_out_of_district_maryland"),
    ("Chevy Chase Legal Partners", "5400 Wisconsin Ave, Chevy Chase MD", "no_match_out_of_district_maryland"),
    ("Hyattsville Automotive Services", "3500 East West Hwy, Hyattsville MD", "no_match_out_of_district_maryland"),
    # 4 Pure Gibberish & Unlocated Web complaints
    ("asdfkjh qwerty enterprise", "9999 Unknown Blvd NW", "no_match_gibberish_junk"),
    ("Invalid Nonexistent Biz 123", "000 Zero St SE", "no_match_gibberish_junk"),
    ("Random Internet Online Seller", "Online Purchase / No Physical Premise", "no_match_unlocated_web_complaint"),
    ("Fake Web Merchant Anonymous", "Internet Transaction / No Address Provided", "no_match_unlocated_web_complaint"),
]

for i, (nm, ad, cat) in enumerate(no_match_data, start=131):
    # S132 is not a true negative. "Woodner Apartments Tenant Mgmt" at
    # 4801 16th St NW is WOODNER APARTMENTS (Bef91ed1ab626, 3636 16TH ST NW):
    # same name, same street, different house number. That is a conflict a human
    # should see, so MEDIUM against that entity -- not NO_MATCH. The assert in
    # add_case will fail loudly if the id ever leaves the registry.
    if f"S{i:03d}" == "S132":
        add_case("S132", nm, ad, "Bef91ed1ab626", "MEDIUM", "same_street_house_number_conflict")
    else:
        add_case(f"S{i:03d}", nm, ad, "", "NO_MATCH", cat)

print(f"Total Constructed Cases: {len(cases)} rows.")
assert len(cases) == 150, f"Expected 150 rows, got {len(cases)}"

# The v1 defect, encoded so it cannot come back silently: a substring replace
# left `StreetREET`, `AvenueNUE`, `St.REET` -- a lowercase tail butting straight
# into the uppercase remainder of the word it was spliced into.
mangled = [c['case_id'] for c in cases
           if re.search(r"[a-z]\.?[A-Z]{2,}", c['entered_address'])]
assert not mangled, f"Mangled addresses emitted for {mangled}"

df_out = pd.DataFrame(cases)
df_out.to_csv('data/synthetic/eval_stress_cases_v1_150.csv', index=False)
print("Successfully generated balanced data/synthetic/eval_stress_cases_v1_150.csv with exactly 150 rows!")
