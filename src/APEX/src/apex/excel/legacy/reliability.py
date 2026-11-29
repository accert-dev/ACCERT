import os
import xlsxwriter

filename = os.environ.get('APEX_RELIABILITY_OUT',
                          'reliability_calculator_v0.xlsx')
workbook = xlsxwriter.Workbook(filename)

# --- CONFIGURATION VARIABLES ---
project_duration_years = 20
num_months = project_duration_years * 12
MAX_FAIL_STATES = 15

# Parameters whose Active Value cell accepts EITHER a dropdown pick
# OR a user-typed manual value. The dropdown stays for convenience;
# manual entry is permitted via warning-level data validation (Excel
# will prompt "value not in list, keep anyway?" — clicking Yes accepts
# the manual value).
# Nuclear Role stays under strict validation because it is a text
# field consumed by downstream IF() formulas — a typo would silently
# break every calc.
MANUAL_ENTRY_ALLOWED = {
    'Target Reliability',
    'Grid Reliability',
    'Peak Demand (MW)',
    'Reactor Size (MW)',
    'Refueling Cycle (Months)',
    'Refueling Duration (Mo)',
    'Nuc Forced Outage Rate',
    'Grid Import Capacity (MW)',
    'Diesel Total Capacity (MW)',
    'Diesel Fail to Start',
    'Project Duration (Years)',
    'Commissioning Interval (Mo)',
    'First Nuclear Start Year',
    'Starting Nuclear Batch',
}

# --- FORMATS ---
header_fmt = workbook.add_format({
    'bold': True, 'bg_color': '#4F81BD', 'font_color': 'white',
    'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True
})
input_active_fmt = workbook.add_format({
    'bg_color': '#FFFFCC', 'border': 1, 'bold': True
})
input_label_fmt = workbook.add_format({
    'bg_color': '#DCE6F1', 'border': 1, 'bold': True
})
desc_fmt = workbook.add_format({
    'bg_color': '#F2F2F2', 'border': 1, 'italic': True,
    'font_size': 9, 'text_wrap': True, 'valign': 'vcenter'
})
default_val_fmt = workbook.add_format({
    'bg_color': '#E4DFEC', 'border': 1, 'font_color': '#595959'
})
selectable_fmt = workbook.add_format({
    'bg_color': '#FFFFFF', 'border': 1, 'font_color': '#808080'
})

# Value formats
pct_fmt = workbook.add_format({'num_format': '0.0000%'})
pct_1_fmt = workbook.add_format({'num_format': '0.0%'})
num_fmt = workbook.add_format({'num_format': '#,##0'})

# Output formats
output_label_fmt = workbook.add_format({
    'bg_color': '#EBF1DE', 'border': 1, 'bold': True
})
output_val_fmt_res = workbook.add_format({
    'bg_color': '#FFFFFF', 'border': 1, 'bold': True, 'align': 'center'
})
output_val_fmt_num = workbook.add_format({
    'bg_color': '#FFFFFF', 'border': 1, 'bold': True,
    'align': 'center', 'num_format': '#,##0'
})
# High precision for reliability near 100%
output_val_fmt_pct = workbook.add_format({
    'bg_color': '#FFFFFF', 'border': 1, 'bold': True,
    'align': 'center', 'num_format': '0.0000000%'
})
output_val_fmt_sci = workbook.add_format({
    'bg_color': '#FFFFFF', 'border': 1, 'bold': True,
    'align': 'center', 'num_format': '0.00E+00'
})

calc_header_fmt = workbook.add_format({
    'bold': True, 'bg_color': '#BFBFBF', 'border': 1,
    'align': 'center', 'text_wrap': True
})
calc_row_fmt = workbook.add_format({'border': 1, 'align': 'center'})
calc_pct_fmt = workbook.add_format({'border': 1, 'num_format': '0.0000%'})
calc_avail_fmt = workbook.add_format({'border': 1, 'num_format': '0%'})
# High precision for reliability
calc_rel_fmt = workbook.add_format({'border': 1, 'num_format': '0.00000000%'})
calc_dec_year_fmt = workbook.add_format({'border': 1, 'num_format': '0.00'})
# Scientific notation for P(Sys Fail)
calc_sci_fmt = workbook.add_format({'border': 1, 'num_format': '0.00E+00'})


# =============================================================================
# HELPER: Build the scaled backup-failure formula
# =============================================================================
def build_scaled_backup_formula(
    active_units_ref: str,
    base_needed_ref: str,
    size_ref: str,
    grid_cap_ref: str,
    grid_rel_ref: str,
    dies_cap_ref: str,
    dies_fail_ref: str,
    nuc_for_ref: str,
    max_k: int = MAX_FAIL_STATES,
) -> str:
    """
    Return an Excel formula string that computes:

        P(system fail) = SUM over k=0..min(active, max_k) of
            Binom_PMF(k, active, FOR) * P_backup_fail(deficit(k))

    where:
        deficit(k) = MAX(0, base_needed - (active - k)) * reactor_size

    P_backup_fail(deficit) branch logic:
        - deficit <= 0                      -> 0
            No shortfall; backup not needed.
        - deficit <= MIN(grid_cap, dies_cap) -> (1 - grid_rel) * dies_fail
            Either source alone covers (OR-redundancy).
            Backup fails only if BOTH fail simultaneously.
        - deficit <= grid_cap               -> 1 - grid_rel
            Only grid alone can cover (deficit > diesel).
        - deficit <= dies_cap               -> dies_fail
            Only diesel alone can cover (deficit > grid).
        - deficit <= grid_cap + dies_cap    -> 1 - grid_rel * (1 - dies_fail)
            Neither alone suffices, but combined they do (AND-requirement).
            Backup fails if EITHER is down.
        - deficit > grid_cap + dies_cap     -> 1
            Nothing can cover the deficit.

    Implementation notes:
        - Uses BINOMDIST(k, N, p, FALSE) for array-safe binomial PMF
          (COMBIN can fail with array arguments in some Excel builds).
        - Uses shortfall * (shortfall > 0) for element-wise MAX(0, x)
          (Excel's MAX() collapses arrays to scalar).
    """
    # ---- per-k vector ----
    k_vec = f'(ROW(INDIRECT("1:"&MIN({active_units_ref}+1,{max_k + 1})))-1)'

    # ---- element-wise deficit(k) ----
    # shortfall = base_needed - (active - k) = base_needed - active + k
    # deficit = MAX(0, shortfall) * size — done element-wise
    shortfall = f'({base_needed_ref} - ({active_units_ref} - {k_vec}))'
    deficit = f'({shortfall}) * (({shortfall})>0) * {size_ref}'

    # ---- P(exactly k failures) via binomial PMF ----
    binom_pmf = (
        f'BINOMDIST({k_vec}, {active_units_ref}, {nuc_for_ref}, FALSE)'
    )

    # ---- P(backup fails | deficit) ----
    #
    # IMPORTANT: nested IF inside SUMPRODUCT does NOT reliably array-evaluate
    # across Excel versions. When the outer IF's condition (e.g. d<=0) is true
    # for element 0 of the deficit array, Excel may return scalar 0 for the
    # whole array, collapsing SUMPRODUCT to 0 and Reliability to 100%.
    # Bullet-proof rewrite: Boolean-multiplication over mutually-exclusive,
    # exhaustive branches. All operations are element-wise.
    #
    # Branches (mutually exclusive for d > 0):
    #   b_either: 0 < d <= g AND d <= dl  -> (1-Rg)*Pd   [OR-redundancy]
    #   b_grid:   d > dl AND d <= g       -> 1-Rg        [grid alone needed]
    #   b_diesel: d > g  AND d <= dl      -> Pd          [diesel alone needed]
    #   b_combined: d > g AND d > dl AND d <= g+dl -> 1-Rg*(1-Pd)  [AND]
    #   b_none:   d > g+dl                -> 1           [nothing covers]
    #   (d <= 0 makes ALL indicators 0, so bp = 0 — no deficit)
    d = deficit
    g = grid_cap_ref
    dl = dies_cap_ref
    Rg = grid_rel_ref
    Pd = dies_fail_ref

    b_either = f'(({d})>0) * (({d})<={g}) * (({d})<={dl})'
    b_grid = f'(({d})>{dl}) * (({d})<={g})'
    b_diesel = f'(({d})>{g}) * (({d})<={dl})'
    b_combined = f'(({d})>{g}) * (({d})>{dl}) * (({d})<=({g}+{dl}))'
    b_none = f'(({d})>({g}+{dl}))'

    bp = (
        f'({b_either})*((1-{Rg})*{Pd}) '
        f'+ ({b_grid})*(1-{Rg}) '
        f'+ ({b_diesel})*{Pd} '
        f'+ ({b_combined})*(1-{Rg}*(1-{Pd})) '
        f'+ ({b_none})*1'
    )

    formula = f'=SUMPRODUCT(({binom_pmf}) * ({bp}))'
    return formula


def build_scaled_reliability_formula(
    active_units_ref: str,
    base_needed_ref: str,
    size_ref: str,
    grid_cap_ref: str,
    grid_rel_ref: str,
    dies_cap_ref: str,
    dies_fail_ref: str,
    nuc_for_ref: str,
    max_k: int = MAX_FAIL_STATES,
) -> str:
    """Return formula for Assessed Reliability = 1 - P(system fail)."""
    fail = build_scaled_backup_formula(
        active_units_ref, base_needed_ref, size_ref,
        grid_cap_ref, grid_rel_ref, dies_cap_ref, dies_fail_ref,
        nuc_for_ref, max_k,
    )
    return '=1-(' + fail[1:] + ')'

def build_secondary_backup_formula(
    active_units_ref: str,
    base_needed_ref: str,
    size_ref: str,
    grid_cap_ref: str,
    grid_rel_ref: str,
    dies_cap_ref: str,
    dies_fail_ref: str,
    nuc_for_ref: str,
    max_k: int = MAX_FAIL_STATES,
    demand_ref: str = '$B$4',
) -> str:
    """SECONDARY: P(fail) = P(available nuclear + grid + diesel < demand).

    Grid and diesel are part of normal dispatch, so their outages are states,
    not just backup.  Boolean multiplication keeps every term element-wise.

    IMPORTANT: demand_ref must be sheet-qualified ('Summary!$B$4') on any sheet
    other than Summary -- a bare '$B$4' on Availability_Profile resolves to that
    sheet's Year column.

    PARITY CAVEAT: like the Primary helper, the binomial sum is truncated at
    max_k failed units (workbook formula-size limit).  The Python port
    enumerates all states, so results diverge for very large fleets or high
    forced-outage rates.  The workbook also uses Diesel Fail to Start, not the
    Python-only diesel_forced_outage_rate.

    base_needed_ref is unused here (the boundary is total demand, not the
    nuclear requirement); it is kept for signature symmetry with the Primary
    helper.
    """
    k_vec = f'(ROW(INDIRECT("1:"&MIN({active_units_ref}+1,{max_k + 1})))-1)'
    binom = f'BINOMDIST({k_vec}, {active_units_ref}, {nuc_for_ref}, FALSE)'
    nuc_mw = f'(({active_units_ref} - {k_vec}) * {size_ref})'
    D, G, B = demand_ref, grid_cap_ref, dies_cap_ref
    Rg, Pd = grid_rel_ref, dies_fail_ref
    fail = (
        f'({Rg})*(1-{Pd})*(({nuc_mw}+{G}+{B})<{D}) '
        f'+ ({Rg})*({Pd})*(({nuc_mw}+{G})<{D}) '
        f'+ (1-{Rg})*(1-{Pd})*(({nuc_mw}+{B})<{D}) '
        f'+ (1-{Rg})*({Pd})*(({nuc_mw})<{D})'
    )
    return f'=SUMPRODUCT(({binom}) * ({fail}))'


def build_role_aware_backup_formula(
    role_ref: str = '$B$16',
    *,
    active_units_ref: str,
    base_needed_ref: str,
    size_ref: str,
    grid_cap_ref: str,
    grid_rel_ref: str,
    dies_cap_ref: str,
    dies_fail_ref: str,
    nuc_for_ref: str,
    max_k: int = MAX_FAIL_STATES,
    demand_ref: str = '$B$4',
) -> str:
    """Select Primary or Secondary P(fail) on the Nuclear Role cell.

    Explicit signature, not **kwargs: demand_ref applies only to the Secondary
    builder, and forwarding it to the Primary builder would raise TypeError.

    role_ref must be sheet-qualified ('Summary!$B$16') on any sheet other than
    Summary.

    A scalar IF is safe here: each SUMPRODUCT collapses to a scalar before the
    branch is taken.  The array-collapse hazard applies only to IF() used
    INSIDE element-wise branch logic.  An unknown role yields NA() rather than
    silently returning 0 (which would display as 100% reliability).
    """
    primary = build_scaled_backup_formula(
        active_units_ref=active_units_ref,
        base_needed_ref=base_needed_ref,
        size_ref=size_ref,
        grid_cap_ref=grid_cap_ref,
        grid_rel_ref=grid_rel_ref,
        dies_cap_ref=dies_cap_ref,
        dies_fail_ref=dies_fail_ref,
        nuc_for_ref=nuc_for_ref,
        max_k=max_k,
    )[1:]
    secondary = build_secondary_backup_formula(
        active_units_ref=active_units_ref,
        base_needed_ref=base_needed_ref,
        size_ref=size_ref,
        grid_cap_ref=grid_cap_ref,
        grid_rel_ref=grid_rel_ref,
        dies_cap_ref=dies_cap_ref,
        dies_fail_ref=dies_fail_ref,
        nuc_for_ref=nuc_for_ref,
        max_k=max_k,
        demand_ref=demand_ref,
    )[1:]
    return (
        f'=IF({role_ref}="Primary",({primary}),'
        f'IF({role_ref}="Secondary",({secondary}),NA()))'
    )


def build_role_aware_reliability_formula(role_ref: str = '$B$16', **kwargs) -> str:
    """Assessed reliability = 1 - P(fail).

    No ISNA() guard: Excel errors propagate through arithmetic, so an unknown
    role still yields #N/A while the (large) failure formula is emitted once.
    """
    fail_formula = build_role_aware_backup_formula(role_ref=role_ref, **kwargs)
    return f'=1-({fail_formula[1:]})'

# =============================================================================
# SHEET 1: SUMMARY
# =============================================================================
ws_calc = workbook.add_worksheet('Summary')
ws_calc.set_column('A:A', 30)
ws_calc.set_column('B:B', 18)  # Wider for high-precision percentages
ws_calc.set_column('C:C', 45)
ws_calc.set_column('D:D', 15)
ws_calc.set_column('E:Z', 12)

# --- INPUT DATA STRUCTURE ---
input_data = [
    ('Target Reliability', 0.99995, pct_fmt,
     "Tier IV: 99.995%, Tier III: 99.982%, Tier II: 99.741%, "
     "Tier I: 99.671%. 99.9% added as common commercial-grade target.",
     [0.999999, 0.99999, 0.99995, 0.99982, 0.999, 0.99741, 0.99671, 0.90]),

    ('Grid Reliability', 0.999985, pct_fmt,
     "Reliability of external grid connection. 100% (1.0) treats grid as "
     "perfectly reliable. EU/US Target 99.9985%; 99.965% (reserve <10%); "
     "99.9% (typical Chicago Area).",
     [1.0, 0.999985, 0.9999, 0.99965, 0.999, 0.99]),

    ('Peak Demand (MW)', 1000, num_fmt,
     "Maximum power load required by the facility.",
     [10, 30, 50, 100, 200, 300, 500, 1000, 2000, 3000, 4000, 5000, 6000]),

    ('Reactor Size (MW)', 100, num_fmt,
     "Electrical capacity of a single nuclear unit. "
     "330 MW added for C2N-scale SMR reference.",
     [10, 15, 20, 30, 50, 100, 150, 200, 300, 330, 600, 1000]),

    ('Refueling Cycle (Months)', 18, num_fmt,
     "Time between scheduled refueling outages.",
     [18, 24]),

    ('Refueling Duration (Mo)', 1, num_fmt,
     "Duration of offline time for refueling. "
     "(e.g. 0 for online refueling)",
     [1, 0]),

    ('Nuc Forced Outage Rate', 0.02, pct_1_fmt,
     "Probability of unplanned outage (2% US/Korea average, "
     "Min/max of 2004-2018, annual, Korea). 0% models an idealized "
     "reactor with no unplanned outages (baseline reliability upper bound).",
     [0, 0.018, 0.02, 0.03, 0.05, 0.128]),

    ('Grid Import Capacity (MW)', 300, num_fmt,
     "Max power available from grid backup.",
     [0, 50, 100, 200, 300, 500, 1000, 1500, 2000]),

    ('Diesel Total Capacity (MW)', 100, num_fmt,
     "Total capacity of onsite diesel generators.",
     [10, 30, 50, 100, 150, 200, 300, 500]),

    ('Diesel Fail to Start', 0.01, pct_1_fmt,
     "Probability diesel fails to start on demand. 0% treats diesel as a "
     "perfectly reliable start (upper-bound backup).",
     [0, 0.005, 0.01, 0.02]),

    ('Project Duration (Years)', 20, num_fmt,
     "Total timeline for analysis.",
     [10, 15, 20, 30]),

    ('Commissioning Interval (Mo)', 1, num_fmt,
     "Months between sequential unit startups.",
     [1, 3, 4, 12]),

    ('First Nuclear Start Year', 1, num_fmt,
     "Project year the first unit comes online. "
     "(Positive Integer >= 1)",
     [1, 2, 3, 4, 5]),

    ('Starting Nuclear Batch', 1, num_fmt,
     "Number of units starting simultaneously in first batch. "
     "(Positive Integer >= 1)",
     [1, 2, 3, 4, 5, 10]),

    ('Nuclear Role', 'Primary', None,
     "Primary (Meet Demand) or Secondary (Fill Gap).",
     ['Primary', 'Secondary']),
]

# --- WRITE INPUT HEADERS ---
headers = [
    'INPUT PARAMETERS', 'Active Value\n(dropdown OR manual entry)',
    'Description', 'Default', 'Selectable Values -->'
]
for col, text in enumerate(headers):
    ws_calc.write(0, col, text, header_fmt)

# --- WRITE INPUT ROWS & VALIDATION ---
row_offset = 1
for i, (label, default, fmt, desc, options) in enumerate(input_data):
    row = row_offset + i
    ws_calc.write(row, 0, label, input_label_fmt)

    start_let = xlsxwriter.utility.xl_col_to_name(4)
    end_let = xlsxwriter.utility.xl_col_to_name(4 + len(options) - 1)
    validation_options = {
        'validate': 'list',
        'source': f'=${start_let}${row+1}:${end_let}${row+1}'
    }
    # Numeric parameters: allow manual entry in addition to the dropdown.
    # 'error_type': 'warning' → Excel shows a "value not in list" prompt
    # but the user can click "Yes" to keep the manual value.
    if label in MANUAL_ENTRY_ALLOWED:
        validation_options.update({
            'error_type': 'warning',
            'error_title': 'Manual value entered',
            'error_message': (
                'This value is not in the dropdown list. Click "Yes" to '
                'keep your manual entry, or "No" to pick from the list.'
            ),
        })

    active_cell_fmt = workbook.add_format({
        'bg_color': '#FFFFCC', 'border': 1, 'bold': True
    })
    if fmt and fmt.num_format:
        active_cell_fmt.set_num_format(fmt.num_format)

    if label == 'Nuclear Role':
        ws_calc.write(row, 1, default, input_active_fmt)
    else:
        ws_calc.write(row, 1, default, active_cell_fmt)
    ws_calc.data_validation(row, 1, row, 1, validation_options)

    if label in ['First Nuclear Start Year', 'Starting Nuclear Batch',
                 'Commissioning Interval (Mo)']:
        ws_calc.conditional_format(row, 1, row, 1, {
            'type': 'cell', 'criteria': '<', 'value': 1,
            'format': workbook.add_format({
                'bg_color': '#FFC7CE', 'font_color': '#9C0006'
            })
        })
    elif label != 'Nuclear Role':
        ws_calc.conditional_format(row, 1, row, 1, {
            'type': 'cell', 'criteria': '<', 'value': 0,
            'format': workbook.add_format({
                'bg_color': '#FFC7CE', 'font_color': '#9C0006'
            })
        })

    ws_calc.write(row, 2, desc, desc_fmt)

    def_cell_fmt = workbook.add_format({
        'bg_color': '#E4DFEC', 'border': 1, 'font_color': '#595959'
    })
    if fmt and fmt.num_format:
        def_cell_fmt.set_num_format(fmt.num_format)
    ws_calc.write(row, 3, default, def_cell_fmt)

    for idx, opt in enumerate(options):
        opt_fmt = workbook.add_format({
            'bg_color': '#FFFFFF', 'border': 1, 'font_color': '#808080'
        })
        if fmt and fmt.num_format:
            opt_fmt.set_num_format(fmt.num_format)
        ws_calc.write(row, 4 + idx, opt, opt_fmt)

# --- CELL REFERENCE MAP ---
# B2  = Target Reliability    B9  = Grid Import Capacity
# B3  = Grid Reliability      B10 = Diesel Total Capacity
# B4  = Peak Demand           B11 = Diesel Fail to Start
# B5  = Reactor Size          B12 = Project Duration
# B6  = Refueling Cycle       B13 = Commissioning Interval
# B7  = Refueling Duration    B14 = First Nuclear Start Year
# B8  = Nuc Forced Outage     B15 = Starting Nuclear Batch
#                              B16 = Nuclear Role

# --- OUTPUTS ---
out_start_row = 18
ws_calc.merge_range(out_start_row, 0, out_start_row, 1,
                    'RECOMMENDED CONFIGURATION', header_fmt)

base_needed_form = (
    '=IF($B$16="Primary", CEILING($B$4/$B$5, 1), '
    'CEILING(MAX(0, $B$4-($B$9+$B$10))/$B$5, 1))'
)
ws_calc.write(out_start_row + 1, 0, 'Base Units Needed (Load)',
              output_label_fmt)
ws_calc.write_formula(out_start_row + 1, 1, base_needed_form,
                      output_val_fmt_res)

# Table 1 locations
t1_header = 30
t1_start = 32
range_total = f'B{t1_start+1}:B{t1_start+6}'
range_meet = f'K{t1_start+1}:K{t1_start+6}'
range_assess = f'J{t1_start+1}:J{t1_start+6}'

ws_calc.write(out_start_row + 2, 0, 'Recommended Total Units',
              output_label_fmt)
ws_calc.write_formula(
    out_start_row + 2, 1,
    f'{{=INDEX({range_total}, MATCH(TRUE, {range_meet}, 0))}}',
    output_val_fmt_res
)

ws_calc.write(out_start_row + 3, 0, 'Total Nuclear Capacity',
              output_label_fmt)
ws_calc.write_formula(out_start_row + 3, 1,
                      f'=B{out_start_row+3}*$B$5', output_val_fmt_num)

ws_calc.write(out_start_row + 4, 0, 'Sys Max Capacity', output_label_fmt)
ws_calc.write_formula(out_start_row + 4, 1,
                      f'=B{out_start_row+4}+$B$9', output_val_fmt_num)

ws_calc.write(out_start_row + 5, 0, 'Total Backup', output_label_fmt)
ws_calc.write_formula(out_start_row + 5, 1, '=$B$9+$B$10',
                      output_val_fmt_num)

ws_calc.write(out_start_row + 6, 0, 'Target Reliability', output_label_fmt)
ws_calc.write_formula(out_start_row + 6, 1, '=$B$2', output_val_fmt_pct)

ws_calc.write(out_start_row + 7, 0, 'Reliability Met?', output_label_fmt)
ws_calc.write_formula(
    out_start_row + 7, 1,
    f'=IF(ISNUMBER(B{out_start_row+3}), "YES", "NO")',
    output_val_fmt_res
)

ws_calc.write(out_start_row + 8, 0, 'Assessed Reliability', output_label_fmt)
ws_calc.write_formula(
    out_start_row + 8, 1,
    f'{{=INDEX({range_assess}, MATCH(TRUE, {range_meet}, 0))}}',
    output_val_fmt_pct
)

# P(System Fail) in scientific notation
ws_calc.write(out_start_row + 9, 0, 'P(System Fail)', output_label_fmt)
ws_calc.write_formula(
    out_start_row + 9, 1,
    f'=1-B{out_start_row+9}',
    output_val_fmt_sci
)

# --- SENSITIVITY TABLE (Reactor Size) ---
sens_start_col = 4
sens_start_row = out_start_row
ws_calc.merge_range(
    sens_start_row, sens_start_col,
    sens_start_row, sens_start_col + 3,
    'REACTOR SIZING SENSITIVITY', header_fmt
)

reactor_sizes = [10, 15, 20, 30, 50, 100, 150, 200, 300, 330, 600, 1000]
size_arr_str = "{" + ",".join(map(str, reactor_sizes)) + "}"

ws_calc.write(sens_start_row + 1, sens_start_col, "Metric",
              output_label_fmt)
ws_calc.write(sens_start_row + 1, sens_start_col + 1,
              "Size Down (-1)", output_label_fmt)
ws_calc.write(sens_start_row + 1, sens_start_col + 2,
              "Active Size", output_label_fmt)
ws_calc.write(sens_start_row + 1, sens_start_col + 3,
              "Size Up (+1)", output_label_fmt)

# Row labels with Active Units row for refueling adjustment
ws_calc.write(sens_start_row + 2, sens_start_col,
              "Reactor Size (MW)", output_label_fmt)
ws_calc.write(sens_start_row + 3, sens_start_col,
              "Base Units Needed", output_label_fmt)
ws_calc.write(sens_start_row + 4, sens_start_col,
              "Recommended Total Units", output_label_fmt)
ws_calc.write(sens_start_row + 5, sens_start_col,
              "Active Units (excl. refuel)", output_label_fmt)
ws_calc.write(sens_start_row + 6, sens_start_col,
              "Total Fleet Capacity", output_label_fmt)
ws_calc.write(sens_start_row + 7, sens_start_col,
              "Assessed Reliability", output_label_fmt)
ws_calc.write(sens_start_row + 8, sens_start_col,
              "P(Sys Fail)", output_label_fmt)
ws_calc.write(sens_start_row + 9, sens_start_col,
              "Reliability Met?", output_label_fmt)

# Size Down
size_down_f = (
    f'=IFERROR(MAX(IF({size_arr_str}<$B$5, {size_arr_str})), '
    f'"MIN REACHED")'
)
ws_calc.write_formula(sens_start_row + 2, sens_start_col + 1,
                      f'{{ {size_down_f} }}', output_val_fmt_num)

# Active Size
ws_calc.write_formula(sens_start_row + 2, sens_start_col + 2,
                      '=$B$5', output_val_fmt_res)

# Size Up
size_up_f = (
    f'=IFERROR(MIN(IF({size_arr_str}>$B$5, {size_arr_str})), '
    f'"MAX REACHED")'
)
ws_calc.write_formula(sens_start_row + 2, sens_start_col + 3,
                      f'{{ {size_up_f} }}', output_val_fmt_num)

col_dwn = xlsxwriter.utility.xl_col_to_name(sens_start_col + 1)
col_act = xlsxwriter.utility.xl_col_to_name(sens_start_col + 2)
col_up = xlsxwriter.utility.xl_col_to_name(sens_start_col + 3)
r_size = sens_start_row + 3  # 1-indexed Excel row for reactor size

# Base Units Needed (row sens_start_row + 3)
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    base_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'IF($B$16="Primary", CEILING($B$4/{c}{r_size}, 1), '
        f'CEILING(MAX(0, $B$4-($B$9+$B$10))/{c}{r_size}, 1)), "-")'
    )
    ws_calc.write_formula(sens_start_row + 3, col_index, base_f,
                          output_val_fmt_res)
    col_index += 1

# Recommended Total Units (row sens_start_row + 4)
reserve_ratio = f'(B{out_start_row+3} - B{out_start_row+2})'
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    tot_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'{c}{sens_start_row+4} + {reserve_ratio}, "-")'
    )
    ws_calc.write_formula(sens_start_row + 4, col_index, tot_f,
                          output_val_fmt_res)
    col_index += 1

# FIX Bug 2: Active Units = Total - Offline refueling (row sens_start_row + 5)
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    act_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'MAX(0,{c}{sens_start_row+5}-$B$7),"-")'
    )
    ws_calc.write_formula(sens_start_row + 5, col_index, act_f,
                          output_val_fmt_res)
    col_index += 1

# Total Fleet Capacity (row sens_start_row + 6)
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    cap_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'{c}{sens_start_row+5} * {c}{r_size}, "-")'
    )
    ws_calc.write_formula(sens_start_row + 6, col_index, cap_f,
                          output_val_fmt_num)
    col_index += 1

# Assessed Reliability (row sens_start_row + 7)
# FIX: Uses Active Units (after refueling), not Total Units
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    active_ref = f'{c}{sens_start_row + 6}'  # Active Units excl. refuel
    base_ref = f'{c}{sens_start_row + 4}'    # Base Units Needed
    size_ref = f'{c}{r_size}'

    rel_f_inner = build_role_aware_reliability_formula(
        role_ref='$B$16',
        active_units_ref=active_ref,
        base_needed_ref=base_ref,
        size_ref=size_ref,
        grid_cap_ref='$B$9',
        grid_rel_ref='$B$3',
        dies_cap_ref='$B$10',
        dies_fail_ref='$B$11',
        nuc_for_ref='$B$8',
        demand_ref='$B$4',
    )
    rel_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'{rel_f_inner[1:]}, "-")'
    )
    ws_calc.write_formula(sens_start_row + 7, col_index, rel_f,
                          output_val_fmt_pct)
    col_index += 1

# P(Sys Fail) in scientific notation (row sens_start_row + 8)
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    pfail_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'1-{c}{sens_start_row+8}, "-")'
    )
    ws_calc.write_formula(sens_start_row + 8, col_index, pfail_f,
                          output_val_fmt_sci)
    col_index += 1

# Reliability Met? (row sens_start_row + 9)
col_index = sens_start_col + 1
for c in [col_dwn, col_act, col_up]:
    met_f = (
        f'=IF(ISNUMBER({c}{r_size}), '
        f'IF({c}{sens_start_row+8}>=$B$2, "YES", "NO"), "-")'
    )
    ws_calc.write_formula(sens_start_row + 9, col_index, met_f,
                          output_val_fmt_res)
    col_index += 1


# --- TABLES ---
table_headers = [
    'Reserves', 'Total Units', 'Offline', 'Active Units', 'Base Needed',
    'Max Deficit (MW)', 'P(Sys Fail)', 'P(Sys Fail) Sci', 'Unused',
    'Assessed Rel.', 'Meets Target?'
]

# ===================== TABLE 1: Steady State / Mature Fleet ==================
ws_calc.merge_range(
    t1_header, 0, t1_header, 10,
    'SCENARIO COMPARISON (Steady State / Worst Month) - Mature Fleet',
    header_fmt
)
for col, h in enumerate(table_headers):
    ws_calc.write(t1_header + 1, col, h, calc_header_fmt)

for i in range(6):
    row = t1_start + i
    r_idx = row + 1
    base_needed_ref = f'$B${out_start_row+2}'

    ws_calc.write(row, 0, i, calc_row_fmt)
    ws_calc.write_formula(
        row, 1,
        f'=MAX({base_needed_ref} + A{r_idx}, $B$15)', calc_row_fmt
    )
    ws_calc.write_formula(row, 2, '=$B$7', calc_row_fmt)
    ws_calc.write_formula(
    row,
    3,
    f'=MAX(0,B{r_idx}-C{r_idx})',
    calc_row_fmt,
    )
    ws_calc.write_formula(row, 4, base_needed_ref, calc_row_fmt)
    ws_calc.write_formula(
        row, 5,
        f'=MAX((E{r_idx}-D{r_idx})*$B$5, $B$5)', calc_row_fmt
    )

    # G: P(System Fail) — SCALED
    sys_fail_f = build_role_aware_backup_formula(
        role_ref='$B$16',
        active_units_ref=f'D{r_idx}',
        base_needed_ref=f'E{r_idx}',
        size_ref='$B$5',
        grid_cap_ref='$B$9',
        grid_rel_ref='$B$3',
        dies_cap_ref='$B$10',
        dies_fail_ref='$B$11',
        nuc_for_ref='$B$8',
        demand_ref='$B$4',
    )
    ws_calc.write_formula(row, 6, sys_fail_f, calc_rel_fmt)

    # H: Same value in scientific notation
    ws_calc.write_formula(row, 7, f'=G{r_idx}', calc_sci_fmt)

    ws_calc.write(row, 8, '', calc_row_fmt)

    # J: Assessed Reliability = 1 - P(sys fail)
    ws_calc.write_formula(row, 9, f'=1-G{r_idx}', calc_rel_fmt)

    # K: Meets Target?
    ws_calc.write_formula(row, 10, f'=J{r_idx}>=$B$2', calc_row_fmt)


# ===================== TABLE 2: Project Life Worst Month =====================
t2_header = t1_start + 6 + 2
t2_start = t2_header + 2

ws_calc.merge_range(
    t2_header, 0, t2_header, 10,
    'SCENARIO COMPARISON (Project Life Worst Month) - Including Ramp-Up',
    header_fmt
)
for col, h in enumerate(table_headers):
    ws_calc.write(t2_header + 1, col, h, calc_header_fmt)

for i in range(6):
    row = t2_start + i
    r_idx = row + 1
    base_needed_ref = f'$B${out_start_row+2}'

    ws_calc.write(row, 0, i, calc_row_fmt)
    ws_calc.write_formula(
        row, 1,
        f'=MAX({base_needed_ref} + A{r_idx}, $B$15)', calc_row_fmt
    )

    col_act_let = xlsxwriter.utility.xl_col_to_name(3 + i * 3)
    col_rel_let = xlsxwriter.utility.xl_col_to_name(3 + i * 3 + 2)
    rel_rng = f"'Availability_Profile'!{col_rel_let}:{col_rel_let}"
    act_rng = f"'Availability_Profile'!{col_act_let}:{col_act_let}"

    ws_calc.write_formula(
        row, 3,
        f'=INDEX({act_rng}, MATCH(MIN({rel_rng}), {rel_rng}, 0))',
        calc_row_fmt
    )
    ws_calc.write_formula(row, 2, f'=B{r_idx}-D{r_idx}', calc_row_fmt)
    ws_calc.write_formula(row, 4, base_needed_ref, calc_row_fmt)
    ws_calc.write_formula(
        row, 5,
        f'=MAX((E{r_idx}-D{r_idx})*$B$5, $B$5)', calc_row_fmt
    )

    sys_fail_f = build_role_aware_backup_formula(
        role_ref='$B$16',
        active_units_ref=f'D{r_idx}',
        base_needed_ref=f'E{r_idx}',
        size_ref='$B$5',
        grid_cap_ref='$B$9',
        grid_rel_ref='$B$3',
        dies_cap_ref='$B$10',
        dies_fail_ref='$B$11',
        nuc_for_ref='$B$8',
        demand_ref='$B$4',
    )
    ws_calc.write_formula(row, 6, sys_fail_f, calc_rel_fmt)

    ws_calc.write_formula(row, 7, f'=G{r_idx}', calc_sci_fmt)
    ws_calc.write(row, 8, '', calc_row_fmt)

    ws_calc.write_formula(row, 9, f'=MIN({rel_rng})', calc_rel_fmt)
    ws_calc.write_formula(row, 10, f'=J{r_idx}>=$B$2', calc_row_fmt)


# ===================== TABLE 3: Strict Refueling Schedule ====================
t3_header = t2_start + 6 + 2
t3_start = t3_header + 2

ws_calc.merge_range(
    t3_header, 0, t3_header, 10,
    'SCENARIO COMPARISON (Steady State / Worst Month) '
    '- Strict Refueling Schedule',
    header_fmt
)
for col, h in enumerate(table_headers):
    ws_calc.write(t3_header + 1, col, h, calc_header_fmt)

for i in range(6):
    row = t3_start + i
    r_idx = row + 1
    base_needed_ref = f'$B${out_start_row+2}'

    ws_calc.write(row, 0, i, calc_row_fmt)
    ws_calc.write_formula(
        row, 1,
        f'=MAX({base_needed_ref} + A{r_idx}, $B$15)', calc_row_fmt
    )
    # FIX Bug 3: Offline = max simultaneous refueling under strict schedule
    ws_calc.write_formula(
        row, 2,
        f'=CEILING(B{r_idx}*$B$7/$B$6, 1)', calc_row_fmt
    )
    ws_calc.write_formula(
    row,
    3,
    f'=MAX(0,B{r_idx}-C{r_idx})',
    calc_row_fmt,
    )
    ws_calc.write_formula(row, 4, base_needed_ref, calc_row_fmt)
    ws_calc.write_formula(
        row, 5,
        f'=MAX(C{r_idx}*$B$5, $B$5)', calc_row_fmt
    )

    sys_fail_f = build_role_aware_backup_formula(
        role_ref='$B$16',
        active_units_ref=f'D{r_idx}',
        base_needed_ref=f'E{r_idx}',
        size_ref='$B$5',
        grid_cap_ref='$B$9',
        grid_rel_ref='$B$3',
        dies_cap_ref='$B$10',
        dies_fail_ref='$B$11',
        nuc_for_ref='$B$8',
        demand_ref='$B$4',
    )
    ws_calc.write_formula(row, 6, sys_fail_f, calc_rel_fmt)

    ws_calc.write_formula(row, 7, f'=G{r_idx}', calc_sci_fmt)
    ws_calc.write(row, 8, '', calc_row_fmt)

    ws_calc.write_formula(row, 9, f'=1-G{r_idx}', calc_rel_fmt)
    ws_calc.write_formula(row, 10, f'=J{r_idx}>=$B$2', calc_row_fmt)


# =============================================================================
# SHEET 2: AVAILABILITY PROFILE
# =============================================================================
ws_prof = workbook.add_worksheet('Availability_Profile')
ws_prof.freeze_panes(1, 0)
ws_prof.set_column('A:Z', 15)

ws_prof.write('A1', 'Month', header_fmt)
ws_prof.write('B1', 'Year', header_fmt)
ws_prof.write('C1', 'Chart Year', header_fmt)

for i in range(6):
    base_col = 3 + (i * 3)
    ws_prof.write(0, base_col, f'Res {i} Act', header_fmt)
    ws_prof.write(0, base_col + 1, f'Res {i} Avail', header_fmt)
    ws_prof.write(0, base_col + 2, f'Res {i} Rel', header_fmt)

# NOTE: Named ranges removed — they caused xlsxwriter warnings and are
# not used by the charts (which use explicit cell ranges below).

for r in range(1, num_months + 1):
    r_idx = r + 1
    ws_prof.write(r, 0, r, calc_row_fmt)
    ws_prof.write_formula(r, 1, f'=CEILING(A{r_idx}/12, 1)', calc_row_fmt)
    ws_prof.write_formula(r, 2, f'=A{r_idx}/12', calc_dec_year_fmt)

    for i in range(6):
        base_col = 3 + (i * 3)
        col_act = base_col
        col_avail = base_col + 1
        col_rel = base_col + 2

        excel_row_data = t1_start + i + 1
        tot_cell = f'Summary!$B${excel_row_data}'
        comm_cell = 'Summary!$B$13'
        cycle_cell = 'Summary!$B$6'
        dur_cell = 'Summary!$B$7'
        start_year_cell = 'Summary!$B$14'
        batch_cell = 'Summary!$B$15'

        base_start = f'(({start_year_cell}-1)*12 + 1)'
        k_vec = f'(ROW(INDIRECT("1:"&{tot_cell})))'
        start_vec = (
            f'({base_start} + ({k_vec}>{batch_cell})'
            f' * ({k_vec}-{batch_cell}) * {comm_cell})'
        )
        is_started = f'($A{r_idx} >= {start_vec})'
        is_running = (
            f'MOD($A{r_idx} - {start_vec}, {cycle_cell})'
            f' < ({cycle_cell}-{dur_cell})'
        )
        act_form = f'=SUMPRODUCT(--({is_started}), --({is_running}))'
        ws_prof.write_formula(r, col_act, act_form, calc_row_fmt)

        act_ref = xlsxwriter.utility.xl_col_to_name(col_act) + str(r_idx)
        avail_form = f'={act_ref} / {tot_cell}'
        ws_prof.write_formula(r, col_avail, avail_form, calc_avail_fmt)

        # --- RELIABILITY PER MONTH — SCALED BACKUP ---
        base_req = f'Summary!$B${out_start_row+2}'
        size_cell = 'Summary!$B$5'
        grid_cap = 'Summary!$B$9'
        grid_rel = 'Summary!$B$3'
        dies_cap = 'Summary!$B$10'
        dies_fail = 'Summary!$B$11'
        nuc_for = 'Summary!$B$8'

        rel_form = build_role_aware_reliability_formula(
            # MUST be sheet-qualified: a bare $B$16 / $B$4 on this sheet would
            # resolve to Availability_Profile's Year column, not Summary.
            role_ref='Summary!$B$16',
            active_units_ref=act_ref,
            base_needed_ref=base_req,
            size_ref=size_cell,
            grid_cap_ref=grid_cap,
            grid_rel_ref=grid_rel,
            dies_cap_ref=dies_cap,
            dies_fail_ref=dies_fail,
            nuc_for_ref=nuc_for,
            demand_ref='Summary!$B$4',
        )
        ws_prof.write_formula(r, col_rel, rel_form, calc_rel_fmt)


# =============================================================================
# CHARTS — Use explicit cell ranges
# =============================================================================
colors = ['red', 'orange', 'yellow', 'green', 'blue', 'purple']

cat_range = f"'Availability_Profile'!$C$2:$C${num_months + 1}"

for i in range(6):
    base_col = 3 + (i * 3)
    col_avail = base_col + 1
    col_let = xlsxwriter.utility.xl_col_to_name(col_avail)

    val_range = (
        f"'Availability_Profile'!${col_let}$2:${col_let}${num_months + 1}"
    )

    chart = workbook.add_chart({'type': 'line'})
    chart.add_series({
        'name':       f'Reserve {i}',
        'categories': cat_range,
        'values':     val_range,
        'line':       {'color': colors[i], 'width': 1.5},
    })
    chart.set_title({'name': f'Nuclear Fleet Availability (Reserve {i})'})
    chart.set_x_axis({
        'name': 'Year',
        'major_unit': 2,
        'num_format': '0.0',
        'major_gridlines': {'visible': False},
    })
    chart.set_y_axis({
        'name': 'Availability',
        'min': 0,
        'max': 1.0,
        'major_unit': 0.2,
        'num_format': '0%',
    })
    row_pos = 2 + (i * 16)
    ws_prof.insert_chart(f'O{row_pos}', chart)

workbook.close()
print(f"Created: {filename}")
