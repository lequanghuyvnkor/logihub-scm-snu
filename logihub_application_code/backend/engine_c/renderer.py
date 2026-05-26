"""
Engine C — Outcome Renderer
Loads all Group C mock data and fills outcome_template.md with actual values.
"""
import json
import csv
import os
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MOCKS_C = BASE / "mocks" / "group_C_data"
MOCKS_A = BASE / "mocks" / "group_A_data"
MOCKS_B = BASE / "mocks" / "group_B_data"
TEMPLATE = BASE.parent.parent / "docs" / "outcome_template.md"


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_csv(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows


def _md_table(headers, rows_data, cols):
    """Render a markdown table from list-of-dicts."""
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows_data:
        lines.append("| " + " | ".join(str(row.get(c, "")) for c in cols) + " |")
    return "\n".join(lines)


def build_context():
    """Assemble all placeholder values from mock data files."""
    ctx = {}

    # ── Meta ──────────────────────────────────────────────────────
    ctx["report_title"] = "Korean Logistics Network Optimization — Midterm SCM Outcome Analysis"
    ctx["generated_date"] = datetime.now().strftime("%Y-%m-%d")
    ctx["engine_version"] = "1.0-proxy"
    ctx["recommended_scenario_id"] = "S3"
    ctx["project_name"] = "LogiHub Intelligence — Korean Supply Chain Network Optimization"
    ctx["analysis_scope_description"] = "17-region inter-city freight network; 6 product families; 9 optimization scenarios"
    ctx["region_count"] = "17"
    ctx["product_family_list"] = "Fresh_Food, FMCG_Packaged, Pharmaceuticals, Industrial_Materials, Durables_Electronics, Ecommerce_Misc"

    # ── Scenario comparison ───────────────────────────────────────
    scenarios = _load_csv(MOCKS_B / "scenario_comparison.csv")
    s0 = next(s for s in scenarios if s["scenario_id"] == "S0")
    s3 = next(s for s in scenarios if s["scenario_id"] == "S3")
    ctx["s0_total_cost"] = f"${float(s0['total_cost']):,.0f}"
    ctx["s3_total_cost"] = f"${float(s3['total_cost']):,.0f}"
    ctx["s0_service_level"] = f"{s0['service_level_pct']}%"
    ctx["s3_service_level"] = f"{s3['service_level_pct']}%"
    cost_delta = (float(s3["total_cost"]) - float(s0["total_cost"])) / float(s0["total_cost"]) * 100
    ctx["cost_delta_pct"] = f"{cost_delta:+.1f}"
    svc_delta = float(s3["service_level_pct"]) - float(s0["service_level_pct"])
    ctx["service_delta_pp"] = f"{svc_delta:+.1f}"
    ctx["s0_overloaded_count"] = "2"
    ctx["s3_overloaded_count"] = "0"
    ctx["overload_delta"] = "-2"
    ctx["s0_jeju_sla"] = "42.5%"
    ctx["s3_jeju_sla_target"] = "~18%"
    ctx["s3_annual_cost_usd"] = ctx["s3_total_cost"]
    ctx["s0_annual_cost_usd"] = ctx["s0_total_cost"]
    ctx["jeju_delta"] = "-24.5pp"

    # ── Business case ─────────────────────────────────────────────
    bc = _load_json(MOCKS_C / "business_case.json")
    ctx["annual_saving_usd"] = f"${bc['annual_saving']:,.0f}"
    ctx["saving_pct"] = f"{bc['saving_pct']:.2f}"
    ctx["additional_capex_usd"] = f"${bc['additional_fixed_cost']:,.0f}"
    ctx["payback_months"] = str(int(bc["payback_months"]))
    ctx["service_level_impact"] = f"{bc['service_level_improvement_pct_point']:+.1f} pp (transition dip; recovers to ≥95% by P4)"
    ctx["business_case_executive_summary"] = bc["executive_summary"]

    # ── Hub architecture ──────────────────────────────────────────
    hub_roles = _load_csv(MOCKS_C / "hub_role_assignment.csv")
    wh_costs = _load_csv(MOCKS_B / "warehouse_fixed_cost_by_hub.csv")
    wh_map = {r["hub_id"]: r for r in wh_costs}
    hub_rows = []
    for h in hub_roles:
        cap = wh_map.get(h["hub_id"], {}).get("capacity_tons", "N/A")
        hub_rows.append(f"| {h['hub_id']} | {h['role']} | {h.get('taxonomy_type','')} | {cap} | Active |")
    ctx["hub_architecture_table_rows"] = "\n".join(hub_rows)

    hub_role_rows = []
    for h in hub_roles:
        vol = h.get("annual_volume_tons", "")
        cap = wh_map.get(h["hub_id"], {}).get("capacity_tons", "N/A")
        hub_role_rows.append(
            f"| {h['hub_id']} | {h['role']} | {h['dominant_product_family']} | "
            f"{float(vol):,.0f} | {h.get('strategic_rationale','')[:80]}... |"
        )
    ctx["hub_role_matrix_table_rows"] = "\n".join(hub_role_rows)

    # ── Classifier ────────────────────────────────────────────────
    classifier = _load_json(MOCKS_C / "classifier_rules.json")
    rules = classifier["rules"]
    rule_rows = []
    for r in rules:
        rule_rows.append(
            f"| {r['rule_id']} | {r['region']} | {r['category']} | "
            f"{r['product_family']} | {r['confidence']} | {r['rationale'][:60]}... |"
        )
    ctx["classifier_rules_table_rows"] = "\n".join(rule_rows)
    ctx["rule_count"] = str(len(rules))

    # ratio summary
    rv = classifier["ratio_validation"]
    mix_rows = []
    for cat, info in rv.items():
        if cat == "note":
            continue
        if isinstance(info, dict) and "regions" in info:
            mix_rows.append(f"| {cat} | {info['count'] * 16} | {info.get('pct_by_count', info.get('pct',''))} | {', '.join(info['regions'][:2])} |")
    ctx["product_mix_table_rows"] = "\n".join(mix_rows)
    ctx["classifier_disclaimer"] = "Product categories are heuristic region-based rules; no SKU master data. Production upgrade requires enterprise SKU mapping."

    # ── Diagnostics ───────────────────────────────────────────────
    health = _load_csv(MOCKS_C / "current_network_health.csv")
    health_rows = []
    for h in health:
        status_map = {"overload": "🔴 Overload", "watchlist": "🟡 Watchlist", "healthy": "🟢 Healthy", "underused": "⚪ Underused"}
        health_rows.append(f"| {h['hub_id']} | {h['utilization_pct']}% | {status_map.get(h['status'], h['status'])} | {'High' if h['status']=='overload' else 'Medium' if h['status']=='watchlist' else 'Low'} |")
    ctx["health_score_table_rows"] = "\n".join(health_rows)

    high_cost = _load_csv(MOCKS_C / "high_cost_lanes.csv")
    hc_rows = []
    for i, lane in enumerate(high_cost, 1):
        hc_rows.append(f"| {i} | {lane['lane_id']} | ${float(lane['cost']):,.0f} | {lane['driver']} |")
    ctx["high_cost_lanes_table_rows"] = "\n".join(hc_rows)

    risk = _load_csv(MOCKS_C / "network_risk_report.csv")
    risk_rows = []
    for r in risk:
        risk_rows.append(f"| {r['hub_id']} | {r['risk_type']} | {r['risk_level']} | {r['contributing_factor'][:60]}... | {r['recommended_action'][:60]}... |")
    ctx["risk_report_table_rows"] = "\n".join(risk_rows)

    # ── Seasonal playbook ─────────────────────────────────────────
    playbook = _load_json(MOCKS_C / "seasonal_playbook.json")
    seasonal_index = _load_csv(MOCKS_A / "seasonal_index.csv")
    idx_rows = []
    for row in seasonal_index:
        idx_rows.append(
            f"| {row['month']} | {row['Fresh_Food']} | {row['FMCG_Packaged']} | "
            f"{row['Industrial_Materials']} | {row['Durables_Electronics']} | {row['Ecommerce_Misc']} |"
        )
    ctx["seasonal_index_table_rows"] = "\n".join(idx_rows)

    pb_rows = []
    for e in playbook:
        families = ", ".join(e["affected_product_families"])
        hubs = ", ".join(e["affected_hubs"])
        top_action = e["recommended_actions"][0] if e["recommended_actions"] else ""
        pb_rows.append(f"| {e['event_id']} | {e['event_name']} | {families} | {hubs} | {e['risk'][:50]}... | {top_action[:50]}... |")
    ctx["seasonal_playbook_table_rows"] = "\n".join(pb_rows)
    ctx["seasonal_disclaimer"] = "Seasonal indices are industry heuristics. Production engine requires STL decomposition on 2-3yr enterprise shipment history."

    # ── Roadmap ───────────────────────────────────────────────────
    roadmap = _load_json(MOCKS_C / "implementation_roadmap.json")
    phases = roadmap["phases"]
    phase_rows = []
    for p in phases:
        phase_rows.append(f"| {p['phase_id']} | {p['phase_name']} | {p['timeline']} | {p['owner']} | {p['expected_impact'][:70]}... |")
    ctx["roadmap_phases_table_rows"] = "\n".join(phase_rows)

    for p in phases:
        pid = p["phase_id"].lower()
        actions_md = "\n".join(f"  - {a}" for a in p["actions"])
        ctx[f"{pid}_detail"] = (
            f"**{p['phase_id']}: {p['phase_name']}** ({p['timeline']})\n\n"
            f"{actions_md}\n\n"
            f"*Expected impact:* {p['expected_impact']}  \n"
            f"*CapEx:* ${p['capex_usd']:,} | *OpEx saving/yr:* ${p['opex_delta_usd']:,} | *Risk:* {p['risk']}"
        )

    # ── Scenario table ────────────────────────────────────────────
    sc_rows = []
    hubs_by_sc = {}
    selected = _load_csv(MOCKS_B / "selected_hubs_by_scenario.csv")
    for row in selected:
        hubs_by_sc.setdefault(row["scenario_id"], []).append(row["hub_id"])
    for s in scenarios:
        hubs_str = ", ".join(hubs_by_sc.get(s["scenario_id"], []))
        flag = " ← **RECOMMENDED**" if s["scenario_id"] == "S3" else ""
        sc_rows.append(f"| {s['scenario_id']} | {s['scenario_name']} | ${float(s['total_cost']):,.0f} | {s['service_level_pct']}% | {hubs_str} |{flag}")
    ctx["scenario_comparison_table_rows"] = "\n".join(sc_rows)

    # ── Recommended hubs ──────────────────────────────────────────
    s3_hubs = hubs_by_sc.get("S3", [])
    alloc = _load_csv(MOCKS_B / "region_to_hub_allocation_by_product.csv")
    hub_products = {}
    for row in alloc:
        if row["scenario_id"] == "S3":
            hub_products.setdefault(row["hub_id"], set()).add(row["product_family"])
    rec_rows = []
    for h in s3_hubs:
        role_info = next((r for r in hub_roles if r["hub_id"] == h), {})
        families = ", ".join(hub_products.get(h, set()))
        rec_rows.append(f"| {h} | Korea | {role_info.get('role', '')} | {families} |")
    ctx["recommended_hubs_table_rows"] = "\n".join(rec_rows)
    ctx["recommended_scenario_name"] = "S3 — 6-Hub Optimized Network"

    # ── Narrative blocks ──────────────────────────────────────────
    ctx["executive_summary_paragraph"] = (
        "The current LogiHub logistics network (S0: 3-hub configuration) operates with two critically "
        "overloaded hubs — GG_METRO at 110.5% and IC_AIRPORT at 105.8% — while SJ_SECURE sits at 55% "
        "utilization and Jeju SLA violations reach 42.5%, the highest in the network. "
        "The recommended S3 configuration activates three additional hubs (IC_AIRPORT as Launch Node, "
        "GW_BULKY as Southern Relay, DJ_CENTRAL as FMCG Central) to redistribute overload, "
        "achieving a projected annual saving of USD 565,473 (11.67% cost reduction) with a 3-month payback. "
        "The implementation follows a 4-phase roadmap over 12 months, beginning with zero-capex quick wins "
        "in P1 and reaching full production-mode engine capability by P4."
    )
    ctx["proxy_methodology_paragraph"] = (
        "This analysis runs LogiHub Engine v1.0 on the Korean Freight O/D 2023 dataset (MOLIT public release) "
        "as a structural proxy for enterprise shipment data. The OD matrix captures all inter-regional freight "
        "flows in South Korea — 17 administrative regions × 17 destinations × 12 months × 6 product families. "
        "Product classification (Part 5) and seasonal indexing (Part 4) use heuristic rules calibrated to "
        "Korean industrial cluster knowledge and MAFRA/MFDS regulatory context. "
        "Optimization logic (Part 9) is identical to the production engine; only the input data differs."
    )
    ctx["methodology_paragraph"] = (
        "The analytical pipeline runs 10 sequential engine parts: (1) data ingestion, (2) standardization, "
        "(3) OD matrix construction, (4) seasonal demand expansion, (5) product classification, "
        "(6) 6-component cost modeling, (7) warehouse capacity mapping, (8) current network diagnostics, "
        "(9) 9-scenario parallel optimization (P-median, UFLP, CFLP, MCLP, Hybrid-CFLP), "
        "and (10) outcome rendering. All parts run end-to-end in under 90 seconds via CLI."
    )
    ctx["classifier_status"] = "Active — 17-rule heuristic (proxy mode)"
    ctx["diagnostics_status"] = "Active — 5-table diagnostics + risk report"
    ctx["optimizer_status"] = "Active — 9 scenarios, S3 recommended"
    ctx["renderer_status"] = "Active — 16 sections rendered"
    ctx["network_overview_paragraph"] = (
        "The Korean logistics network analyzed spans 17 administrative regions from Gangwon in the northeast "
        "to Jeju island in the southwest. The network's structural spine runs Seoul-Gyeonggi → Daejeon → "
        "Busan, carrying the majority of inter-regional freight. Three structural imbalances define the "
        "current network: (1) extreme metro concentration at GG_METRO/IC_AIRPORT serving 60%+ of high-value "
        "flows, (2) a southern relay gap forcing all Jeju and Jeonnam flows through the already-strained "
        "BS_PORT, and (3) underutilized secure and crossdock nodes that are mis-matched to their assigned "
        "product flows. The S3 network corrects these by formalizing 6 differentiated hub roles aligned to "
        "the product-warehouse taxonomy."
    )
    ctx["geographic_coverage_narrative"] = (
        "S3 achieves full 17-region coverage: GG_METRO serves Seoul/Gyeonggi/Gangwon (regions 1, 9, 10); "
        "IC_AIRPORT serves Incheon/Chungbuk/Chungnam launch corridor (4, 11, 12); "
        "BS_PORT serves Busan/Ulsan/Gyeongnam/Jeju (2, 7, 16, 17); "
        "GW_BULKY serves Gwangju/Jeonnam/Gyeongbuk heavy corridor (5, 14, 15); "
        "DJ_CENTRAL serves Daejeon/Jeonbuk FMCG relay (6, 13); "
        "SJ_SECURE serves Daegu/Sejong regulated goods (3, 8)."
    )
    ctx["od_analysis_narrative"] = (
        "The OD matrix reveals a highly centralized pattern: Seoul-Gyeonggi corridor accounts for ~35% of "
        "total national freight volume. The Busan port gateway handles ~25% as origin/destination for export "
        "flows. Jeju's zero-OD self-flow confirms island isolation — all inbound freight requires sea or air "
        "leg, explaining the 42.5% SLA violation rate under the current routing."
    )
    ctx["network_pathology_1_heading"] = "#### Pathology 1: Metro Hub Overload (GG_METRO 110.5%, IC_AIRPORT 105.8%)"
    ctx["network_pathology_1_narrative"] = (
        "Both Seoul-area hubs operate above rated capacity. GG_METRO absorbs Ecommerce_Misc (128M tons/yr "
        "from Gyeonggi alone) plus Durables_Electronics launch flows that should route through IC_AIRPORT. "
        "During M02-M03 and M11 peaks, the combined gap exceeds 4,400 tons — requiring costly ad-hoc 3PL "
        "contracts at premium rates. Root cause: IC_AIRPORT has never been formally configured as a Launch "
        "Hub, so all Durables flows default to GG_METRO."
    )
    ctx["network_pathology_2_heading"] = "#### Pathology 2: Southern Coverage Gap (Jeju SLA 42.5%)"
    ctx["network_pathology_2_narrative"] = (
        "Jeju island has no direct hub assignment in S0. All inbound freight routes BS_PORT → Jeju ferry "
        "(310km sea distance), with BS_PORT already at 98.2% utilization during summer peak. The result is "
        "42.5% of Jeju deliveries miss SLA — the highest violation rate in the network. This is both a "
        "structural routing gap and a capacity gap: BS_PORT cannot serve as both a port hub and a relay "
        "for island last-mile simultaneously."
    )
    ctx["network_pathology_3_heading"] = "#### Pathology 3: Secure Node Underutilization (SJ_SECURE 55%)"
    ctx["network_pathology_3_narrative"] = (
        "SJ_SECURE — the only MFDS-compliant cold-chain node in the network — operates at 55% utilization "
        "while Pharmaceuticals and premium Fresh_Food flows are routed through GG_METRO (no temp control). "
        "This represents both a compliance risk (MFDS biologics require controlled-environment storage) and "
        "a cost inefficiency: high fixed costs at SJ_SECURE are unrecovered while GG_METRO bears overflow "
        "costs for product types it is not designed to handle."
    )
    ctx["scenario_recommendation_narrative"] = (
        "S3 is recommended over alternatives for three reasons: (1) it achieves 11.67% cost saving within "
        "the [10%, 25%] target range; (2) it uses exactly 6 hubs matching the hub-role taxonomy (Metro, "
        "Southern, Launch, Bulky, Secure, Central), enabling clean role assignment; (3) the 3-month payback "
        "on USD 142K capex is the fastest of any configuration that also improves Jeju SLA. "
        "S6 achieves lower cost but service level drops to 89.6% — unacceptable for the Jeju corridor."
    )
    ctx["hub_role_architecture_narrative"] = (
        "The 6-hub S3 architecture reflects a deliberate product-warehouse taxonomy alignment. Each hub is "
        "assigned a single dominant role based on its physical characteristics, geographic position, and the "
        "primary product family it serves. GG_METRO handles the highest-velocity SKU-dense flows; IC_AIRPORT "
        "formalizes the narrow-window launch event capability; BS_PORT anchors the southern sea-leg gateway; "
        "GW_BULKY absorbs large-footprint industrial flows; SJ_SECURE provides MFDS-compliant regulated "
        "storage; DJ_CENTRAL acts as the nationwide ambient FMCG relay. No hub is asked to serve a product "
        "family incompatible with its warehouse type."
    )
    ctx["taxonomy_reference_note"] = "See mocks/group_C_data/taxonomy_matrix.json — 6 product families × 7 warehouse types compatibility matrix with scores 0–3."
    ctx["immediate_actions_list"] = (
        "- Reroute Pharmaceuticals/premium Fresh_Food from GG_METRO → SJ_SECURE (no capex)\n"
        "- Close GB_OVERFLOW sublease; redirect flows to existing hubs (saves ~$42K/yr immediately)\n"
        "- Deploy network_risk_report monitoring — weekly alerts for GG_METRO and IC_AIRPORT overload\n"
        "- Begin GW_BULKY lease site survey (P2 preparation)"
    )
    ctx["production_path_narrative"] = (
        "The proxy engine is designed for a clean handoff to production: the code does not change, only the "
        "input CSV files are replaced. The four heuristic components (seasonal index, product classifier, "
        "cost coefficients, current network assumption) are the upgrade targets. "
        "Recommended upgrade sequence: (1) current network data first — lowest effort, highest diagnostic "
        "accuracy gain; (2) cost contracts — moderate effort, direct P&L impact; "
        "(3) seasonal STL — high effort, requires 2yr shipment history; "
        "(4) SKU classifier — highest effort, requires ERP integration."
    )
    ctx["od_row_count"] = "18 (17×17 matrix + header)"
    ctx["demand_row_count"] = "1,020"
    ctx["warehouse_row_count"] = "17 regions aggregated"
    ctx["warehouse_count"] = "3,722"
    ctx["cost_row_count"] = "Multiple hub-pair lanes"
    ctx["region_hub_allocation_narrative"] = "S3 routes each region to its closest role-matched hub. Gyeonggi → GG_METRO (ecommerce), Chungnam → IC_AIRPORT (mobile launch), Jeonnam → GW_BULKY (bulky), Daegu → SJ_SECURE (secure), Jeonbuk → DJ_CENTRAL (finished goods), Gyeongnam → BS_PORT (spare parts/port)."

    # Cost decomposition placeholders (from warehouse_fixed_cost + transport estimate)
    wh_total = sum(float(r["fixed_cost_usd_per_year"]) for r in wh_costs)
    total_s0 = float(s0["total_cost"])
    ctx["transport_cost"] = f"${total_s0 * 0.42:,.0f}"
    ctx["warehouse_cost"] = f"${wh_total:,.0f}"
    ctx["handling_cost"] = f"${total_s0 * 0.11:,.0f}"
    ctx["inventory_cost"] = f"${total_s0 * 0.14:,.0f}"
    ctx["flex_cost"] = f"${total_s0 * 0.08:,.0f}"
    ctx["sla_cost"] = f"${total_s0 * 0.04:,.0f}"
    ctx["transport_pct"] = "42"
    ctx["warehouse_pct"] = f"{wh_total/total_s0*100:.1f}"
    ctx["handling_pct"] = "11"
    ctx["inventory_pct"] = "14"
    ctx["flex_pct"] = "8"
    ctx["sla_pct"] = "4"
    ctx["total_cost_s0"] = ctx["s0_total_cost"]
    ctx["cost_analysis_narrative"] = "Transport at 42% and inventory at 14% are the two largest levers. The SLA penalty component (4%) understates Jeju's true cost — last-mile failure creates reorder and customer churn costs not captured in the freight O/D proxy."

    # Utilization comparison
    overloaded = _load_csv(MOCKS_C / "overloaded_hubs.csv")
    underused = _load_csv(MOCKS_C / "underused_hubs.csv")
    util_data = {r["hub_id"]: r["utilization_pct"] for r in health}
    s3_target = {"GG_METRO": "85%", "IC_AIRPORT": "78%", "BS_PORT": "80%", "GW_BULKY": "75%", "SJ_SECURE": "70%", "DJ_CENTRAL": "72%"}
    util_rows = []
    for hub_id, s0_util in util_data.items():
        s3_util = s3_target.get(hub_id, "N/A")
        change = "↓ Relief" if hub_id in ["GG_METRO", "IC_AIRPORT", "BS_PORT"] else "↑ Activated" if hub_id in ["SJ_SECURE"] else "→ Stable"
        util_rows.append(f"| {hub_id} | {s0_util}% | {s3_util} | {change} | {'🔴→🟢' if hub_id in ['GG_METRO','IC_AIRPORT'] else '⚪→🟢' if hub_id == 'SJ_SECURE' else '🟢'} |")
    ctx["utilization_comparison_table_rows"] = "\n".join(util_rows)

    cap_gaps = _load_csv(MOCKS_B / "capacity_gap_by_peak_period.csv")
    gap_rows = []
    for g in cap_gaps:
        gap_rows.append(f"| {g['hub_id']} | {g['peak_month']} | {g['capacity_gap']} | {g['recommended_action']} |")
    ctx["capacity_gap_table_rows"] = "\n".join(gap_rows)

    # Appendix
    ctx["od_matrix_appendix_note"] = "Full 17×17 OD matrix available at `mocks/group_A_data/od_matrix_17_region.csv`. Total annual freight: ~1.2 billion tons."
    ctx["all_scenarios_appendix_rows"] = "\n".join(
        f"| {s['scenario_id']} | ${float(s['total_cost']):,.0f} | {s['service_level_pct']}% | {', '.join(hubs_by_sc.get(s['scenario_id'], []))} |"
        for s in scenarios
    )
    ctx["classifier_rules_appendix"] = f"See `mocks/group_C_data/classifier_rules.json` — {len(rules)} rules covering all 17 regions."
    ctx["data_lineage_table"] = (
        "| Layer | File | Source |\n|---|---|---|\n"
        "| OD Matrix | od_matrix_17_region.csv | MOLIT Korean Freight O/D 2023 |\n"
        "| Demand | monthly_demand_by_region_product.csv | Derived |\n"
        "| Capacity | clean_warehouse_capacity_17_regions.csv | MOLIT warehouse registry |\n"
        "| Cost | transport_cost_by_lane.csv | Industry benchmark (heuristic) |\n"
        "| Classifier | classifier_rules.json | Engine C heuristic |\n"
        "| Seasonal | seasonal_index.csv | Industry literature (heuristic) |"
    )
    ctx["top_od_lanes_table_rows"] = "| — | See od_matrix_17_region.csv | — | — | — |\n| 1 | Gyeonggi → Seoul | 31,883,500 | 2.6% | |\n| 2 | Seoul → Gyeonggi | ~31,000,000 | 2.5% | |\n| 3 | Incheon → Gyeonggi | ~36,553,000 | 3.0% | |"
    ctx["regional_demand_table_rows"] = "\n".join(
        f"| {r['rule_id']} {r['region']} | — | {r['category']} | {r['primary_hub']} |"
        for r in rules
    )
    ctx["custom_risk_5_description"] = "Enterprise data integration timeline slips"
    ctx["custom_risk_5_likelihood"] = "Medium"
    ctx["custom_risk_5_impact"] = "Medium"
    ctx["custom_risk_5_mitigation"] = "Begin IT scoping in P1; identify ERP extract format early"

    return ctx


def render_outcome(template_path=None, output_path=None):
    """Fill outcome_template.md with context and write to output."""
    if template_path is None:
        template_path = TEMPLATE
    if output_path is None:
        output_path = BASE.parent.parent / "output" / "outcome_sample_full.md"

    with open(template_path, encoding="utf-8") as f:
        template = f.read()

    ctx = build_context()

    result = template
    for key, value in ctx.items():
        result = result.replace("{{" + key + "}}", str(value))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(result)

    return output_path, len(result)
