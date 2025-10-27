# Extended Thonthwaite Waterbalance Model (ETWM) – Getting Started

For a technical description of the processes included in the model, please refer to [etwm_model_description.md](etwm_model_description.md).

## 1. Setup & Launch

### Requirements
- A web browser (**Chrome** or **Firefox** recommended)  
- Access to either:
  - The **Streamlit Playground**, or  
  - The hosted app via **Streamlit Cloud** (recommended if you deploy via GitHub)  
- The model code file: `etwm.py` *(contains the Python app code)*  
- Example climate data file, e.g. `Example.csv`  
- *(Optional)* Observed runoff CSV for calibration validation  

### Option A – Run in the Streamlit Playground

1. Open [https://streamlit.io/playground?example=blank](https://streamlit.io/playground?example=blank)  
2. In the big black editor, **select all** and delete so it’s empty.  
3. Open `etwm.py` locally, copy **all** its contents.  
4. Paste the code into the Streamlit editor.  
5. Click **“Run”** to launch the app.  

### Option B – Run via GitHub and Streamlit Cloud

Go to [https://waterbalance.streamlit.app/](https://waterbalance.streamlit.app/) 

---

## 2. Try the app with the example dataset

1. In the app UI, use the uploader **“Upload climate CSV (T, P)”**.  
2. Select `example_climate_input.csv`  
3. The app expects a **monthly climate table** with these columns:

   ```text
   Year   Month   Tm   P
   ```

   Common header variants are recognized:  
   `Year/year`, `Month/month`, `T/Tm/temp`, `P/precip/rain`.  
   The file may be comma-, semicolon-, or tab-separated.  
   Decimal commas (e.g., `12,3`) are handled.  

4. After upload, the app computes:
   - Potential evapotranspiration (PET)  
   - Snow/partitioning  
   - Soil water balance  
   - Baseflow  

5. Use the **sliders** on the left to experiment with parameters — figures and tables update automatically.  
6. Download buttons are available for:
   - Model results (`.csv`)  
   - Calibrated parameters (`.csv`)  
   - All figures (`.zip` or `.pdf`)  

---

## 3. Understanding the calibration period

- The app uses the **last 10 overlapping years** between the modeled period and observed runoff series (if provided) as the **calibration window**.  
- The **validation** period is the earlier part of the overlap (hidden by default — toggle it on if needed).  
- Time-series plots at the top show **only calibration years** to focus on tuning.  

---

## 4. Preparation of Input Data

1. Check the example files to ensure correct formatting.  
2. Open the `.csv` file in **Microsoft Excel**.  
3. **Separate date and data**:  
   - Select the first column → **Data → Text to Columns**.  
   - Choose the correct delimiter.  
4. Verify that **Year** and **Month** are separated correctly.  
5. **Insert a new column** to the right of the date column.  
6. Copy the date column into the new empty column.  
7. **Format the date columns**:  
   - Select all dates (`Ctrl + Shift + ↓`) → **Format Cells → Custom**  
   - For *Year*: type `YYYY` (German PCs: `JJJJ`)  
   - For *Month*: type `MM`  
8. **Rename headers** as follows:

   ```csv
   Year,Month,RO,year,month,Tm,P
   ```

9. Save the file — keep the `.csv` format.  

---

## 5. How to Calibrate

1. Set the **latitude** of your basin.  
2. Review **monthly potential evapotranspiration (PET)** rates — adjust if necessary.  
3. **Initial conditions** are not critical; defaults are fine.  
4. Identify **sensitive parameters** that strongly affect model output.  
5. Understand whether parameters influence **peak flow** or **baseflow** more.  
6. During calibration, aim for the **highest NSE (Nash–Sutcliffe Efficiency)**:  
   - Values near 1.0 are rare; > 0.7 is often good.  
7. Once you find a good parameter set, **validate** it with unseen data.  
   - Check performance under varying climate conditions.  
8. **Export** and save your results, graphs, and parameter sets for documentation.  

---
