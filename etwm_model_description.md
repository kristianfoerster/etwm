# Extended Thonthwaite Waterbalance Model (ETWM) — Model Description

## 1. Big Picture
- **Time step:** monthly  
- **Inputs:** mean air temperature *T* (°C) and precipitation *P* (mm)  
- **States:** soil moisture storage (SMS, mm), snowpack (mm), groundwater storage (GW, mm)  
- **Main outputs:** PET (potential ET), AET (actual ET), quick/surface runoff (RO), baseflow (BF), total runoff (TOT_RO), percolation (Perc), snowmelt (SMRO), plus diagnostics  

---

## 2. Potential Evapotranspiration (PET)
- **Method:** Thornthwaite with (a) month-length and (b) daylength correction.  
- Heat index per calendar year:  

  ```math
  I = Σ ((max(T, 0) / 5) ^ 1.514)
  ```

- Exponent *a* is a polynomial in *I*; monthly PET is scaled by month length (days/30) and by relative daylength at the selected latitude.  
- **PET correction:**  
  ```text
  PET_eff = k_pet * PET_Thornthwaite
  ```
- **Controls:** `lat_pet` (degrees), `k_pet` (multiplier)  

---

## 3. Snow and Melt Module
- **Rain–snow partition:**  
  - If `T >= rainTempThreshold` → all precipitation is rain  
  - If `T <= snowTempThreshold` → all precipitation is snow  
  - Between thresholds → linear mix  
- **Snowpack update:** snowfall accumulates in the snowpack.  
- **Degree-day melt** (if `T > rainTempThreshold`):  

  ```text
  melt = min(snowpack, ddf * (T - rainTempThreshold) * days_in_month)
  ```

- **Liquid inflow to land surface:**  
  ```text
  inflow_liquid = P_rain + melt
  ```

---

## 4. Soil Bucket (Root-Zone) Water Balance
Single store with finite capacity `SMSC`. Called once per month by `soil_water_balance()`.

**Parameters:** `SMSC`, `DRf`, `Rf`, `PercF`

### 4.1 Direct (quick) runoff from incident water
- Fraction `DRf` of liquid inflow bypasses infiltration.  
- ```text
  Runoff_D = DRf * inflow0
  ```  
  Remaining `(1 - DRf)` infiltrates.

### 4.2 Evapotranspiration and soil withdrawal
- When infiltration < PET, plants withdraw from soil storage:  

  ```text
  STW = SMS * (1 - exp((infiltration - PET) / SMSC))
  ```

  (capped by available SMS)  
- **Actual ET (AET):**  
  - Dry case: `AET = infiltration + STW` (capped to PET)  
  - Wet case: `AET = PET`

### 4.3 Storage update and surplus
- After ET, update storage; if `SMS > SMSC`, the excess is surplus.

### 4.4 Percolation (recharge) and routing of surplus
- Background percolation: `Perc_background = PercF * SMS`  
- Surplus split: `Rf * surplus → percolation`, `(1 - Rf) * surplus → quick runoff`  
- Total monthly percolation:  
  ```text
  Perc = Perc_background + Rf * surplus
  ```

### 4.5 Mass-balance check
```text
(SMS_prev - SMS_new) + inflow0 - AET - Perc - Runoff_D ≈ 0
```

---

## 5. Groundwater Reservoir and Baseflow
- **Linear reservoir** fed by percolation.  
- Parameters: `k_base` (1/month), `gw_init` (mm).  
- ```text
  BF = k_base * GW_prev
  GW_new = GW_prev + Perc - BF
  TOT_RO = RO + BF
  ```

---

## 6. What Tables and Plots Show
- **Monthly table:** P, PET, AET, ST, Perc, RO, BF, TOT_RO, SMRO, P_rain, P_snow, GW, etc.  
- **Annual totals:** yearly sums of key variables.  
- **Plots (calibration years only):**
  - Precipitation bars with PET and AET lines  
  - Soil storage, snowmelt, percolation, baseflow, total runoff  

---

## 7. Calibration Logic (10-Year Window)
- If observed runoff is provided, overlap modeled and observed dates.  
- **Calibration period:** last 10 overlapping calendar years.  
- **Validation period:** earlier overlap.  
- If no observations: last 10 modeled years are shown.  
- Goodness of fit via **NSE** (Nash–Sutcliffe Efficiency).  

---

## 8. Parameter Glossary (Sliders)

| Parameter | Unit | Description |
|------------|------|-------------|
| `SMSC` | mm | Soil storage capacity (field capacity) |
| `DRf` | 0–1 | Fraction of liquid inflow routed immediately to quick runoff |
| `Rf` | 0–1 | Fraction of surplus routed to percolation (recharge) |
| `PercF` | 0–1 | Background leakage (Perc = PercF * SMS) |
| `lat_pet` | ° | Latitude for daylength correction in PET |
| `k_pet` | × | PET bias correction factor |
| `rainTempThreshold` / `snowTempThreshold` | °C | Rain–snow split thresholds |
| `ddf` | mm/°C/day | Degree-day melt factor |
| `k_base` | 1/month | Groundwater recession parameter |
| `start_storage` | mm | Initial soil moisture storage |
| `gw_init` | mm | Initial groundwater storage |

---

## 9. How a Month Plays Out

### Wet and Warm Month
1. Most P is rain; snowpack melts if present.  
2. `inflow_liquid = rain + melt`  
3. `Direct runoff = DRf * inflow_liquid`  
4. Infiltration meets PET; surplus if storage > SMSC.  
5. Surplus split → Rf to percolation, (1 - Rf) to quick runoff.  
6. Background percolation adds to recharge.  
7. Groundwater releases baseflow.  
8. `TOT_RO = RO + BF`  

### Dry and Cool Month
1. More snow than rain (accumulation).  
2. PET partly met by soil withdrawal; storage declines.  
3. Little or no surplus → low runoff.  
4. Background percolation may still recharge slightly; GW drains to baseflow.  

---

## 10. Assumptions and Limitations
- Single soil bucket (no layered vadose zone).  
- Groundwater is one linear reservoir (no travel-time distribution).  
- Monthly time step (no sub-monthly dynamics).  
- PET = Thornthwaite * `k_pet` (can be replaced by external PET).  
- Rain–snow split is temperature-based and linear.  

---

# References

### Core Monthly Water-Balance Framework
McCabe, G. J., & Markstrom, S. L. (2007). *A monthly water-balance model driven by a graphical user interface.*  
U.S. Geological Survey Open-File Report 2007–1088.  

Thornthwaite, C. W., & Mather, J. R. (1957). *Instructions and Tables for Computing Potential Evapotranspiration and the Water Balance.*  
Publications in Climatology, Laboratory of Climatology, Centerton, NJ.  

Westenbroek, S. M., Kelson, V. A., Dripps, W. R., Hunt, R. J., & Bradbury, K. R. (2018).  
*SWB Version 2.0—A soil-water-balance code for estimating net infiltration and other water-budget components.*  
U.S. Geological Survey Techniques and Methods, book 6, chap. A59.  

### Potential Evapotranspiration (PET)
Thornthwaite method with daylength correction (`k_pet` scalar). See Thornthwaite & Mather (1957).  

### Snow Partitioning and Temperature‑Index Melt
Hock, R. (2003). *Temperature-index melt modelling in mountain areas.*  
*Journal of Hydrology*, 282(1–4), 104–115.  

### Linear Groundwater (Baseflow) Reservoir
Leavesley, G. H., Lichty, R. W., Troutman, B. M., & Saindon, L. G. (1983).  
*Precipitation-Runoff Modeling System: User's Manual.*  
USGS Water-Resources Investigations Report 83–4238.  

Markstrom, S. L., Regan, R. S., Hay, L. E., Viger, R. J., et al. (2015).  
*PRMS—Precipitation-Runoff Modeling System, version 4.*  
USGS Techniques and Methods, book 6, chap. B7.  

Bergström, S. (1992). *The HBV model—its structure and applications.*  
SMHI Reports RH No. 4, Swedish Meteorological and Hydrological Institute.  

Saelthun, N. R. (1996). *The 'Nordic' HBV model.*  
NHP Report No. 7, Norwegian Water Resources and Energy Administration (NVE).  

U.S. Army Corps of Engineers (USACE). *HEC-HMS Hydrologic Modeling System, Technical Reference Manual.*  

### The AWARE Model
[The Alpine Water balance And Runoff Estimation (AWARE) model](https://github.com/kristianfoerster/aware)  

Förster, K. et al. (2016, 2018). *Snow and ice melt seasonal prediction modelling system for Alpine reservoirs.*  
Proc. Int. Assoc. Hydrol. Sci., 374, 143–150; *Hydrol. Earth Syst. Sci.*, 22, 1157–1173.  

---

## Attribution Note
The Python/Streamlit code in this app is a **custom re-implementation** of a monthly soil-water-balance model with:
- single soil store (bucket) using Thornthwaite PET,  
- temperature-index (degree-day) snowmelt and rain–snow partition,  
- linear groundwater reservoir for baseflow.  

Concepts follow the references above; any mistakes/omissions are our own.  
