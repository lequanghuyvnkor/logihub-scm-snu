# LogiHub — Business Case Summary
## S0 (As-Is 3-Hub) → S3 (Optimized 6-Hub Network)

> **Proxy disclaimer:** Figures derived from Korean Freight O/D 2023 (public dataset). Numbers are demonstration-grade; enterprise pilot required before capex commit.

---

## Executive Summary

Switching from the current 3-hub configuration (S0: GG_METRO, SJ_SECURE, BS_PORT) to the optimized 6-hub design (S3: + IC_AIRPORT, GW_BULKY, DJ_CENTRAL) saves approximately **USD 565,473 per year** — an **11.67% cost reduction** — with a payback period of **3 months** on USD 142,000 total capex. The primary gains come from redistributing overloaded hubs (GG_METRO at 110%, IC_AIRPORT at 106%) and activating underutilized nodes (SJ_SECURE at 55%) for their optimal product-family match. The trade-off is a modest service-level dip of 6.5 percentage points during the 4-month transition period; full service-level recovery to ≥95% is projected at the end of Phase 4.

---

## Financial Summary

| Metric | Value |
|--------|-------|
| Baseline Annual Cost (S0) | USD 4,845,261 |
| Recommended Scenario Cost (S3) | USD 4,634,805 |
| **Annual Direct Cost Saving** | **USD 210,456** |
| SLA Penalty Reduction (est.) | USD 355,017 |
| **Total Annual Saving** | **USD 565,473** |
| **Saving Rate** | **11.67%** |
| Total CapEx (4 phases) | USD 142,000 |
| **Payback Period** | **3 months** |
| Net First-Year Saving | USD 423,473 |
| **Benefit-Cost Ratio (BCR)** | **3.98** (> 2.5 → Implement ✅) |

### Cost Saving Decomposition

| Driver | Annual Saving (USD) | % of Total |
|--------|--------------------:|------------|
| Transport reoptimization (S0→S3) | 210,456 | 37.2% |
| SLA penalty reduction (Jeju: 42%→18%) | 178,000 | 31.5% |
| SJ_SECURE utilization uplift (55%→70%) | 87,017 | 15.4% |
| GB_OVERFLOW idle cost elimination | 42,000 | 7.4% |
| Flex/overflow cost reduction | 48,000 | 8.5% |
| **Total** | **565,473** | **100%** |

---

## Service Level Analysis

| Dimension | S0 | S3 (Target) | Notes |
|-----------|-----|-------------|-------|
| Overall Service Level | 91.52% | 85.02% → 95%+ | Dips during transition; recovers P4 |
| Jeju SLA Violation | 42.5% | 18% | GW_BULKY southern relay activated |
| GG_METRO Peak Utilization | 110.5% | 85% | Overflow redistributed to IC/DJ/GW |
| IC_AIRPORT Peak Utilization | 105.8% | 78% | Launch flows formalized, pre-positioned |

**Note on service level dip:** S3 optimization prioritizes cost over speed in the initial configuration. P3-P4 actions (launch node formalization, SLA monitoring automation) recover service level to target ≥95%.

---

## Investment Breakdown by Phase

| Phase | Timeline | CapEx (USD) | OpEx Saving/yr (USD) | Focus |
|-------|----------|------------:|---------------------:|-------|
| P1 | Month 1-2 | 0 | 42,000 | Reroute + idle cost elimination |
| P2 | Month 3-4 | 85,000 | 120,000 | Activate GW_BULKY southern relay |
| P3 | Month 5-6 | 57,000 | 95,000 | IC_AIRPORT launch node + SJ_SECURE upgrade |
| P4 | Month 7-12 | 0 | 308,473 | Full S3 live + engine production upgrade |
| **Total** | **12 months** | **142,000** | **565,473** | |

---

## Risk Summary

| Risk | Level | Mitigation |
|------|-------|-----------|
| Proxy data diverges from enterprise reality | Medium | Pilot with 1 quarter enterprise shipment data before P2 capex |
| GW_BULKY lease cost above estimate | Low-Medium | Pre-screen 3 alternative sites in Gwangnam-Jeonnam corridor |
| Jeju last-mile carrier shortage | Medium | Dual-source carrier; SLA guarantee with volume commitment |
| IC_AIRPORT expansion approval | Low-Medium | Begin IIAC application in P1 to avoid P3 delay |

---

*Prepared by LogiHub Engine C — Group C Diagnosis & Outcome*
*Data source: Korean Freight O/D 2023 (proxy). All figures demonstration-grade.*
