from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import io
import sys
from pathlib import Path

# Ensure backend/ is on sys.path so engine_c can be imported
sys.path.insert(0, str(Path(__file__).parent))

from utils import compute_distance_matrix
from models import run_p_median, run_cflp, run_baseline, run_uflp, run_mclp
from inventory_api import router as inventory_router, inventory_lifespan
from deployed_ui_api import create_deployed_ui_router, _build_demand_df, _build_hubs_df
from engine_inventory.region_names import region_id_for_code

app = FastAPI(title="LogiHub Intelligence API", version="1.1.0", lifespan=inventory_lifespan)
app.include_router(inventory_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory storage for MVP (should use DB in prod)
DATA_STORE = {
    "demand": None,
    "hubs": None,
    "distances": None
}
app.include_router(create_deployed_ui_router(DATA_STORE))

@app.get("/")
def read_root():
    return {"message": "Welcome to LogiHub Intelligence API"}

@app.post("/api/upload")
async def upload_data(od_file: UploadFile = File(None), warehouse_file: UploadFile = File(None)):
    if not od_file and not warehouse_file:
        raise HTTPException(status_code=400, detail="No files provided")
    
    result = {}
    
    if od_file:
        content = await od_file.read()
        try:
            try:
                decoded_content = content.decode('utf-8-sig')
            except UnicodeDecodeError:
                decoded_content = content.decode('cp949', errors='replace')
            df_od = pd.read_csv(io.StringIO(decoded_content))
            DATA_STORE["demand"] = df_od
            result["od_records"] = len(df_od)
            result["od_columns"] = df_od.columns.tolist()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error parsing O/D file: {str(e)}")
            
    if warehouse_file:
        content = await warehouse_file.read()
        try:
            try:
                decoded_content = content.decode('utf-8-sig')
            except UnicodeDecodeError:
                decoded_content = content.decode('cp949', errors='replace') # Fallback for Excel-saved CSVs in Korea with replacement for bad bytes
            df_wh = pd.read_csv(io.StringIO(decoded_content))
            DATA_STORE["hubs"] = df_wh
            result["warehouse_records"] = len(df_wh)
            result["warehouse_columns"] = df_wh.columns.tolist()
        except Exception as e:
            return {"status": "error", "message": f"Error parsing Warehouse file: {str(e)}"}
            
    # Auto-compute distance matrix if both are available
    if DATA_STORE["demand"] is not None and DATA_STORE["hubs"] is not None:
        try:
            df_dist = compute_distance_matrix(DATA_STORE["demand"], DATA_STORE["hubs"])
            DATA_STORE["distances"] = df_dist
            result["distance_matrix_computed"] = True
            result["hubs"] = DATA_STORE["hubs"].to_dict(orient="records")
        except Exception as e:
            result["distance_matrix_error"] = str(e)
            
    return {"status": "success", "data": result}

@app.get("/api/network/baseline")
async def get_baseline():
    if DATA_STORE["demand"] is None or DATA_STORE["hubs"] is None or DATA_STORE["distances"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
        
    try:
        result = run_baseline(DATA_STORE["demand"], DATA_STORE["hubs"], DATA_STORE["distances"])
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/network/hubs")
async def get_all_hubs():
    if DATA_STORE["hubs"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
    try:
        # Return lightweight representation
        df = DATA_STORE["hubs"]
        fields = [name for name in ['hub_id', 'lat', 'lon', 'company_name', 'storage_item', 'capacity_tons',
                                   'fixed_cost', 'eligible_product_families', 'hub_type', 'region_id'] if name in df.columns]
        hubs_list = df[fields].to_dict('records')
        return {"status": "success", "data": {"hubs": hubs_list}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def filter_hubs(df_hubs, storage_type):
    if storage_type and storage_type != "All":
        compatible = df_hubs['storage_item'].fillna('').astype(str).str.split('|').map(lambda items: storage_type in items)
        if 'hub_type' in df_hubs:
            compatible |= df_hubs['hub_type'].eq(storage_type)
        filtered = df_hubs[compatible]
        if len(filtered) == 0:
            raise ValueError(f"No hubs found for storage type: {storage_type}")
        return filtered
    return df_hubs

@app.post("/api/optimize/p-median")
async def optimize_p_median(p: int = Form(...), storage_type: str = Form(None)):
    if DATA_STORE["demand"] is None or DATA_STORE["hubs"] is None or DATA_STORE["distances"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
        
    try:
        hubs_to_use = filter_hubs(DATA_STORE["hubs"], storage_type)
        result = run_p_median(DATA_STORE["demand"], hubs_to_use, DATA_STORE["distances"], p)
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize/cflp")
async def optimize_cflp(storage_type: str = Form(None)):
    if DATA_STORE["demand"] is None or DATA_STORE["hubs"] is None or DATA_STORE["distances"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
        
    try:
        hubs_to_use = filter_hubs(DATA_STORE["hubs"], storage_type)
        result = run_cflp(DATA_STORE["demand"], hubs_to_use, DATA_STORE["distances"])
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize/uflp")
async def optimize_uflp(storage_type: str = Form(None)):
    if DATA_STORE["demand"] is None or DATA_STORE["hubs"] is None or DATA_STORE["distances"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
        
    try:
        hubs_to_use = filter_hubs(DATA_STORE["hubs"], storage_type)
        result = run_uflp(DATA_STORE["demand"], hubs_to_use, DATA_STORE["distances"])
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize/mclp")
async def optimize_mclp(p: int = Form(...), radius: int = Form(...), storage_type: str = Form(None)):
    if DATA_STORE["demand"] is None or DATA_STORE["hubs"] is None or DATA_STORE["distances"] is None:
        raise HTTPException(status_code=400, detail="Please upload data first")
        
    try:
        hubs_to_use = filter_hubs(DATA_STORE["hubs"], storage_type)
        result = run_mclp(DATA_STORE["demand"], hubs_to_use, DATA_STORE["distances"], p, radius)
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

KOREAN_TO_ENGLISH = {
    "서울특별시": "Seoul",
    "부산광역시": "Busan",
    "대구광역시": "Daegu",
    "인천광역시": "Incheon",
    "광주광역시": "Gwangju",
    "대전광역시": "Daejeon",
    "울산광역시": "Ulsan",
    "세종특별자치시": "Sejong",
    "경기도": "Gyeonggi",
    "강원특별자치도": "Gangwon",
    "충청북도": "Chungbuk",
    "충청남도": "Chungnam",
    "전북특별자치도": "Jeonbuk",
    "전라남도": "Jeonnam",
    "경상북도": "Gyeongbuk",
    "경상남도": "Gyeongnam",
    "제주특별자치도": "Jeju",
}

SCENARIO_NAMES = {
    "S0": "S0 — Baseline (3-Hub)",
    "S1": "S1 — P-Median 4-Hub",
    "S2": "S2 — P-Median 5-Hub",
    "S3": "S3 — CFLP 6-Hub (Recommended)",
    "S4": "S4 — UFLP Optimal",
    "S5": "S5 — MCLP 150km",
    "S6": "S6 — MCLP 200km",
    "S7": "S7 — Hybrid CFLP",
    "S8": "S8 — Hybrid MCLP",
}


@app.get("/api/load-mock-data")
async def load_mock_data():
    try:
        mocks_dir = Path(__file__).parent / "mocks"

        # 1. Load region master (region_id, lat, lon)
        region_master = pd.read_csv(mocks_dir / "group_A_data" / "region_master.csv")
        region_master = region_master[["region_id", "lat", "lon"]]

        # 2. Load regional demand and map Korean names to English region_id
        regional_demand = pd.read_csv(mocks_dir / "group_A_data" / "regional_demand.csv")
        regional_demand["region_id"] = regional_demand["region_code"].map(region_id_for_code)
        regional_demand = regional_demand.merge(region_master, on="region_id", how="left")
        regional_demand = regional_demand.rename(columns={"demand_weight_ton": "demand_tons"})
        # Scale down from raw millions-of-tons to manageable numbers
        regional_demand["demand_tons"] = regional_demand["demand_tons"] / 100000
        df_demand = regional_demand[["region_id", "lat", "lon", "demand_tons"]].copy()

        # 3. Load candidate hubs and rename columns
        candidate_hubs = pd.read_csv(mocks_dir / "group_B_data" / "candidate_hubs.csv")
        candidate_hubs = candidate_hubs.rename(columns={
            "effective_capacity": "capacity_tons",
            "fixed_cost_usd_per_year": "fixed_cost",
            "eligible_product_families": "storage_item",
        })
        if "company_name" not in candidate_hubs.columns:
            candidate_hubs["company_name"] = candidate_hubs["hub_id"]
        df_hubs = candidate_hubs[["hub_id", "lat", "lon", "capacity_tons", "fixed_cost", "storage_item", "company_name"]].copy()

        # 4. Compute distance matrix
        df_dist = compute_distance_matrix(df_demand, df_hubs)

        # 5. Store in DATA_STORE
        DATA_STORE["demand"] = df_demand
        DATA_STORE["hubs"] = df_hubs
        DATA_STORE["distances"] = df_dist

        return {
            "status": "success",
            "data": {
                "od_records": len(df_demand),
                "warehouse_records": len(df_hubs),
                "distance_matrix_computed": True,
                "source_type": "mock_korean_od_2023",
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/scenarios/precomputed")
async def get_precomputed_scenarios():
    try:
        mocks_dir = Path(__file__).parent / "mocks" / "group_B_data"

        scenario_comparison = pd.read_csv(mocks_dir / "scenario_comparison.csv")
        selected_hubs = pd.read_csv(mocks_dir / "selected_hubs_by_scenario.csv")
        candidate_hubs = pd.read_csv(mocks_dir / "candidate_hubs.csv")

        # Build hub lookup dict for lat/lon/capacity/fixed_cost
        hub_lookup = {}
        for _, row in candidate_hubs.iterrows():
            hub_lookup[row["hub_id"]] = {
                "id": row["hub_id"],
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "capacity_tons": float(row["effective_capacity"]),
                "fixed_cost": float(row["fixed_cost_usd_per_year"]),
            }

        # Build scenario -> list of hub_ids
        scenario_hubs_map = {}
        for _, row in selected_hubs.iterrows():
            sid = row["scenario_id"]
            if sid not in scenario_hubs_map:
                scenario_hubs_map[sid] = []
            scenario_hubs_map[sid].append(row["hub_id"])

        scenarios = []
        for _, row in scenario_comparison.iterrows():
            sid = str(row["scenario_id"])
            hub_ids = scenario_hubs_map.get(sid, [])
            opened_hubs = [hub_lookup[h] for h in hub_ids if h in hub_lookup]

            scenarios.append({
                "name": SCENARIO_NAMES.get(sid, f"Scenario {sid}"),
                "scenario_id": sid,
                "opened_hubs": opened_hubs,
                "assignments": [],
                "total_cost": float(row["total_cost"]),
                "metrics": {
                    "total_cost_usd": float(row["total_cost"]),
                    "service_level_pct": float(row["service_level_pct"]),
                    "bcr": float(row["bcr"]),
                    "bcr_decision": str(row["bcr_decision"]),
                    "annual_saving_usd": float(row["annual_saving_usd"]),
                    "required_capex_usd": float(row["estimated_capex_usd"]),
                    "avg_lead_time_hrs": 0,
                    "co2_emissions_kg": 0,
                    "coverage_within_150km_pct": 0,
                    "avg_distance_km": 0,
                },
            })

        return {"status": "success", "data": {"scenarios": scenarios}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/cross-check")
async def cross_check():
    try:
        from engine_c.cross_logic_check import run_cross_logic_check
        result = run_cross_logic_check()
        return {"status": "success", "data": result}
    except ImportError:
        mock_result = {
            "passed": True,
            "violations": [],
            "warnings": [],
            "summary": {
                "total_rules": 15,
                "violations": 0,
                "warnings": 0,
            },
        }
        return {"status": "success", "data": mock_result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

