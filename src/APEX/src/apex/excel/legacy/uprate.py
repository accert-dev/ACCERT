import xlsxwriter
import re
from apex.excel.legacy.interface import add_interface_sheet
from apex.core.constants import MACRS_15YR, MACRS_5YR

def create_uprate():
    """
    APEX Uprate PPA Calculation Tool.

    Builds the Uprate workbook (PPA Calculator + base Cash Flow DCF + four phased
    DCF sheets DCF_1U/2U/3U/All). Behavior:
      1. Uprate OCC Source selector: APEX defaults (flat $5,200/kWe MUR/SPU/EPU;
         $6,400 PWR / $5,000 BWR EPU+) or INL 2025 per-category values from Talbot,
         Bryan, Joseck (Dec 2025) "Preliminary Projections to Incentivize Nuclear
         Plant Uprates by 2030" (INL/RPT-25-89185), Table 2 (per-kWe of added
         capacity): MUR $1,412; PWR SPU/EPU $7,938 (BWR $3,000); PWR EPU+ $7,789
         (BWR $2,667).
      2. MACRS auto-selected from the tax-credit section (45U -> 15-yr;
         45Y/48E -> 5-yr).
      3. ITC/PTC section selector: ITC forces 48E; otherwise manual {45U,45Y,48E}.
      4. ACCERT interface: EXT_OCC_VALUE supplies the USD2025 first-unit/BOAK
         OCC while configured learning and multi-unit savings remain active.
         EXT_FOM_VALUE directly replaces Fixed O&M and reverse-calculates
         displayed Total O&M.
      5. PTC fires only during the 10 operating years post-COD (yr >= start+cd).
      6. Mode 3 DC-ramp: DC consumption ramps up with commissioned units during
         phased build.

    Design notes:
    - Strategy-table OCC Effective Phased mirrors the learning-curve formula.
    - Strategy-table Mode 1/2 Phased rows point to the four standalone DCF sheets
      for exact NPV-discounted phased values.
    - Even construction-spending allocation for uprate CFF.
    """
    filename = "apex_uprate_v0.xlsx"
    workbook = xlsxwriter.Workbook(filename)

    # ACCERT interface sheet (external override inputs). Placed first so
    # the EXT_* defined names exist before any formula on any sheet
    # references them.
    add_interface_sheet(workbook)

    # =================================================================
    # FORMATS
    # =================================================================
    header_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#4472C4', 'font_color': 'white',
        'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True
    })
    sub_header_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#D9E1F2', 'border': 1, 'align': 'left'
    })
    input_center_fmt = workbook.add_format({
        'bg_color': '#FFFFCC', 'border': 1, 'align': 'center'
    })
    calc_fmt = workbook.add_format({'bg_color': '#F2F2F2', 'border': 1})
    result_large_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#E2EFDA', 'border': 2,
        'num_format': '$0.00', 'font_size': 14,
        'align': 'center', 'valign': 'vcenter'
    })
    result_it_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#FFF2CC', 'border': 2,
        'num_format': '$0.00', 'font_size': 14,
        'align': 'center', 'valign': 'vcenter', 'font_color': '#993300'
    })
    phased_result_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#DDEBF7', 'border': 2,
        'num_format': '$0.00', 'font_size': 12,
        'align': 'center', 'valign': 'vcenter', 'font_color': '#002060'
    })
    rv_header_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#FF8C00', 'font_color': 'white',
        'border': 1, 'align': 'left', 'valign': 'vcenter'
    })
    rv_input_fmt = workbook.add_format({
        'bg_color': '#FFE4B5', 'border': 2, 'border_color': '#FF8C00',
        'num_format': '0.00%', 'bold': True, 'align': 'center'
    })
    rv_calc_fmt = workbook.add_format({
        'bg_color': '#FFF0D0', 'border': 1, 'border_color': '#FF8C00',
        'num_format': '$#,##0.00,,"M"', 'align': 'center'
    })
    rv_label_fmt = workbook.add_format({
        'bg_color': '#FFE4B5', 'border': 1, 'border_color': '#FF8C00',
        'bold': True, 'align': 'left'
    })
    rv_kwe_fmt = workbook.add_format({
        'num_format': '$#,##0.00', 'bg_color': '#FFF0D0',
        'border': 1, 'border_color': '#FF8C00', 'align': 'center'
    })
    uprate_header_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#7030A0', 'font_color': 'white',
        'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True
    })
    uprate_sub_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#E2D0F0', 'border': 1, 'align': 'left'
    })
    uprate_input_fmt = workbook.add_format({
        'bg_color': '#F3E8FF', 'border': 1, 'align': 'center'
    })
    strategy_header_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#00B050', 'font_color': 'white',
        'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True
    })
    strategy_calc_fmt = workbook.add_format({
        'bg_color': '#E2EFDA', 'border': 1,
        'num_format': '$#,##0.00', 'align': 'center'
    })
    strategy_int_fmt = workbook.add_format({
        'bg_color': '#E2EFDA', 'border': 1,
        'num_format': '0', 'align': 'center'
    })
    strategy_pct_fmt = workbook.add_format({
        'bg_color': '#E2EFDA', 'border': 1,
        'num_format': '0.00%', 'align': 'center'
    })
    strategy_mill_fmt = workbook.add_format({
        'bg_color': '#E2EFDA', 'border': 1,
        'num_format': '$#,##0.00,,"M"', 'align': 'center'
    })
    strategy_label_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#C6EFCE', 'border': 1, 'align': 'left'
    })
    strategy_result_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#92D050', 'border': 2,
        'num_format': '$0.00', 'font_size': 11,
        'align': 'center', 'font_color': '#1F4E79'
    })
    strategy_phased_fmt = workbook.add_format({
        'bold': True, 'bg_color': '#BDD7EE', 'border': 2,
        'num_format': '$0.00', 'font_size': 11,
        'align': 'center', 'font_color': '#002060'
    })
    pct_fmt = workbook.add_format({
        'num_format': '0.00%', 'bg_color': '#FFFFCC', 'border': 1
    })
    pct_calc_fmt = workbook.add_format({
        'num_format': '0.00%', 'bg_color': '#F2F2F2', 'border': 1
    })
    currency_fmt = workbook.add_format({
        'num_format': '$#,##0.00', 'bg_color': '#FFFFCC', 'border': 1
    })
    currency_calc_fmt = workbook.add_format({
        'num_format': '$#,##0.00', 'bg_color': '#F2F2F2', 'border': 1
    })
    mill_fmt = workbook.add_format({
        'num_format': '$#,##0.00,,"M"', 'bg_color': '#F2F2F2', 'border': 1
    })
    int_fmt = workbook.add_format({
        'num_format': '0', 'bg_color': '#FFFFCC', 'border': 1
    })
    int_calc_fmt = workbook.add_format({
        'num_format': '0', 'bg_color': '#F2F2F2', 'border': 1
    })
    dec_fmt = workbook.add_format({
        'num_format': '0.0', 'bg_color': '#FFFFCC', 'border': 1
    })
    dec3_calc_fmt = workbook.add_format({
        'num_format': '0.0000', 'bg_color': '#F2F2F2', 'border': 1
    })
    note_fmt = workbook.add_format({
        'text_wrap': True, 'align': 'left', 'valign': 'top',
        'border': 1, 'font_size': 9
    })

    # =================================================================
    # SHEET 1: PPA Calculator (Uprate)
    # =================================================================
    sheet_name = 'PPA Calculator'
    s1 = f"'{sheet_name}'!"

    ws = workbook.add_worksheet(sheet_name)
    ws.set_column('A:A', 55)
    ws.set_column('B:B', 22)
    ws.set_column('C:C', 10)
    ws.set_column('D:D', 65)
    ws.set_column('E:E', 22)
    ws.set_column('F:F', 2)

    r = 0

    # -----------------------------------------------------------------
    # GLOBAL INPUT PARAMETERS
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'GLOBAL INPUT PARAMETERS (UPRATE)', header_fmt)
    r += 1

    ws.write(r, 0, 'TECHNICAL SPECIFICATIONS (Uprate Target Plant)', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'Reactor Type', calc_fmt)
    ws.write(r, 1, 'PWR', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {'validate': 'list', 'source': ['PWR', 'BWR']})
    ws.write(r, 3, 'PWR or BWR. Affects EPU/EPU+ thresholds.', note_fmt)
    r += 1
    b_reactor_type = f'B{r}'

    ws.write(r, 0, 'Unit Reactor Capacity (P) [Pre-Uprate]', calc_fmt)
    ws.write(r, 1, 1000, int_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_unit_cap = f'B{r}'

    ws.write(r, 0, 'Total Units at Site', calc_fmt)
    ws.write_number(r, 1, 3, int_fmt)
    ws.write(r, 2, 'Units')
    r += 1
    b_total_units = f'B{r}'

    ws.write(r, 0, 'Total Installed Capacity (Pre-Uprate)', calc_fmt)
    ws.write_formula(r, 1, f'={b_unit_cap}*{b_total_units}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_total_cap_pre = f'B{r}'

    ws.write(r, 0, 'Refueling Cycle', calc_fmt)
    ws.write(r, 1, 18, int_fmt)
    ws.write(r, 2, 'Months')
    r += 1
    b_refuel_cycle = f'B{r}'

    ws.write(r, 0, 'Refueling Outage Duration', calc_fmt)
    ws.write(r, 1, 1, int_fmt)
    ws.write(r, 2, 'Months')
    r += 1
    b_refuel_outage = f'B{r}'

    ws.write(r, 0, 'Unplanned Outage Rate', calc_fmt)
    ws.write(r, 1, 0.02, pct_fmt)
    ws.write(r, 2, '%')
    ws.write(r, 3, 'Default 2%.', note_fmt)
    r += 1
    b_unplanned = f'B{r}'

    ws.write(r, 0, 'Capacity Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_refuel_cycle}/({b_refuel_cycle}+{b_refuel_outage})',
        pct_calc_fmt)
    ws.write(r, 2, '%')
    r += 1
    b_cf_calc = f'B{r}'

    ws.write(r, 0, 'Final Capacity Factor', calc_fmt)
    ws.write_formula(r, 1, f'={b_cf_calc}-{b_unplanned}', pct_calc_fmt)
    ws.write(r, 2, '%')
    ws.write(r, 3, 'CF(calc) - Unplanned. Used in ALL calculations.', note_fmt)
    r += 1
    b_cf = f'B{r}'

    ws.write(r, 0, 'Project Lifetime', calc_fmt)
    ws.write(r, 1, 60, int_fmt)
    ws.write(r, 2, 'Years')
    r += 1
    b_life = f'B{r}'

    ws.write(r, 0, 'PPA Contract Duration', calc_fmt)
    ws.write(r, 1, 30, int_fmt)
    ws.write(r, 2, 'Years')
    r += 1
    b_ppa_dur = f'B{r}'

    ws.write(r, 0, 'DATA CENTER SPECIFICATIONS', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'Data Center Peak Load', calc_fmt)
    ws.write(r, 1, 100, int_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_dc_load = f'B{r}'

    ws.write(r, 0, 'Coefficient of Performance (COP)', calc_fmt)
    ws.write(r, 1, 5.2, dec_fmt)
    r += 1
    b_cop = f'B{r}'

    ws.write(r, 0, 'IT Load Share % (Calculated)', calc_fmt)
    ws.write_formula(r, 1,
        f'=(0.0004*({b_cop}^3))-(0.0099*({b_cop}^2))+(0.086*{b_cop})+0.4269',
        pct_calc_fmt)
    r += 1
    b_it_share = f'B{r}'

    ws.write(r, 0, 'DC Load Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1,
        f'=(-0.0008*({b_cop}^3))+(0.018*({b_cop}^2))-(0.1459*{b_cop})+1.3197',
        pct_calc_fmt)
    r += 1
    b_dc_lf = f'B{r}'

    # -----------------------------------------------------------------
    # UPRATE ECONOMIC SETTINGS
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'UPRATE ECONOMIC SETTINGS', uprate_header_fmt)
    r += 1

    ws.write(r, 0, 'Uprate OCC Source', calc_fmt)
    ws.write(r, 1, 'Default', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': ['Default', 'INL 2025']
    })
    ws.write(r, 3,
        'Default: APEX uniform $5,200/kWe (MUR/SPU/EPU); PWR $6,400 / BWR $5,000 EPU+. '
        'INL 2025: Talbot/Bryan/Joseck INL/RPT-25-89185 Table 2 per-category '
        '$/kWe values.',
        note_fmt)
    r += 1
    b_occ_source = f'B{r}'

    # INL 2025 OCC values (USD2025/kWe of added uprate capacity),
    # sourced from INL/RPT-25-89185 Table 2:
    #   MUR              $24M  / 17 MWe   = $1,412/kWe (reactor-agnostic)
    #   PWR SPU/EPU      $635M / 80 MWe   = $7,938/kWe
    #   BWR EPU          $660M / 220 MWe  = $3,000/kWe
    #                    (BWR SPU inherits BWR EPU value)
    #   PWR EPU+         $1,480M/ 190 MWe = $7,789/kWe
    #   BWR EPU+         $880M / 330 MWe  = $2,667/kWe

    ws.write(r, 0, 'MUR OCC (USD2025/kWe) [Uprate <=2%]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_occ_source}="INL 2025",1412,5200)', currency_calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    ws.write(r, 3,
        'Default $5,200. INL 2025 $1,412 (Sprint Table 2: $24M / 17 MWe).',
        note_fmt)
    r += 1
    b_mur_occ = f'B{r}'

    ws.write(r, 0, 'SPU OCC (USD2025/kWe) [Uprate >2% to <7%]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_occ_source}="INL 2025",'
        f'IF({b_reactor_type}="PWR",7938,3000),'
        f'5200)', currency_calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    ws.write(r, 3,
        'Default $5,200. INL 2025 PWR $7,938 (Sprint PWR SPU/EPU $635M / 80 MWe); '
        'BWR SPU inherits BWR EPU $3,000/kWe (Sprint reports no separate BWR SPU).',
        note_fmt)
    r += 1
    b_spu_occ = f'B{r}'

    ws.write(r, 0, 'EPU OCC (USD2025/kWe) [PWR 7-20%, BWR 7-25%]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_occ_source}="INL 2025",'
        f'IF({b_reactor_type}="PWR",7938,3000),'
        f'5200)', currency_calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    ws.write(r, 3,
        'Default $5,200. INL 2025 PWR $7,938 ($635M / 80 MWe); '
        'BWR $3,000 ($660M / 220 MWe).',
        note_fmt)
    r += 1
    b_epu_occ = f'B{r}'

    ws.write(r, 0, 'EPU+ OCC (USD2025/kWe) [PWR 20-25%, BWR 25-30%]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_occ_source}="INL 2025",'
        f'IF({b_reactor_type}="PWR",7789,2667),'
        f'IF({b_reactor_type}="PWR",6400,5000))',
        currency_calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    ws.write(r, 3,
        'Default PWR $6,400 / BWR $5,000. INL 2025 PWR $7,789 '
        '($1,480M / 190 MWe); BWR $2,667 ($880M / 330 MWe).',
        note_fmt)
    r += 1
    b_epu_plus_occ = f'B{r}'

    ws.write(r, 0, 'COST ADJUSTMENT MULTIPLIERS', uprate_sub_fmt)
    r += 1

    ws.write(r, 0, 'Fixed O&M Change', calc_fmt)
    ws.write(r, 1, 'Unchanged', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list',
        'source': ['Unchanged', '+3%', '+5%', '+10%', '-3%', '-5%', '-10%']
    })
    r += 1
    b_fom_change = f'B{r}'

    ws.write(r, 0, 'Fixed O&M Multiplier (Calculated)', calc_fmt)
    fom_mult_f = (
        f'=IF({b_fom_change}="Unchanged",1,'
        f'IF(OR({b_fom_change}="+3%",{b_fom_change}="3%"),1.03,'
        f'IF(OR({b_fom_change}="+5%",{b_fom_change}="5%"),1.05,'
        f'IF(OR({b_fom_change}="+10%",{b_fom_change}="10%"),1.1,'
        f'IF(OR({b_fom_change}="-3%"),0.97,'
        f'IF(OR({b_fom_change}="-5%"),0.95,'
        f'IF(OR({b_fom_change}="-10%"),0.9,1)))))))'
    )
    ws.write_formula(r, 1, fom_mult_f, dec3_calc_fmt)
    r += 1
    b_fom_mult = f'B{r}'

    ws.write(r, 0, 'Fuel Cost Change', calc_fmt)
    ws.write(r, 1, 'Unchanged', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list',
        'source': ['Unchanged', '+3%', '+5%', '+7%', '+10%']
    })
    r += 1
    b_fuel_change = f'B{r}'

    ws.write(r, 0, 'Fuel Cost Multiplier (Calculated)', calc_fmt)
    fuel_mult_f = (
        f'=IF({b_fuel_change}="Unchanged",1,'
        f'IF(OR({b_fuel_change}="+3%",{b_fuel_change}="3%"),1.03,'
        f'IF(OR({b_fuel_change}="+5%",{b_fuel_change}="5%"),1.05,'
        f'IF(OR({b_fuel_change}="+7%",{b_fuel_change}="7%"),1.07,'
        f'IF(OR({b_fuel_change}="+10%",{b_fuel_change}="10%"),1.1,1)))))'
    )
    ws.write_formula(r, 1, fuel_mult_f, dec3_calc_fmt)
    r += 1
    b_fuel_mult = f'B{r}'

    # -----------------------------------------------------------------
    # UPRATE % CALCULATION
    # -----------------------------------------------------------------
    ws.write(r, 0, 'UPRATE % CALCULATION', uprate_sub_fmt)
    r += 1

    ws.write(r, 0, 'Single Unit Uprate %', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_load}/{b_unit_cap}', pct_calc_fmt)
    r += 1
    b_up_1u = f'B{r}'

    ws.write(r, 0, '2-Unit Uprate %', calc_fmt)
    ws.write_formula(r, 1,
                     f'=IF({b_total_units}>=2,{b_dc_load}/2/{b_unit_cap},0)',
                     pct_calc_fmt)
    r += 1
    b_up_2u = f'B{r}'

    ws.write(r, 0, '3-Unit Uprate %', calc_fmt)
    ws.write_formula(r, 1,
                     f'=IF({b_total_units}>=3,{b_dc_load}/3/{b_unit_cap},0)',
                     pct_calc_fmt)
    r += 1
    b_up_3u = f'B{r}'

    ws.write(r, 0, 'All-Unit Uprate %', calc_fmt)
    ws.write_formula(r, 1,
                     f'={b_dc_load}/{b_total_units}/{b_unit_cap}',
                     pct_calc_fmt)
    r += 1
    b_up_all = f'B{r}'

    # -----------------------------------------------------------------
    # RESULT REPORT OPTION
    # -----------------------------------------------------------------
    ws.write(r, 0, 'RESULT REPORT OPTION', uprate_sub_fmt)
    r += 1

    ws.write(r, 0, 'Report Option (# units uprated)', calc_fmt)
    ws.write(r, 1, '1 Unit', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list',
        'source': ['1 Unit', '2 Units', '3 Units', 'All Units']
    })
    r += 1
    b_report_opt = f'B{r}'

    ws.write(r, 0, 'Selected Uprate %', calc_fmt)
    ws.write_formula(r, 1,
                     f'=IF({b_report_opt}="1 Unit",{b_up_1u},'
                     f'IF({b_report_opt}="2 Units",{b_up_2u},'
                     f'IF({b_report_opt}="3 Units",{b_up_3u},'
                     f'{b_up_all})))',
                     pct_calc_fmt)
    r += 1
    b_sel_uprate = f'B{r}'

    ws.write(r, 0, 'Number of Units Uprated', calc_fmt)
    ws.write_formula(r, 1,
                     f'=IF({b_report_opt}="1 Unit",1,'
                     f'IF({b_report_opt}="2 Units",MIN(2,{b_total_units}),'
                     f'IF({b_report_opt}="3 Units",MIN(3,{b_total_units}),'
                     f'{b_total_units})))',
                     int_calc_fmt)
    r += 1
    b_n_uprated = f'B{r}'

    ws.write(r, 0, 'Per-Unit Uprate Capacity (MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_unit_cap}*{b_sel_uprate}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_per_unit_mw = f'B{r}'

    ws.write(r, 0, 'Total Uprate Capacity (MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_per_unit_mw}*{b_n_uprated}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_total_uprate_mw = f'B{r}'

    ws.write(r, 0, 'Post-Uprate Unit Capacity (MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_unit_cap}+{b_per_unit_mw}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_post_unit = f'B{r}'

    ws.write(r, 0, 'Total Post-Uprate Plant Capacity (MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_cap_pre}+{b_total_uprate_mw}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_total_post_cap = f'B{r}'

    ws.write(r, 0, 'Uprate Type Classification', calc_fmt)
    uprate_type_f = (
        f'=IF({b_sel_uprate}<=0.02,"MUR",'
        f'IF({b_sel_uprate}<0.07,"SPU",'
        f'IF({b_reactor_type}="PWR",'
        f'IF({b_sel_uprate}<=0.20,"EPU",IF({b_sel_uprate}<=0.25,"EPU+","EXCEEDS MAX")),'
        f'IF({b_sel_uprate}<=0.25,"EPU",IF({b_sel_uprate}<=0.30,"EPU+","EXCEEDS MAX")))))'
    )
    ws.write_formula(r, 1, uprate_type_f, input_center_fmt)
    r += 1
    b_uprate_type = f'B{r}'

    ws.write(r, 0, 'Selected Uprate OCC (USD2025/kWe)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_uprate_type}="MUR",{b_mur_occ},'
        f'IF({b_uprate_type}="SPU",{b_spu_occ},'
        f'IF({b_uprate_type}="EPU",{b_epu_occ},'
        f'IF({b_uprate_type}="EPU+",{b_epu_plus_occ},0))))',
        currency_calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    r += 1
    b_sel_occ = f'B{r}'

    # -----------------------------------------------------------------
    # FINANCIAL PARAMETERS
    # -----------------------------------------------------------------
    ws.write(r, 0, 'FINANCIAL PARAMETERS (NREL METHODOLOGY)', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'Debt Share', calc_fmt)
    ws.write(r, 1, 0.80, pct_fmt)
    r += 1
    b_wd = f'B{r}'

    ws.write(r, 0, 'Equity Share', calc_fmt)
    ws.write_formula(r, 1, f'=1-{b_wd}', pct_calc_fmt)
    r += 1
    b_we = f'B{r}'

    ws.write(r, 0, 'Interest Rate (Rd) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.075, pct_fmt)
    r += 1
    b_rd = f'B{r}'

    ws.write(r, 0, 'Cost of Equity (Re) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.10, pct_fmt)
    r += 1
    b_re = f'B{r}'

    ws.write(r, 0, 'Equity Premium during Construction', calc_fmt)
    ws.write(r, 1, 0.02, pct_fmt)
    r += 1
    b_eq_prem = f'B{r}'

    ws.write(r, 0, 'Tax Rate', calc_fmt)
    ws.write(r, 1, 0.257, pct_fmt)
    r += 1
    b_tax = f'B{r}'

    ws.write(r, 0, 'Inflation Rate (i) [Nominal]', calc_fmt)
    ws.write(r, 1, 0.025, pct_fmt)
    r += 1
    b_infl = f'B{r}'

    ws.write(r, 0, 'WACC (Nominal, Operational)', calc_fmt)
    ws.write_formula(r, 1,
                     f'=({b_wd}*{b_rd}*(1-{b_tax}))+({b_we}*{b_re})',
                     pct_calc_fmt)
    r += 1
    b_wacc_nom = f'B{r}'

    ws.write(r, 0, 'WACC (Nominal, Construction)', calc_fmt)
    ws.write_formula(r, 1,
                     f'=({b_wd}*{b_rd}*(1-{b_tax}))+({b_we}*({b_re}+{b_eq_prem}))',
                     pct_calc_fmt)
    r += 1
    b_wacc_con = f'B{r}'

    ws.write(r, 0, 'WACC (Real, Operational)', calc_fmt)
    ws.write_formula(r, 1,
                     f'=((1+{b_wacc_nom})/(1+{b_infl}))-1',
                     pct_calc_fmt)
    r += 1
    b_wacc_real = f'B{r}'

    # -----------------------------------------------------------------
    # RESIDUAL VALUE
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'FINANCIAL ASSUMPTIONS (APEX)', rv_header_fmt)
    r += 1

    ws.write(r, 0, 'Residual Value % of TCI at end of PPA term', rv_label_fmt)
    ws.write(r, 1, 0.00, rv_input_fmt)
    ws.write(r, 2, '%')
    ws.write(r, 3,
        'Default 0% at 30-yr PPA (uprate has minimal residual value). '
        'Type a manual value to override.',
        note_fmt)
    r += 1
    b_rv_pct = f'B{r}'

    b_rv_tau_row = r
    ws.write(r, 0, 'Residual Value in Year-tau dollars (USD2025/kWe)', calc_fmt)
    ws.write(r, 2, 'USD2025/kWe')
    r += 1
    b_rv_tau = f'B{r}'

    b_rv_pv0_row = r
    ws.write(r, 0, 'PV0 of Residual Value (mil. USD2025)', calc_fmt)
    ws.write(r, 2, 'mil. $')
    r += 1
    b_rv_pv0 = f'B{r}'

    b_capex_net_row = r
    ws.write(r, 0, 'TCI_net Capital DC must cover (mil. USD2025)', calc_fmt)
    ws.write(r, 2, 'mil. $')
    r += 1
    b_capex_net = f'B{r}'

    # -----------------------------------------------------------------
    # NREL PVD & CRF
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'NREL PVD & CRF (BASE)', sub_header_fmt)
    r += 1

    macrs_15yr = MACRS_15YR
    macrs_5yr = MACRS_5YR

    ws.write(r, 0, 'PVD (15-yr MACRS, existing-nuclear)', calc_fmt)
    pvd15_terms = [f"({v}/(1+{b_wacc_nom})^{i+1})" for i, v in enumerate(macrs_15yr)]
    ws.write_formula(r, 1, "=" + "+".join(pvd15_terms), dec3_calc_fmt)
    ws.write(r, 3,
        'IRS Publication 946 Table A-1: 15-yr MACRS half-year convention '
        '(applied to Section 45U existing nuclear).',
        note_fmt)
    r += 1
    b_pvd_15 = f'B{r}'

    ws.write(r, 0, 'PVD (5-yr MACRS, new-nuclear)', calc_fmt)
    pvd5_terms = [f"({v}/(1+{b_wacc_nom})^{i+1})" for i, v in enumerate(macrs_5yr)]
    ws.write_formula(r, 1, "=" + "+".join(pvd5_terms), dec3_calc_fmt)
    ws.write(r, 3,
        'IRS Publication 946 Table A-1: 5-yr MACRS half-year convention '
        '(applied to Section 45Y new-nuclear PTC and Section 48E ITC per '
        'IRA IRC §168(e)(3)(B)(vi)).',
        note_fmt)
    r += 1
    b_pvd_5 = f'B{r}'

    # NOTE: b_pvd (Effective PVD) is computed after the TAX CREDITS
    # block once the ITC/PTC Section (Effective) cell exists. See the
    # "MACRS SCHEDULE (Auto by Section)" block below for the selector.

    ws.write(r, 0, 'CRF (Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_real},{b_life},1)', pct_calc_fmt)
    r += 1
    b_crf_life = f'B{r}'

    ws.write(r, 0, 'CRF (PPA Duration)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_real},{b_ppa_dur},1)', pct_calc_fmt)
    r += 1
    b_crf_ppa = f'B{r}'

    ws.write(r, 0, 'CRF (10-Year PTC)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_wacc_real},10,1)', pct_calc_fmt)
    r += 1
    b_crf_10 = f'B{r}'

    # -----------------------------------------------------------------
    # TAX CREDITS
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'TAX CREDITS & INCENTIVES (IRA/NREL)', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'Select Tax Credit Type', calc_fmt)
    ws.write(r, 1, 'ITC', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': ['None', 'ITC', 'PTC']
    })
    r += 1
    b_tc_type = f'B{r}'

    ws.write(r, 0, 'ITC Rate selection', calc_fmt)
    ws.write(r, 1, 0.30, pct_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': [0.06, 0.08, 0.10, 0.30, 0.40, 0.50]
    })
    r += 1
    b_itc_sel = f'B{r}'

    ws.write(r, 0, 'Effective ITC Rate applied', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type}="ITC",{b_itc_sel},0)', pct_calc_fmt)
    r += 1
    b_itc_eff = f'B{r}'

    ws.write(r, 0, 'ITC/PTC Section (Manual)', calc_fmt)
    ws.write(r, 1, '45U', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': ['45U', '45Y', '48E']
    })
    ws.write(r, 3,
        '45U: existing-nuclear PTC. 45Y: new-nuclear PTC. 48E: new-nuclear ITC. '
        'This cell is the user pick; the Effective cell below forces 48E when '
        'Tax Credit Type = ITC.',
        note_fmt)
    r += 1
    b_tc_section_man = f'B{r}'

    ws.write(r, 0, 'ITC/PTC Section (Effective)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type}="ITC","48E",{b_tc_section_man})',
        input_center_fmt)
    ws.write(r, 3,
        'Effective section used for MACRS lookup and downstream credit logic. '
        'Auto-forces 48E when Tax Credit Type = ITC.',
        note_fmt)
    r += 1
    b_tc_section_eff = f'B{r}'

    ws.write(r, 0, 'PTC Rate selection (USD2025/MWh)', calc_fmt)
    ws.write(r, 1, 30.00, currency_fmt)
    ws.write(r, 3,
        'Manual entry (USD2025/MWh). Common values: IRA $27.50, bonused $33.00. '
        'Default 30.00 as a mid-point.',
        note_fmt)
    r += 1
    b_ptc_sel = f'B{r}'

    ws.write(r, 0, 'Raw Statutory PTC Rate (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_type}="PTC",{b_ptc_sel},0)', currency_calc_fmt)
    r += 1
    b_ptc_raw = f'B{r}'

    ws.write(r, 0, 'Effective Levelized PTC — 60-yr LCOE (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_ptc_raw}/(1-{b_tax}))*({b_crf_life}/{b_crf_10})',
        currency_calc_fmt)
    ws.write(r, 3,
        '10-yr after-tax credit normalized to 60-yr pre-tax LCOE (Mode 1/4).',
        note_fmt)
    r += 1
    b_ptc_eff = f'B{r}'

    ws.write(r, 0, 'Effective Levelized PTC — PPA Duration (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_ptc_raw}/(1-{b_tax}))*({b_crf_ppa}/{b_crf_10})',
        currency_calc_fmt)
    ws.write(r, 3,
        '10-yr after-tax credit normalized to PPA-term pre-tax price (Mode 2/3).',
        note_fmt)
    r += 1
    b_ptc_eff_ppa = f'B{r}'

    # -----------------------------------------------------------------
    # MACRS SCHEDULE (Auto by Section) + Effective PVD
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'MACRS SCHEDULE (AUTO BY ITC/PTC SECTION)', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'MACRS Schedule (Auto)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_tc_section_eff}="45U","15-year","5-year")',
        input_center_fmt)
    ws.write(r, 3,
        '45U (existing-nuclear PTC) -> 15-yr MACRS; 45Y (new-nuclear PTC) and '
        '48E (new-nuclear ITC) -> 5-yr MACRS. Per IRA §168(e)(3)(B)(vi) and '
        'IRS Publication 946.',
        note_fmt)
    r += 1
    b_macrs_choice = f'B{r}'

    ws.write(r, 0, 'PVD (Effective, USD per USD basis)', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_macrs_choice}="15-year",{b_pvd_15},{b_pvd_5})',
        dec3_calc_fmt)
    ws.write(r, 3,
        'Present value of depreciation shield selected by MACRS Schedule. '
        'Feeds ProFinFactor below.',
        note_fmt)
    r += 1
    b_pvd = f'B{r}'

    # -----------------------------------------------------------------
    # PROFINFACTOR & FCR
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'EXACT NREL PROFINFACTOR & EFFECTIVE FCR', sub_header_fmt)
    r += 1

    ws.write(r, 0, 'ProFinFactor (NREL ITC Basis Adj)', calc_fmt)
    ws.write_formula(r, 1,
        f'=(1-({b_tax}*{b_pvd}*(1-0.5*{b_itc_eff}))-{b_itc_eff})/(1-{b_tax})',
        dec3_calc_fmt)
    r += 1
    b_profin = f'B{r}'

    ws.write(r, 0, 'Effective FCR (Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'={b_crf_life}*{b_profin}', pct_calc_fmt)
    r += 1
    b_fcr_life = f'B{r}'

    ws.write(r, 0, 'Effective FCR (PPA Duration)', calc_fmt)
    ws.write_formula(r, 1, f'={b_crf_ppa}*{b_profin}', pct_calc_fmt)
    r += 1
    b_fcr_ppa = f'B{r}'

    # -----------------------------------------------------------------
    # COST ESTIMATION, MULTIPLES & CONSTRUCTION
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'COST ESTIMATION, MULTIPLES & CONSTRUCTION', header_fmt)
    r += 1

    ws.write(r, 0, 'Grid Connection Cost (GCC) [USD2025/kWe]', calc_fmt)
    # NREL ATB default $100/kWe (USD2022 base) x 1.1 -> USD2025
    ws.write_formula(
    r, 1,
    '=IF(EXT_GCC_ENABLED="Yes",EXT_GCC_VALUE,100*1.1)',
    currency_fmt,
    )

    ws.write(r, 3,
        'NREL ATB default $100/kWe (USD2022) x 1.1 = $110/kWe (USD2025).',
        note_fmt)
    r += 1
    b_gcc = f'B{r}'

    ws.write(r, 0, 'Construction Duration (Years per unit)', calc_fmt)
    ws.write(r, 1, 5, int_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    })
    r += 1
    b_con_dur = f'B{r}'

    ws.write(r, 0, 'Multi-unit Phasing Strategy', calc_fmt)
    ws.write(r, 1, 'Serial', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list',
        'source': ['All at once', 'Two-phase', 'Three-phase', 'Serial']
    })
    r += 1
    b_phasing = f'B{r}'

    ws.write('AG1', 'All at once')
    ws.write('AG2', 'Two-phase')
    ws.write('AG3', 'Three-phase')
    ws.write('AG4', 'Serial')

    ws.write(r, 0, 'Phasing Interval (Months)', calc_fmt)
    ws.write(r, 1, 12, int_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': [0, 12, 24, 36, 48, 60]
    })
    r += 1
    b_interval = f'B{r}'

    ws.write(r, 0, 'Learning Rate (LR)', calc_fmt)
    ws.write(r, 1, 0.00, pct_fmt)
    ws.write(r, 3,
        'Default 0% for uprate. Changing this cell updates ALL strategy '
        'columns (1/2/3/All units) via live Excel cell reference.',
        note_fmt)
    r += 1
    b_lr = f'B{r}'

    ws.write(r, 0, 'Apply Multi-Unit Saving', calc_fmt)
    ws.write(r, 1, 'None', input_center_fmt)
    ws.data_validation(r, 1, r, 1, {
        'validate': 'list', 'source': ['Yes', 'None']
    })
    r += 1
    b_multi_save = f'B{r}'

    ws.write(r, 0, 'OCC 1st Uprate Unit [USD2025/kWe]', calc_fmt)
    # EXT_OCC_ENABLED replaces the internal first-unit/BOAK OCC estimate.
    # The external value is already USD2025 and is not re-escalated.
    # Learning and multi-unit savings remain active downstream.
    ws.write_formula(r, 1,
        f'=IF(EXT_OCC_ENABLED="Yes",EXT_OCC_VALUE,{b_sel_occ})',
        currency_calc_fmt)
    r += 1
    b_occ_1st = f'B{r}'

    b_n = b_n_uprated
    b1_2p = f"ROUNDUP({b_n}/2,0)"
    b1_3p = f"ROUNDUP({b_n}/3,0)"
    b2_3p = f"ROUNDUP(({b_n}-{b1_3p})/2,0)"
    log_factor = f'LOG(1-{b_lr},2)'

    # Fleet-average multi-unit savings remain active for internal and
    # externally supplied first-unit/BOAK OCC.
    m_all = (
        f'IF({b_multi_save}="Yes",'
        f'SUMPRODUCT((ROW(INDIRECT("1:"&{b_n}))^0.825)'
        f'/ROW(INDIRECT("1:"&{b_n})))/{b_n},1)'
    )

    ws.write(r, 0, 'OCC 2nd Batch Base [USD2025/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF(OR({b_phasing}="All at once",{b_n}<2),0,'
        f'{b_occ_1st}*(2^{log_factor}))',
        currency_calc_fmt)
    r += 1
    b_occ_2nd_base = f'B{r}'

    u_2nd = (
        f'IF({b_phasing}="Two-phase",{b1_2p}+1,'
        f'IF({b_phasing}="Three-phase",{b1_3p}+1,2))'
    )
    ws.write(r, 0, 'OCC 2nd Batch w/ Multi-Unit [USD2025/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF(OR({b_phasing}="All at once",{b_n}<2),0,'
        f'{b_occ_2nd_base}'
        f'*IF({b_multi_save}="Yes",({u_2nd}^0.825)/{u_2nd},1))',
        currency_calc_fmt)
    r += 1

    ws.write(r, 0, 'OCC Last Unit Base [USD2025/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_phasing}="All at once",{b_occ_1st},'
        f'IF({b_phasing}="Two-phase",{b_occ_1st}*(2^{log_factor}),'
        f'IF({b_phasing}="Three-phase",{b_occ_1st}*(3^{log_factor}),'
        f'{b_occ_1st}*({b_n}^{log_factor}))))',
        currency_calc_fmt)
    r += 1
    b_occ_last = f'B{r}'

    ws.write(r, 0, 'OCC Last Unit w/ Multi-Unit [USD2025/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f'=IF({b_multi_save}="Yes",'
        f'{b_occ_last}*({b_n}^0.825)/{b_n},{b_occ_last})',
        currency_calc_fmt)
    r += 1

    ws.write(r, 0, 'Effective Average OCC [USD2025/kWe]', calc_fmt)
    ws.write_formula(r, 1,
        f"=IF({b_n}<=1,{b_occ_1st},"
        f"SUM('Cash Flow DCF'!$B$29:$B$78)/{b_n})",
        currency_calc_fmt)
    ws.write(r, 3,
        'Average OCC across all uprated units from DCF sheet. '
        'Driven by b_lr via DCF OCC matrix.',
        note_fmt)
    r += 1
    b_occ_eff = f'B{r}'

    # =================================================================
    # UPRATE STRATEGY COMPARISON TABLE
    # =================================================================
    ws.merge_range(r, 0, r, 4,
        'UPRATE STRATEGY COMPARISON (1 / 2 / 3 / All Units)',
        strategy_header_fmt)
    r += 1

    ws.write(r, 0, 'Metric', strategy_label_fmt)
    ws.write(r, 1, '1 Unit', strategy_label_fmt)
    ws.write(r, 2, '2 Units', strategy_label_fmt)
    ws.write(r, 3, '3 Units', strategy_label_fmt)
    ws.write(r, 4, 'All Units', strategy_label_fmt)
    r += 1

    min_units = [1, 2, 3, 1]
    strat_ups = [b_up_1u, b_up_2u, b_up_3u, b_up_all]

    strat_n_formulas = [
        '1',
        f'MIN(2,{s1}{b_total_units})',
        f'MIN(3,{s1}{b_total_units})',
        f'{s1}{b_total_units}'
    ]

    def type_formula(up_ref):
        return (
            f'IF({up_ref}<=0.02,"MUR",'
            f'IF({up_ref}<0.07,"SPU",'
            f'IF({b_reactor_type}="PWR",'
            f'IF({up_ref}<=0.20,"EPU",IF({up_ref}<=0.25,"EPU+","EXCEEDS")),'
            f'IF({up_ref}<=0.25,"EPU",IF({up_ref}<=0.30,"EPU+","EXCEEDS")))))'
        )

    def occ_formula(type_cell):
        return (
            f'IF({type_cell}="MUR",{b_mur_occ},'
            f'IF({type_cell}="SPU",{b_spu_occ},'
            f'IF({type_cell}="EPU",{b_epu_occ},'
            f'IF({type_cell}="EPU+",{b_epu_plus_occ},0))))'
        )

    def guard(ci, formula):
        mu = min_units[ci]
        if mu <= 1:
            return formula
        return f'IF({b_total_units}>={mu},{formula},0)'

    # --- Row: Uprate % ---
    ws.write(r, 0, 'Uprate %', strategy_label_fmt)
    for ci, up in enumerate(strat_ups):
        ws.write_formula(r, 1 + ci, f'={guard(ci, up)}', strategy_pct_fmt)
    r += 1

    # --- Row: Uprate Type ---
    ws.write(r, 0, 'Uprate Type', strategy_label_fmt)
    type_cells = []
    for ci, up in enumerate(strat_ups):
        f_inner = type_formula(up)
        if min_units[ci] > 1:
            f_full = f'=IF({b_total_units}>={min_units[ci]},{f_inner},"N/A")'
        else:
            f_full = f'={f_inner}'
        ws.write_formula(r, 1 + ci, f_full, uprate_input_fmt)
        type_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: OCC Base (USD2025/kWe) ---
    ws.write(r, 0, 'OCC Base (USD2025/kWe)', strategy_label_fmt)
    occ_base_cells = []
    for ci, tc in enumerate(type_cells):
        f_inner = occ_formula(tc)
        ws.write_formula(r, 1 + ci, f'={guard(ci, f_inner)}', strategy_calc_fmt)
        occ_base_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: Per-Unit Uprate (MWe) ---
    ws.write(r, 0, 'Per-Unit Uprate (MWe)', strategy_label_fmt)
    pu_cells = []
    for ci, up in enumerate(strat_ups):
        ws.write_formula(r, 1 + ci,
            f'={guard(ci, f"{b_unit_cap}*{up}")}', strategy_calc_fmt)
        pu_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: N Units Uprated ---
    ws.write(r, 0, 'N Units Uprated', strategy_label_fmt)
    nu_cells = []
    for ci, nl in enumerate(strat_n_formulas):
        ws.write_formula(r, 1 + ci, f'={guard(ci, nl)}', strategy_int_fmt)
        nu_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: Total Uprate (MWe) ---
    ws.write(r, 0, 'Total Uprate (MWe)', strategy_label_fmt)
    tmw_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={pu_cells[ci]}*{nu_cells[ci]}', strategy_calc_fmt)
        tmw_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    dcf_sheet_names = ['DCF_1U', 'DCF_2U', 'DCF_3U', 'DCF_All']

    # --- Row: OCC (Effective Phased) (USD2025/kWe) ---
    ws.write(r, 0, 'OCC (Effective Phased) (USD2025/kWe)', strategy_label_fmt)
    occ_eff_cells = []
    for ci in range(4):
        form = f"IF({nu_cells[ci]}<1, 0, SUM('{dcf_sheet_names[ci]}'!$B$29:$B$78)/{nu_cells[ci]})"
        ws.write_formula(r, 1 + ci, f'={guard(ci, form)}', strategy_calc_fmt)
        occ_eff_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: TCI (Effective Phased, selected) (USD2025/kWe) --- DEFERRED
    ws.write(r, 0, 'TCI [USD2025/kWe] (Effective Phased, selected)', strategy_label_fmt)
    tci_cells = []
    for ci in range(4):
        ws.write(r, 1 + ci, 0, strategy_calc_fmt)
        tci_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    tci_row = r
    r += 1

    # --- Row: CFC (Effective Phased) (USD2025/kWe) --- DEFERRED
    ws.write(r, 0, 'CFC [USD2025/kWe] (Effective Phased)', strategy_label_fmt)
    cfc_cells = []
    for ci in range(4):
        ws.write(r, 1 + ci, 0, strategy_calc_fmt)
        cfc_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    cfc_row = r
    r += 1

    # --- Row: Total Plant CapEx (Eff. Phased) (mil. USD2025) ---
    ws.write(r, 0, 'Total Plant CapEx (Eff. Phased) (mil. USD2025)', strategy_label_fmt)
    capex_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={tci_cells[ci]}*{tmw_cells[ci]}*1000', strategy_mill_fmt)
        capex_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

# --- Row: Post-Uprate Plant Cap (MWe) ---
    ws.write(r, 0, 'Post-Uprate Plant Cap (MWe)', strategy_label_fmt)
    pcap_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={b_total_cap_pre}+{tmw_cells[ci]}', strategy_calc_fmt)
        pcap_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: Estimated Site O&M (USD2025/MWh) [Capacity-Weighted] ---
    ws.write(r, 0, 'Estimated Site O&M (USD2025/MWh) [Cap-Weighted]', strategy_label_fmt)
    om_strat_cells = []
    for ci in range(4):
        n_u = nu_cells[ci]
        dp = pu_cells[ci]
        p_up = f'({b_unit_cap}+{dp})'
        P_tot = pcap_cells[ci]

        # The VOM row is the next worksheet row.
        vom_future_cell = xlsxwriter.utility.xl_rowcol_to_cell(
            r + 1,
            1 + ci,
        )
        # EXT_FOM_ENABLED bypasses the internal multi-unit reduction in this
        # informational estimate. The effective FOM row below uses
        # EXT_FOM_VALUE directly.
        om_inner = (
            f'IF(EXT_FOM_ENABLED="Yes",'
            f'EXT_FOM_VALUE/(8.760*{b_cf})+{vom_future_cell},'
            f'IF({P_tot}<=0,0,'
            f'1.1*181*((0.53/{b_total_units})+0.47)'
            f'*({n_u}*{p_up}^0.72'
            f'+({b_total_units}-{n_u})'
            f'*{b_unit_cap}^0.72)'
            f'/{P_tot}))'
        )
        ws.write_formula(r, 1 + ci, f'={guard(ci, om_inner)}', strategy_calc_fmt)
        om_strat_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: VOM (USD2025/MWh) ---
    # FIXED: Extracted the duplicate copy-paste row block that was here
    ws.write(r, 0, "VOM (USD2025/MWh)", strategy_label_fmt)
    vom_strat_cells = []

    for ci in range(4):
        ws.write_formula(
            r,
            1 + ci,
            '=IF(EXT_VOM_ENABLED="Yes",EXT_VOM_VALUE,2.80*1.1)',
            strategy_calc_fmt,
        )
        vom_strat_cells.append(
            xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci)
        )

    r += 1
    # --- Row: Fuel (USD2025/MWh) [Adjusted] ---
    ws.write(
        r,
        0,
        "Fuel (USD2025/MWh) [Adjusted]",
        strategy_label_fmt,
    )
    fuel_cells = []

    for ci in range(4):
        ws.write_formula(
            r,
            1 + ci,
            f'=IF(EXT_FUEL_ENABLED="Yes",EXT_FUEL_VALUE,'
            f'10.30*1.1*{b_fuel_mult})',
            strategy_calc_fmt,
        )
        fuel_cells.append(
            xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci)
        )

    r += 1

    # --- Row: Fixed O&M (USD2025/kWe-yr) [Adjusted] ---
    # FOM = (site_O&M - VOM) * 8.760 * CF * FOM_mult
    # This is the fixed O&M per kWe of UPRATE capacity
    ws.write(r, 0, 'Fixed O&M (USD2025/kWe-yr) [Adjusted]', strategy_label_fmt)
    fom_cells = []
    for ci in range(4):
        ws.write_formula(
            r, 1 + ci,
            f'=IF(EXT_FOM_ENABLED="Yes",EXT_FOM_VALUE,'
            f'({om_strat_cells[ci]}-{vom_strat_cells[ci]})'
            f'*8.760*{b_cf}*{b_fom_mult})',
            strategy_calc_fmt,
        )
        fom_cells.append(
            xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci)
        )
    r += 1

    # --- Row: Annual FOM (mil. USD2025) ---
    ws.write(r, 0, 'Annual FOM (mil. USD2025)', strategy_label_fmt)
    afom_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={fom_cells[ci]}*{tmw_cells[ci]}*1000', strategy_mill_fmt)
        afom_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: Total VOM+Fuel (USD2025/MWh) ---
    ws.write(r, 0, 'Total VOM+Fuel (USD2025/MWh)', strategy_label_fmt)
    tvom_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={vom_strat_cells[ci]}+{fuel_cells[ci]}', strategy_calc_fmt)
        tvom_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: Annual Generation (MWh) ---
    ws.write(r, 0, 'Annual Generation (MWh)', strategy_label_fmt)
    gen_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci,
            f'={tmw_cells[ci]}*8760*{b_cf}', strategy_calc_fmt)
        gen_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: MODE 1 LCOE Phased (USD2025/MWh) ---
    ws.write(r, 0, 'MODE 1 LCOE Phased (USD2025/MWh)', strategy_label_fmt)
    m1p_strat_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci, f"=IF({nu_cells[ci]}<1,0,'{dcf_sheet_names[ci]}'!B9)", strategy_phased_fmt)
        m1p_strat_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # --- Row: MODE 2 PPA Phased (USD2025/MWh) ---
    ws.write(r, 0, 'MODE 2 PPA Phased (USD2025/MWh)', strategy_label_fmt)
    m2p_strat_cells = []
    for ci in range(4):
        ws.write_formula(r, 1 + ci, f"=IF({nu_cells[ci]}<1,0,'{dcf_sheet_names[ci]}'!B11)", strategy_phased_fmt)
        m2p_strat_cells.append(xlsxwriter.utility.xl_rowcol_to_cell(r, 1 + ci))
    r += 1

    # =================================================================
    # CFF (Construction Finance Factor) — Even spending allocation
    # =================================================================
    ws.merge_range(r, 0, r, 3,
        'NREL CONSTRUCTION FINANCE (CFF / CFC)', sub_header_fmt)
    r += 1

    def ai(y):
        """After-tax interest accumulation factor for construction year y."""
        return (f'(1+(1-{b_tax})*((1+{b_wacc_con})'
                f'^({b_con_dur}-{y}-0.5)-1))')

    def even_cff(n):
        """Even spending: each of n years gets 1/n of total investment."""
        if n == 0:
            return "1"
        terms = [f'(1/{n})*{ai(y)}' for y in range(n)]
        return f'({"+".join(terms)})'

    cases = [even_cff(y) for y in range(11)]
    cff_formula = (
        f'=IF({b_con_dur}=0,{cases[0]},'
        f'IF({b_con_dur}=1,{cases[1]},'
        f'IF({b_con_dur}=2,{cases[2]},'
        f'IF({b_con_dur}=3,{cases[3]},'
        f'IF({b_con_dur}=4,{cases[4]},'
        f'IF({b_con_dur}=5,{cases[5]},'
        f'IF({b_con_dur}=6,{cases[6]},'
        f'IF({b_con_dur}=7,{cases[7]},'
        f'IF({b_con_dur}=8,{cases[8]},'
        f'IF({b_con_dur}=9,{cases[9]},'
        f'IF({b_con_dur}=10,{cases[10]},1)'
        f'))))))))))'
    )
    ws.write(r, 0, 'Construction Finance Factor (CFF)', calc_fmt)
    ws.write_formula(r, 1, cff_formula, dec3_calc_fmt)
    r += 1
    b_cff = f'B{r}'

    # ---------------------------------------------------------------
    # NOW fill deferred TCI and CFC strategy cells (need b_cff)
    # ---------------------------------------------------------------
    for ci in range(4):
        tci_inner = f'({occ_eff_cells[ci]}+{b_gcc})*{b_cff}'
        ws.write_formula(
            tci_row, 1 + ci,
            f'={guard(ci, tci_inner)}',
            strategy_calc_fmt
        )
        cfc_inner = f'{tci_cells[ci]}-({occ_eff_cells[ci]}+{b_gcc})'
        ws.write_formula(
            cfc_row, 1 + ci,
            f'={guard(ci, cfc_inner)}',
            strategy_calc_fmt
        )

    # Main calculator TCI/CFC/CapEx rows
    ws.write(r, 0, 'TCI [USD2025/kWe] (All at once, selected)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_occ_1st}*{m_all}+{b_gcc})*{b_cff}', currency_calc_fmt)
    r += 1
    b_tci_all = f'B{r}'

    ws.write(r, 0, 'TCI [USD2025/kWe] (Effective Phased, selected)', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_occ_eff}+{b_gcc})*{b_cff}', currency_calc_fmt)
    r += 1
    b_tci_eff = f'B{r}'

    ws.write(r, 0, 'CFC [USD2025/kWe] (All at once)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_all}-({b_occ_1st}*{m_all}+{b_gcc})', currency_calc_fmt)
    r += 1

    ws.write(r, 0, 'CFC [USD2025/kWe] (Effective Phased)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_eff}-({b_occ_eff}+{b_gcc})', currency_calc_fmt)
    r += 1

    ws.write(r, 0, 'Total Plant CapEx (All at once) (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_all}*{b_total_uprate_mw}*1000', mill_fmt)
    r += 1
    b_capex_all = f'B{r}'

    ws.write(r, 0, 'Total Plant CapEx (Eff. Phased) (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_tci_eff}*{b_total_uprate_mw}*1000', mill_fmt)
    r += 1
    b_capex_phased = f'B{r}'

    ws.write(r, 0, 'Pre-Tax Equivalent Capital (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_capex_phased}*{b_profin}', mill_fmt)
    r += 1

    # Fill deferred RV formulas (need b_tci_all)
    ws.write_formula(b_rv_tau_row, 1,
        f'={b_tci_all}*{b_rv_pct}', rv_kwe_fmt)
    ws.write_formula(b_rv_pv0_row, 1,
        f'=({b_rv_tau}*{b_total_uprate_mw}*1000)'
        f'/((1+{b_wacc_real})^{b_ppa_dur})',
        rv_calc_fmt)
    ws.write_formula(b_capex_net_row, 1,
        f'={b_capex_all}-{b_rv_pv0}', rv_calc_fmt)

    # -----------------------------------------------------------------
    # O&M ESTIMATION (Capacity-Weighted Site Average)
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3, 'O&M ESTIMATION (Capacity-Weighted Site Average)', sub_header_fmt)
    r += 1
    b_vom_future = f"B{r + 2}"
    ws.write(
    r,
    0,
    "Estimated Total O&M (USD2025/MWh)",
    calc_fmt,
    )   
    ws.write(r, 3,
        'Capacity-weighted site average: '
        '1.1*181*(0.53/N+0.47)*[n_u*(P+dP)^0.72 + (N-n_u)*P^0.72] / '
        '[n_u*(P+dP) + (N-n_u)*P]. '
        'N=total units (all share economy), n_u=units uprated. '
        'Hanna et al. (2024) base coefficient $181 (USD2022) scaled x1.1 to USD2025. '
        'Informational when EXT_FOM_ENABLED="Yes"; '
        'Calculated Fixed O&M uses EXT_FOM_VALUE directly.',
        note_fmt)
    # When external FOM is enabled, reverse-calculate displayed Total O&M
    # from external FOM and resolved VOM. Fuel is intentionally excluded.
    # The internal path retains the capacity-weighted site formulation.
    ws.write_formula(
        r,
        1,
        f'=IF(EXT_FOM_ENABLED="Yes",'
        f'EXT_FOM_VALUE/(8.760*{b_cf})+{b_vom_future},'
        f'IF({b_total_post_cap}<=0,0,'
        f'1.1*181*((0.53/{b_total_units})+0.47)'
        f'*({b_n_uprated}*({b_unit_cap}+{b_per_unit_mw})^0.72'
        f'+({b_total_units}-{b_n_uprated})'
        f'*{b_unit_cap}^0.72)'
        f'/{b_total_post_cap}))',
        currency_fmt,
    )
    r += 1
    b_est_om = f'B{r}'

    ws.write(r, 0, 'Variable O&M Cost (USD2025/MWh)', calc_fmt)
    # NREL ATB Moderate VOM 2.80 (USD2022) x 1.1 -> USD2025
    ws.write_formula(
    r, 1,
    '=IF(EXT_VOM_ENABLED="Yes",EXT_VOM_VALUE,2.80*1.1)',
    currency_fmt,
    )
    ws.write(r, 3,
        'NREL ATB Moderate $2.80/MWh (USD2022) x 1.1 = $3.08/MWh (USD2025).',
        note_fmt)
    r += 1
    b_vom = f'B{r}'

    ws.write(r, 0, 'Fuel Cost (USD2025/MWh) [Base]', calc_fmt)
    # NREL ATB Moderate Fuel 10.30 (USD2022) x 1.1 -> USD2025
    ws.write_formula(r, 1, '=10.30*1.1', currency_fmt)
    ws.write(r, 3,
        'NREL ATB Moderate $10.30/MWh (USD2022) x 1.1 = $11.33/MWh (USD2025).',
        note_fmt)
    r += 1
    b_fuel_base = f'B{r}'

    ws.write(r, 0, 'Fuel Cost (USD2025/MWh) [Adjusted]', calc_fmt)
    ws.write_formula(
    r, 1,
    f'=IF(EXT_FUEL_ENABLED="Yes",EXT_FUEL_VALUE,'
    f'{b_fuel_base}*{b_fuel_mult})',
    currency_calc_fmt,
    )
    r += 1
    b_fuel = f'B{r}'

    ws.write(
        r, 0,
        'Calculated Fixed O&M (USD2025/kWe-yr) [Base]',
        calc_fmt,
    )
    ws.write_formula(
        r, 1,
        f'=({b_est_om}-{b_vom})*8.760*{b_cf}',
        currency_fmt,
    )
    r += 1
    b_fom_base = f'B{r}'

    ws.write(
        r, 0,
        'Calculated Fixed O&M (USD2025/kWe-yr) [Adjusted]',
        calc_fmt,
    )
    ws.write_formula(
        r, 1,
        f'=IF(EXT_FOM_ENABLED="Yes",EXT_FOM_VALUE,'
        f'{b_fom_base}*{b_fom_mult})',
        currency_fmt,
    )
    r += 1
    b_fom_kwe = f'B{r}'

    ws.write(r, 0, 'Total Annual Fixed O&M (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_fom_kwe}*{b_total_uprate_mw}*1000', mill_fmt)
    r += 1
    b_total_fom = f'B{r}'

    ws.write(r, 0, 'Total Variable O&M (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_vom}+{b_fuel}', currency_fmt)
    r += 1
    b_total_vom = f'B{r}'
    # -----------------------------------------------------------------
    # MODE 1: REGULAR LCOE
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'MODE 1: REGULAR LCOE (Uprated Capacity)', header_fmt)
    r += 1

    ws.write(r, 0, 'Annualized Capital Cost (GROSS, 60-yr) (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_capex_all}*{b_fcr_life}', mill_fmt)
    r += 1
    b_m1_cap = f'B{r}'

    ws.write(r, 0, 'Annual Fixed O&M (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_fom}', mill_fmt)
    r += 1
    b_m1_fom = f'B{r}'

    ws.write(r, 0, 'Total Annual Fixed Cost (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_cap}+{b_m1_fom}', mill_fmt)
    r += 1
    b_m1_fix = f'B{r}'

    ws.write(r, 0, 'Annual Generation from Uprate (MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_total_uprate_mw}*8760*{b_cf}', int_calc_fmt)
    r += 1
    b_m1_gen = f'B{r}'

    ws.write(r, 0, 'Annual IT Load Generation (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}*{b_it_share}', int_calc_fmt)
    r += 1

    ws.write(r, 0, 'MODE 1 LCOE (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'=({b_m1_fix}/{b_m1_gen})+{b_total_vom}-{b_ptc_eff}',
        result_large_fmt)
    r += 1
    b_lcoe_std = f'B{r}'

    ws.write(r, 0, 'MODE 1 LCOE (USD2025/MWh-IT)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_std}/{b_it_share}', result_it_fmt)
    r += 1
    b_m1_it_std = f'B{r}'

    # DYNAMIC SHEET SELECTOR FOR MAIN RESULTS
    dyn_dcf_b9 = f'=IF({b_report_opt}="1 Unit", \'DCF_1U\'!B9, IF({b_report_opt}="2 Units", \'DCF_2U\'!B9, IF({b_report_opt}="3 Units", \'DCF_3U\'!B9, \'DCF_All\'!B9)))'

    ws.write(r, 0, 'MODE 1 EFFECTIVE LCOE (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, dyn_dcf_b9, phased_result_fmt)
    r += 1
    b_lcoe_phased = f'B{r}'

    ws.write(r, 0, 'MODE 1 EFFECTIVE LCOE (USD2025/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_phased}/{b_it_share}', phased_result_fmt)
    r += 1
    b_m1_it_phased = f'B{r}'

    # -----------------------------------------------------------------
    # MODE 2: TWO-PART PPA
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'MODE 2: TWO-PART PPA (Uprated Capacity)', header_fmt)
    r += 1

    ws.write(r, 0, 'Contracted Power (Total Uprate MWe)', calc_fmt)
    ws.write_formula(r, 1, f'={b_total_uprate_mw}', calc_fmt)
    ws.write(r, 2, 'MWe')
    r += 1
    b_m2_mw = f'B{r}'

    ws.write(r, 0, 'Annual Capital Recovery (NET of RV) (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_capex_net}*{b_fcr_ppa}', mill_fmt)
    r += 1
    b_m2_cap = f'B{r}'

    ws.write(r, 0, 'Total Fixed Revenue Requirement (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m2_cap}+{b_m1_fom}', mill_fmt)
    r += 1
    b_m2_req = f'B{r}'

    ws.write(r, 0, 'Fixed Cost (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_req}/({b_m2_mw}*8760*{b_cf})', currency_calc_fmt)
    r += 1
    b_m2_fix = f'B{r}'

    ws.write(r, 0, 'MODE 2 TOTAL PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'={b_m2_fix}+{b_total_vom}-{b_ptc_eff_ppa}', result_large_fmt)
    r += 1
    b_m2_std = f'B{r}'

    ws.write(r, 0, 'MODE 2 PPA (USD2025/MWh-IT)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_m2_std}/{b_it_share}', result_it_fmt)
    r += 1
    b_m2_it_std = f'B{r}'

    dyn_dcf_b11 = f'=IF({b_report_opt}="1 Unit", \'DCF_1U\'!B11, IF({b_report_opt}="2 Units", \'DCF_2U\'!B11, IF({b_report_opt}="3 Units", \'DCF_3U\'!B11, \'DCF_All\'!B11)))'

    ws.write(r, 0, 'MODE 2 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, dyn_dcf_b11, phased_result_fmt)
    r += 1
    b_m2_eff = f'B{r}'

    ws.write(r, 0, 'MODE 2 EFFECTIVE PPA (USD2025/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_m2_eff}/{b_it_share}', phased_result_fmt)
    r += 1
    b_m2_it_phased = f'B{r}'

    # -----------------------------------------------------------------
    # MODE 3: SHARED RISK
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'MODE 3: SHARED RISK (Uprated Capacity)', header_fmt)
    r += 1

    ws.write(r, 0, 'Grid Electricity Price (USD2025/MWh)', calc_fmt)
    ws.write(r, 1, 35.00, currency_fmt)
    r += 1
    b_m3_grid = f'B{r}'

    ws.write(r, 0, 'DC Load Factor (Calculated)', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_lf}', pct_calc_fmt)
    r += 1

    ws.write(r, 0, 'Gross Annual Fixed Cost (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m2_req}', mill_fmt)
    r += 1
    b_m3_gross = f'B{r}'

    ws.write(r, 0, 'Total Generation (Uprate Plant) (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}', int_calc_fmt)
    r += 1

    ws.write(r, 0, 'DC Consumption (MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_dc_load}*8760*{b_dc_lf}', int_calc_fmt)
    r += 1
    b_m3_dc = f'B{r}'

    ws.write(r, 0, 'Gen/DC Balance (MWh, signed)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m1_gen}-{b_m3_dc}', int_calc_fmt)
    r += 1
    b_m3_exp_vol = f'B{r}'

    ws.write(r, 0, 'Wholesale Settlement (mil. USD2025, signed)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_exp_vol}*{b_m3_grid}', mill_fmt)
    r += 1
    b_m3_exp_rev = f'B{r}'

    ws.write(r, 0, 'Net Annual Fixed Cost (mil. USD2025)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_gross}-{b_m3_exp_rev}', mill_fmt)
    r += 1
    b_m3_net = f'B{r}'

    ws.write(r, 0, 'Net Levelized Fixed (USD2025/MWh)', calc_fmt)
    ws.write_formula(r, 1, f'={b_m3_net}/{b_m3_dc}', currency_calc_fmt)
    r += 1
    b_m3_lev = f'B{r}'

    ws.write(r, 0, 'MODE 3 PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'={b_m3_lev}+({b_total_vom}-{b_ptc_eff_ppa})*{b_m1_gen}/{b_m3_dc}', result_large_fmt)
    ws.write(r, 3, 'Full underwrite: (F + (VOM-PTC) x nuclear gen - signed settlement) / DC consumption.', note_fmt)
    r += 1
    b_m3_std = f'B{r}'

    ws.write(r, 0, 'MODE 3 PPA (USD2025/MWh-IT)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_m3_std}/{b_it_share}', result_it_fmt)
    r += 1
    b_m3_it_std = f'B{r}'

    dyn_dcf_b13 = f'=IF({b_report_opt}="1 Unit", \'DCF_1U\'!B13, IF({b_report_opt}="2 Units", \'DCF_2U\'!B13, IF({b_report_opt}="3 Units", \'DCF_3U\'!B13, \'DCF_All\'!B13)))'

    ws.write(r, 0, 'MODE 3 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, dyn_dcf_b13, phased_result_fmt)
    r += 1
    b_m3_eff = f'B{r}'

    ws.write(r, 0, 'MODE 3 EFFECTIVE PPA (USD2025/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_m3_eff}/{b_it_share}', phased_result_fmt)
    r += 1
    b_m3_it_phased = f'B{r}'

    # -----------------------------------------------------------------
    # MODE 4: MANKALA
    # -----------------------------------------------------------------
    ws.merge_range(r, 0, r, 3,
        'MODE 4: MANKALA (Uprated Capacity)', header_fmt)
    r += 1

    ws.write(r, 0, 'DC Cost of Capital (Real)', calc_fmt)
    ws.write(r, 1, 0.00, pct_fmt)
    r += 1
    b_m4_dc = f'B{r}'

    ws.write(r, 0, 'DC Ownership Share', calc_fmt)
    ws.write(r, 1, 0.40, pct_fmt)
    r += 1
    b_m4_share = f'B{r}'

    ws.write(r, 0, 'Blended WACC', calc_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_dc})+((1-{b_m4_share})*{b_wacc_real})',
        pct_calc_fmt)
    r += 1
    b_m4_wacc = f'B{r}'

    ws.write(r, 0, 'Blended CRF (Project Life)', calc_fmt)
    ws.write_formula(r, 1, f'=-PMT({b_m4_wacc},{b_life},1)', pct_calc_fmt)
    r += 1
    b_m4_crf = f'B{r}'

    ws.write(r, 0, 'Mankala Base Price (Cost, All at once)', calc_fmt)
    ws.write_formula(r, 1,
        f'=((({b_capex_all}*{b_m4_crf}*{b_profin})'
        f'+{b_m1_fom})/{b_m1_gen})'
        f'+{b_total_vom}-{b_ptc_eff}',
        currency_calc_fmt)
    r += 1
    b_m4_base = f'B{r}'

    ws.write(r, 0, 'Market Purchase Price', calc_fmt)
    ws.write_formula(r, 1, f'={b_lcoe_std}', currency_calc_fmt)
    r += 1
    b_m4_mkt = f'B{r}'

    ws.write(r, 0, 'MODE 4 AVG PPA (Standard, All at once)', result_large_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_base})+((1-{b_m4_share})*{b_m4_mkt})',
        result_large_fmt)
    r += 1
    b_m4_std = f'B{r}'

    ws.write(r, 0, 'MODE 4 AVG PPA (USD2025/MWh-IT)', result_it_fmt)
    ws.write_formula(r, 1, f'={b_m4_std}/{b_it_share}', result_it_fmt)
    r += 1
    b_m4_it_std = f'B{r}'

    ws.write(r, 0, 'MODE 4 EFFECTIVE PPA (Phased)', phased_result_fmt)
    ws.write_formula(r, 1,
        f'=({b_m4_share}*{b_m4_base})+((1-{b_m4_share})*{b_lcoe_phased})',
        phased_result_fmt)
    r += 1
    b_m4_eff = f'B{r}'

    ws.write(r, 0, 'MODE 4 EFFECTIVE AVG PPA (USD2025/MWh-IT) (Phased)', phased_result_fmt)
    ws.write_formula(r, 1, f'={b_m4_eff}/{b_it_share}', phased_result_fmt)
    r += 1
    b_m4_it_phased = f'B{r}'


    # =================================================================
    # COST DECOMPOSITION TABLE
    # =================================================================
    _C_LBL  = 33  # AH
    _C_OCC  = 34  # AI
    _C_CFC  = 35  # AJ
    _C_FOM  = 36  # AK
    _C_VOMF = 37  # AL
    _C_EXP  = 38  # AM
    _C_PTC  = 39  # AN
    _C_RV   = 40  # AO

    _R_HDR  = 4
    _R_M1   = 5
    _R_M1P  = 6
    _R_M2   = 7
    _R_M2P  = 8
    _R_M3   = 9
    _R_M3P  = 10
    _R_M4   = 11
    _R_M4P  = 12

    _col_occ  = xlsxwriter.utility.xl_col_to_name(_C_OCC)
    _col_cfc  = xlsxwriter.utility.xl_col_to_name(_C_CFC)
    _col_fom  = xlsxwriter.utility.xl_col_to_name(_C_FOM)
    _col_ptc = xlsxwriter.utility.xl_col_to_name(_C_PTC)
    m1p_xl_row = _R_M1P + 1

    ws.write(_R_HDR, _C_LBL,  'Mode',             sub_header_fmt)
    ws.write(_R_HDR, _C_OCC,  'OCC Capital',     sub_header_fmt)
    ws.write(_R_HDR, _C_CFC,  'Const. Finance (std) / CFF Share (phased)',  sub_header_fmt)
    ws.write(_R_HDR, _C_FOM,  'Fixed O&M',       sub_header_fmt)
    ws.write(_R_HDR, _C_VOMF, 'VOM & Fuel',      sub_header_fmt)
    ws.write(_R_HDR, _C_EXP,  'Grid Settlement',   sub_header_fmt)
    ws.write(_R_HDR, _C_PTC,  'PTC Credit',      sub_header_fmt)
    ws.write(_R_HDR, _C_RV,   'RV Credit',       sub_header_fmt)

    ws.write(_R_M1,  _C_LBL, 'LCOE')
    ws.write(_R_M1P, _C_LBL, 'LCOE Phased')
    ws.write(_R_M2,  _C_LBL, 'Two-Part PPA')
    ws.write(_R_M2P, _C_LBL, 'Two-Part PPA Phased')
    ws.write(_R_M3,  _C_LBL, 'Shared Risk')
    ws.write(_R_M3P, _C_LBL, 'Shared Risk Phased')
    ws.write(_R_M4,  _C_LBL, 'Mankala')
    ws.write(_R_M4P, _C_LBL, 'Mankala Phased')

    _fcr_m4 = (
        f'({b_m4_share}*{b_m4_crf}*{b_profin}'
        f'+(1-{b_m4_share})*{b_fcr_life})'
    )
    _gen_m2 = f'({b_m2_mw}*8760*{b_cf})'
    _occ_all_at_once_base = (
        f'(({b_occ_1st}*{m_all}+{b_gcc})*{b_total_uprate_mw}*1000)'
    )
    _tci_kwe = b_tci_all
    _rv_ppa = (
        f'=IF({b_rv_pct}=0,0,'
        f'-{_tci_kwe}*{b_rv_pct}*{b_fcr_ppa}'
        f'/((1+{b_wacc_real})^{b_ppa_dur})'
        f'*{b_total_uprate_mw}*1000/({{}}))'
    )

    # var_scale: Mode 3 (full underwrite) bills VOM/fuel and credits PTC on
    # nuclear generation, so per-DC-MWh they scale by E_N / E_DC.
    _m3_var_scale = f'{b_m1_gen}/{b_m3_dc}'
    mode_configs = [
        (_R_M1, b_m1_gen, b_fcr_life, '0',                          False, b_ptc_eff,     '1'),
        (_R_M2, _gen_m2,  b_fcr_ppa,  '0',                          True,  b_ptc_eff_ppa, '1'),
        (_R_M3, b_m3_dc,  b_fcr_ppa,  f'-{b_m3_exp_rev}/{b_m3_dc}', True,  b_ptc_eff_ppa, _m3_var_scale),
        (_R_M4, b_m1_gen, _fcr_m4,    '0',                          False, b_ptc_eff,     '1'),
    ]

    for row, gen, fcr, exp_f, apply_rv, ptc_cell, var_scale in mode_configs:
        ws.write_formula(row, _C_OCC,
            f'={_occ_all_at_once_base}*{fcr}/({gen})', currency_calc_fmt)
        ws.write_formula(row, _C_CFC,
            f'={_occ_all_at_once_base}*({b_cff}-1)*{fcr}/({gen})',
            currency_calc_fmt)
        ws.write_formula(row, _C_FOM,
            f'={b_total_fom}/({gen})', currency_calc_fmt)
        ws.write_formula(row, _C_VOMF,
            f'={b_total_vom}*{var_scale}', currency_calc_fmt)
        ws.write_formula(row, _C_EXP,
            f'={exp_f}', currency_calc_fmt)
        ws.write_formula(row, _C_PTC,
            f'=-{ptc_cell}*{var_scale}', currency_calc_fmt)
        if apply_rv:
            ws.write_formula(row, _C_RV,
                _rv_ppa.format(gen), currency_calc_fmt)
        else:
            ws.write_formula(row, _C_RV, '=0', currency_calc_fmt)

    # DYNAMIC SHEET SELECTOR FOR NPV DECOMPOSITION (So charts don't break)
    d_sel = (
        f'IF({b_report_opt}="1 Unit","DCF_1U",'
        f'IF({b_report_opt}="2 Units","DCF_2U",'
        f'IF({b_report_opt}="3 Units","DCF_3U","DCF_All")))'
    )
    w_r = f"'{sheet_name}'!{b_wacc_real}"

    n_occ = (
        f"(NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$15:$DB$15"))'
        f"*(1+{w_r}))"
    )
    n_cfc = (
        f"(NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$16:$DB$16"))'
        f"*(1+{w_r}))"
    )
    n_ptc = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$17:$DB$17"))'
    )
    n_fom1 = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$18:$DB$18"))'
    )
    n_fom2 = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$84:$DB$84"))'
    )
    n_gen1 = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$22:$DB$22"))'
    )
    n_gen2 = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$83:$DB$83"))'
    )
    n_gen3 = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$86:$DB$86"))'
    )
    n_exp = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$85:$DB$85"))'
    )
    n_ppa_plant_gen = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$82:$DB$82"))'
    )
    n_rv = (
        f"NPV({w_r},"
        f'INDIRECT("\'"&{d_sel}&"\'!$C$87:$DB$87"))'
    )
    # LCOE Phased decomposition
    ws.write_formula(_R_M1P, _C_OCC,
        f"=-({n_occ})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_CFC,
        f"=-({n_cfc})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_FOM,
        f"=-({n_fom1})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_VOMF,
        f'={b_total_vom}', currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_EXP, "=0", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_PTC,
        f"=-({n_ptc})/({n_gen1})", currency_calc_fmt)
    ws.write_formula(_R_M1P, _C_RV, "=0", currency_calc_fmt)

    # Two-Part PPA Phased decomposition
    ws.write_formula(_R_M2P, _C_OCC,
        f"=-({n_occ})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_CFC,
        f"=-({n_cfc})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_FOM,
        f"=-({n_fom2})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_VOMF,
        f"={b_total_vom}", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_EXP, "=0", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_PTC,
        f"=-({n_ptc})/({n_gen2})", currency_calc_fmt)
    ws.write_formula(_R_M2P, _C_RV,
        f"=IF({b_rv_pct}=0,0,-({n_rv})/({n_gen2}))", currency_calc_fmt)

    # Shared Risk Phased decomposition
    ws.write_formula(_R_M3P, _C_OCC,
        f"=-({n_occ})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_CFC,
        f"=-({n_cfc})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_FOM,
        f"=-({n_fom2})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_VOMF,
        f"={b_total_vom}*({n_ppa_plant_gen})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_EXP,
        f"=-({n_exp})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_PTC,
        f"=-({n_ptc})/({n_gen3})", currency_calc_fmt)
    ws.write_formula(_R_M3P, _C_RV,
        f"=IF({b_rv_pct}=0,0,-({n_rv})/({n_gen3}))", currency_calc_fmt)

    # Mankala Phased decomposition
    sh = b_m4_share
    b_occ_m4 = f"({_occ_all_at_once_base}*{b_m4_crf}*{b_profin}/{b_m1_gen})"
    b_cfc_m4 = f"({_occ_all_at_once_base}*({b_cff}-1)*{b_m4_crf}*{b_profin}/{b_m1_gen})"
    b_fom_m4 = f"({b_total_fom}/{b_m1_gen})"

    ws.write_formula(_R_M4P, _C_OCC,
        f"={sh}*{b_occ_m4}+(1-{sh})*{_col_occ}{m1p_xl_row}",
        currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_CFC,
        f"={sh}*{b_cfc_m4}+(1-{sh})*{_col_cfc}{m1p_xl_row}",
        currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_FOM,
        f"={sh}*{b_fom_m4}+(1-{sh})*{xlsxwriter.utility.xl_col_to_name(_C_FOM)}{m1p_xl_row}",
        currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_VOMF,
        f"={b_total_vom}", currency_calc_fmt)
    ws.write_formula(_R_M4P, _C_EXP, "=0", currency_calc_fmt)
    ws.write_formula(
        _R_M4P,
        _C_PTC,
        f"={sh}*(-{b_ptc_eff})"
        f"+(1-{sh})*{_col_ptc}{m1p_xl_row}",
        currency_calc_fmt,
    )
    ws.write_formula(_R_M4P, _C_RV, "=0", currency_calc_fmt)

    # =================================================================
    # CHART DATA TABLE
    # =================================================================
    ws.write('AH1', 'LCOE')
    ws.write('AH2', 'Two-Part\nPPA')
    ws.write('AH3', 'Shared-Risk')
    ws.write('AH4', 'Mankala')

    ws.write_formula('AI1', f'={b_lcoe_std}')
    ws.write_formula('AI2', f'={b_m2_std}')
    ws.write_formula('AI3', f'={b_m3_std}')
    ws.write_formula('AI4', f'={b_m4_std}')

    ws.write_formula('AJ1', f'={b_m1_it_std}')
    ws.write_formula('AJ2', f'={b_m2_it_std}')
    ws.write_formula('AJ3', f'={b_m3_it_std}')
    ws.write_formula('AJ4', f'={b_m4_it_std}')

    ws.write_formula('AK1', f'={b_lcoe_phased}')
    ws.write_formula('AK2', f'={b_m2_eff}')
    ws.write_formula('AK3', f'={b_m3_eff}')
    ws.write_formula('AK4', f'={b_m4_eff}')

    ws.write_formula('AL1', f'={b_m1_it_phased}')
    ws.write_formula('AL2', f'={b_m2_it_phased}')
    ws.write_formula('AL3', f'={b_m3_it_phased}')
    ws.write_formula('AL4', f'={b_m4_it_phased}')

    # =================================================================
    # CHARTS
    # =================================================================
    CW1 = 572
    CH1 = 374
    CW2 = 1144
    CH2 = 462

    SZ_TICK   = 11
    SZ_AXIS   = 13
    SZ_TITLE  = 15
    SZ_DLABEL = 11
    SZ_LEGEND = 11

    MODE_COLORS = ['#1F4E79', '#2E75B6', '#70AD47', '#ED7D31']
    dl_props = {
        'value': True,
        'num_format': '$0',
        'position': 'inside_end',
        'font': {'name': 'Arial', 'size': SZ_DLABEL, 'bold': True, 'color': 'white'}
    }
    common_y = {
        'name': 'Price (USD2025/MWh)',
        'min': 0, 'max': 200, 'major_unit': 50,
        'num_format': '$0',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'},
        'major_gridlines': {'visible': True, 'line': {'color': '#E0E0E0', 'width': 0.75}}
    }
    common_x = {
        'name': 'Pricing Mode',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS, 'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'},
        'major_tick_mark': 'none'
    }

    chart_anchor = 'G2'

    def make_chart(title, vals_col, x_off=0, y_off=0):
        chart = workbook.add_chart({'type': 'column'})
        chart.add_series({
            'name':       title,
            'categories': f"='{sheet_name}'!$AH$1:$AH$4",
            'values':     f"='{sheet_name}'!${vals_col}$1:${vals_col}$4",
            'points': [{'fill': {'color': c}} for c in MODE_COLORS],
            'gap': 60,
            'data_labels': dl_props
        })
        chart.set_title({
            'name': title,
            'name_font': {'name': 'Arial', 'size': SZ_TITLE,
                          'bold': True, 'color': '#1A1A1A'}
        })
        chart.set_chartarea({
            'border': {'color': '#000000', 'width': 2.25},
            'fill':   {'color': '#FFFFFF'}
        })
        chart.set_plotarea({
            'border': {'color': '#CCCCCC', 'width': 0.75},
            'fill':   {'color': '#FAFAFA'}
        })
        chart.set_size({'width':CW1, 'height':CH1})
        chart.set_y_axis(common_y)
        chart.set_x_axis(common_x)
        chart.set_legend({'none': True})
        ws.insert_chart(chart_anchor, chart, {'x_offset': x_off, 'y_offset': y_off})

    make_chart('Standard PPA Price (USD2025/MWh)',             'AI', 0,   0)
    make_chart('IT-Load PPA (USD2025/MWh-IT) Standard',        'AJ', CW1, 0)
    make_chart('Effective Phased PPA (USD2025/MWh)',           'AK', 0,   CH1)
    make_chart('Effective IT-Load PPA (USD2025/MWh-IT) Phased','AL', CW1, CH1)

    # Drawdown chart
    chart_dd = workbook.add_chart({'type': 'column'})
    chart_dd.add_series({
        'name': 'Yearly Investment %',
        'categories': f"='{sheet_name}'!$AR$2:$AR$11",
        'values':     f"='{sheet_name}'!$AS$2:$AS$11",
        'fill':   {'color': '#17C3E8', 'transparency': 25},
        'border': {'color': '#0A7FA3', 'width': 1.75},
        'gap': 55,
        'data_labels': {
            'value': True, 'num_format': '0%', 'position': 'inside_end',
            'font': {'name': 'Arial', 'size': SZ_DLABEL,
                     'bold': True, 'color': '#FFFFFF'}
        }
    })
    chart_dd.add_series({
        'name': 'Cumulative Progress %',
        'categories': f"='{sheet_name}'!$AR$2:$AR$11",
        'values':     f"='{sheet_name}'!$AT$2:$AT$11",
        'type': 'line', 'y2_axis': 1,
        'line':   {'color': '#FF4136', 'width': 3.25, 'dash_type': 'solid'},
        'marker': {
            'type': 'square', 'size': 9,
            'fill':   {'color': '#FF4136', 'transparency': 15},
            'border': {'color': '#8B0000', 'width': 1.75}
        }
    })
    chart_dd.set_title({
        'name': 'Capital Investment Drawdown Schedule',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE,
                      'bold': True, 'color': '#1A1A1A'}
    })
    chart_dd.set_chartarea({'border': {'color': '#000000', 'width': 2.25},
                            'fill':   {'color': '#FFFFFF'}})
    chart_dd.set_plotarea({'border': {'color': '#8ECAE6', 'width': 1.0},
                           'fill':   {'color': '#EAF6FB'}})
    chart_dd.set_x_axis({
        'name': 'Construction Year',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#8ECAE6'},
        'major_tick_mark': 'none'
    })
    chart_dd.set_y_axis({
        'name': 'Yearly Investment Fraction',
        'min': 0, 'max': 1, 'major_unit': 0.2,
        'num_format': '0%',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#0A7FA3'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#0A7FA3'},
        'line': {'color': '#0A7FA3', 'width': 1.25},
        'major_gridlines': {'visible': True,
                            'line': {'color': '#C5E8F5', 'width': 0.75}}
    })
    chart_dd.set_y2_axis({
        'name': 'Cumulative Progress',
        'min': 0, 'max': 1, 'major_unit': 0.2,
        'num_format': '0%',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#CC1100'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#CC1100'},
        'line': {'color': '#CC1100', 'width': 1.25}
    })
    chart_dd.set_legend({
        'position': 'bottom',
        'font': {'name': 'Arial', 'size': SZ_LEGEND,
                 'bold': True, 'color': '#222222'}
    })
    chart_dd.set_size({'width':CW1, 'height':CH1})
    ws.insert_chart(chart_anchor, chart_dd, {'x_offset': 0, 'y_offset':CH1 * 2})

    # Cost Decomposition chart
    DECOMP_SERIES = [
        (_C_OCC,  'OCC Base (USD2025/MWh)',         '#1F4E79', True),
        (_C_CFC,  'Const. Finance (std) / CFF Share (phased) (USD2025/MWh)', '#2E75B6', True),
        (_C_FOM,  'Fixed O&M (USD2025/MWh)',         '#ED7D31', True),
        (_C_VOMF, 'VOM & Fuel (USD2025/MWh)',        '#FFC000', False),
        (_C_EXP,  'Grid Settlement (USD2025/MWh, signed)',     '#A5A5A5', False),
        (_C_PTC,  'PTC Credit (USD2025/MWh)',        '#70AD47', False),
        (_C_RV,   'RV Credit (USD2025/MWh)',         '#9DC3E6', False),
    ]
    chart_decomp = workbook.add_chart({'type': 'column', 'subtype': 'stacked'})
    for col_idx, label, color, white_label in DECOMP_SERIES:
        col_letter = xlsxwriter.utility.xl_col_to_name(col_idx)
        font_color = '#FFFFFF' if white_label else '#333333'
        chart_decomp.add_series({
            'name':       label,
            'categories': f"='{sheet_name}'!$AH$6:$AH$13",
            'values':     f"='{sheet_name}'!${col_letter}$6:${col_letter}$13",
            'fill':   {'color': color},
            'border': {'color': '#FFFFFF', 'width': 0.5},
            'gap': 60,
            'data_labels': {
                'value': True, 'num_format': '$0.0',
                'font': {'name': 'Arial', 'size': 10,
                         'bold': True, 'color': font_color}
            }
        })
    chart_decomp.set_title({
        'name': 'PPA Price Decomposition - Standard & Phased (USD2025/MWh)',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE,
                      'bold': True, 'color': '#1A1A1A'},
        'overlay': False
    })
    chart_decomp.set_chartarea({'border': {'color': '#000000', 'width': 2.25},
                                'fill':   {'color': '#FFFFFF'}})
    chart_decomp.set_plotarea({'border': {'color': '#CCCCCC', 'width': 0.75},
                               'fill':   {'color': '#FAFAFA'}})
    chart_decomp.set_x_axis({
        'name': 'Pricing Mode',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'},
        'major_tick_mark': 'none'
    })
    chart_decomp.set_y_axis({
        'name': 'Price (USD2025/MWh)',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'num_format': '$0',
        'major_gridlines': {'visible': True,
                            'line': {'color': '#E0E0E0', 'width': 0.75}},
        'line': {'color': '#CCCCCC'}
    })
    chart_decomp.set_legend({
        'position': 'bottom',
        'font': {'name': 'Arial', 'size': SZ_LEGEND, 'color': '#333333'}
    })
    chart_decomp.set_size({'width':CW1 * 1.30, 'height':CH1 * 1.15})
    ws.insert_chart(chart_anchor, chart_decomp,
                    {'x_offset':CW1, 'y_offset':CH1 * 2})

    # Cash Flow chart (first 20 years)
    CF_COLORS = {
        'capex_occ': '#1F4E79',
        'capex_cfc': '#2E75B6',
        'fom':       '#ED7D31',
        'vom':       '#FFC000',
        'ptc':       '#70AD47'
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
            'name':   label,
            'values': col_ref,
            'fill':   {'color': CF_COLORS[key]},
            'border': {'color': '#FFFFFF', 'width': 0.5}
        }
        if key == 'capex_occ':
            series['categories'] = "='Cash Flow DCF'!$C$14:$V$14"
        chart_cf.add_series(series)

    chart_cf.add_series({
        'name':       'PPA Revenue (Phased LCOE)',
        'categories': "='Cash Flow DCF'!$C$14:$V$14",
        'values':     "='Cash Flow DCF'!$C$27:$V$27",
        'fill':   {'color': '#006E6E'},
        'border': {'color': '#FFFFFF', 'width': 0.5},
    })
    chart_cf.set_title({
        'name': 'Cash Flow Timeline - First 20 Years',
        'name_font': {'name': 'Arial', 'size': SZ_TITLE,
                      'bold': True, 'color': '#1A1A1A'}
    })
    chart_cf.set_chartarea({'border': {'color': '#000000', 'width': 2.25},
                            'fill':   {'color': '#FFFFFF'}})
    chart_cf.set_plotarea({'border': {'color': '#CCCCCC', 'width': 0.75},
                           'fill':   {'color': '#FAFAFA'}})
    chart_cf.set_x_axis({
        'name': 'Project Year',
        'min': 1, 'max': 20,
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'line': {'color': '#CCCCCC'},
        'major_tick_mark': 'none',
        'label_position': 'high'
    })
    chart_cf.set_y_axis({
        'name': 'Cash Flow (mil. USD2025)',
        'num_format': '0,,"M"',
        'name_font': {'name': 'Arial', 'size': SZ_AXIS,
                      'bold': True, 'color': '#333333'},
        'num_font':  {'name': 'Arial', 'size': SZ_TICK, 'color': '#333333'},
        'major_gridlines': {'visible': True,
                            'line': {'color': '#E0E0E0', 'width': 0.75}},
        'line': {'color': '#CCCCCC'}
    })
    chart_cf.set_legend({
        'position': 'overlay_right',
        'layout': {'x': 0.78, 'y': 0.65, 'width': 0.20, 'height': 0.25},
        'font':   {'name': 'Arial', 'size': SZ_LEGEND, 'color': '#333333'},
        'border': {'color': '#000000', 'width': 1}
    })
    chart_cf.set_size({'width':CW2, 'height':CH2})
    ws.insert_chart(chart_anchor, chart_cf,
                    {'x_offset': 0, 'y_offset':CH1 * 3 + 100})

    # -----------------------------------------------------------------
    # Drawdown table
    # -----------------------------------------------------------------
    ws.write('AR1', 'Year', sub_header_fmt)
    ws.write('AS1', 'Yearly Drawdown (%)', sub_header_fmt)
    ws.write('AT1', 'Cumulative (%)', sub_header_fmt)
    s1_drw = f"'{sheet_name}'!"
    for i in range(1, 11):
        ws.write(i, 43, i)
        yf = (
            f'=IF({i}<={s1_drw}{b_con_dur},'
            f'IF({s1_drw}{b_con_dur}>0,1/{s1_drw}{b_con_dur},0),0)'
        )
        ws.write_formula(i, 44, yf, pct_calc_fmt)
        ws.write_formula(i, 45, f'=SUM($AS$2:AS{i+1})', pct_calc_fmt)


    # =================================================================
    # BLACK BOUNDARY BOX
    # =================================================================
    black_fmt = workbook.add_format({'bg_color': 'black'})
    ws.set_column(6,  6,  1.2)
    ws.set_column(28, 28, 1.2)
    ws.set_column(7,  27, 9.5)

    for col_idx in range(6, 29):
        ws.write(0,   col_idx, '', black_fmt)
        ws.write(105, col_idx, '', black_fmt)
    for r_idx in range(0, 106):
        ws.write(r_idx, 6,  '', black_fmt)
        ws.write(r_idx, 28, '', black_fmt)

    # =================================================================
    # SHEET 2 & STRATEGY DCFS: DCF GENERATOR FUNCTION
    # =================================================================

    def build_dcf(
        sheet_title,
        ref_n,
        ref_gen,
        ref_pu_mw,
        ref_fom,
        ref_occ_1st,
    ):
        """Generate one DCF sheet from strategy-specific inputs."""
        ws_cf = workbook.add_worksheet(sheet_title)
        ws_cf.set_column('A:A', 30)
        ws_cf.set_column('B:DB', 18)
        wacc_r = f"{s1}{b_wacc_real}"

        ws_cf.write('A1', f'DCF CALCULATION ENGINE ({sheet_title})', header_fmt)
        ws_cf.write('A2', 'Total NPV Costs ($)', sub_header_fmt)
        ws_cf.write_formula('B2',
            f'=((NPV({wacc_r},C15:DB15)+NPV({wacc_r},C16:DB16))'
            f'*(1+{wacc_r}))'
            f'+NPV({wacc_r},C18:DB18)+NPV({wacc_r},C19:DB19)',
            currency_fmt)
        ws_cf.write('A3', 'Total NPV Generation (MWh)', sub_header_fmt)
        ws_cf.write_formula('B3', f'=NPV({wacc_r},C22:DB22)', int_fmt)
        ws_cf.write('A4', 'Total NPV PTC ($)', sub_header_fmt)
        ws_cf.write_formula('B4', f'=NPV({wacc_r},C17:DB17)', currency_fmt)
        ws_cf.write('A5', 'Levelized OCC Base (USD2025/MWh)', sub_header_fmt)
        ws_cf.write_formula('B5', f'=-((NPV({wacc_r},C15:DB15))*(1+{wacc_r}))/B3', currency_fmt)
        ws_cf.write('A6', 'Levelized CFF Share of Capital (USD2025/MWh) - legacy split, not IDC', sub_header_fmt)
        ws_cf.write_formula('B6', f'=-((NPV({wacc_r},C16:DB16))*(1+{wacc_r}))/B3', currency_fmt)
        ws_cf.write('A7', 'Levelized Fixed O&M (USD2025/MWh)', sub_header_fmt)
        ws_cf.write_formula('B7', f'=-(NPV({wacc_r},C18:DB18))/B3', currency_fmt)
        ws_cf.write('A8', 'Levelized VOM + Fuel (USD2025/MWh)', sub_header_fmt)
        ws_cf.write_formula('B8', f'=-(NPV({wacc_r},C19:DB19))/B3', currency_fmt)

        ws_cf.write('A9', 'Effective LCOE (Mode 1) 60-yr', sub_header_fmt)
        ws_cf.write_formula('B9', '=-(B2+B4)/B3', currency_fmt)

        ws_cf.write('A10', 'Levelized PTC (USD2025/MWh)', sub_header_fmt)
        ws_cf.write_formula('B10', f'=(NPV({wacc_r},C17:DB17))/B3', currency_fmt)

        # PTC now NPV-integrated from row 17 over the PPA horizon (parallel
        # to how B9 handles Mode 1) instead of subtracting the 60-yr-
        # levelized scalar b_ptc_eff. Aligns every term with the PPA-term
        # generation denominator.
        ws_cf.write('A11', 'Effective PPA (Mode 2) 30-yr, RV applied', sub_header_fmt)
        ws_cf.write_formula('B11',
            f'=(-((NPV({wacc_r},C15:DB15)+NPV({wacc_r},C16:DB16))'
            f'*(1+{wacc_r}))'
            f'-NPV({wacc_r},C87:DB87)'
            f'-NPV({wacc_r},C84:DB84)'
            f'-NPV({wacc_r},C17:DB17))'
            f'/NPV({wacc_r},C83:DB83)'
            f'+{s1}{b_total_vom}',
            currency_fmt)

        ws_cf.write('A13', 'Effective PPA (Mode 3) 30-yr, RV applied', sub_header_fmt)
        ws_cf.write_formula('B13',
            f'=((-((NPV({wacc_r},C15:DB15)+NPV({wacc_r},C16:DB16))'
            f'*(1+{wacc_r}))'
            f'-NPV({wacc_r},C87:DB87)'
            f'-NPV({wacc_r},C84:DB84)'
            f'+{s1}{b_total_vom}*NPV({wacc_r},C82:DB82)'
            f'-NPV({wacc_r},C17:DB17))'
            f'-NPV({wacc_r},C85:DB85))'
            f'/NPV({wacc_r},C86:DB86)',
            currency_fmt)

        ws_cf.write('A14', 'Project Year', header_fmt)
        ws_cf.write('A15', 'CAPEX: OCC Base (Negative)', sub_header_fmt)
        ws_cf.write('A16', 'CAPEX: CFF Share of Capital (Negative) - legacy split, not IDC', sub_header_fmt)
        ws_cf.write('A17', 'PTC Revenue (Positive)', sub_header_fmt)
        ws_cf.write('A18', 'Fixed O&M (Negative) [60 Yr]', sub_header_fmt)
        ws_cf.write('A19', 'Variable O&M + Fuel (Negative)', sub_header_fmt)
        ws_cf.write('A20', 'Net Cash Flow', header_fmt)
        ws_cf.write('A21', 'Total Opex+Capex', sub_header_fmt)
        ws_cf.write('A22', 'Total Generation [60 Yr]', sub_header_fmt)
        ws_cf.write('A23', 'CapEx + FOM ($) [60 Yr]', sub_header_fmt)
        ws_cf.write('A24', 'Contracted Gen M2 (MWh) [60 Yr]', sub_header_fmt)
        ws_cf.write('A25', 'Export/Backup Settlement M3 ($, signed) [60 Yr]', sub_header_fmt)
        ws_cf.write('A26', 'DC Cons M3 (MWh) [60 Yr]', sub_header_fmt)
        ws_cf.write('A27', 'PPA Revenue (effective LCOE) ($)', sub_header_fmt)
        ws_cf.write('A28', 'UNIT START YEARS Matrix', header_fmt)
        ws_cf.write('B28', 'Unit OCC (USD2025/kWe)', header_fmt)

        s1_bn = ref_n
        s1_b1_2p = f"ROUNDUP({s1_bn}/2,0)"
        s1_b1_3p = f"ROUNDUP({s1_bn}/3,0)"
        s1_b2_3p = f"ROUNDUP(({s1_bn}-{s1_b1_3p})/2,0)"
        log_f_dcf = f"LOG(1-{s1}{b_lr},2)"

        for u in range(1, 51):
            sf = (
                f'=IF({u}>{s1_bn},0,'
                f'IF({s1}{b_phasing}="All at once",1,'
                f'IF({s1}{b_phasing}="Two-phase",'
                f'IF({u}<={s1_b1_2p},1,1+INT({s1}{b_interval}/12)),'
                f'IF({s1}{b_phasing}="Three-phase",'
                f'IF({u}<={s1_b1_3p},1,'
                f'IF({u}<=({s1_b1_3p}+{s1_b2_3p}),'
                f'1+INT({s1}{b_interval}/12),'
                f'1+INT(2*{s1}{b_interval}/12))),'
                f'1+INT(({u}-1)*{s1}{b_interval}/12)))))'
            )
            ws_cf.write_formula(27 + u, 0, sf)

            batch_idx = (
                f'IF({s1}{b_phasing}="All at once",1,'
                f'IF({s1}{b_phasing}="Two-phase",'
                f'IF({u}<={s1_b1_2p},1,2),'
                f'IF({s1}{b_phasing}="Three-phase",'
                f'IF({u}<={s1_b1_3p},1,'
                f'IF({u}<=({s1_b1_3p}+{s1_b2_3p}),2,3)),'
                f'{u})))'
            )

            # ref_occ_1st is the strategy-specific first-unit/BOAK OCC.
            # Learning and multi-unit savings remain active downstream.
            occ_f = (
                f'=IF({u}>{s1_bn},0,'
                f'({ref_occ_1st})*({batch_idx}^{log_f_dcf})'
                f'*IF({s1}{b_multi_save}="Yes",'
                f'({u}^0.825)/{u},1))'
            )
            ws_cf.write_formula(27 + u, 1, occ_f, currency_calc_fmt)

        ws_cf.write('A81', '--- PPA TERM SPECIFIC DCF ---', header_fmt)
        ws_cf.write('A82', 'PPA Gen (Total Plant)', sub_header_fmt)
        ws_cf.write('A83', 'PPA Gen (M2 Contracted)', sub_header_fmt)
        ws_cf.write('A84', 'PPA FOM (Negative)', sub_header_fmt)
        ws_cf.write('A85', 'PPA Export/Backup Settle M3 (Signed $)', sub_header_fmt)
        ws_cf.write('A86', 'PPA DC Cons M3 (MWh)', sub_header_fmt)
        ws_cf.write('A87', 'PPA Residual Value Credit (Positive $)', sub_header_fmt)

        for col in range(2, 102):
            col_let = xlsxwriter.utility.xl_col_to_name(col)
            yr = col - 1
            ws_cf.write(13, col, yr, input_center_fmt)

            # ADDED DIV/0 PROTECTION: Check if unit count is 0 before dividing
            unit_gen = f'IF({s1_bn}=0,0,({ref_gen}/{s1_bn}))'
            unit_fom = f'IF({s1_bn}=0,0,({ref_fom}/{s1_bn}))'

            cd       = f'{s1}{b_con_dur}'
            life_ref = f'{s1}{b_life}'
            ppa_ref  = f'{s1}{b_ppa_dur}'

            c_flag = (
                f'($A$29:$A$78>0)*({yr}>=$A$29:$A$78)'
                f'*({yr}<($A$29:$A$78+{cd}))'
            )
            c_flag_0 = f'($A$29:$A$78>0)*({yr}=$A$29:$A$78)'
            op_flag = (
                f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                f'*({yr}<($A$29:$A$78+{cd}+{life_ref}))'
            )
            ppa_flag = (
                f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                f'*({yr}<($A$29:$A$78+{cd}+{ppa_ref}))'
            )

            drawdown_str = " + ".join([
                f"(({yr}-$A$29:$A$78+1)={i})*'{sheet_name}'!$AS${i+1}"
                for i in range(1, 11)
            ])

            raw_occ = (
                f'IF({cd}>0,'
                f'-SUMPRODUCT({c_flag}*($B$29:$B$78+{s1}{b_gcc})'
                f'*({drawdown_str}))'
                f'*({ref_pu_mw}*1000*{s1}{b_profin}),'
                f'-SUMPRODUCT({c_flag_0}*($B$29:$B$78+{s1}{b_gcc}))'
                f'*({ref_pu_mw}*1000*{s1}{b_profin}))'
            )

            occ_f  = f'=({raw_occ})/{s1}{b_cff}'
            cfc_f  = f'=({raw_occ})*(1-1/{s1}{b_cff})'
            gen_f  = f'=SUMPRODUCT({op_flag})*{unit_gen}'
            fom_f  = f'=-SUMPRODUCT({op_flag})*{unit_fom}'
            vom_f  = f'=-{col_let}22*({s1}{b_total_vom})'
            # PTC applies to the first 10 OPERATING years only (IRA
            # nuclear PTC window starts at COD, not at construction start).
            # Bug fix: previously the left bound was yr>=start, which
            # made PTC fire for cd + 10 years (e.g. 15 yrs at cd=5).
            ptc_flag = (
                f'($A$29:$A$78>0)*({yr}>=($A$29:$A$78+{cd}))'
                f'*({yr}<($A$29:$A$78+{cd}+10))'
            )
            ptc_f  = (
                f'=SUMPRODUCT({ptc_flag})*{unit_gen}'
                f'*({s1}{b_ptc_raw}/(1-{s1}{b_tax}))'
            )
            net_f  = (
                f'=SUM({col_let}15:{col_let}19)'
                f'+({col_let}22*{s1}{b_lcoe_std})'
            )
            opex_f = f'=({col_let}15+{col_let}16+{col_let}18+{col_let}19)'

            ws_cf.write_formula(14, col, occ_f,  currency_fmt)
            ws_cf.write_formula(15, col, cfc_f,  currency_fmt)
            ws_cf.write_formula(16, col, ptc_f,  currency_fmt)
            ws_cf.write_formula(17, col, fom_f,  currency_fmt)
            ws_cf.write_formula(18, col, vom_f,  currency_fmt)
            ws_cf.write_formula(19, col, net_f,  currency_calc_fmt)
            ws_cf.write_formula(20, col, opex_f, currency_fmt)
            ws_cf.write_formula(21, col, gen_f,  int_fmt)
            ws_cf.write_formula(22, col,
                f'=({col_let}15+{col_let}16+{col_let}18)', currency_fmt)
            ws_cf.write_formula(23, col,
                f'={col_let}22*({s1}{b_m2_mw}/{s1}{b_total_uprate_mw})',
                int_fmt)
            # DC-ramp Mode 3 (chart-data mirror):
            #   Excel row 26 = DC consumption ramps with commissioned units:
            #                  MIN(units_online * per_unit_MW, DC_peak_MW) * lambda_DC * 8760.
            #                  Refueling/outages do NOT reduce DC demand.
            #   Excel row 25 = Export/backup settlement = (Row 22 - Row 26) x p_grid, signed.
            ws_cf.write_formula(25, col,
                f'=IF(SUMPRODUCT({op_flag})>0,'
                f' MIN(SUMPRODUCT({op_flag})*{ref_pu_mw},'
                f' {s1}{b_dc_load})*{s1}{b_dc_lf}*8760, 0)', int_fmt)
            ws_cf.write_formula(24, col,
                f'=({col_let}22-{col_let}26)*{s1}{b_m3_grid}', currency_fmt)
            # Excel row 27 = PPA Revenue (unchanged)
            ws_cf.write_formula(26, col,
                f'={col_let}22*{s1}{b_lcoe_phased}', currency_fmt)

            ppa_gen_f = f'=SUMPRODUCT({ppa_flag})*{unit_gen}'
            ppa_fom_f = (
                f'=-SUMPRODUCT({ppa_flag})*{unit_fom}'
            )
            rv_flag = (
                f'($A$29:$A$78>0)'
                f'*({yr}=($A$29:$A$78+{cd}+{ppa_ref}))'
            )
            rv_f = (
                f'=SUMPRODUCT({rv_flag}*($B$29:$B$78+{s1}{b_gcc}))'
                f'*{s1}{b_cff}'
                f'*({ref_pu_mw}*1000*{s1}{b_profin})'
                f'*{s1}{b_rv_pct}'
            )

            ws_cf.write_formula(81, col, ppa_gen_f, int_fmt)
            ws_cf.write_formula(82, col,
                f'={col_let}82*({s1}{b_m2_mw}/{s1}{b_total_uprate_mw})',
                int_fmt)
            ws_cf.write_formula(83, col, ppa_fom_f, currency_fmt)
            # DC-ramp Mode 3:
            #   Row 86 = DC consumption ramps with commissioned units:
            #            MIN(units_online * per_unit_MW, DC_peak_MW) * lambda_DC * 8760.
            #            DC load grows with fleet during phased build, then caps at
            #            DC_peak. Refueling/outages do NOT reduce DC demand.
            #   Row 85 = (Row 82 - Row 86) x p_grid, signed:
            #            positive -> export revenue; negative -> grid backup cost.
            ws_cf.write_formula(85, col,
                f'=IF(SUMPRODUCT({ppa_flag})>0,'
                f' MIN(SUMPRODUCT({ppa_flag})*{ref_pu_mw},'
                f' {s1}{b_dc_load})*{s1}{b_dc_lf}*8760, 0)', int_fmt)
            ws_cf.write_formula(84, col,
                f'=({col_let}82-{col_let}86)*{s1}{b_m3_grid}', currency_fmt)
            ws_cf.write_formula(86, col, rv_f, currency_fmt)

    # -----------------------------------------------------------------
    # INVOCATION OF THE DCF GENERATOR FOR ALL STRATEGIES
    # -----------------------------------------------------------------

    # 1. Main dynamic DCF (Required so the Cash Flow chart has a live target to plot)
    build_dcf(
        "Cash Flow DCF",
        f"{s1}{b_n_uprated}",
        f"{s1}{b_m1_gen}",
        f"{s1}{b_per_unit_mw}",
        f"{s1}{b_total_fom}",
        f"{s1}{b_occ_1st}",
    )

    # 2. Generating 4 independent DCF engines behind the scenes. This guarantees
    # the Strategy Table Phase metrics match perfectly regardless of the Report Option.
    strategy_occ_refs = [
        (
            f'IF(EXT_OCC_ENABLED="Yes",EXT_OCC_VALUE,'
            f'{s1}{occ_base_cells[ci]})'
        )
        for ci in range(4)
    ]

    build_dcf(
        "DCF_1U",
        strat_n_formulas[0],
        f"{s1}{gen_cells[0]}",
        f"{s1}{pu_cells[0]}",
        f"{s1}{afom_cells[0]}",
        strategy_occ_refs[0],
    )
    build_dcf(
        "DCF_2U",
        strat_n_formulas[1],
        f"{s1}{gen_cells[1]}",
        f"{s1}{pu_cells[1]}",
        f"{s1}{afom_cells[1]}",
        strategy_occ_refs[1],
    )
    build_dcf(
        "DCF_3U",
        strat_n_formulas[2],
        f"{s1}{gen_cells[2]}",
        f"{s1}{pu_cells[2]}",
        f"{s1}{afom_cells[2]}",
        strategy_occ_refs[2],
    )
    build_dcf(
        "DCF_All",
        strat_n_formulas[3],
        f"{s1}{gen_cells[3]}",
        f"{s1}{pu_cells[3]}",
        f"{s1}{afom_cells[3]}",
        strategy_occ_refs[3],
    )

    # =================================================================
    # CLOSE WORKBOOK
    # =================================================================
    workbook.close()
    print(f"File created successfully: {filename}")


if __name__ == '__main__':
    create_uprate()