
import xlsxwriter
import re
from apex.excel.legacy.interface import add_interface_sheet
from apex.core.constants import MACRS_15YR, MACRS_5YR

def abs_ref(cell_str):
    """Converts a relative cell reference like 'B45' to absolute '$B$45' for Excel charts."""
    match = re.match(r"([a-zA-Z]+)([0-9]+)", cell_str)
    return f"${match.group(1)}${match.group(2)}"

def create_ppa_tool():
    """
    APEX C2N (Coal-to-Nuclear) PPA Calculation Tool.

    Builds the C2N workbook. Same financing/pricing structure as Greenfield, with
    a retrofit OCC lookup (INL/RPT-22-67964), GCC = $0 (existing site), and a 1.1x
    brownfield adder on O&M/VOM/Fuel. Behavior:
      1. MACRS auto-selected from the tax-credit section (45U -> 15-yr;
         45Y/48E -> 5-yr).
      2. ITC/PTC section selector: ITC forces 48E; otherwise manual {45U,45Y,48E}.
      3. ACCERT interface EXT_OCC_VALUE supplies the USD2025 first-unit/BOAK OCC while 
         configured batch learning and multi-unit savings remain active. 
         EXT_FOM_VALUE directly replaces Fixed O&M and reverse-calculates displayed Total O&M.
      4. PTC fires only during the 10 operating years post-COD (yr >= start+cd).
      5. Mode 3 DC-ramp: DC consumption ramps up with commissioned units during
         phased build.
    """
    filename = "apex_c2n_v0.xlsx"
    full_path = filename

    workbook = xlsxwriter.Workbook(full_path)

    # ACCERT interface sheet (external override inputs). Placed first so
    # the EXT_* defined names exist before any formula references them.
    interface_map = add_interface_sheet(workbook)

    # --- FORMATS ---
    header_fmt        = workbook.add_format({'bold': True, 'bg_color': '#4472C4', 'font_color': 'white',
                                             'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True})
    sub_header_fmt    = workbook.add_format({'bold': True, 'bg_color': '#D9E1F2', 'border': 1, 'align': 'left'})
    input_fmt         = workbook.add_format({'bg_color': '#FFFFCC', 'border': 1})
    input_center_fmt  = workbook.add_format({'bg_color': '#FFFFCC', 'border': 1, 'align': 'center'})
    calc_fmt          = workbook.add_format({'bg_color': '#F2F2F2', 'border': 1})
    result_large_fmt  = workbook.add_format({'bold': True, 'bg_color': '#E2EFDA', 'border': 2,
                                             'num_format': '$0.00', 'font_size': 14,
                                             'align': 'center', 'valign': 'vcenter'})
    result_it_fmt     = workbook.add_format({'bold': True, 'bg_color': '#FFF2CC', 'border': 2,
                                             'num_format': '$0.00', 'font_size': 14,
                                             'align': 'center', 'valign': 'vcenter', 'font_color': '#993300'})
    phased_result_fmt = workbook.add_format({'bold': True, 'bg_color': '#DDEBF7', 'border': 2,
                                             'num_format': '$0.00', 'font_size': 12,
                                             'align': 'center', 'valign': 'vcenter', 'font_color': '#002060'})
    metric_fmt        = workbook.add_format({'bold': True, 'bg_color': '#EDEDED', 'border': 1,
                                             'num_format': '0.00%', 'align': 'center'})
    rv_header_fmt     = workbook.add_format({'bold': True, 'bg_color': '#FF8C00', 'font_color': 'white',
                                             'border': 1, 'align': 'left', 'valign': 'vcenter'})
    rv_input_fmt      = workbook.add_format({'bg_color': '#FFE4B5', 'border': 2, 'border_color': '#FF8C00',
                                             'num_format': '0.00%', 'bold': True, 'align': 'center'})
    rv_calc_fmt       = workbook.add_format({'bg_color': '#FFF0D0', 'border': 1, 'border_color': '#FF8C00',
                                             'num_format': '$#,##0.00,,"M"', 'align': 'center'})
    rv_label_fmt      = workbook.add_format({'bg_color': '#FFE4B5', 'border': 1, 'border_color': '#FF8C00',
                                             'bold': True, 'align': 'left'})
    pct_fmt           = workbook.add_format({'num_format': '0.00%', 'bg_color': '#FFFFCC', 'border': 1})
    pct_calc_fmt      = workbook.add_format({'num_format': '0.00%', 'bg_color': '#F2F2F2', 'border': 1})
    currency_fmt      = workbook.add_format({'num_format': '$#,##0.00', 'bg_color': '#FFFFCC', 'border': 1})
    currency_calc_fmt = workbook.add_format({'num_format': '$#,##0.00', 'bg_color': '#F2F2F2', 'border': 1})
    mill_fmt          = workbook.add_format({'num_format': '$#,##0.00,,"M"', 'bg_color': '#F2F2F2', 'border': 1})
    int_fmt           = workbook.add_format({'num_format': '0', 'bg_color': '#FFFFCC', 'border': 1})
    dec_fmt           = workbook.add_format({'num_format': '0.0', 'bg_color': '#FFFFCC', 'border': 1})
    dec3_calc_fmt     = workbook.add_format({'num_format': '0.0000', 'bg_color': '#F2F2F2', 'border': 1})
    note_fmt          = workbook.add_format({'text_wrap': True, 'align': 'left', 'valign': 'top',
                                             'border': 1, 'font_size': 9})
    rv_kwe_fmt        = workbook.add_format({'num_format': '$#,##0.00', 'bg_color': '#FFF0D0',
                                             'border': 1, 'border_color': '#FF8C00', 'align': 'center'})

    # ==========================================
    # SHEET 1: CALCULATOR
    # ==========================================
    sheet_name = 'PPA Calculator'
    ws = workbook.add_worksheet(sheet_name)
    ws.set_column('A:A', 55)
    ws.set_column('B:B', 22)
    ws.set_column('C:C', 10)
    ws.set_column('D:D', 65)

    r = 0
    ws.merge_range(r, 0, r, 3, 'GLOBAL INPUT PARAMETERS', header_fmt); r += 1

    ws.write(r, 0, 'TECHNICAL SPECIFICATIONS', sub_header_fmt); r += 1
    ws.write(r, 0, 'Unit Reactor Capacity (P)', calc_fmt)
    ws.write(r, 1, 330, int_fmt); ws.write(r, 2, 'MWe'); r += 1
    b_unit_cap_cell = f'B{r}'

    ws.write(r, 0, 'Total Units', calc_fmt)
    ws.write_number(r, 1, 3, int_fmt); ws.write(r, 2, 'Units'); r += 1
    b_total_units_cell = f'B{r}'

    ws.write(r, 0, 'Total Installed Capacity', calc_fmt)
    ws.write_formula(r, 1, '=B3*B4', calc_fmt); ws.write(r, 2, 'MWe'); r += 1
    b_total_cap_cell = f'B{r}'

    ws.write(r, 0, 'Refueling Cycle', calc_fmt)
    ws.write(r, 1, 18, int_fmt); ws.write(r, 2, 'Months'); r += 1

    ws.write(r, 0, 'Refueling Outage Duration', calc_fmt)
    ws.write(r, 1, 1, int_fmt); ws.write(r, 2, 'Months'); r += 1

    ws.write(r, 0, 'Unplanned Outage Rate', calc_fmt)
    ws.write(r, 1, 0.00, pct_fmt); ws.write(r, 2, '%')
    ws.write(r, 3, 'Default 0% for C2N.', note_fmt); r += 1
    b_unplanned_cell = f'B{r}'

    ws.write(r, 0, 'Capacity Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1, '=B6/(B6+B7)', pct_calc_fmt); ws.write(r, 2, '%'); r += 1
    b_cf_calc_cell = f'B{r}'

    ws.write(r, 0, 'Final Capacity Factor', calc_fmt)
    ws.write_formula(r, 1, f'={b_cf_calc_cell}-{b_unplanned_cell}', pct_calc_fmt); ws.write(r, 2, '%')
    ws.write(r, 3, 'CF(calc) - Unplanned. Used in ALL calculations.', note_fmt); r += 1
    b_cf_cell = f'B{r}'

    ws.write(r, 0, 'Project Lifetime', calc_fmt)
    ws.write(r, 1, 60, int_fmt); ws.write(r, 2, 'Years'); r += 1
    b_life_cell = f'B{r}'

    ws.write(r, 0, 'PPA Contract Duration', calc_fmt)
    ws.write(r, 1, 30, int_fmt); ws.write(r, 2, 'Years')
    ws.write(r, 3, 'Capital recovery period for Standard PPA pricing.', note_fmt); r += 1
    b_ppa_dur_cell = f'B{r}'

    ws.write(r, 0, 'DATA CENTER SPECIFICATIONS', sub_header_fmt); r += 1
    ws.write(r, 0, 'Data Center Peak Load', calc_fmt)
    ws.write(r, 1, 1000, int_fmt); ws.write(r, 2, 'MWe'); r += 1
    b_dc_load_cell = f'B{r}'

    ws.write(r, 0, 'Coefficient of Performance (COP)', calc_fmt)
    ws.write(r, 1, 5.2, dec_fmt); r += 1

    poly_it = f'=(0.0004*(B{r}^3)) - (0.0099*(B{r}^2)) + (0.086*B{r}) + 0.4269'
    ws.write(r, 0, 'IT Load Share % (Calculated)', calc_fmt)
    ws.write_formula(r, 1, poly_it, pct_calc_fmt); r += 1
    b_it_share_cell = f'B{r}'

    poly_dc = f'=(-0.0008*(B{r-1}^3)) + (0.018*(B{r-1}^2)) - (0.1459*B{r-1}) + 1.3197'
    ws.write(r, 0, 'DC Load Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1, poly_dc, pct_calc_fmt); r += 1
    b_dc_lf_cell = f'B{r}'

    ws.write(r, 0, 'FINANCIAL PARAMETERS (NREL METHODOLOGY)', sub_header_fmt); r += 1
    ws.write(r, 0, 'Debt Share', calc_fmt); ws.write(r, 1, 0.80, pct_fmt); r += 1
    b_debt_share_cell = f'B{r}'

    ws.write(r, 0, 'Equity Share', calc_fmt)
    ws.write_formula(r, 1, f'=1-{b_debt_share_cell}', pct_calc_fmt); r += 1
    b_eq_share_cell = f'B{r}'

    ws.write(r, 0, 'Interest Rate (Rd) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.075, pct_fmt); r += 1
    b_rd_cell = f'B{r}'

    ws.write(r, 0, 'Cost of Equity (Re) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.10, pct_fmt); r += 1
    b_re_op_cell = f'B{r}'

    ws.write(r, 0, 'Equity Premium during Construction', calc_fmt)
    ws.write(r, 1, 0.02, pct_fmt); r += 1
    b_eq_prem_cell = f'B{r}'

    ws.write(r, 0, 'Tax Rate', calc_fmt); ws.write(r, 1, 0.257, pct_fmt); r += 1
    b_tax_cell = f'B{r}'

    ws.write(r, 0, 'Inflation Rate (i) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.025, pct_fmt); r += 1
    b_infl_cell = f'B{r}'

    ws.write(r, 0, 'WACC (Nominal, Operational)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_debt_share_cell}*{b_rd_cell}*(1-{b_tax_cell}))+({b_eq_share_cell}*{b_re_op_cell})',
        pct_calc_fmt); r += 1
    b_wacc_op_nom_cell = f'B{r}'

    ws.write(r, 0, 'WACC (Nominal, Construction)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_debt_share_cell}*{b_rd_cell}*(1-{b_tax_cell}))'
        f'+({b_eq_share_cell}*({b_re_op_cell}+{b_eq_prem_cell}))',
        pct_calc_fmt); r += 1
    b_wacc_con_nom_cell = f'B{r}'

    ws.write(r, 0, 'WACC (Real, Operational)', calc_fmt)
    ws.write_formula(r, 1, f'=((1+{b_wacc_op_nom_cell})/(1+{b_infl_cell}))-1', pct_calc_fmt); r += 1
    b_wacc_op_real_cell = f'B{r}'

    # =========================================================
    # RESIDUAL VALUE (APEX)
    # =========================================================
    ws.merge_range(r, 0, r, 3, 'FINANCIAL ASSUMPTIONS (APEX)', rv_header_fmt); r += 1

    ws.write(r, 0, 'Residual Value % of TCI at end of PPA term', rv_label_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_ppa_dur_cell}=20, 0.66, 0.50)', rv_input_fmt)
    ws.write(r, 2, '%')
    ws.write(r, 3,
        'Auto: 50% at 30-yr PPA, 66% at 20-yr PPA. '
        'Type a manual value into this cell to override the formula.',
        note_fmt); r += 1
    b_rv_pct_cell = f'B{r}'

    b_rv_yr_tau_row = r
    ws.write(r, 0, 'Residual Value in Year-tau dollars ($/kWe)', calc_fmt)
    ws.write(r, 2, '$/kWe')
    ws.write(r, 3, 'RV(tau) = TCI_all_at_once [$/kWe] x RV%.', note_fmt); r += 1
    b_rv_yr_tau_cell = f'B{r}'

    b_rv_pv0_row = r
    ws.write(r, 0, 'PV0 of Residual Value (mil. USD)', calc_fmt)
    ws.write(r, 2, 'mil.$')
    ws.write(r, 3, 'Discounted to year 0.', note_fmt); r += 1
    b_rv_pv0_cell = f'B{r}'

    b_capex_net_row = r
    ws.write(r, 0, 'TCI_net — Capital DC must cover (mil. USD)', calc_fmt)
    ws.write(r, 2, 'mil.$')
    ws.write(r, 3, 'TCI_net = TCI_all_at_once_CapEx - PV0[RV].', note_fmt); r += 1
    b_capex_net_cell = f'B{r}'

    # NREL PVD & CRF
    ws.merge_range(r, 0, r, 3, 'NREL PVD & CRF (BASE)', sub_header_fmt); r += 1
    wr = b_wacc_op_nom_cell
    macrs_15yr = MACRS_15YR
    macrs_5yr = MACRS_5YR

    ws.write(r, 0, 'PVD (15-yr MACRS, existing-nuclear)', calc_fmt)
    pvd15_terms = [f"({val}/(1+{wr})^{i+1})" for i, val in enumerate(macrs_15yr)]
    ws.write_formula(r, 1, "=" + " + ".join(pvd15_terms), dec3_calc_fmt)
    ws.write(r, 3,
        'IRS Publication 946 Table A-1: 15-yr MACRS half-year convention '
        '(applied to Section 45U existing nuclear).',
        note_fmt); r += 1
    b_pvd_15_cell = f'B{r}'

    ws.write(r, 0, 'PVD (5-yr MACRS, new-nuclear)', calc_fmt)
    pvd5_terms = [f"({val}/(1+{wr})^{i+1})" for i, val in enumerate(macrs_5yr)]
    ws.write_formula(r, 1, "=" + " + ".join(pvd5_terms), dec3_calc_fmt)
    ws.write(r, 3,
        'IRS Publication 946 Table A-1: 5-yr MACRS half-year convention '
        '(applied to Section 45Y new-nuclear PTC and Section 48E ITC per '
        'IRA IRC §168(e)(3)(B)(vi)).',
        note_fmt); r += 1
    b_pvd_5_cell = f'B{r}'
    # NOTE: b_pvd_cell (Effective) is defined after the TAX CREDITS block
    # once the ITC/PTC Section (Effective) cell exists.

    ws.write(r, 0, 'CRF (Capital Recovery Factor, Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_op_real_cell},{b_life_cell},1)', pct_calc_fmt); r += 1
    b_crf_life_cell = f'B{r}'

    ws.write(r, 0, 'CRF (Capital Recovery Factor, PPA Duration)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_op_real_cell},{b_ppa_dur_cell},1)', pct_calc_fmt); r += 1
    b_crf_ppa_cell = f'B{r}'

    ws.write(r, 0, 'CRF (Capital Recovery Factor, 10-Year PTC)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_op_real_cell},10,1)', pct_calc_fmt); r += 1
    b_crf_10yr_cell = f'B{r}'

    # Tax Credits
    ws.merge_range(r, 0, r, 3, 'TAX CREDITS & INCENTIVES (IRA/NREL)', sub_header_fmt); r += 1
    ws.write(r, 0, 'Select Tax Credit Type', calc_fmt)
    ws.write(r, 1, 'ITC', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {'validate': 'list', 'source': ['None', 'ITC', 'PTC']}); r += 1
    b_tc_type_cell = f'B{r}'

    ws.write(r, 0, 'ITC Rate selection', calc_fmt)
    ws.write(r, 1, 0.40, pct_fmt)
    ws.data_validation(r, 1, r, 1,
        {'validate': 'list', 'source': [0.06, 0.08, 0.10, 0.30, 0.40, 0.50]}); r += 1
    b_itc_rate_select_cell = f'B{r}'

    ws.write(r, 0, 'Effective ITC Rate applied', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type_cell}="ITC", {b_itc_rate_select_cell}, 0)', pct_calc_fmt); r += 1
    b_itc_eff_cell = f'B{r}'

    ws.write(r, 0, 'ITC/PTC Section (Manual)', calc_fmt)
    ws.write(r, 1, '45U', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {'validate': 'list', 'source': ['45U', '45Y', '48E']})
    ws.write(r, 3,
        '45U: existing-nuclear PTC. 45Y: new-nuclear PTC. 48E: new-nuclear ITC. '
        'This is the user pick; the Effective cell below forces 48E when Tax '
        'Credit Type = ITC.',
        note_fmt); r += 1
    b_tc_section_man_cell = f'B{r}'

    ws.write(r, 0, 'ITC/PTC Section (Effective)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type_cell}="ITC","48E",{b_tc_section_man_cell})',
        input_center_fmt)
    ws.write(r, 3,
        'Effective section used for MACRS lookup and downstream credit logic. '
        'Auto-forces 48E when Tax Credit Type = ITC.',
        note_fmt); r += 1
    b_tc_section_eff_cell = f'B{r}'

    ws.write(r, 0, 'PTC Rate selection ($/MWh, matches Dollar Year)', calc_fmt)
    ws.write(r, 1, 30.00, currency_fmt)
    ws.write(r, 3,
        'Manual entry. Enter the value in the SELECTED Dollar Year vintage: '
        'if Dollar Year=USD2025 use nominal statutory rate (IRA $27.50, bonused $33.00, '
        'default $30 as mid-point); if Dollar Year=USD2022 divide by 1.1 first '
        '(~$27.27 for $30 nominal). PTC is NOT auto-escalated by the Cost Vintage Multiplier.',
        note_fmt); r += 1
    b_ptc_rate_select_cell = f'B{r}'

    ws.write(r, 0, 'Raw Statutory PTC Rate ($/MWh, matches Dollar Year)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type_cell}="PTC", {b_ptc_rate_select_cell}, 0)',
        currency_calc_fmt); r += 1
    b_ptc_raw_cell = f'B{r}'

    ws.write(r, 0, 'Effective Levelized PTC — 60-yr LCOE ($/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_ptc_raw_cell}/(1-{b_tax_cell})) * ({b_crf_life_cell}/{b_crf_10yr_cell})',
        currency_calc_fmt)
    ws.write(r, 3, '10-yr after-tax credit normalized to 60-yr pre-tax LCOE (Mode 1/4).', note_fmt); r += 1
    b_ptc_eff_cell = f'B{r}'

    ws.write(r, 0, 'Effective Levelized PTC — PPA Duration ($/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_ptc_raw_cell}/(1-{b_tax_cell})) * ({b_crf_ppa_cell}/{b_crf_10yr_cell})',
        currency_calc_fmt)
    ws.write(r, 3, '10-yr after-tax credit normalized to PPA-term pre-tax price (Mode 2/3).', note_fmt); r += 1
    b_ptc_eff_ppa_cell = f'B{r}'

    # MACRS Schedule (Auto by Section) + Effective PVD
    ws.merge_range(r, 0, r, 3,
        'MACRS SCHEDULE (AUTO BY ITC/PTC SECTION)', sub_header_fmt); r += 1

    ws.write(r, 0, 'MACRS Schedule (Auto)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_section_eff_cell}="45U","15-year","5-year")',
        input_center_fmt)
    ws.write(r, 3,
        '45U (existing-nuclear PTC) -> 15-yr MACRS; 45Y (new-nuclear PTC) and '
        '48E (new-nuclear ITC) -> 5-yr MACRS. Per IRA §168(e)(3)(B)(vi) and '
        'IRS Publication 946.',
        note_fmt); r += 1
    b_macrs_choice_cell = f'B{r}'

    ws.write(r, 0, 'PVD (Effective, USD per USD basis)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_macrs_choice_cell}="15-year",{b_pvd_15_cell},{b_pvd_5_cell})',
        dec3_calc_fmt)
    ws.write(r, 3,
        'PVD selected by MACRS Schedule. Feeds ProFinFactor below.',
        note_fmt); r += 1
    b_pvd_cell = f'B{r}'

    # ProFinFactor & FCR
    ws.merge_range(r, 0, r, 3, 'EXACT NREL PROFINFACTOR & EFFECTIVE FCR', sub_header_fmt); r += 1
    ws.write(r, 0, 'ProFinFactor (NREL ITC Basis Adj)', calc_fmt)
    ws.write_formula(r, 1,
        f'=(1 - ({b_tax_cell}*{b_pvd_cell}*(1 - 0.5*{b_itc_eff_cell})) - {b_itc_eff_cell})'
        f' / (1 - {b_tax_cell})',
        dec3_calc_fmt)
    ws.write(r, 3, 'Formula: (1 - [Tax * PVD * (1 - 0.5*ITC)] - ITC)/(1-TR)', note_fmt); r += 1
    b_profin_cell = f'B{r}'

    ws.write(r, 0, 'Effective FCR (Fixed Charge Rate, Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'=({b_crf_life_cell}*{b_profin_cell})', pct_calc_fmt)
    ws.write(r, 3, 'FCR matching precise NREL tax shield mechanics (60 Yr).', note_fmt); r += 1
    b_fcr_life_cell = f'B{r}'

    ws.write(r, 0, 'Effective FCR (Fixed Charge Rate, PPA Duration)', calc_fmt)
    ws.write_formula(r, 1, f'=({b_crf_ppa_cell}*{b_profin_cell})', pct_calc_fmt)
    ws.write(r, 3, 'FCR matching precise NREL tax shield mechanics (PPA Term).', note_fmt); r += 1
    b_fcr_ppa_cell = f'B{r}'

    # Cost Estimation & Learning
    ws.merge_range(r, 0, r, 3, 'COST ESTIMATION, MULTIPLES & CONSTRUCTION', header_fmt); r += 1

    # Dollar Year (cost vintage). For C2N the multiplier is applied ON TOP of
    # the existing C2N x1.1 premium that lives inside the O&M / VOM / Fuel
    # formulas, so selecting USD2025 gives a combined x1.21 effect on those
    # items. OCC and GCC have no built-in C2N premium and get the plain x1.1.
    ws.write(r, 0, 'Dollar Year (cost vintage)', calc_fmt)
    ws.write(r, 1, 'USD2025', input_center_fmt)
    ws.data_validation(r, 1, r, 1,
        {'validate': 'list', 'source': ['USD2022', 'USD2025']})
    ws.write(r, 3,
        'USD2022 (default): cost formulas as published. '
        'USD2025: scales OCC, GCC, Total O&M, VOM and Fuel by an ADDITIONAL '
        '1.1 (on top of the C2N x1.1 premium already baked into the O&M / VOM / Fuel formulas).',
        note_fmt); r += 1
    b_dollar_year_cell = f'B{r}'

    ws.write(r, 0, 'Cost Vintage Multiplier (auto)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_dollar_year_cell}="USD2025", 1.1, 1)',
        dec3_calc_fmt)
    ws.write_string(r, 3,
        'Formula: IF(Dollar Year="USD2025", 1.1, 1). '
        'Referenced by OCC, GCC, Total O&M, VOM and Fuel cells below.',
        note_fmt); r += 1
    b_dy_mult_cell = f'B{r}'

    # C2N: GCC = $0 (still 0 after multiplier, but kept as a formula for consistency)
    ws.write(r, 0, 'Grid Connection Cost (GCC) [$/kWe]', calc_fmt)
    ws.write_formula(
        r,
        1,
        f'=IF(EXT_GCC_ENABLED="Yes",EXT_GCC_VALUE,'
        f'0*{b_dy_mult_cell})',
        currency_fmt,
    )
    ws.write(r, 3,
        'Set to $0/kWe for C2N assuming existing infrastructure/connection is leveraged. '
        'Multiplied by Cost Vintage Multiplier for consistency (no effect when base=0).',
        note_fmt); r += 1
    b_gcc_cell = f'B{r}'

    ws.write(r, 0, 'Construction Duration (Years per unit)', calc_fmt)
    ws.write(r, 1, 5, int_fmt)
    ws.data_validation(r, 1, r, 1,
        {'validate': 'list', 'source': [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]}); r += 1
    b_con_dur_cell = f'B{r}'

    # C2N: Default phasing = One by one
    ws.write(r, 0, 'Multi-unit Phasing Strategy', calc_fmt)
    ws.write(r, 1, 'One by one', input_center_fmt)
    dynamic_phasing_list = f'=IF({b_total_units_cell}=1, $AG$1:$AG$1, $AG$1:$AG$4)'
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': dynamic_phasing_list,
        'error_title': 'Invalid Phasing Strategy',
        'error_message': 'When Total Units is 1, the phasing strategy must be "All at once".',
        'show_error': True
    })
    ws.write(r, 3, "Batches are front-loaded for uneven unit counts.", note_fmt); r += 1
    b_phasing_cell = f'B{r}'

    ws.write('AG1', 'All at once')
    ws.write('AG2', 'Two-phase')
    ws.write('AG3', 'Three-phase')
    ws.write('AG4', 'One by one')

    ws.data_validation(b_total_units_cell, {
        'validate': 'integer', 'criteria': '>=',
        'value': f'=IF({b_phasing_cell}="All at once", 1, 2)',
        'error_title': 'Phasing Constraint',
        'error_message': 'Total units cannot be 1 for a phased strategy.'
    })

    ws.write(r, 0, 'Phasing Interval (Months)', calc_fmt)
    ws.write(r, 1, 12, int_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': [0, 12, 24, 36, 48, 60],
        'input_title': 'Annual Intervals Only',
        'input_message': 'Select an interval in multiples of 12 months.',
        'error_title': 'Invalid Interval',
        'error_message': 'Intervals must be multiples of 12 months.'
    })
    r += 1
    b_interval_cell = f'B{r}'

    ws.write(r, 0, 'Learning Rate (LR) - Eq: 0.145 * P^-0.083', calc_fmt)
    ws.write_formula(r, 1, f'=0.145*({b_unit_cap_cell}^-0.083)', pct_calc_fmt)
    ws.write(r, 3, 'Derived from paper. For 1000MW ~8.1%.', note_fmt); r += 1
    b_lr_cell = f'B{r}'

    ws.write(r, 0, 'Apply Multi-Unit Saving', calc_fmt)
    ws.write(r, 1, 'Yes', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {'validate': 'list', 'source': ['Yes', 'None']})
    ws.write(r, 3, 'Bulk construction savings (Abou-Joude et al. 2024)', note_fmt); r += 1
    b_multi_save_cell = f'B{r}'

    # OCC Assumption — selects between Moderate (default) and Conservative
    # C2N OCC values derived from the INL/RPT-22-67964 C2N retrofit study.
    ws.write(r, 0, 'OCC Assumption', calc_fmt)
    ws.write(r, 1, 'Moderate', input_center_fmt)
    ws.data_validation(r, 1, r, 1,
        {'validate': 'list', 'source': ['Moderate', 'Conservative']})
    ws.write(r, 3,
        'Moderate (default): IF(P>=1000, 4583, 6020). '
        'Conservative: IF(P>=1000, 6177, 7525). '
        '20.3% (large) / 24.8% (small) savings vs greenfield per INL/RPT-22-67964.',
        note_fmt); r += 1
    b_occ_assumption_cell = f'B{r}'

    # C2N: OCC formula — branches on OCC Assumption above, scales with vintage
    ws.write(r, 0, 'Overnight Capital Cost (OCC) 1st Unit [$/kWe]', calc_fmt)
    # EXT_OCC_ENABLED replaces the internal first-unit/BOAK OCC estimate.
    # The external value is already USD2025 and is not vintage-escalated.
    # Learning and multi-unit savings remain active downstream.
    ws.write_formula(r, 1,
        f'=IF(EXT_OCC_ENABLED="Yes",EXT_OCC_VALUE,'
        f'IF({b_occ_assumption_cell}="Conservative", '
        f'IF({b_unit_cap_cell}>=1000, 6177, 7525), '
        f'IF({b_unit_cap_cell}>=1000, 4583, 6020))'
        f'*{b_dy_mult_cell})',
        currency_fmt)
    ws.write(
        r,
        3,
        'C2N retrofit OCC from INL/RPT-22-67964. The published savings '
        'percentages refer to the study reference basis. Internal values are '
        'scaled by the Cost Vintage Multiplier. EXT_OCC_VALUE supplies the '
        'USD2025 first-unit/BOAK cost when enabled; learning and multi-unit '
        'savings remain active.',
        note_fmt,
    )
    r += 1
    b_occ_1st_cell = f'B{r}'

    b_n        = b_total_units_cell
    b1_2p      = f"ROUNDUP({b_n}/2, 0)"
    b1_3p      = f"ROUNDUP({b_n}/3, 0)"
    b2_3p      = f"ROUNDUP(({b_n}-{b1_3p})/2, 0)"
    log_factor = f'LOG(1-{b_lr_cell}, 2)'
    # Fleet-average multi-unit savings remain active for internal and
    # externally supplied first-unit/BOAK OCC.
    m_all = (
        f'IF({b_multi_save_cell}="Yes",'
        f'SUMPRODUCT((ROW(INDIRECT("1:"&{b_n}))^0.825)'
        f'/ROW(INDIRECT("1:"&{b_n})))/{b_n},'
        f'1)'
    )

    ws.write(r, 0, 'OCC 2nd Batch Base (without Multi-Unit Saving) [$/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF(OR({b_phasing_cell}="All at once", {b_n}<2), 0,'
        f' {b_occ_1st_cell} * (2^{log_factor}))',
        currency_calc_fmt)
    ws.write(r, 3, 'Pure learning curve base cost for the 2nd phase batch.', note_fmt); r += 1
    b_occ_2nd_batch_base_cell = f'B{r}'

    u_2nd_batch = (f'IF({b_phasing_cell}="Two-phase", {b1_2p}+1,'
                   f' IF({b_phasing_cell}="Three-phase", {b1_3p}+1, 2))')
    ws.write(r, 0, 'OCC 2nd Batch, 1st Unit (with Multi-Unit Saving) [$/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF(OR({b_phasing_cell}="All at once", {b_n}<2), 0,'
        f' {b_occ_2nd_batch_base_cell}'
        f' * IF({b_multi_save_cell}="Yes", ({u_2nd_batch}^0.825)/{u_2nd_batch}, 1))',
        currency_calc_fmt)
    ws.write(r, 3, 'Cost of the first unit in the 2nd batch.', note_fmt); r += 1
    b_occ_2nd_batch_save_cell = f'B{r}'

    ws.write(r, 0, 'Overnight Capital Cost (OCC) Last Unit Base [$/kWe]', calc_fmt)
    pure_last_unit_f = (
        f'=IF({b_phasing_cell}="All at once", {b_occ_1st_cell},'
        f' IF({b_phasing_cell}="Two-phase", {b_occ_1st_cell}*(2^{log_factor}),'
        f' IF({b_phasing_cell}="Three-phase", {b_occ_1st_cell}*(3^{log_factor}),'
        f' {b_occ_1st_cell}*({b_n}^{log_factor}))))'
    )
    ws.write_formula(r, 1, pure_last_unit_f, currency_calc_fmt)
    ws.write(r, 3, 'Pure learning curve base cost of the final batch/unit.', note_fmt); r += 1
    b_occ_last_unit_cell = f'B{r}'

    ws.write(r, 0, 'OCC Last Unit (incl. Multi-Unit Saving) [$/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_multi_save_cell}="Yes",'
        f' {b_occ_last_unit_cell} * ({b_n}^0.825)/{b_n},'
        f' {b_occ_last_unit_cell})',
        currency_calc_fmt)
    ws.write(r, 3, 'Final unit cost with batch learning and bulk discount.', note_fmt); r += 1
    b_occ_last_batch_cell = f'B{r}'

    ws.write(r, 0, 'Effective Average OCC [$/kWe]', calc_fmt)
    ws.write_formula(r, 1, f"=SUM('Cash Flow DCF'!$B$29:$B$78) / {b_n}", currency_calc_fmt)
    ws.write(r, 3, 'Average across all units from DCF sheet.', note_fmt); r += 1
    b_occ_eff_cell = f'B{r}'

    # CFF
    ws.merge_range(r, 0, r, 3, 'NREL CONSTRUCTION FINANCE (CFF / CFC)', sub_header_fmt); r += 1

    tr  = b_tax_cell
    idc = b_wacc_con_nom_cell
    cd  = b_con_dur_cell

    def ai(y):
        return f'(1 + (1-{tr}) * ((1+{idc})^({cd}-{y}-0.5) - 1))'

    cff_0yr  = "1"
    cff_1yr  = f'(1*{ai(0)})'
    cff_2yr  = f'(0.4*{ai(0)} + 0.6*{ai(1)})'
    cff_3yr  = f'(0.2*{ai(0)} + 0.5*{ai(1)} + 0.3*{ai(2)})'
    cff_4yr  = (f'(0.1786062*{ai(0)} + 0.4082179*{ai(1)} '
            f'+ 0.3461886*{ai(2)} + 0.0669873*{ai(3)})')
    cff_5yr  = f'(0.103459*{ai(0)} + 0.267309*{ai(1)} + 0.319984*{ai(2)} + 0.241629*{ai(3)} + 0.067620*{ai(4)})'
    cff_6yr  = f'(0.07*{ai(0)} + 0.18*{ai(1)} + 0.26*{ai(2)} + 0.25*{ai(3)} + 0.18*{ai(4)} + 0.06*{ai(5)})'
    cff_7yr  = f'(0.05*{ai(0)} + 0.14*{ai(1)} + 0.21*{ai(2)} + 0.22*{ai(3)} + 0.20*{ai(4)} + 0.14*{ai(5)} + 0.04*{ai(6)})'
    cff_8yr  = f'(0.04*{ai(0)} + 0.11*{ai(1)} + 0.17*{ai(2)} + 0.19*{ai(3)} + 0.19*{ai(4)} + 0.15*{ai(5)} + 0.10*{ai(6)} + 0.05*{ai(7)})'
    cff_9yr  = f'(0.03*{ai(0)} + 0.08*{ai(1)} + 0.13*{ai(2)} + 0.16*{ai(3)} + 0.17*{ai(4)} + 0.16*{ai(5)} + 0.13*{ai(6)} + 0.09*{ai(7)} + 0.05*{ai(8)})'
    cff_10yr = f'(0.02*{ai(0)} + 0.06*{ai(1)} + 0.10*{ai(2)} + 0.14*{ai(3)} + 0.14*{ai(4)} + 0.15*{ai(5)} + 0.14*{ai(6)} + 0.12*{ai(7)} + 0.08*{ai(8)} + 0.05*{ai(9)})'

    ws.write(r, 0, 'Construction Finance Factor (CFF)', calc_fmt)
    # 10 nested IFs → 11 closing parens
    nested_if_formula = (
        f'=IF({cd}=0, {cff_0yr}, '
        f'IF({cd}=1, {cff_1yr}, '
        f'IF({cd}=2, {cff_2yr}, '
        f'IF({cd}=3, {cff_3yr}, '
        f'IF({cd}=4, {cff_4yr}, '
        f'IF({cd}=5, {cff_5yr}, '
        f'IF({cd}=6, {cff_6yr}, '
        f'IF({cd}=7, {cff_7yr}, '
        f'IF({cd}=8, {cff_8yr}, '
        f'IF({cd}=9, {cff_9yr}, '
        f'IF({cd}=10, {cff_10yr}, 1)'
        f'))))))))))'
    )
    ws.write_formula(r, 1, nested_if_formula, dec3_calc_fmt); r += 1
    b_cff_cell = f'B{r}'

    ws.write(r, 0, 'Total Capital Investment (TCI) [$/kWe] (All at once base)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_occ_1st_cell}*{m_all}+{b_gcc_cell})*{b_cff_cell}',
        currency_calc_fmt); r += 1
    b_tci_kwe_all_at_once_cell = f'B{r}'

    ws.write(r, 0, 'Total Capital Investment (TCI) [$/kWe] (Effective Phased)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_occ_eff_cell}+{b_gcc_cell})*{b_cff_cell}',
        currency_calc_fmt); r += 1
    b_tci_kwe_cell = f'B{r}'

    ws.write(r, 0, 'Construction Financing Cost (CFC) [$/kWe] (All at once base)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_kwe_all_at_once_cell}-({b_occ_1st_cell}*{m_all}+{b_gcc_cell})',
        currency_calc_fmt); r += 1

    ws.write(r, 0, 'Construction Financing Cost (CFC) [$/kWe] (Effective Phased)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_kwe_cell}-({b_occ_eff_cell}+{b_gcc_cell})',
        currency_calc_fmt); r += 1
    b_cfc_kwe_cell = f'B{r}'

    ws.write(r, 0, 'Total Plant CapEx (All at once base) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_kwe_all_at_once_cell}*{b_total_cap_cell}*1000', mill_fmt); r += 1
    b_capex_all_at_once_cell = f'B{r}'

    ws.write(r, 0, 'Total Plant CapEx (Effective Phased) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_tci_kwe_cell}*{b_total_cap_cell}*1000', mill_fmt); r += 1
    b_total_capex_cell = f'B{r}'

    ws.write(r, 0, 'Total Plant OCC Cost Base (mil. USD)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_occ_eff_cell}+{b_gcc_cell})*{b_total_cap_cell}*1000', mill_fmt); r += 1
    b_total_occ_cell = f'B{r}'

    ws.write(r, 0, 'Pre-Tax Equivalent Capital (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_capex_cell}*{b_profin_cell}', mill_fmt); r += 1
    b_eff_pretax_capex_cell = f'B{r}'

    # --- Fill deferred RV formulas ---
    ws.write_formula(b_rv_yr_tau_row, 1,
        f'={b_tci_kwe_all_at_once_cell}*{b_rv_pct_cell}', rv_kwe_fmt)
    ws.write_formula(b_rv_pv0_row, 1,
        f'=({b_rv_yr_tau_cell}*{b_total_cap_cell}*1000)'
        f'/((1+{b_wacc_op_real_cell})^{b_ppa_dur_cell})',
        rv_calc_fmt)
    ws.write_formula(b_capex_net_row, 1,
        f'={b_capex_all_at_once_cell}-{b_rv_pv0_cell}', rv_calc_fmt)

    # O&M — C2N: 10% adder applied to both Moderate and Conservative variants
    ws.merge_range(r, 0, r, 3, 'O&M ESTIMATION', sub_header_fmt); r += 1

    # O&M Projection (moved above Estimated Total O&M so it can drive both
    # the total O&M formula AND the existing VOM / Fuel branching below).
    ws.write(r, 0, 'O&M Projection', calc_fmt)
    ws.write(r, 1, 'Moderate', input_center_fmt)
    ws.data_validation(r, 1, r, 1,
        {'validate': 'list', 'source': ['Moderate', 'Conservative']})
    ws.write(r, 3,
        'Moderate (default): 181*P^-0.28*(0.53/N+0.47)*1.1. '
        'Conservative: 248.6*P^-0.305*(0.53/N+0.47)*1.1. '
        'C2N 10% adder applies to both per Hansen et al. 2022.',
        note_fmt); r += 1
    b_proj_select_cell = f'B{r}'
    b_vom_future_cell = f"B{r + 2}"
    ws.write(r, 0, 'Estimated Total O&M (USD/MWh)', calc_fmt)
    # When external FOM is enabled, reverse-calculate displayed Total O&M
    # from external FOM and resolved VOM. Fuel is intentionally excluded.
    # The internal path retains the C2N brownfield and vintage multipliers.
    ws.write_formula(
        r,
        1,
        f'=IF(EXT_FOM_ENABLED="Yes",'
        f'EXT_FOM_VALUE/(8.760*{b_cf_cell})+{b_vom_future_cell},'
        f'IF({b_proj_select_cell}="Conservative",'
        f'248.6*({b_unit_cap_cell}^-0.305),'
        f'181*({b_unit_cap_cell}^-0.28))'
        f'*((0.53/{b_total_units_cell})+0.47)'
        f'*1.1*{b_dy_mult_cell})',
        currency_fmt,
    )
    ws.write(
        r,
        3,
        'When EXT_FOM_ENABLED="Yes", Estimated Total O&M is '
        'reverse-calculated as EXT_FOM_VALUE/(8.760*CF)+VOM. '
        'Fuel is excluded. Calculated Fixed O&M uses EXT_FOM_VALUE directly.',
        note_fmt,
    )
    r += 1
    b_est_tot_om_cell = f'B{r}'

    ws.write(r, 0, 'Variable O&M Cost (USD/MWh)', calc_fmt)
    # Variable O&M and Fuel — branch on O&M Projection only (no size split).
    # Both branches carry the C2N 10% adder (x1.1) per Hansen et al. (2022),
    # then the Cost Vintage Multiplier on top (x1.1 more for USD2025 -> x1.21).
    vom_f = (
        f'=IF(EXT_VOM_ENABLED="Yes",EXT_VOM_VALUE,'
        f'IF({b_proj_select_cell}="Conservative",2.8*1.1,2.6*1.1)'
        f'*{b_dy_mult_cell})'
    )
    ws.write_formula(r, 1, vom_f, currency_fmt)
    ws.write(r, 3,
        'Moderate: 2.6 x 1.1 (C2N premium). Conservative: 2.8 x 1.1. '
        'Multiplied by Cost Vintage Multiplier (USD2025 adds another x1.1 -> total x1.21).',
        note_fmt); r += 1
    b_vom_cell = f'B{r}'

    ws.write(r, 0, 'Fuel Cost (USD/MWh)', calc_fmt)
    fuel_f = (
        f'=IF(EXT_FUEL_ENABLED="Yes",EXT_FUEL_VALUE,'
        f'IF({b_proj_select_cell}="Conservative",12.1*1.1,11*1.1)'
        f'*{b_dy_mult_cell})'
    )
    ws.write_formula(r, 1, fuel_f, currency_fmt)
    ws.write(r, 3,
        'Moderate: 11 x 1.1 (C2N premium). Conservative: 12.1 x 1.1. '
        'Multiplied by Cost Vintage Multiplier (USD2025 adds another x1.1 -> total x1.21).',
        note_fmt); r += 1
    b_fuel_cell = f'B{r}'

    ws.write(r, 0, 'Calculated Fixed O&M ($/kWe-yr)', calc_fmt)
    ws.write_formula(
        r,
        1,
        f'=IF(EXT_FOM_ENABLED="Yes",EXT_FOM_VALUE,'
        f'({b_est_tot_om_cell}-{b_vom_cell})'
        f'*8.760*{b_cf_cell})',
        currency_fmt,
    )
    r += 1
    b_fom_kwe_cell = f'B{r}'

    ws.write(r, 0, 'Total Annual Fixed O&M (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_fom_kwe_cell}*{b_total_cap_cell}*1000', mill_fmt); r += 1
    b_total_fom_cell = f'B{r}'

    ws.write(r, 0, 'Total Variable O&M ($/MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_vom_cell}+{b_fuel_cell}', currency_fmt); r += 1
    b_total_vom_cell = f'B{r}'

    # =========================================================
    # MODE 1: REGULAR LCOE
    # =========================================================
    ws.merge_range(r, 0, r, 3, 'MODE 1: REGULAR LCOE', header_fmt); r += 1

    ws.write(r, 0, 'Annualized Capital Cost (GROSS, 60-yr) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_capex_all_at_once_cell}*{b_fcr_life_cell}', mill_fmt)
    ws.write(r, 3, 'Uses GROSS CapEx — LCOE is 60-yr, RV does not apply.', note_fmt); r += 1
    b_m1_cap = f'B{r}'

    ws.write(r, 0, 'Annual Fixed O&M (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_fom_cell}', mill_fmt); r += 1
    b_m1_fom = f'B{r}'

    ws.write(r, 0, 'Total Annual Fixed Cost (All at once base) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_cap}+{b_m1_fom}', mill_fmt); r += 1
    b_m1_tot_fix = f'B{r}'

    ws.write(r, 0, 'Annual Generation (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_cap_cell}*8760*{b_cf_cell}', int_fmt); r += 1
    b_m1_gen = f'B{r}'

    ws.write(r, 0, 'Annual IT Load Generation (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}*{b_it_share_cell}', int_fmt); r += 1
    b_m1_it_gen = f'B{r}'

    ws.write(r, 0, 'MODE 1 LCOE (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'=({b_m1_tot_fix}/{b_m1_gen})+{b_total_vom_cell}-{b_ptc_eff_cell}',
        result_large_fmt); r += 1
    b_lcoe_std_cell = f'B{r}'

    ws.write(r, 0, 'MODE 1 LCOE ($/MWh-IT) (Standard, All at once)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_std_cell}/{b_it_share_cell}', result_it_fmt); r += 1
    b_m1_it_std_price = f'B{r}'

    ws.write(r, 0, 'MODE 1 EFFECTIVE LCOE (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f"='Cash Flow DCF'!B9", phased_result_fmt)
    ws.write(r, 3, 'Pulled from DCF B9 — 60-yr basis, RV has no effect.', note_fmt); r += 1
    b_lcoe_phased_cell = f'B{r}'

    ws.write(r, 0, 'MODE 1 EFFECTIVE LCOE ($/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_phased_cell}/{b_it_share_cell}', phased_result_fmt); r += 1
    b_m1_it_phased_price = f'B{r}'

    ws.write(r, 0, 'Target Project IRR (Nominal)', calc_fmt)
    ws.write_formula(r, 1, f'={b_wacc_op_nom_cell}', metric_fmt); r += 1

    ws.write(r, 0, 'Simple ROI (Lifetime)', calc_fmt)
    ws.write_formula(r, 1,
        f'=((({b_lcoe_std_cell}+{b_ptc_eff_cell})*{b_m1_gen})'
        f' - ({b_m1_fom} + ({b_total_vom_cell})*{b_m1_gen}))*{b_life_cell}'
        f' / {b_capex_all_at_once_cell} - 1', metric_fmt); r += 1

    # =========================================================
    # MODE 2: TWO-PART PPA
    # =========================================================
    ws.merge_range(r, 0, r, 3, 'MODE 2: TWO-PART PPA', header_fmt); r += 1

    ws.write(r, 0, 'Contracted Power (Per Unit)', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_load_cell}/{b_total_units_cell}', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'decimal', 'criteria': '<=', 'value': f'={b_unit_cap_cell}',
        'error_message': 'Cannot exceed Unit Reactor Capacity.'
    })
    r += 1
    b_m2_per_u = f'B{r}'

    ws.write(r, 0, 'IT Load Share (as CF)', calc_fmt)
    ws.write_formula(r, 1, f'={b_it_share_cell}', pct_calc_fmt); r += 1

    ws.write(r, 0, 'Total Contracted Capacity (MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_units_cell}*{b_m2_per_u}', int_fmt); r += 1
    b_m2_tot_mw = f'B{r}'

    ws.write(r, 0, 'Annual Capital Recovery (PPA, NET of RV) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_capex_net_cell}*{b_fcr_ppa_cell}', mill_fmt)
    ws.write(r, 3,
        'Uses NET CapEx (gross minus PV0[RV]) — RV reduces capital buyer must recover.',
        note_fmt); r += 1
    b_m2_cap_rec = f'B{r}'

    ws.write(r, 0, 'Total Fixed Revenue Requirement (All at once) (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m2_cap_rec}+{b_m1_fom}', mill_fmt); r += 1
    b_m2_tot_req = f'B{r}'

    ws.write(r, 0, 'Fixed Cost ($/MWh) [Standard, All at once]', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_tot_req}/({b_m2_tot_mw}*8760*{b_cf_cell})',
        currency_calc_fmt); r += 1
    b_m2_fix_std = f'B{r}'

    ws.write(r, 0, 'MODE 2 TOTAL PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_fix_std}+{b_total_vom_cell}-{b_ptc_eff_ppa_cell}',
        result_large_fmt); r += 1
    b_m2_std = f'B{r}'

    ws.write(r, 0, 'Fixed Cost ($/MWh-IT) [Standard, All at once]', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_tot_req}/({b_m2_tot_mw}*8760*{b_cf_cell}*{b_it_share_cell})',
        currency_calc_fmt); r += 1
    b_m2_fix_it = f'B{r}'

    ws.write(r, 0, 'MODE 2 PPA ($/MWh-IT) (Standard, All at once)', result_it_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_fix_it}+(({b_total_vom_cell}-{b_ptc_eff_ppa_cell})/{b_it_share_cell})',
        result_it_fmt); r += 1
    b_m2_it_std_price = f'B{r}'

    ws.write(r, 0, 'MODE 2 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f"='Cash Flow DCF'!B11", phased_result_fmt)
    ws.write(r, 3, 'Pulled from DCF B11 — includes RV credit via row 87.', note_fmt); r += 1
    b_m2_eff = f'B{r}'

    ws.write(r, 0, 'MODE 2 EFFECTIVE PPA ($/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_fix_it}+(({b_m2_eff}-{b_m2_fix_std})/{b_it_share_cell})',
        phased_result_fmt); r += 1
    b_m2_it_phased_price = f'B{r}'

    ws.write(r, 0, 'Target Project IRR (Nominal)', calc_fmt)
    ws.write_formula(r, 1, f'={b_wacc_op_nom_cell}', metric_fmt); r += 1

    ws.write(r, 0, 'Simple ROI (Contract Term)', calc_fmt)
    ws.write_formula(r, 1,
        f'=((({b_m2_std}+{b_ptc_eff_ppa_cell})*({b_m2_tot_mw}*8760*{b_cf_cell}))'
        f' - ({b_m1_fom} + ({b_total_vom_cell})*({b_m2_tot_mw}*8760*{b_cf_cell})))'
        f'*{b_ppa_dur_cell} / {b_capex_all_at_once_cell} - 1', metric_fmt); r += 1

    # =========================================================
    # MODE 3: SHARED RISK
    # =========================================================
    ws.merge_range(r, 0, r, 3, 'MODE 3: SHARED RISK', header_fmt); r += 1

    ws.write(r, 0, 'Grid Electricity Price ($/MWh)', calc_fmt)
    ws.write(r, 1, 35.00, currency_fmt); r += 1
    b_m3_grid = f'B{r}'

    ws.write(r, 0, 'DC Load Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_lf_cell}', pct_calc_fmt); r += 1

    ws.write(r, 0, 'Gross Annual Fixed Cost (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m2_tot_req}', mill_fmt)
    ws.write(r, 3, 'Inherits NET CapEx from Mode 2 — RV already applied.', note_fmt); r += 1
    b_m3_gross = f'B{r}'

    ws.write(r, 0, 'Total Generation (Plant)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}', int_fmt); r += 1

    ws.write(r, 0, 'DC Consumption (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_load_cell}*8760*{b_dc_lf_cell}', int_fmt); r += 1
    b_m3_dc_cons = f'B{r}'

    ws.write(r, 0, 'Gen/DC Balance (MWh, signed)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}-{b_m3_dc_cons}', int_fmt); r += 1
    b_m3_exp_vol = f'B{r}'

    ws.write(r, 0, 'Wholesale Settlement (mil. USD, signed)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_exp_vol}*{b_m3_grid}', mill_fmt); r += 1
    b_m3_exp_rev = f'B{r}'

    ws.write(r, 0, 'Net Annual Fixed Cost (mil. USD)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_gross}-{b_m3_exp_rev}', mill_fmt); r += 1
    b_m3_net_fix = f'B{r}'

    # FIX: b_m3_net_fix defined above, b_m3_net_lev assigned after write
    ws.write(r, 0, 'Net Levelized Fixed ($/MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_net_fix}/{b_m3_dc_cons}', currency_calc_fmt); r += 1
    b_m3_net_lev = f'B{r}'

    ws.write(r, 0, 'MODE 3 PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'={b_m3_net_lev}+({b_total_vom_cell}-{b_ptc_eff_ppa_cell})*{b_m1_gen}/{b_m3_dc_cons}',
        result_large_fmt)
    ws.write(r, 3, 'Full underwrite: (F + (VOM-PTC) x nuclear gen - signed settlement) / DC consumption.', note_fmt); r += 1
    b_m3_std = f'B{r}'

    ws.write(r, 0, 'IT Load Consumption (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_dc_cons}*{b_it_share_cell}', int_fmt); r += 1
    b_m3_it_cons = f'B{r}'

    ws.write(r, 0, 'MODE 3 PPA ($/MWh-IT) (Standard, All at once)', result_it_fmt)
    ws.write_formula(r, 1,
        f'=({b_m3_net_fix}+(({b_total_vom_cell}-{b_ptc_eff_ppa_cell})*{b_m1_gen}))/{b_m3_it_cons}',
        result_it_fmt); r += 1
    b_m3_it_std_price = f'B{r}'

    ws.write(r, 0, 'MODE 3 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f"='Cash Flow DCF'!B13", phased_result_fmt)
    ws.write(r, 3, 'Pulled from DCF B13 — includes RV credit via row 87.', note_fmt); r += 1
    b_m3_eff = f'B{r}'

    # FIX: IT phased price = phased PPA / IT share
    ws.write(r, 0, 'MODE 3 EFFECTIVE PPA ($/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_m3_eff}/{b_it_share_cell}', phased_result_fmt); r += 1
    b_m3_it_phased_price = f'B{r}'

    ws.write(r, 0, 'Target Project IRR (Nominal)', calc_fmt)
    ws.write_formula(r, 1, f'={b_wacc_op_nom_cell}', metric_fmt); r += 1

    ws.write(r, 0, 'Simple ROI (Lifetime)', calc_fmt)
    ws.write_formula(r, 1,
        f'=((({b_m3_std}*{b_m3_dc_cons}+{b_m3_exp_rev})'
        f'+({b_ptc_eff_ppa_cell}*{b_m1_gen}))'
        f'-({b_m1_fom}+({b_total_vom_cell})*{b_m1_gen}))*{b_ppa_dur_cell}'
        f'/{b_capex_all_at_once_cell}-1', metric_fmt); r += 1

    # =========================================================
    # MODE 4: MANKALA
    # =========================================================
    ws.merge_range(r, 0, r, 3, 'MODE 4: MANKALA', header_fmt); r += 1

    ws.write(r, 0, 'DC Cost of Capital (Real)', calc_fmt)
    ws.write(r, 1, 0.00, pct_fmt); r += 1
    b_m4_dc_cost = f'B{r}'

    ws.write(r, 0, 'DC Ownership Share', calc_fmt)
    ws.write(r, 1, 0.40, pct_fmt); r += 1
    b_m4_share = f'B{r}'

    ws.write(r, 0, 'Blended WACC', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_dc_cost})+((1-{b_m4_share})*{b_wacc_op_real_cell})',
        pct_calc_fmt); r += 1
    b_m4_wacc = f'B{r}'

    ws.write(r, 0, 'Blended CRF (Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_m4_wacc},{b_life_cell},1)', pct_calc_fmt); r += 1
    b_m4_crf = f'B{r}'

    ws.write(r, 0, 'Mankala Base Price (Cost, All at once)', calc_fmt)
    ws.write_formula(r, 1,
        f'=((({b_capex_all_at_once_cell}*{b_m4_crf}*{b_profin_cell})+{b_m1_fom})/{b_m1_gen})'
        f'+{b_total_vom_cell}-{b_ptc_eff_cell}', currency_calc_fmt)
    ws.write(r, 3, 'Uses GROSS CapEx — Mankala is 60-yr, RV does not apply.', note_fmt); r += 1
    b_m4_base = f'B{r}'

    ws.write(r, 0, 'Market Purchase Price', calc_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_std_cell}', currency_calc_fmt)
    ws.write(r, 3, 'Market price = LCOE (Standard, GROSS) — RV does not apply.', note_fmt); r += 1
    b_m4_market = f'B{r}'

    ws.write(r, 0, 'MODE 4 AVG PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_base})+((1-{b_m4_share})*{b_m4_market})',
        result_large_fmt); r += 1
    b_m4_std = f'B{r}'

    ws.write(r, 0, 'MODE 4 AVG PPA ($/MWh-IT) (Standard, All at once)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_m4_std}/{b_it_share_cell}', result_it_fmt); r += 1
    b_m4_it_std_price = f'B{r}'

    ws.write(r, 0, 'MODE 4 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_base})+((1-{b_m4_share})*{b_lcoe_phased_cell})',
        phased_result_fmt)
    ws.write(r, 3,
        'DC share at Mankala cost (GROSS 60-yr). Utility share at phased LCOE (no RV).',
        note_fmt); r += 1
    b_m4_eff = f'B{r}'

    ws.write(r, 0, 'MODE 4 EFFECTIVE AVG PPA ($/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_m4_eff}/{b_it_share_cell}', phased_result_fmt); r += 1
    b_m4_it_phased_price = f'B{r}'

    ws.write(r, 0, 'Implied IRR (Blended)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m4_wacc}', metric_fmt); r += 1

    # ==========================================
    # SHEET 2: CASH FLOW DCF
    # ==========================================
    ws_cf = workbook.add_worksheet('Cash Flow DCF')
    ws_cf.set_column('A:A', 30)
    ws_cf.set_column('B:DB', 18)

    s1     = f"'{sheet_name}'!"
    wacc_r = f"{s1}{b_wacc_op_real_cell}"

    ws_cf.write('A1', 'DCF CALCULATION ENGINE', header_fmt)
    ws_cf.write('A2', 'Total NPV Costs ($)', sub_header_fmt)
    ws_cf.write_formula('B2',
        f'=((NPV({wacc_r}, C15:DB15) + NPV({wacc_r}, C16:DB16)) * (1 + {wacc_r}))'
        f' + NPV({wacc_r}, C18:DB18) + NPV({wacc_r}, C19:DB19)', currency_fmt)

    ws_cf.write('A3', 'Total NPV Generation (MWh)', sub_header_fmt)
    ws_cf.write_formula('B3', f'=NPV({wacc_r}, C22:DB22)', int_fmt)

    ws_cf.write('A4', 'Total NPV PTC ($)', sub_header_fmt)
    ws_cf.write_formula('B4', f'=NPV({wacc_r}, C17:DB17)', currency_fmt)

    ws_cf.write('A5', 'Levelized OCC Base ($/MWh)', sub_header_fmt)
    ws_cf.write_formula('B5', f'=-((NPV({wacc_r}, C15:DB15))*(1+{wacc_r}))/B3', currency_fmt)

    ws_cf.write('A6', 'Levelized CFF Share of Capital ($/MWh) - legacy split, not IDC', sub_header_fmt)
    ws_cf.write_formula('B6', f'=-((NPV({wacc_r}, C16:DB16))*(1+{wacc_r}))/B3', currency_fmt)

    ws_cf.write('A7', 'Levelized Fixed O&M ($/MWh)', sub_header_fmt)
    ws_cf.write_formula('B7', f'=-(NPV({wacc_r}, C18:DB18))/B3', currency_fmt)

    ws_cf.write('A8', 'Levelized VOM + Fuel ($/MWh)', sub_header_fmt)
    ws_cf.write_formula('B8', f'=-(NPV({wacc_r}, C19:DB19))/B3', currency_fmt)

    # B9: 60-yr LCOE — RV EXCLUDED
    ws_cf.write('A9', 'Effective LCOE (Mode 1) — 60-yr, no RV', sub_header_fmt)
    ws_cf.write_formula('B9', '=-(B2 + B4) / B3', currency_fmt)

    ws_cf.write('A10', 'Levelized PTC ($/MWh)', sub_header_fmt)
    ws_cf.write_formula('B10', f'=(NPV({wacc_r}, C17:DB17))/B3', currency_fmt)

    # B11: Mode 2 — 30-yr PPA, RV INCLUDED
    # PTC now NPV-integrated from row 17 over the PPA horizon (parallel to
    # B9's treatment of Mode 1) instead of subtracting the 60-yr-levelized
    # scalar b_ptc_eff_cell. Aligns every term with the PPA denominator.
    ws_cf.write('A11', 'Effective PPA (Mode 2) — 30-yr, RV applied', sub_header_fmt)
    ws_cf.write_formula('B11',
        f'=(-((NPV({wacc_r}, C15:DB15) + NPV({wacc_r}, C16:DB16)) * (1 + {wacc_r}))'
        f' - NPV({wacc_r}, C87:DB87)'
        f' - NPV({wacc_r}, C84:DB84)'
        f' - NPV({wacc_r}, C17:DB17)) / NPV({wacc_r}, C83:DB83)'
        f' + {s1}{b_total_vom_cell}',
        currency_fmt)

    # B13: Mode 3 — 30-yr PPA, RV INCLUDED
    ws_cf.write('A13', 'Effective PPA (Mode 3) — 30-yr, RV applied', sub_header_fmt)
    ws_cf.write_formula('B13',
        f'=((-((NPV({wacc_r}, C15:DB15) + NPV({wacc_r}, C16:DB16)) * (1 + {wacc_r}))'
        f' - NPV({wacc_r}, C87:DB87)'
        f' - NPV({wacc_r}, C84:DB84)'
        f' + {s1}{b_total_vom_cell}*NPV({wacc_r}, C82:DB82)'
        f' - NPV({wacc_r}, C17:DB17))'
        f' - NPV({wacc_r}, C85:DB85)) / NPV({wacc_r}, C86:DB86)',
        currency_fmt)

    ws_cf.write('A14', 'Project Year',                         header_fmt)
    ws_cf.write('A15', 'CAPEX: OCC Base (Negative)',           sub_header_fmt)
    ws_cf.write('A16', 'CAPEX: CFF Share of Capital (Negative) - legacy split, not IDC', sub_header_fmt)
    ws_cf.write('A17', 'PTC Revenue (Positive)',               sub_header_fmt)
    ws_cf.write('A18', 'Fixed O&M (Negative) [60 Yr]',        sub_header_fmt)
    ws_cf.write('A19', 'Variable O&M + Fuel (Negative)',       sub_header_fmt)
    ws_cf.write('A20', 'Net Cash Flow',                        header_fmt)
    ws_cf.write('A21', 'Total Opex+Capex',                     sub_header_fmt)
    ws_cf.write('A22', 'Total Generation [60 Yr]',             sub_header_fmt)
    ws_cf.write('A23', 'CapEx + FOM ($) [60 Yr]',             sub_header_fmt)
    ws_cf.write('A24', 'Contracted Gen M2 (MWh) [60 Yr]',     sub_header_fmt)
    ws_cf.write('A25', 'Export/Backup Settlement M3 ($, signed) [60 Yr]', sub_header_fmt)
    ws_cf.write('A26', 'DC Cons M3 (MWh) [60 Yr]',            sub_header_fmt)
    # FIX #1:A27 label was missing — added here
    ws_cf.write('A27', 'PPA Revenue (effective LCOE) ($)',     sub_header_fmt)
    ws_cf.write('A28', 'UNIT START YEARS Matrix',              header_fmt)
    ws_cf.write('B28', 'Unit OCC ($/kWe)',                     header_fmt)

    s1_b_n   = f"{s1}{b_total_units_cell}"
    s1_b1_2p = f"ROUNDUP({s1_b_n}/2, 0)"
    s1_b1_3p = f"ROUNDUP({s1_b_n}/3, 0)"
    s1_b2_3p = f"ROUNDUP(({s1_b_n}-{s1_b1_3p})/2, 0)"
    log_f    = f"LOG(1-{s1}{b_lr_cell}, 2)"

    for u in range(1, 51):
        sf = (
            f'=IF({u}>{s1_b_n}, 0,'
            f' IF({s1}{b_phasing_cell}="All at once", 1,'
            f' IF({s1}{b_phasing_cell}="Two-phase",'
            f'  IF({u}<={s1_b1_2p}, 1, 1+INT({s1}{b_interval_cell}/12)),'
            f' IF({s1}{b_phasing_cell}="Three-phase",'
            f'  IF({u}<={s1_b1_3p}, 1,'
            f'   IF({u}<=({s1_b1_3p}+{s1_b2_3p}), 1+INT({s1}{b_interval_cell}/12),'
            f'    1+INT(2*{s1}{b_interval_cell}/12))),'
            f'  1+INT(({u}-1)*{s1}{b_interval_cell}/12)))))'
        )
        ws_cf.write_formula(27 + u, 0, sf)


        batch_idx_expr = (
            f'IF({s1}{b_phasing_cell}="All at once", 1,'
            f' IF({s1}{b_phasing_cell}="Two-phase",'
            f'  IF({u}<={s1_b1_2p}, 1, 2),'
            f' IF({s1}{b_phasing_cell}="Three-phase",'
            f'  IF({u}<={s1_b1_3p}, 1, IF({u}<=({s1_b1_3p}+{s1_b2_3p}), 2, 3)),'
            f'  {u})))'
        )
        # b_occ_1st_cell already resolves the external BOAK override.
        # Batch learning and multi-unit savings are applied downstream.
        occ_unit_f = (
            f'=IF({u}>{s1_b_n},0,'
            f'{s1}{b_occ_1st_cell}*({batch_idx_expr}^{log_f})'
            f'*IF({s1}{b_multi_save_cell}="Yes",'
            f'({u}^0.825)/{u},1))'
        )
        ws_cf.write_formula(27 + u, 1, occ_unit_f, currency_calc_fmt)

    ws_cf.write('A81', '--- PPA TERM SPECIFIC DCF ---',                       header_fmt)
    ws_cf.write('A82', 'PPA Gen (Total Plant)',                                sub_header_fmt)
    ws_cf.write('A83', 'PPA Gen (M2 Contracted)',                              sub_header_fmt)
    ws_cf.write('A84', 'PPA FOM (Negative)',                                   sub_header_fmt)
    ws_cf.write('A85', 'PPA Export/Backup Settle M3 (Signed $)',               sub_header_fmt)
    ws_cf.write('A86', 'PPA DC Cons M3 (MWh)',                                 sub_header_fmt)
    ws_cf.write('A87', 'PPA Residual Value Credit (Positive $) — M2/M3 only', sub_header_fmt)

    for col in range(2, 102):
        col_let = xlsxwriter.utility.xl_col_to_name(col)
        yr      = col - 1
        ws_cf.write(13, col, yr, input_center_fmt)

        unit_gen = f'({s1}{b_m1_gen}/{s1}{b_total_units_cell})'
        cd       = f'{s1}{b_con_dur_cell}'
        life     = f'{s1}{b_life_cell}'
        ppa_dur  = f'{s1}{b_ppa_dur_cell}'

        c_flag   = (f'($A$29:$A$78>0)*({yr}>=$A$29:$A$78)'
                    f'*({yr}<($A$29:$A$78+{cd}))')
        c_flag_0 = f'($A$29:$A$78>0)*({yr}=$A$29:$A$78)'
        op_flag  = (f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                    f'*({yr}<($A$29:$A$78+{cd}+{life}))')
        ppa_flag = (f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                    f'*({yr}<($A$29:$A$78+{cd}+{ppa_dur}))')

        drawdown_array_str = " + ".join([
            f"(({yr} - $A$29:$A$78 + 1) = {i}) * '{sheet_name}'!$AS${i+1}"
            for i in range(1, 11)
        ])

        raw_occ_math = (
            f'IF({cd}>0,'
            f' -SUMPRODUCT({c_flag} * ($B$29:$B$78 + {s1}{b_gcc_cell})'
            f'  * ({drawdown_array_str}))'
            f' * ({s1}{b_unit_cap_cell} * 1000 * {s1}{b_profin_cell}),'
            f' -SUMPRODUCT({c_flag_0} * ($B$29:$B$78 + {s1}{b_gcc_cell}))'
            f' * ({s1}{b_unit_cap_cell} * 1000 * {s1}{b_profin_cell}))'
        )

        occ_f      = f'=({raw_occ_math}) / {s1}{b_cff_cell}'
        cfc_f      = f'=({raw_occ_math}) * (1 - 1/{s1}{b_cff_cell})'
        gen_f      = f'=SUMPRODUCT({op_flag})*{unit_gen}'
        fom_f      = f'=-SUMPRODUCT({op_flag})*({s1}{b_m1_fom}/{s1}{b_total_units_cell})'
        vom_f      = f'=-{col_let}22*({s1}{b_total_vom_cell})'
        ptc_flag   = (f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                      f'*({yr}<($A$29:$A$78+{cd}+10))')
        ptc_f      = (f'=SUMPRODUCT({ptc_flag})*{unit_gen}'
                      f'*({s1}{b_ptc_raw_cell}/(1-{s1}{b_tax_cell}))')
        net_f      = f'=SUM({col_let}15:{col_let}19) + ({col_let}22*{s1}{b_lcoe_std_cell})'
        opex_capex = f'=({col_let}15+{col_let}16+{col_let}18+{col_let}19)'

        ws_cf.write_formula(14, col, occ_f,      currency_fmt)
        ws_cf.write_formula(15, col, cfc_f,      currency_fmt)
        ws_cf.write_formula(16, col, ptc_f,      currency_fmt)
        ws_cf.write_formula(17, col, fom_f,      currency_fmt)
        ws_cf.write_formula(18, col, vom_f,      currency_fmt)
        ws_cf.write_formula(19, col, net_f,      currency_calc_fmt)
        ws_cf.write_formula(20, col, opex_capex, currency_fmt)
        ws_cf.write_formula(21, col, gen_f,      int_fmt)

        ws_cf.write_formula(22, col, f'=({col_let}15+{col_let}16+{col_let}18)', currency_fmt)
        ws_cf.write_formula(23, col,
            f'={col_let}22 * ({s1}{b_m2_tot_mw}/{s1}{b_total_cap_cell})', int_fmt)
        # DC-ramp Mode 3 (chart-data mirror):
        #   Excel row 26 = DC consumption ramps with commissioned units:
        #                  MIN(units_online * unit_cap_MW, DC_peak_MW) * lambda_DC * 8760.
        #                  Under commissioning ramp DC load rises with fleet; capped at
        #                  DC_peak once fleet reaches parity. Refueling/outage does NOT
        #                  reduce DC demand (Case A backup cost surfaces in Row 25).
        #   Excel row 25 = Export/backup settlement = (Row 22 - Row 26) x p_grid, signed.
        ws_cf.write_formula(25, col,
            f'=IF(SUMPRODUCT({op_flag})>0,'
            f' MIN(SUMPRODUCT({op_flag})*{s1}{b_unit_cap_cell},'
            f' {s1}{b_dc_load_cell})*{s1}{b_dc_lf_cell}*8760, 0)',
            int_fmt)
        ws_cf.write_formula(24, col,
            f'=({col_let}22 - {col_let}26) * {s1}{b_m3_grid}', currency_fmt)
        # Excel row 27 = PPA Revenue (unchanged)
        ws_cf.write_formula(26, col,
            f'={col_let}22 * {s1}{b_lcoe_phased_cell}', currency_fmt)

        ppa_gen_f = f'=SUMPRODUCT({ppa_flag})*{unit_gen}'
        ppa_fom_f = (f'=-SUMPRODUCT({ppa_flag})'
                     f'*({s1}{b_m1_fom}/{s1}{b_total_units_cell})')

        rv_flag = (f'($A$29:$A$78>0)*({yr}=($A$29:$A$78+{cd}+{ppa_dur}))')
        rv_f = (
            f'=SUMPRODUCT({rv_flag} * ($B$29:$B$78 + {s1}{b_gcc_cell}))'
            f' * {s1}{b_cff_cell}'
            f' * ({s1}{b_unit_cap_cell} * 1000 * {s1}{b_profin_cell})'
            f' * {s1}{b_rv_pct_cell}'
        )

        ws_cf.write_formula(81, col, ppa_gen_f, int_fmt)
        ws_cf.write_formula(82, col,
            f'={col_let}82 * ({s1}{b_m2_tot_mw}/{s1}{b_total_cap_cell})', int_fmt)
        ws_cf.write_formula(83, col, ppa_fom_f, currency_fmt)
        # DC-ramp Mode 3:
        #   Row 86 = DC consumption ramps with commissioned units under phased build:
        #            MIN(units_online * unit_cap_MW, DC_peak_MW) * lambda_DC * 8760.
        #            DC load grows with fleet during commissioning ramp (2029-2036 for
        #            phased Greenfield), then caps at DC_peak. Refueling/outages do NOT
        #            reduce DC demand -> Case A shortfall surfaces as negative Row 85.
        #   Row 85 = (Row 82 - Row 86) x p_grid, signed:
        #            positive -> export revenue; negative -> grid backup cost.
        ws_cf.write_formula(85, col,
            f'=IF(SUMPRODUCT({ppa_flag})>0,'
            f' MIN(SUMPRODUCT({ppa_flag})*{s1}{b_unit_cap_cell},'
            f' {s1}{b_dc_load_cell})*{s1}{b_dc_lf_cell}*8760, 0)',
            int_fmt)
        ws_cf.write_formula(84, col,
            f'=({col_let}82 - {col_let}86) * {s1}{b_m3_grid}',
            currency_fmt)
        ws_cf.write_formula(86, col, rv_f, currency_fmt)

    # ==========================================
    # CHART DATA TABLE — 4 rows
    # ==========================================
    ws.write('AA1', 'LCOE')
    ws.write('AA2', 'Two-Part\nPPA')
    ws.write('AA3', 'Shared-Risk')
    ws.write('AA4', 'Mankala')

    ws.write_formula('AB1', f'={b_lcoe_std_cell}')
    ws.write_formula('AB2', f'={b_m2_std}')
    ws.write_formula('AB3', f'={b_m3_std}')
    ws.write_formula('AB4', f'={b_m4_std}')

    ws.write_formula('AC1', f'={b_m1_it_std_price}')
    ws.write_formula('AC2', f'={b_m2_it_std_price}')
    ws.write_formula('AC3', f'={b_m3_it_std_price}')
    ws.write_formula('AC4', f'={b_m4_it_std_price}')

    ws.write_formula('AD1', f'={b_lcoe_phased_cell}')
    ws.write_formula('AD2', f'={b_m2_eff}')
    ws.write_formula('AD3', f'={b_m3_eff}')
    ws.write_formula('AD4', f'={b_m4_eff}')

    ws.write_formula('AE1', f'={b_m1_it_phased_price}')
    ws.write_formula('AE2', f'={b_m2_it_phased_price}')
    ws.write_formula('AE3', f'={b_m3_it_phased_price}')
    ws.write_formula('AE4', f'={b_m4_it_phased_price}')

    # ==========================================
    # DRAWDOWN TABLE
    # ==========================================
    ws.write('AR1', 'Year',                sub_header_fmt)
    ws.write('AS1', 'Yearly Drawdown (%)', sub_header_fmt)
    ws.write('AT1', 'Cumulative (%)',       sub_header_fmt)

    for i in range(1, 11):
        ws.write(i, 43, i)
        yf = (
            f'=IF({s1}{b_con_dur_cell}=1, IF({i}=1, 1, 0),'
            f' IF({s1}{b_con_dur_cell}=2, CHOOSE({i}, 0.4, 0.6, 0,0,0,0,0,0,0,0),'
            f' IF({s1}{b_con_dur_cell}=3, CHOOSE({i}, 0.2, 0.5, 0.3, 0,0,0,0,0,0,0),'
            f' IF({s1}{b_con_dur_cell}=4, CHOOSE({i}, 0.1786062, 0.4082179, 0.3461886, 0.0669873, 0, 0, 0, 0, 0, 0), '
            f' IF({s1}{b_con_dur_cell}=5, CHOOSE({i}, 0.103459,0.267309,0.319984,0.241629,0.067620,0,0,0,0,0),'
            f' IF({s1}{b_con_dur_cell}=6, CHOOSE({i}, 0.07,0.18,0.26,0.25,0.18,0.06,0,0,0,0),'
            f' IF({s1}{b_con_dur_cell}=7, CHOOSE({i}, 0.05,0.14,0.21,0.22,0.20,0.14,0.04,0,0,0),'
            f' IF({s1}{b_con_dur_cell}=8, CHOOSE({i}, 0.04,0.11,0.17,0.19,0.19,0.15,0.10,0.05,0,0),'
            f' IF({s1}{b_con_dur_cell}=9, CHOOSE({i}, 0.03,0.08,0.13,0.16,0.17,0.16,0.13,0.09,0.05,0),'
            f' IF({s1}{b_con_dur_cell}=10, CHOOSE({i}, 0.02,0.06,0.10,0.14,0.14,0.15,0.14,0.12,0.08,0.05),'
            f' 0))))))))))'
        )
        ws.write_formula(i, 44, yf, pct_calc_fmt)
        ws.write_formula(i, 45, f'=SUM($AS$2:AS{i+1})', pct_calc_fmt)

    # ==========================================
    # BLACK BOUNDARY BOX
    # ==========================================
    black_fmt = workbook.add_format({'bg_color': 'black'})
    CW1 = 572;  CH1 = 374
    CW2 = 1144; CH2 = 462

    total_width_px   = CW2 + 30
    total_height_px  = (CH1 * 3) + CH2 + 60
    total_height_pts = total_height_px * 0.75
    num_inner_cols   = 17
    num_inner_rows   = 73
    px_per_col       = total_width_px / num_inner_cols
    exact_col_width  = (px_per_col - 5) / 7
    exact_row_height = total_height_pts / (num_inner_rows - 2)

    ws.set_column(4,  4,  1.2)
    ws.set_column(23, 23, 1.2)
    ws.set_column(5,  22, exact_col_width)
    ws.set_row(0,  18)
    ws.set_row(74, 18)
    for r_idx in range(1, 74):
        ws.set_row(r_idx, exact_row_height)
    for col in range(4, 23):
        ws.write(0,  col, '', black_fmt)
        ws.write(74, col, '', black_fmt)
    for r_idx in range(0, 75):
        ws.write(r_idx, 4,  '', black_fmt)
        ws.write(r_idx, 23, '', black_fmt)

    # ==========================================
    # CHART CONSTANTS & HELPERS
    # ==========================================
    SZ_TICK   = 11
    SZ_AXIS   = 13
    SZ_TITLE  = 15
    SZ_LEGEND = 11
    SZ_DLABEL = 11

    def _yax(label, num_fmt='$0', color='#333333', mn=0, mx=200, mu=50, gridlines=True):
        d = {
            'name': label, 'min': mn, 'max': mx, 'major_unit': mu, 'num_format': num_fmt,
            'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': color},
            'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': color},
            'line': {'color': '#CCCCCC'},
        }
        if gridlines:
            d['major_gridlines'] = {'visible': True, 'line': {'color': '#E0E0E0', 'width': 0.75}}
        return d

    def _xax(label, color='#333333', mn=None, mx=None):
        d = {
            'name': label,
            'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': color},
            'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': color},
            'line': {'color': '#CCCCCC'}, 'major_tick_mark': 'none',
        }
        if mn is not None: d['min'] = mn
        if mx is not None: d['max'] = mx
        return d

    def style_chart(chart, title_str, w=CW1, h=CH1):
        chart.set_title({
            'name': title_str,
            'name_font': {'name': 'Arial', 'size': SZ_TITLE, 'bold': True, 'color': '#1A1A1A'},
            'overlay': False
        })
        chart.set_chartarea({'border': {'color': '#000000', 'width': 2.25}, 'fill': {'color': '#FFFFFF'}})
        chart.set_plotarea({'border': {'color': '#CCCCCC', 'width': 0.75}, 'fill': {'color': '#FAFAFA'}})
        chart.set_size({'width': w, 'height': h})

    # 4 colors for 4 standard modes
    MODE_COLORS = ['#1F4E79', '#2E75B6', '#70AD47', '#ED7D31']

    dl_props = {
        'value': True, 'num_format': '$0', 'position': 'inside_end',
        'font': {'name': 'Arial', 'size': SZ_DLABEL, 'bold': True, 'color': 'white'}
    }
    common_y_axis = _yax('Price ($/MWh)')
    common_x_axis = _xax('Pricing Mode')

    # Chart 1: Standard PPA
    chart1 = workbook.add_chart({'type': 'column'})
    chart1.add_series({
        'name':       'Standard PPA',
        'categories': f"='{sheet_name}'!$AA$1:$AA$4",
        'values':     f"='{sheet_name}'!$AB$1:$AB$4",
        'points': [{'fill': {'color': c}} for c in MODE_COLORS],
        'gap': 60, 'data_labels': dl_props
    })
    style_chart(chart1, 'Standard PPA Price ($/MWh)')
    chart1.set_y_axis(common_y_axis); chart1.set_x_axis(common_x_axis)
    chart1.set_legend({'none': True})
    ws.insert_chart('F2', chart1, {'x_offset': 0, 'y_offset': 0})

    # Chart 2: Standard IT-Load PPA
    chart2 = workbook.add_chart({'type': 'column'})
    chart2.add_series({
        'name':       'IT-Load PPA (Standard)',
        'categories': f"='{sheet_name}'!$AA$1:$AA$4",
        'values':     f"='{sheet_name}'!$AC$1:$AC$4",
        'points': [{'fill': {'color': c}} for c in MODE_COLORS],
        'gap': 60, 'data_labels': dl_props
    })
    style_chart(chart2, 'IT-Load PPA Price ($/MWh-IT) — Standard')
    chart2.set_y_axis(common_y_axis); chart2.set_x_axis(common_x_axis)
    chart2.set_legend({'none': True})
    ws.insert_chart('F2', chart2, {'x_offset':CW1, 'y_offset': 0})

    # Chart 3: Effective Phased PPA
    chart3 = workbook.add_chart({'type': 'column'})
    chart3.add_series({
        'name':       'Effective Phased PPA',
        'categories': f"='{sheet_name}'!$AA$1:$AA$4",
        'values':     f"='{sheet_name}'!$AD$1:$AD$4",
        'points': [{'fill': {'color': c}} for c in MODE_COLORS],
        'gap': 60, 'data_labels': dl_props
    })
    style_chart(chart3, 'Effective Phased PPA ($/MWh)')
    chart3.set_y_axis(common_y_axis); chart3.set_x_axis(common_x_axis)
    chart3.set_legend({'none': True})
    ws.insert_chart('F2', chart3, {'x_offset': 0, 'y_offset':CH1})

    # Chart 4: Effective IT-Load PPA Phased
    chart4 = workbook.add_chart({'type': 'column'})
    chart4.add_series({
        'name':       'Effective IT-Load PPA (Phased)',
        'categories': f"='{sheet_name}'!$AA$1:$AA$4",
        'values':     f"='{sheet_name}'!$AE$1:$AE$4",
        'points': [{'fill': {'color': c}} for c in MODE_COLORS],
        'gap': 60, 'data_labels': dl_props
    })
    style_chart(chart4, 'Effective IT-Load PPA ($/MWh-IT) — Phased')
    chart4.set_y_axis(common_y_axis); chart4.set_x_axis(common_x_axis)
    chart4.set_legend({'none': True})
    ws.insert_chart('F2', chart4, {'x_offset':CW1, 'y_offset':CH1})

    # Drawdown chart
    chart_dd = workbook.add_chart({'type': 'column'})
    chart_dd.add_series({
        'name':       'Yearly Investment %',
        'categories': f"='{sheet_name}'!$AR$2:$AR$11",
        'values':     f"='{sheet_name}'!$AS$2:$AS$11",
        'fill': {'color': '#17C3E8', 'transparency': 25},
        'border': {'color': '#0A7FA3', 'width': 1.75}, 'gap': 55,
        'data_labels': {
            'value': True, 'num_format': '0%', 'position': 'inside_end',
            'font': {'name': 'Arial', 'size': SZ_DLABEL, 'bold': True, 'color': '#FFFFFF'}
        }
    })
    chart_dd.add_series({
        'name':       'Cumulative Progress %',
        'categories': f"='{sheet_name}'!$AR$2:$AR$11",
        'values':     f"='{sheet_name}'!$AT$2:$AT$11",
        'type': 'line', 'y2_axis': 1,
        'line': {'color': '#FF4136', 'width': 3.25, 'dash_type': 'solid'},
        'marker': {
            'type': 'square', 'size': 9,
            'fill': {'color': '#FF4136', 'transparency': 15},
            'border': {'color': '#8B0000', 'width': 1.75}
        }
    })
    chart_dd.set_title({
        'name': 'Capital Investment Drawdown Schedule',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE, 'bold': True, 'color': '#1A1A1A'}
    })
    chart_dd.set_chartarea({'border': {'color': '#000000', 'width': 2.25}, 'fill': {'color': '#FFFFFF'}})
    chart_dd.set_plotarea({'border': {'color': '#8ECAE6', 'width': 1.0}, 'fill': {'color': '#EAF6FB'}})
    chart_dd.set_x_axis({
        'name': 'Construction Year',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#8ECAE6'}, 'major_tick_mark': 'none'
    })
    chart_dd.set_y_axis({
        'name': 'Yearly Investment Fraction', 'min': 0, 'max': 1, 'major_unit': 0.2,
        'num_format': '0%',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#0A7FA3'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#0A7FA3'},
        'line': {'color': '#0A7FA3', 'width': 1.25},
        'major_gridlines': {'visible': True, 'line': {'color': '#C5E8F5', 'width': 0.75}}
    })
    chart_dd.set_y2_axis({
        'name': 'Cumulative Progress', 'min': 0, 'max': 1, 'major_unit': 0.2,
        'num_format': '0%',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#CC1100'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#CC1100'},
        'line': {'color': '#CC1100', 'width': 1.25}
    })
    chart_dd.set_legend({
        'position': 'bottom',
        'font': {'name': 'Arial', 'size': SZ_LEGEND, 'bold': True, 'color': '#222222'}
    })
    chart_dd.set_size({'width':CW1, 'height':CH1})
    ws.insert_chart('F2', chart_dd, {'x_offset': 0, 'y_offset':CH1 * 2})

    # Cash flow chart
    CF_COLORS = {
        'capex_occ': '#1F4E79', 'capex_cfc': '#2E75B6',
        'fom': '#ED7D31', 'vom': '#FFC000', 'ptc': '#70AD47'
    }
    chart_cf = workbook.add_chart({'type': 'column', 'subtype': 'stacked'})
    for key, col_ref, label in [
        ('capex_occ', "='Cash Flow DCF'!$C$15:$V$15", 'CAPEX (OCC Base)'),
        ('capex_cfc', "='Cash Flow DCF'!$C$16:$V$16", 'CAPEX (Financing CFC)'),
        ('fom',       "='Cash Flow DCF'!$C$18:$V$18", 'Fixed O&M'),
        ('vom',       "='Cash Flow DCF'!$C$19:$V$19", 'Var O&M + Fuel'),
        ('ptc',       "='Cash Flow DCF'!$C$17:$V$17", 'PTC Revenue'),
    ]:
        series = {
            'name': label, 'values': col_ref,
            'fill': {'color': CF_COLORS[key]}, 'border': {'color': '#FFFFFF', 'width': 0.5}
        }
        if key == 'capex_occ':
            series['categories'] = "='Cash Flow DCF'!$C$14:$V$14"
        chart_cf.add_series(series)

    # PPA Revenue line — added AFTER other series so it renders on top
    chart_cf.add_series({
        'name':       'PPA Revenue (Phased LCOE)',
        'categories': "='Cash Flow DCF'!$C$14:$V$14",
        'values':     "='Cash Flow DCF'!$C$27:$V$27",
        'fill':   {'color': '#006E6E'},
        'border': {'color': '#FFFFFF', 'width': 0.5},
    })

    chart_cf.set_title({
        'name': 'Cash Flow Timeline — First 20 Years',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE, 'bold': True, 'color': '#1A1A1A'}
    })
    chart_cf.set_chartarea({'border': {'color': '#000000', 'width': 2.25}, 'fill': {'color': '#FFFFFF'}})
    chart_cf.set_plotarea({'border': {'color': '#CCCCCC', 'width': 0.75}, 'fill': {'color': '#FAFAFA'}})
    chart_cf.set_x_axis({
        'name': 'Project Year', 'min': 1, 'max': 20,
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'}, 'major_tick_mark': 'none', 'label_position': 'high'
    })
    chart_cf.set_y_axis({
        'name': 'Cash Flow (mil. USD)', 'num_format': '0,,"M"',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'major_gridlines': {'visible': True, 'line': {'color': '#E0E0E0', 'width': 0.75}},
        'line': {'color': '#CCCCCC'}
    })
    chart_cf.set_legend({
        'position': 'overlay_right',
        'layout': {'x': 0.78, 'y': 0.65, 'width': 0.20, 'height': 0.25},
        'font': {'name': 'Arial', 'size': SZ_LEGEND, 'color': '#333333'},
        'border': {'color': '#000000', 'width': 1}
    })
    chart_cf.set_size({'width':CW2, 'height':CH2})
    ws.insert_chart('F2', chart_cf, {'x_offset': 0, 'y_offset':CH1 * 3 + 100})

    # ==========================================
    # COST DECOMPOSITION TABLE & CHART
    # 8 rows: Standard + Phased for all 4 modes; RV column added
    # ==========================================
    _C_LBL  = 33   # AH
    _C_OCC  = 34   # AI
    _C_CFC  = 35   # AJ
    _C_FOM  = 36   # AK
    _C_VOMF = 37   # AL
    _C_EXP  = 38   # AM
    _C_PTC  = 39   # AN
    _C_RV   = 40   # AO

    _R_HDR = 4
    _R_M1  = 5
    _R_M1P = 6
    _R_M2  = 7
    _R_M2P = 8
    _R_M3  = 9
    _R_M3P = 10
    _R_M4  = 11
    _R_M4P = 12

    _col_occ  = xlsxwriter.utility.xl_col_to_name(_C_OCC)
    _col_cfc  = xlsxwriter.utility.xl_col_to_name(_C_CFC)
    _col_fom  = xlsxwriter.utility.xl_col_to_name(_C_FOM)
    _col_vomf = xlsxwriter.utility.xl_col_to_name(_C_VOMF)
    _col_exp  = xlsxwriter.utility.xl_col_to_name(_C_EXP)
    _col_ptc  = xlsxwriter.utility.xl_col_to_name(_C_PTC)
    _col_rv   = xlsxwriter.utility.xl_col_to_name(_C_RV)
    m1p_xl_row = _R_M1P + 1   # Excel row 7

    ws.write(_R_HDR, _C_LBL,  'Mode',           sub_header_fmt)
    ws.write(_R_HDR, _C_OCC,  'OCC Capital',    sub_header_fmt)
    ws.write(_R_HDR, _C_CFC,  'Const. Finance (std) / CFF Share (phased)', sub_header_fmt)
    ws.write(_R_HDR, _C_FOM,  'Fixed O&M',      sub_header_fmt)
    ws.write(_R_HDR, _C_VOMF, 'VOM & Fuel',     sub_header_fmt)
    ws.write(_R_HDR, _C_EXP,  'Grid Settlement',  sub_header_fmt)
    ws.write(_R_HDR, _C_PTC,  'PTC Credit',     sub_header_fmt)
    ws.write(_R_HDR, _C_RV,   'RV Credit',      sub_header_fmt)

    ws.write(_R_M1,  _C_LBL, 'LCOE')
    ws.write(_R_M1P, _C_LBL, 'LCOE Phased')
    ws.write(_R_M2,  _C_LBL, 'Two-Part PPA')
    ws.write(_R_M2P, _C_LBL, 'Two-Part PPA Phased')
    ws.write(_R_M3,  _C_LBL, 'Shared Risk')
    ws.write(_R_M3P, _C_LBL, 'Shared Risk Phased')
    ws.write(_R_M4,  _C_LBL, 'Mankala')
    ws.write(_R_M4P, _C_LBL, 'Mankala Phased')

    _fcr_m4 = f'({b_m4_share}*{b_m4_crf}*{b_profin_cell}+(1-{b_m4_share})*{b_fcr_life_cell})'
    _gen_m2  = f'({b_m2_tot_mw}*8760*{b_cf_cell})'
    _occ_all_at_once_base = f'(({b_occ_1st_cell}*{m_all}+{b_gcc_cell})*{b_total_cap_cell}*1000)'

    # FIX #2: Use the correct Greenfield RV template (TCI_kwe * rv_pct * fcr / (1+wacc)^tau * cap / gen)
    _tci_kwe = b_tci_kwe_all_at_once_cell
    _rv_ppa = (
        f'=IF({b_rv_pct_cell}=0,0,'
        f'-{_tci_kwe}*{b_rv_pct_cell}*{b_fcr_ppa_cell}'
        f'/((1+{b_wacc_op_real_cell})^{b_ppa_dur_cell})'
        f'*{b_total_cap_cell}*1000/({{}}))'
    )

    # Standard analytical rows
    # var_scale: Mode 3 (full underwrite) bills VOM/fuel and credits PTC on
    # nuclear generation, so per-DC-MWh they scale by E_N / E_DC.
    _m3_var_scale = f'{b_m1_gen}/{b_m3_dc_cons}'
    mode_configs = [
        (_R_M1, b_m1_gen,     b_fcr_life_cell, '0',                               False, b_ptc_eff_cell,     '1'),
        (_R_M2, _gen_m2,      b_fcr_ppa_cell,  '0',                               True,  b_ptc_eff_ppa_cell, '1'),
        (_R_M3, b_m3_dc_cons, b_fcr_ppa_cell,  f'-{b_m3_exp_rev}/{b_m3_dc_cons}', True,  b_ptc_eff_ppa_cell, _m3_var_scale),
        (_R_M4, b_m1_gen,     _fcr_m4,         '0',                               False, b_ptc_eff_cell,     '1'),
    ]

    for row, gen, fcr, exp_f, apply_rv, ptc_cell, var_scale in mode_configs:
        ws.write_formula(row, _C_OCC,
            f'={_occ_all_at_once_base}*{fcr}/({gen})', currency_calc_fmt)
        ws.write_formula(row, _C_CFC,
            f'={_occ_all_at_once_base}*({b_cff_cell}-1)*{fcr}/({gen})', currency_calc_fmt)
        ws.write_formula(row, _C_FOM,
            f'={b_total_fom_cell}/({gen})', currency_calc_fmt)
        ws.write_formula(row, _C_VOMF,
            f'=({b_vom_cell}+{b_fuel_cell})*{var_scale}', currency_calc_fmt)
        ws.write_formula(row, _C_EXP,
            f'={exp_f}', currency_calc_fmt)
        ws.write_formula(row, _C_PTC,
            f'=-{ptc_cell}*{var_scale}', currency_calc_fmt)
        ws.write_formula(row, _C_RV,
            _rv_ppa.format(gen) if apply_rv else '=0',
            currency_calc_fmt)

    # Phased NPV strings
    w_r = f"'{sheet_name}'!{b_wacc_op_real_cell}"

    n_occ = (
        f"(NPV({w_r},'Cash Flow DCF'!$C$15:$DB$15)"
        f"*(1+{w_r}))"
    )
    n_cfc = (
        f"(NPV({w_r},'Cash Flow DCF'!$C$16:$DB$16)"
        f"*(1+{w_r}))"
    )
    n_ptc = f"NPV({w_r},'Cash Flow DCF'!$C$17:$DB$17)"
    n_fom1 = f"NPV({w_r},'Cash Flow DCF'!$C$18:$DB$18)"
    n_fom2 = f"NPV({w_r},'Cash Flow DCF'!$C$84:$DB$84)"
    n_gen1 = f"NPV({w_r},'Cash Flow DCF'!$C$22:$DB$22)"
    n_gen2 = f"NPV({w_r},'Cash Flow DCF'!$C$83:$DB$83)"
    n_gen3 = f"NPV({w_r},'Cash Flow DCF'!$C$86:$DB$86)"
    n_ppa_plant_gen = f"NPV({w_r},'Cash Flow DCF'!$C$82:$DB$82)"
    n_exp = f"NPV({w_r},'Cash Flow DCF'!$C$85:$DB$85)"
    n_rv = f"NPV({w_r},'Cash Flow DCF'!$C$87:$DB$87)"

    # LCOE Phased — 60-yr, RV = 0
    ws.write_formula(_R_M1P, _C_OCC,  f"=-({n_occ})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_CFC,  f"=-({n_cfc})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_FOM,  f"=-({n_fom1})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_VOMF, f"={b_total_vom_cell}", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_EXP,  "=0", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_PTC,  f"=-({n_ptc})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_RV,   "=0", currency_calc_fmt)

    # Two-Part PPA Phased — 30-yr, RV from DCF row 87
    ws.write_formula(_R_M2P, _C_OCC,  f"=-({n_occ})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_CFC,  f"=-({n_cfc})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_FOM,  f"=-({n_fom2})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_VOMF, f"={b_total_vom_cell}", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_EXP,  "=0", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_PTC,  f"=-({n_ptc})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_RV,
        f"=IF({b_rv_pct_cell}=0,0,-({n_rv})/({n_gen2}))", currency_calc_fmt)

    # Shared Risk Phased — 30-yr, RV from DCF row 87
    ws.write_formula(_R_M3P, _C_OCC,  f"=-({n_occ})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_CFC,  f"=-({n_cfc})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_FOM,  f"=-({n_fom2})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_VOMF, f"={b_total_vom_cell}*({n_ppa_plant_gen})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_EXP,  f"=-({n_exp})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_PTC,  f"=-({n_ptc})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_RV,
        f"=IF({b_rv_pct_cell}=0,0,-({n_rv})/({n_gen3}))", currency_calc_fmt)

    # Mankala Phased — 60-yr blended, RV = 0
    sh       = b_m4_share
    b_occ_m4 = f"({_occ_all_at_once_base}*{b_m4_crf}*{b_profin_cell}/{b_m1_gen})"
    b_cfc_m4 = f"({_occ_all_at_once_base}*({b_cff_cell}-1)*{b_m4_crf}*{b_profin_cell}/{b_m1_gen})"
    b_fom_m4 = f"({b_total_fom_cell}/{b_m1_gen})"

    ws.write_formula(_R_M4P, _C_OCC,
        f"={sh}*{b_occ_m4}+(1-{sh})*{_col_occ}{m1p_xl_row}", currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_CFC,
        f"={sh}*{b_cfc_m4}+(1-{sh})*{_col_cfc}{m1p_xl_row}", currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_FOM,
        f"={sh}*{b_fom_m4}+(1-{sh})*{_col_fom}{m1p_xl_row}", currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_VOMF, f"={b_total_vom_cell}", currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_EXP,  "=0", currency_calc_fmt)
    ws.write_formula(
        _R_M4P,
        _C_PTC,
        f"={sh}*(-{b_ptc_eff_cell})"
        f"+(1-{sh})*{_col_ptc}{m1p_xl_row}",
        currency_calc_fmt,
    )
    ws.write_formula(_R_M4P, _C_RV,   "=0", currency_calc_fmt)

    # Decomposition chart — 8 rows, RV series included
    DECOMP_SERIES = [
        (_C_OCC,  'OCC Base ($/MWh)',          '#1F4E79', True),
        (_C_CFC,  'Const. Finance (std) / CFF Share (phased) ($/MWh)', '#2E75B6', True),
        (_C_FOM,  'Fixed O&M ($/MWh)',         '#ED7D31', True),
        (_C_VOMF, 'VOM & Fuel ($/MWh)',        '#FFC000', False),
        (_C_EXP,  'Grid Settlement ($/MWh, signed)',     '#A5A5A5', False),
        (_C_PTC,  'PTC Credit ($/MWh)',        '#70AD47', False),
        (_C_RV,   'RV Credit ($/MWh)',         '#9DC3E6', False),
    ]

    chart_decomp = workbook.add_chart({'type': 'column', 'subtype': 'stacked'})
    for col_idx, label, color, white_label in DECOMP_SERIES:
        col_letter = xlsxwriter.utility.xl_col_to_name(col_idx)
        font_color = '#FFFFFF' if white_label else '#333333'
        chart_decomp.add_series({
            'name':       label,
            'categories': f"='{sheet_name}'!$AH$6:$AH$13",   # 8 rows
            'values':     f"='{sheet_name}'!${col_letter}$6:${col_letter}$13",
            'fill':       {'color': color},
            'border':     {'color': '#FFFFFF', 'width': 0.5},
            'gap':        60,
            'data_labels': {
                'value': True, 'num_format': '$0.0',
                'font': {'name': 'Arial', 'size': 10, 'bold': True, 'color': font_color}
            }
        })

    chart_decomp.set_title({
        'name': 'PPA Price Decomposition — Standard & Phased ($/MWh)',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE, 'bold': True, 'color': '#1A1A1A'},
        'overlay': False
    })
    chart_decomp.set_chartarea({'border': {'color': '#000000', 'width': 2.25}, 'fill': {'color': '#FFFFFF'}})
    chart_decomp.set_plotarea({'border': {'color': '#CCCCCC', 'width': 0.75}, 'fill': {'color': '#FAFAFA'}})
    chart_decomp.set_x_axis({
        'name': 'Pricing Mode',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'}, 'major_tick_mark': 'none'
    })
    chart_decomp.set_y_axis({
        'name': 'Price ($/MWh)',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'num_format': '$0',
        'major_gridlines': {'visible': True, 'line': {'color': '#E0E0E0', 'width': 0.75}},
        'line': {'color': '#CCCCCC'}
    })
    chart_decomp.set_legend({
        'position': 'bottom',
        'font': {'name': 'Arial', 'size': SZ_LEGEND, 'color': '#333333'}
    })
    chart_decomp.set_size({'width':CW1 * 1.30, 'height':CH1 * 1.15})
    ws.insert_chart('F2', chart_decomp, {'x_offset':CW1, 'y_offset':CH1 * 2})

    workbook.close()
    print(f"File created successfully at: {full_path}")


if __name__ == '__main__':
    create_ppa_tool()
