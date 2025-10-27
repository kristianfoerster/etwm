import io
import numpy as np
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from math import radians
import zipfile
from matplotlib.backends.backend_pdf import PdfPages

st.set_page_config(page_title="Extended Thonthwaite Waterbalance Model ETWM", layout="wide")

st.title("🌧️ Extended Thonthwaite Waterbalance Model ETWM (CSV Input + Sliders + Observed Runoff)")
st.caption("Expected climate CSV: year, month, Tm (°C), P (mm). Optional observed runoff CSV supports Year, Month, RO.")

# =====================================================================
# Sidebar – reordered sliders: Initial → PET → Snow → Soil → Groundwater
# =====================================================================
with st.sidebar:
    # 1) Initial Conditions
    st.header("Model Parameter:")
    st.header("Initial Conditions")
    start_storage = st.slider("Start: Soil water (mm)", 0, 500, 100, 5)
    gw_init = st.slider("Start: Groundwater (mm)", 0.0, 500.0, 0.0, 5.0)

    # 2) PET
    st.header("PET (evapotranspiration)")
    lat_pet = st.slider("Latitude for PET (°)", -60.0, 60.0, 50.0, 0.5,
                        help="Used for Thornthwaite daylength correction.")
    k_pet = st.slider("PET correction factor (×)", 0.1, 2.0, 1.0, 0.01,
                      help="Scales Thornthwaite PET: PET_eff = k × PET_TW.")

    # 3) Snow & Melt
    st.header("Snow & Melt (liquid inflow)")
    rainTempThreshold = st.slider("Rain threshold (°C)", -2.0, 5.0, 1.5, 0.1,
                                  help="T ≥ threshold → rain; T ≤ snow threshold → snow; linear in between.")
    snowTempThreshold = st.slider("Snow threshold (°C)", -5.0, 3.0, 0.0, 0.1)
    ddf = st.slider("Degree-day melt factor (mm/°C/day)", 0.0, 15.0, 4.0, 0.1,
                    help="Monthly melt = min(snowpack, ddf × max(T − rain threshold, 0) × days).")

    # 4) Soil
    st.header("Soil parameters")
    SMSC  = st.slider("SMSC: Soil storage capacity (mm)", 10, 500, 100, 1)
    DRf   = st.slider("DRf: Direct runoff (0–1)", 0.0, 1.0, 0.15, 0.001)
    Rf    = st.slider("Rf: Share of surplus → GW (0–1)", 0.0, 1.0, 0.10, 0.01,
                      help="Fraction of monthly surplus routed to groundwater; (1−Rf) goes to quick runoff.")
    PercF = st.slider("PercF: Leakage from soil (0–1)", 0.0, 1.0, 0.10, 0.001,
                      help="Background percolation: Perc = PercF × soil water (SMS).")

    # 5) Groundwater
    st.header("Groundwater (baseflow)")
    k_base = st.slider("k_base: Baseflow (1/month)", 0.0, 1.0, 0.05, 0.005,
                       help="Fraction of the groundwater store that drains as baseflow each month.")

    st.markdown("---")
    st.markdown("**Climate CSV**: `year, month, Tm, P`")
    st.markdown("**Observed runoff CSV** (optional): `Year, Month, RO`")

# =========================
# Uploaders
# =========================
uploaded = st.file_uploader("Upload climate CSV (T, P)", type=["csv"])
uploaded_q = st.file_uploader("Upload observed Total Runoff CSV (optional)", type=["csv"])

# =========================
# Robust CSV loader
# =========================
def _read_any_csv(file):
    """
    Try Python's sniffer; if it collapses to one wide column with semicolons,
    retry with sep=';'. Fall back to tab, then comma.
    """
    import pandas as pd
    try:
        file.seek(0)
        df = pd.read_csv(file, sep=None, engine="python")
    except Exception:
        df = None

    need_semicolon = False
    if df is not None:
        if len(df.columns) == 1 and ";" in str(df.columns[0]):
            need_semicolon = True
    else:
        need_semicolon = True

    if need_semicolon:
        try:
            file.seek(0)
            df = pd.read_csv(file, sep=";")
        except Exception:
            df = None

    if df is None:
        try:
            file.seek(0)
            df = pd.read_csv(file, sep="\t")
        except Exception:
            file.seek(0)
            df = pd.read_csv(file)  # fallback comma

    return df

def read_csv_flex(file) -> pd.DataFrame:
    """
    Climate file → DataFrame with columns: Year, Month, T, P (numbers).
    Handles ;, tabs, commas, and decimal commas in T/P.
    """
    df = _read_any_csv(file)
    df.rename(columns={c: str(c).strip() for c in df.columns}, inplace=True)
    lower = {c.lower(): c for c in df.columns}

    def pick(*cands):
        for c in cands:
            if c.lower() in lower:
                return lower[c.lower()]
        return None

    col_year  = pick("Year","year")
    col_month = pick("Month","month")
    col_T     = pick("T","Tm","temp","temperature")
    col_P     = pick("P","precip","precipitation","rain")

    missing = [n for n,c in [("Year",col_year),("Month",col_month),("T",col_T),("P",col_P)] if c is None]
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")

    df = df.rename(columns={col_year:"Year", col_month:"Month", col_T:"T", col_P:"P"}).copy()

    for c in ["T","P"]:
        if df[c].dtype == object:
            df[c] = df[c].astype(str).str.replace(",",".",regex=False)
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df["Year"]  = pd.to_numeric(df["Year"], errors="coerce").astype("Int64")
    df["Month"] = pd.to_numeric(df["Month"], errors="coerce").astype("Int64")
    df = df.dropna(subset=["Year","Month","T","P"]).copy()
    df["Year"]  = df["Year"].astype(int)
    df["Month"] = df["Month"].astype(int)
    return df

def read_obs_runoff_flex(file) -> pd.DataFrame:
    """
    Observed runoff file → DataFrame with Date (month start) and Qobs.
    Accepts (Date, Value) or (Year, Month, Value). Value aliases include:
    RO, Q, Runoff, TOT_RO, total_runoff, value, discharge, Qobs.
    Handles ;, tabs, commas, and decimal commas in the value column.
    """
    df = _read_any_csv(file)
    df.rename(columns={c: str(c).strip() for c in df.columns}, inplace=True)
    lower = {c.lower(): c for c in df.columns}

    def pick(*cands):
        for c in cands:
            if c.lower() in lower:
                return lower[c.lower()]
        return None

    col_date = pick("Date","date","Datetime","datetime")
    col_val  = pick("RO","ro","Q","q","Runoff","runoff","TOT_RO","tot_ro","total_runoff","value","Value","discharge","Qobs","qobs")

    if col_date is not None and col_val is not None:
        out = df[[col_date,col_val]].rename(columns={col_date:"Date", col_val:"Qobs"}).copy()
        out["Date"] = pd.to_datetime(out["Date"], errors="coerce")
        out["Date"] = out["Date"].dt.to_period("M").dt.to_timestamp()
        if out["Qobs"].dtype == object:
            out["Qobs"] = out["Qobs"].astype(str).str.replace(",",".",regex=False)
        out["Qobs"] = pd.to_numeric(out["Qobs"], errors="coerce")
        out = out.dropna(subset=["Date","Qobs"]).sort_values("Date")
        return out

    col_year  = pick("Year","year")
    col_month = pick("Month","month")
    if col_val is None:
        col_val = pick("RO","ro","Q","q","Runoff","runoff","TOT_RO","tot_ro","total_runoff","value","Value","discharge","Qobs","qobs")

    missing = [n for n,c in [("Year",col_year),("Month",col_month),("Value",col_val)] if c is None]
    if missing:
        raise ValueError("Observed runoff file must have either (Date, Value) or (Year, Month, Value) columns.")

    out = df[[col_year,col_month,col_val]].rename(columns={col_year:"Year", col_month:"Month", col_val:"Qobs"}).copy()

    if out["Qobs"].dtype == object:
        out["Qobs"] = out["Qobs"].astype(str).str.replace(",",".",regex=False)
    out["Qobs"] = pd.to_numeric(out["Qobs"], errors="coerce")

    out["Year"]  = pd.to_numeric(out["Year"], errors="coerce").astype("Int64")
    out["Month"] = pd.to_numeric(out["Month"], errors="coerce").astype("Int64")
    out = out.dropna(subset=["Year","Month","Qobs"]).copy()

    out["Year"]  = out["Year"].astype(int)
    out["Month"] = out["Month"].astype(int)
    out["Date"]  = pd.to_datetime(dict(year=out["Year"], month=out["Month"], day=1))
    out = out[["Date","Qobs"]].sort_values("Date")
    return out

# =========================
# Thornthwaite PET helpers
# =========================
def monthly_daylength_hours(latitude_deg):
    """
    Return a 12-element array of approximate mean daylength (hours) per month
    using solar declination at the mid-month day-of-year.
    """
    mid = np.array([15,45,74,105,135,166,196,227,258,288,319,349])
    phi = radians(latitude_deg)
    Hs = []
    for n in mid:
        delta = 23.45*np.pi/180*np.sin(2*np.pi*(284+n)/365)
        cosw = -np.tan(phi)*np.tan(delta)
        cosw = np.clip(cosw, -1, 1)
        w = np.arccos(cosw)
        H = 24/np.pi * w * 2
        Hs.append(H)
    return np.array(Hs)

def thornthwaite_pet(T, lat_deg, months=None, days_in_month=None):
    """
    Thornthwaite PET (mm/month) with daylength & month-length correction.
    Works with any number of months by indexing the 12-month climatology.
    """
    T = np.asarray(T, dtype=float)
    n = len(T)

    # Annual heat index & exponent over the available months in that block
    T_pos = np.maximum(T, 0.0)
    I = np.sum((T_pos/5.0) ** 1.514)
    if I == 0:
        pet_unadj = np.zeros_like(T_pos)
    else:
        a = (6.75e-7)*(I**3) - (7.71e-5)*(I**2) + (1.792e-2)*I + 0.49239
        pet_unadj = 16.0 * ((10.0 * T_pos / I) ** a)

    # Month-length scaling
    default_days12 = np.array([31,28,31,30,31,30,31,31,30,31,30,31], dtype=float)
    if days_in_month is not None:
        days = np.asarray(days_in_month, dtype=float)
    elif months is not None:
        idx = np.asarray(months, dtype=int) - 1
        days = default_days12[idx]
    else:
        reps = int(np.ceil(n/12))
        days = np.tile(default_days12, reps)[:n]

    # Daylength scaling
    Lh12 = monthly_daylength_hours(lat_deg)  # length 12
    if months is not None:
        idx = np.asarray(months, dtype=int) - 1
        dl = (Lh12[idx] / 12.0)
    else:
        reps = int(np.ceil(n/12))
        dl = (np.tile(Lh12, reps)[:n] / 12.0)

    return pet_unadj * (days/30.0) * dl

# =========================
# SoilModel (root-zone bucket)
# =========================
class SoilModel(object):
    def __init__(self, SMSC=100.0, DRf=0.15, Rf=0.1, PercF=0.1):
        self.SMSC  = float(SMSC)
        self.DRf   = float(DRf)
        self.Rf    = float(Rf)
        self.PercF = float(PercF)

    def soil_water_balance(self, inflow0, ET_pot, SMS):
        """
        Monthly water balance for a single-bucket soil store.
        Inputs are 1-element arrays; returns arrays of the same shape.
        """
        inflow0 = np.asarray(inflow0, dtype=float)
        ET_pot  = np.asarray(ET_pot, dtype=float)
        SMS     = np.asarray(SMS, dtype=float)

        Runoff_D = np.zeros_like(inflow0)  # direct/quick runoff from incident water
        STW      = np.zeros_like(inflow0)  # soil withdrawal to meet PET
        ET_act   = np.zeros_like(inflow0)  # actual ET
        Surplus  = np.zeros_like(inflow0)  # overflow above field capacity
        Perc     = np.zeros_like(inflow0)  # percolation to groundwater
        inflow   = np.zeros_like(inflow0)  # inflow after direct runoff
        SMS_1    = SMS.copy()

        # 1) Direct runoff (bypass infiltration)
        Runoff_D = inflow0 * self.DRf
        inflow   = inflow0 * (1 - self.DRf)

        # 2) ET and soil withdrawal
        sel = inflow < ET_pot
        STW[sel] = SMS[sel] * (1 - np.exp((inflow[sel]-ET_pot[sel])/self.SMSC))

        sel2 = SMS[sel] < STW[sel]
        STW_corr = STW[sel].copy()
        SMS_corr = SMS[sel].copy()
        STW_corr[sel2] = SMS_corr[sel2]
        SMS_corr[sel2] = 0
        SMS_corr[~sel2] = SMS_corr[~sel2] - STW_corr[~sel2]
        STW[sel] = STW_corr
        SMS[sel] = SMS_corr

        if np.min(STW) < 0:
            print('Warning: Negative soil moisture storage withdrawal!')

        ET_act[sel] = inflow[sel] + STW[sel]

        sel2 = inflow[sel] + STW[sel] <= ET_pot[sel]
        ETP_sel = ET_pot[sel].copy()
        ETR_sel = ET_act[sel].copy()
        SMS_corr = SMS[sel].copy()
        SMS_corr[~sel2] = SMS_corr[~sel2] + np.abs(ETR_sel[~sel2] - ETP_sel[~sel2])
        ETR_sel[~sel2] = ETP_sel[~sel2]
        SMS[sel] = SMS_corr
        ET_act[sel] = ETR_sel

        # Wet case: inflow >= PET
        not_sel = ~sel
        ET_act[not_sel] = ET_pot[not_sel]
        SMS[not_sel] = SMS[not_sel] + inflow[not_sel] - ET_act[not_sel]

        # 3) Field capacity overflow → surplus
        sel2 = SMS[not_sel] > self.SMSC
        SMS_corr = SMS[not_sel].copy()
        Surplus_corr = Surplus[not_sel].copy()
        Surplus_corr[sel2] = SMS_corr[sel2] - self.SMSC
        SMS_corr[sel2] = self.SMSC
        SMS[not_sel] = SMS_corr
        Surplus[not_sel] = Surplus_corr

        # 4) Percolation (background leakage + routed surplus)
        Perc = self.PercF * SMS
        SMS = SMS - Perc
        Perc += Surplus * self.Rf
        Runoff_D += Surplus * (1 - self.Rf)

        # Mass balance check
        dS = SMS_1 - SMS
        mb = dS + inflow0 - ET_act - Perc - Runoff_D
        if (np.abs(mb) > 1e-3).any():
            print('mass balance error')

        return SMS, Perc, Runoff_D, ET_act

# =========================
# Model runner with snow, PET factor, and groundwater reservoir
# =========================
def run_soilmodel_with_snow(df: pd.DataFrame, sm: SoilModel, start_storage: float,
                            latitude_for_pet: float = 50.0,
                            k_pet: float = 1.0,
                            rainTempThreshold: float = 1.5,
                            snowTempThreshold: float = 0.0,
                            ddf: float = 4.0,
                            k_base: float = 0.05,
                            gw_init: float = 0.0):
    """
    - PET: Thornthwaite × k_pet, computed per calendar-year block, tolerant to partial years.
    - Rain/snow partition with two thresholds (linear in-between).
    - Degree-day melt: melt = min(snowpack, ddf * max(T − rainThr, 0) * days).
    - Liquid inflow to soil: inflow0 = rain + melt.
    - Soil bucket returns new SMS, Perc, quick runoff, and AET.
    - Groundwater reservoir: GW[t+1] = GW[t] + Perc − k_base * GW[t], baseflow BF = k_base * GW[t].
    """
    df = df.copy()
    df["Date"] = pd.to_datetime(dict(year=df["Year"].astype(int), month=df["Month"].astype(int), day=1))
    df = df.sort_values("Date").reset_index(drop=True)

    # PET per calendar year (handle partial year blocks safely)
    pets = []
    idxs = []
    for _, sub in df.groupby(df["Date"].dt.year):
        Tm      = sub["T"].values
        months  = sub["Month"].values
        dim     = sub["Date"].dt.daysinmonth.values.astype(float)
        pet_blk = thornthwaite_pet(Tm, latitude_for_pet, months=months, days_in_month=dim) * k_pet
        pets.extend(pet_blk)
        idxs.extend(sub.index.tolist())
    pet_series = pd.Series(pets, index=idxs).sort_index()
    df["PET"] = pet_series.values

    days_in_month = df["Date"].dt.daysinmonth.values.astype(float)
    T = df["T"].values.astype(float)
    P = df["P"].values.astype(float)

    # Rain/snow partition
    denom = max(1e-9, (rainTempThreshold - snowTempThreshold))
    rain_frac = np.where(
        T >= rainTempThreshold, 1.0,
        np.where(T <= snowTempThreshold, 0.0, (T - snowTempThreshold) / denom)
    )
    rain_frac = np.clip(rain_frac, 0.0, 1.0)
    snow_frac = 1.0 - rain_frac

    P_rain = P * rain_frac
    P_snow = P * snow_frac

    # Initialize arrays and states
    n = len(df)
    SMS_arr = np.zeros(n); Perc_arr = np.zeros(n)
    RO_arr  = np.zeros(n); BF_arr   = np.zeros(n)
    AET_arr = np.zeros(n); SMRO_arr = np.zeros(n)
    SP_arr  = np.zeros(n); GW_arr   = np.zeros(n)

    SMS_prev = float(start_storage)
    snowpack = 0.0
    GW_prev  = float(gw_init)
    PET = df["PET"].values.astype(float)

    for i in range(n):
        # Snowpack accumulation
        snowpack += P_snow[i]

        # Degree-day melt
        if T[i] > rainTempThreshold and ddf > 0:
            melt_pot = ddf * (T[i] - rainTempThreshold) * days_in_month[i]
            melt_i = min(snowpack, melt_pot)
        else:
            melt_i = 0.0
        snowpack -= melt_i

        # Liquid inflow to soil
        inflow_liquid = P_rain[i] + melt_i

        # Soil bucket step
        SMS_new, Perc, Runoff_D, ET_act = sm.soil_water_balance(
            inflow0=np.array([inflow_liquid]),
            ET_pot =np.array([PET[i]]),
            SMS    =np.array([SMS_prev])
        )

        # Groundwater reservoir (linear)
        bf_i = k_base * GW_prev
        GW_new = GW_prev + Perc[0] - bf_i
        if GW_new < 0:
            # cap baseflow to avoid negative storage
            bf_i = min(bf_i, GW_prev + Perc[0])
            GW_new = max(GW_prev + Perc[0] - bf_i, 0.0)

        # Save diagnostics
        SMS_arr[i] = SMS_new[0]
        Perc_arr[i]= Perc[0]
        RO_arr[i]  = Runoff_D[0]
        BF_arr[i]  = bf_i
        AET_arr[i] = ET_act[0]
        SMRO_arr[i]= melt_i
        SP_arr[i]  = snowpack
        GW_arr[i]  = GW_new

        # Update states
        SMS_prev = SMS_new[0]
        GW_prev  = GW_new

    out = df.copy()
    out["delta"] = out["P"] - out["PET"]
    out["AET"]   = np.round(AET_arr, 3)
    out["ST"]    = np.round(SMS_arr, 3)
    out["Perc"]  = np.round(Perc_arr, 3)
    out["RO"]    = np.round(RO_arr, 3)                    # quick/surface runoff
    out["BF"]    = np.round(BF_arr, 3)                    # baseflow
    out["TOT_RO"]= np.round(out["RO"] + out["BF"], 3)     # total runoff
    out["RES"]   = np.round(SMS_arr, 3)
    out["SMRO"]  = np.round(SMRO_arr, 3)
    out["P_rain"]= np.round(P_rain, 3)
    out["P_snow"]= np.round(P_snow, 3)
    out["Snowpack"] = np.round(SP_arr, 3)
    out["GW"]       = np.round(GW_arr, 3)

    cols_order = ["Year","Month","T","P","PET","delta","AET","ST","Perc",
                  "RO","BF","SMRO","TOT_RO","RES","P_rain","P_snow","Date","GW"]
    return out[cols_order]

# =========================
# Load data
# =========================
def show_sidebar_hint():
    st.success("👈 Tip: Use the sliders in the sidebar to set up the model.")

if uploaded is None:
    st.stop()
else:
    try:
        df_in = read_csv_flex(uploaded)
        show_sidebar_hint()
    except Exception as e:
        st.error(f"Could not read the climate file: {e}")
        st.stop()

# =========================
# Run model
# =========================
sm = SoilModel(SMSC=SMSC, DRf=DRf, Rf=Rf, PercF=PercF)
df_out = run_soilmodel_with_snow(
    df_in, sm,
    start_storage=start_storage,
    latitude_for_pet=lat_pet,
    k_pet=k_pet,
    rainTempThreshold=rainTempThreshold,
    snowTempThreshold=snowTempThreshold,
    ddf=ddf,
    k_base=k_base,
    gw_init=gw_init
)

# =========================
# Calibration window: 10 years (with observed overlap)
# =========================
CAL_N_YEARS = 10

ts_df_all = df_out.sort_values("Date").copy()
years_modeled = np.sort(ts_df_all["Date"].dt.year.unique())
cal_years = years_modeled[-CAL_N_YEARS:] if len(years_modeled) >= CAL_N_YEARS else years_modeled
obs_coverage_text = "-"
overlap_coverage_text = "-"

# Defaults for parameter export
calibration_years_for_export = ", ".join(map(str, cal_years)) if len(cal_years) else "-"
nse_calibration = np.nan
nse_validation  = np.nan
n_months_calib  = 0
n_months_valid  = 0

if uploaded_q is not None:
    try:
        _obs_tmp = read_obs_runoff_flex(uploaded_q)
        if len(_obs_tmp):
            obs_min, obs_max = _obs_tmp["Date"].min(), _obs_tmp["Date"].max()
            obs_coverage_text = f"{obs_min.date()} → {obs_max.date()}"
            _ov = pd.merge(ts_df_all[["Date"]], _obs_tmp[["Date"]], on="Date", how="inner")
            if len(_ov):
                ov_min, ov_max = _ov["Date"].min(), _ov["Date"].max()
                overlap_coverage_text = f"{ov_min.date()} → {ov_max.date()}"
                years_overlap = np.sort(_ov["Date"].dt.year.unique())
                if len(_ov) >= 2:
                    cal_years = years_overlap[-CAL_N_YEARS:] if len(years_overlap) >= CAL_N_YEARS else years_overlap
                    calibration_years_for_export = ", ".join(map(str, cal_years))
    except Exception:
        pass

ts_df = ts_df_all[ts_df_all["Date"].dt.year.isin(cal_years)].copy()
cal_years_label = ", ".join(map(str, cal_years)) if len(cal_years) else "-"

# =========================
# Tables
# =========================
st.subheader("📊 Result table")
tbl = df_out.drop(columns=["Date"]).copy()
for c in tbl.columns:
    if c not in ["Year","Month"]:
        tbl[c] = pd.to_numeric(tbl[c], errors="coerce")
num_cols = tbl.select_dtypes(include="number").columns.tolist()
metric_cols = [c for c in num_cols if c not in ["Year","Month"]]
col_cfg = {c: st.column_config.NumberColumn(c, format="%.1f") for c in metric_cols}
col_cfg["Year"]  = st.column_config.NumberColumn("Year", format="%d")
col_cfg["Month"] = st.column_config.NumberColumn("Month", format="%d")
tbl_disp = tbl.copy()
tbl_disp[metric_cols] = tbl_disp[metric_cols].round(1)
st.dataframe(tbl_disp, use_container_width=True, column_config=col_cfg)

st.subheader("📈 Annual totals")
yearly = (df_out
          .groupby("Year")
          .agg(P_sum=("P","sum"),
               PET_sum=("PET","sum"),
               AET_sum=("AET","sum"),
               Perc_sum=("Perc","sum"),
               RO_sum=("RO","sum"),
               BF_sum=("BF","sum"),
               TOT_RO_sum=("TOT_RO","sum"),
               SMRO_sum=("SMRO","sum"))
         ).reset_index()
for c in yearly.columns:
    if c != "Year":
        yearly[c] = pd.to_numeric(yearly[c], errors="coerce")
metric_cols_y = [c for c in yearly.columns if c != "Year"]
col_cfg_y = {c: st.column_config.NumberColumn(c, format="%.1f") for c in metric_cols_y}
col_cfg_y["Year"] = st.column_config.NumberColumn("Year", format="%d")
yearly_disp = yearly.copy()
yearly_disp[metric_cols_y] = yearly_disp[metric_cols_y].round(1)
st.dataframe(yearly_disp, use_container_width=True, column_config=col_cfg_y)

# =========================
# Plots – CALIBRATION YEARS ONLY (10 years)
# =========================
st.subheader("🖼️ Time series: P, PET, AET (calibration years only)")
st.caption(f"Calibration years: {cal_years_label}  |  Observed coverage: {obs_coverage_text}  |  Overlap: {overlap_coverage_text}")

if ts_df.empty and len(years_modeled):
    cal_years = years_modeled[-CAL_N_YEARS:] if len(years_modeled) >= CAL_N_YEARS else years_modeled
    ts_df = ts_df_all[ts_df_all["Date"].dt.year.isin(cal_years)].copy()
    cal_years_label = ", ".join(map(str, cal_years))

date_nums = mdates.date2num(ts_df["Date"])
step_days = np.median(np.diff(date_nums)) if len(date_nums) > 1 else 1.0
bar_width = 0.8 * step_days

fig, ax = plt.subplots()
ax.bar(ts_df["Date"], ts_df["P"], width=bar_width, label="P [mm]", alpha=0.4, edgecolor="none", zorder=1, color="dodgerblue")
ax.plot(ts_df["Date"], ts_df["PET"], label="PET [mm]", linewidth=3, zorder=2, color="gold")
ax.plot(ts_df["Date"], ts_df["AET"], label="AET [mm]", linewidth=2, zorder=2, color="forestgreen")
ax.set_xlabel("Date")
ax.set_ylabel("mm")
ax.legend()
fig.autofmt_xdate()
plt.tight_layout()
st.pyplot(fig)

st.subheader("🖼️ Time series: Storage, Snowmelt, Percolation, Baseflow & Total Runoff (calibration years only)")
st.caption(f"Calibration years: {cal_years_label}")

fig2 = plt.figure()
plt.plot(ts_df["Date"], ts_df["ST"], label="Soil storage ST [mm]", color="gray", lw=2)
plt.plot(ts_df["Date"], ts_df["SMRO"], label="Snowmelt [mm]", color="steelblue", lw=2)
plt.plot(ts_df["Date"], ts_df["Perc"], label="Percolation [mm]", color="purple", lw=2)
plt.plot(ts_df["Date"], ts_df["BF"], label="Baseflow BF [mm]", color="navy", lw=2)
plt.plot(ts_df["Date"], ts_df["TOT_RO"], label="Total runoff TOT_RO [mm]", color="#ff7f0e", lw=2)
plt.xlabel("Date")
plt.ylabel("mm")
plt.legend()
plt.tight_layout()
st.pyplot(fig2)

# =========================
# Goodness of Fit – Calibration = last 10 overlap years
# (validation hidden by default, but figure still available for download)
# =========================
def nse(obs, sim):
    """Nash–Sutcliffe Efficiency."""
    obs = np.asarray(obs, dtype=float)
    sim = np.asarray(sim, dtype=float)
    m = np.isfinite(obs) & np.isfinite(sim)
    if m.sum() < 2:
        return np.nan
    denom = np.sum((obs[m] - obs[m].mean())**2)
    if denom == 0:
        return np.nan
    return 1.0 - np.sum((sim[m] - obs[m])**2) / denom

def make_gof_figure(comp_subset: pd.DataFrame, title: str):
    """Build a GOF figure and return it (or None if too few months)."""
    if len(comp_subset) < 2:
        return None
    nse_val = nse(comp_subset["Qobs"].values, comp_subset["TOT_RO"].values)
    nse_text = f"NSE = {nse_val:.3f}" if np.isfinite(nse_val) else "NSE = n/a"
    fig_local = plt.figure()
    plt.plot(comp_subset["Date"], comp_subset["Qobs"], label="Observed (RO)", linewidth=3.5)
    plt.plot(comp_subset["Date"], comp_subset["TOT_RO"], label="Modeled (TOT_RO)", linewidth=1.5, linestyle="--")
    plt.xlabel("Date"); plt.ylabel("mm"); plt.legend(loc="upper left")
    ax = plt.gca()
    ax.text(0.98, 0.98, nse_text, transform=ax.transAxes, ha="right", va="top",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="white", alpha=0.7, edgecolor="none"))
    plt.tight_layout()
    return fig_local

fig_cal, fig_val = None, None

if uploaded_q is not None:
    try:
        df_q = read_obs_runoff_flex(uploaded_q)
        comp_all = pd.merge(ts_df_all[["Date","TOT_RO"]], df_q, on="Date", how="inner").sort_values("Date").reset_index(drop=True)

        st.subheader("🧪 Goodness of Fit")
        st.markdown("Calibration uses the **last 10 calendar years** within the observed–modeled overlap. "
                    "Validation uses **earlier overlap years**.")
        if len(df_q):
            st.caption(f"Observed coverage: {df_q['Date'].min().date()} → {df_q['Date'].max().date()}")

        if len(comp_all) < 2:
            st.info("Not enough overlapping months to evaluate goodness of fit.")
        else:
            comp_all["Year"] = comp_all["Date"].dt.year
            years_sorted = np.sort(comp_all["Year"].unique())
            cal_years_obs = years_sorted[-CAL_N_YEARS:] if len(years_sorted) >= CAL_N_YEARS else years_sorted

            calib = comp_all[comp_all["Year"].isin(cal_years_obs)].copy()
            valid = comp_all[~comp_all["Year"].isin(cal_years_obs)].copy()

            cal_years_list = ", ".join(str(y) for y in cal_years_obs)
            val_years = np.setdiff1d(years_sorted, cal_years_obs)
            val_years_list = ", ".join(str(y) for y in val_years) if len(val_years) else "-"

            st.markdown(f"**Calibration years (overlap):** {cal_years_list}")
            st.markdown(f"**Validation years (overlap):** {val_years_list}")

            # Store metadata for parameter export
            calibration_years_for_export = cal_years_list
            n_months_calib = int(len(calib))
            n_months_valid = int(len(valid))
            nse_calibration = nse(calib["Qobs"].values, calib["TOT_RO"].values) if len(calib) >= 2 else np.nan
            nse_validation  = nse(valid["Qobs"].values, valid["TOT_RO"].values) if len(valid) >= 2 else np.nan

            # Build figures (always), display calibration; validation hidden by default
            fig_cal = make_gof_figure(calib.sort_values("Date"), title="Calibration") if len(calib) >= 2 else None
            fig_val = make_gof_figure(valid.sort_values("Date"), title="Validation") if len(valid) >= 2 else None

            if fig_cal is not None:
                st.markdown("#### Calibration (last 10 overlap years)")
                st.pyplot(fig_cal)
            else:
                st.info("Too few months in the calibration period to compute NSE.")

            show_val = st.toggle("Show the validation period (earlier overlap years)?", value=False)
            if show_val and fig_val is not None:
                st.markdown("#### Validation (earlier overlap years)")
                st.pyplot(fig_val)

    except Exception as e:
        st.error(f"Could not read/compare observed runoff file: {e}")

# =========================
# Download
# =========================
# 1) Results CSV
csv_bytes = df_out.drop(columns=["Date"]).to_csv(index=False).encode("utf-8")
st.download_button("⬇️ Download results (CSV)", data=csv_bytes,
                   file_name="ETWM_results.csv", mime="text/csv")

# 2) Calibrated parameters CSV (current slider values + calibration metadata)
def _safe_float(x):
    try:
        xf = float(x)
        return xf if np.isfinite(xf) else np.nan
    except Exception:
        return np.nan

params_row = {
    "SMSC_mm": SMSC,
    "DRf": DRf,
    "Rf": Rf,
    "PercF": PercF,
    "rainTempThreshold_degC": rainTempThreshold,
    "snowTempThreshold_degC": snowTempThreshold,
    "ddf_mm_per_degC_day": ddf,
    "lat_pet_deg": lat_pet,
    "k_pet": k_pet,
    "k_base_per_month": k_base,
    "start_storage_mm": start_storage,
    "gw_init_mm": gw_init,
    # metadata
    "observed_coverage": obs_coverage_text,
    "overlap_coverage": overlap_coverage_text,
    "calibration_years": calibration_years_for_export,
    "n_months_calibration": n_months_calib,
    "n_months_validation": n_months_valid,
    "NSE_calibration": _safe_float(nse_calibration),
    "NSE_validation": _safe_float(nse_validation),
}

params_csv_bytes = pd.DataFrame([params_row]).to_csv(index=False).encode("utf-8")
st.download_button("⬇️ Download calibrated parameters (CSV)", data=params_csv_bytes,
                   file_name="ETWM_parameters_calibrated.csv", mime="text/csv")

# 3) Download all figures (ZIP / PDF) at the end
# Collect the figure objects that exist
figs = []
names = []
# Main time-series figs
figs.append(fig);   names.append("fig1_P-PET-AET.png")
figs.append(fig2);  names.append("fig2_storage-runoff.png")
# GOF figs (may be None if no obs or too short)
if fig_cal is not None:
    figs.append(fig_cal); names.append("fig3_calibration.png")
if fig_val is not None:
    figs.append(fig_val); names.append("fig4_validation.png")

if len(figs):
    # ZIP of PNGs
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f, nm in zip(figs, names):
            png_buf = io.BytesIO()
            f.savefig(png_buf, format="png", dpi=300, bbox_inches="tight")
            zf.writestr(nm, png_buf.getvalue())
    zip_buf.seek(0)
    st.download_button(
        "⬇️ Download all figures (ZIP)",
        data=zip_buf,
        file_name="ETWM_figures.zip",
        mime="application/zip"
    )


    