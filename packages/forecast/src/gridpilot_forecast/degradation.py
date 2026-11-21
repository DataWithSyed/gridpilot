"""Degradation-aware dispatch: SoH fade model, physics wear value and lifecycle NPV.

Paper trading only. The cost-aware LP charges ``costs.degradation_eur_per_mwh`` on
every MWh of grid throughput (charge and discharge). Here that addend becomes a
decision: each value gives a different cycling rate, the fade model turns cycling
into state of health (SoH), and SoH scales usable energy in later years.

Sources (retrieved 2026-11-16):

* Cole, Ramasamy & Turan (2025), *Cost Projections for Utility-Scale Battery Storage:
  2025 Update*, NREL/TP-6A40-93281: 2024 Li-ion battery cabinets **210 $/kWh** of a
  334 $/kWh 4-h system (Fig. 1); mid normalised cost **0.92** in 2026 (Table 2);
  lifetime **15 years** at about **one cycle per day** (Sec. 3, Fig. 8); round-trip 85 %.
* ECB euro reference rate, annual average 2024: **1.0824 USD/EUR** (EXR.A.USD.EUR.SP00.A).

ASSUMED (labelled): end of life at 80 % SoH; the 20 % fade over 15 y × 365 EFC is split
50/50 between cycling and calendar ageing (sensitivity 25 % / 75 %); fade is linear in
EFC and time (no DoD, C-rate or temperature dependence); cabinets follow the system
cost index to 2026; replacement of lost capacity is valued at the cabinet cost.
EFC follows the gridpilot convention: (grid_in + grid_out) / (2 × energy_mwh).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NREL_CABINET_USD_PER_KWH_2024 = 210.0
NREL_MID_INDEX_2026 = 0.92
NREL_LIFETIME_YEARS = 15.0
NREL_CYCLES_PER_DAY = 1.0
ECB_USD_PER_EUR_2024 = 1.0824


def cabinet_cost_eur_per_kwh(index: float = NREL_MID_INDEX_2026, usd_per_eur: float = ECB_USD_PER_EUR_2024) -> float:
    """NREL 2024 cabinet cost scaled to 2026 (mid index), converted to EUR (2024 rate)."""
    return NREL_CABINET_USD_PER_KWH_2024 * float(index) / float(usd_per_eur)


@dataclass(frozen=True)
class FadeModel:
    cycle_fade_per_efc: float
    calendar_fade_per_year: float
    eol_soh: float = 0.80

    @classmethod
    def from_lifetime(cls, life_years: float = NREL_LIFETIME_YEARS, efc_per_year: float = 365.0 * NREL_CYCLES_PER_DAY,
                      eol_soh: float = 0.80, cycle_share: float = 0.5) -> "FadeModel":
        """Calibrate so that ``life_years`` at ``efc_per_year`` reaches ``eol_soh``."""
        if not 0.0 <= cycle_share <= 1.0:
            raise ValueError("cycle_share must be in [0, 1]")
        total = 1.0 - eol_soh
        return cls(cycle_fade_per_efc=total * cycle_share / (life_years * efc_per_year),
                   calendar_fade_per_year=total * (1 - cycle_share) / life_years, eol_soh=eol_soh)

    def soh(self, efc: float, years: float) -> float:
        return float(max(0.0, 1.0 - self.cycle_fade_per_efc * efc - self.calendar_fade_per_year * years))


def physics_wear_addend(fade: FadeModel, cabinet_eur_per_kwh: float) -> float:
    """Per-side LP addend (€/MWh of grid throughput) equal to the replacement value of cycle fade.

    One EFC moves 2·E MWh through the grid and removes ``cycle_fade_per_efc``·E MWh of
    capacity worth ``cabinet_eur_per_kwh``·1000 €/MWh, so the addend is k·capex/2.
    Calendar fade is excluded (it happens whether or not the battery trades).
    """
    return float(fade.cycle_fade_per_efc * cabinet_eur_per_kwh * 1000.0 / 2.0)


def interp_by_soh(soh_grid: np.ndarray, values: np.ndarray, soh: float) -> float:
    """Linear interpolation of a per-year result measured at a few SoH levels."""
    g = np.asarray(soh_grid, float)
    v = np.asarray(values, float)
    o = np.argsort(g)
    return float(np.interp(soh, g[o], v[o]))


def lifecycle(soh_grid, cash_by_soh, efc_by_soh, fade: FadeModel, *, horizon_years: int = 15,
              discount_rate: float = 0.07) -> dict:
    """Year-by-year SoH trajectory and NPV of market cash (no augmentation, no residual value).

    ``cash_by_soh`` / ``efc_by_soh``: one-year paper results re-run at each SoH in ``soh_grid``
    (usable energy scaled by SoH). SoH is held at its start-of-year value within a year.
    Below the lowest grid point values are linearly extrapolated towards SoH 0 → cash 0.
    """
    g = np.append(np.asarray(soh_grid, float), 0.0)
    c = np.append(np.asarray(cash_by_soh, float), 0.0)
    e = np.append(np.asarray(efc_by_soh, float), 0.0)
    soh, efc_cum = 1.0, 0.0
    years, npv, eol_year = [], 0.0, None
    for y in range(1, horizon_years + 1):
        cash_y = interp_by_soh(g, c, soh)
        efc_y = interp_by_soh(g, e, soh)
        npv += cash_y / (1 + discount_rate) ** y
        years.append({"year": y, "soh_start": soh, "cash_eur": cash_y, "efc": efc_y})
        efc_cum += efc_y
        soh = fade.soh(efc_cum, y)
        if eol_year is None and soh < fade.eol_soh:
            eol_year = y
    return {"npv_eur": float(npv), "soh_end": float(soh), "efc_total": float(efc_cum),
            "first_year_below_eol": eol_year, "years": years}


# ---------------------------------------------------------------------------
# Warranty EFC budget (added 2026-11-17, v0.8.0)
# ---------------------------------------------------------------------------

BUDGET_MODES = ("flat", "bank", "shadow")


@dataclass
class EfcBudget:
    """Causal allocator of an annual warranty EFC budget across trading days.

    Paper trading only. The allowance for a day is decided before the day is
    planned, from what has been used so far; nothing looks ahead.

    * ``flat``: every day may use ``annual_efc / days_per_year`` EFC; unused
      allowance is lost.
    * ``bank``: allowance accrues pro rata (``annual_efc / days_per_year`` per
      day, today's share included) and unused EFC carry forward. The day may
      spend the whole bank, up to ``daily_max_efc``.
    * ``shadow``: ``bank`` plus an adaptive extra wear addend that rises as the
      bank empties: ``lambda_max * (1 - bank / bank_ref)`` clipped to
      ``[0, lambda_max]``, with bank measured before today's accrual. Cycles
      are cheap while the bank is full and dear when it is nearly spent.

    EFC uses the gridpilot convention (grid_in + grid_out) / (2 * energy_mwh).
    ``daily_max_efc``, ``lambda_max`` and ``bank_ref_efc`` are ASSUMED.

    Warranty variants (v0.10.0, stylised contract forms, ASSUMED):

    * ``basis="efc"`` (default): units are EFC of the *current* usable energy,
      (grid_in + grid_out) / (2 * energy_now). A faded battery uses a unit faster.
    * ``basis="nameplate_discharge"``: units are discharged energy over the
      *nameplate* energy, grid_out / energy_nameplate (a throughput warranty in
      MWh delivered). It ignores charging losses and does not shrink with SoH.
    * ``reset="none"`` (default): one cumulative bank over the whole life.
    * ``reset="annual"``: the allowance is per warranty year; the bank (and any
      unused allowance) is cleared every ``days_per_year`` recorded days.

    Use :func:`warranty_units` to measure a day and :func:`lp_caps` to turn the
    allowance into the LP constraint. Defaults reproduce v0.8.0/v0.9.0 exactly.
    """

    annual_efc: float = 365.0
    mode: str = "bank"
    days_per_year: float = 365.0
    daily_max_efc: float = 2.0
    lambda_max: float = 10.0
    bank_ref_efc: float = 30.0
    used_efc: float = 0.0
    n_days: int = 0
    basis: str = "efc"
    reset: str = "none"
    year_used_efc: float = 0.0
    year_n_days: int = 0

    def __post_init__(self) -> None:
        if self.mode not in BUDGET_MODES:
            raise ValueError(f"mode must be one of {BUDGET_MODES}")
        if self.basis not in WARRANTY_BASES:
            raise ValueError(f"basis must be one of {WARRANTY_BASES}")
        if self.reset not in WARRANTY_RESETS:
            raise ValueError(f"reset must be one of {WARRANTY_RESETS}")
        if self.annual_efc < 0 or self.daily_max_efc <= 0 or self.bank_ref_efc <= 0:
            raise ValueError("annual_efc >= 0, daily_max_efc > 0 and bank_ref_efc > 0 required")

    @property
    def per_day(self) -> float:
        return self.annual_efc / self.days_per_year

    def bank_before_today(self) -> float:
        if self.reset == "annual":
            return max(0.0, self.per_day * self.year_n_days - self.year_used_efc)
        return max(0.0, self.per_day * self.n_days - self.used_efc)

    def allowance_efc(self) -> float:
        if self.mode == "flat":
            return min(self.per_day, self.daily_max_efc)
        return min(self.daily_max_efc, self.bank_before_today() + self.per_day)

    def extra_wear_eur_per_mwh(self) -> float:
        if self.mode != "shadow":
            return 0.0
        frac = 1.0 - self.bank_before_today() / self.bank_ref_efc
        return float(self.lambda_max * min(1.0, max(0.0, frac)))

    def record(self, efc_used: float) -> None:
        e = max(0.0, float(efc_used))
        self.used_efc += e
        self.n_days += 1
        self.year_used_efc += e
        self.year_n_days += 1
        if self.reset == "annual" and self.year_n_days >= int(round(self.days_per_year)):
            self.start_warranty_year()

    def start_warranty_year(self) -> None:
        """Clear the current warranty year's bank (called at an anniversary).

        With ``reset="annual"`` this happens automatically every ``days_per_year``
        recorded days; call it explicitly when anniversaries fall on known dates.
        It does nothing to the cumulative bank used by ``reset="none"``.
        """
        self.year_used_efc, self.year_n_days = 0.0, 0


WARRANTY_BASES = ("efc", "nameplate_discharge")
WARRANTY_RESETS = ("none", "annual")


def warranty_units(grid_in_mwh: float, grid_out_mwh: float, energy_now_mwh: float,
                   nameplate_mwh: float | None = None, basis: str = "efc") -> float:
    """Warranty units used by one day of trading (see ``EfcBudget`` for the bases)."""
    if basis == "efc":
        return float(grid_in_mwh + grid_out_mwh) / (2.0 * float(energy_now_mwh))
    if basis == "nameplate_discharge":
        return float(grid_out_mwh) / float(nameplate_mwh if nameplate_mwh is not None else energy_now_mwh)
    raise ValueError(f"basis must be one of {WARRANTY_BASES}")


def lp_caps(budget: "EfcBudget | None", energy_now_mwh: float, nameplate_mwh: float | None = None) -> dict:
    """LP keyword arguments for today's allowance: ``max_throughput_mwh`` or ``max_discharge_mwh``."""
    if budget is None:
        return {}
    a = budget.allowance_efc()
    if budget.basis == "efc":
        return {"max_throughput_mwh": a * 2.0 * float(energy_now_mwh)}
    return {"max_discharge_mwh": a * float(nameplate_mwh if nameplate_mwh is not None else energy_now_mwh)}
