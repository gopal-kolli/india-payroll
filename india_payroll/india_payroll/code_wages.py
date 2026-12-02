# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""
Wages under section 2(88) of the Code on Social Security, 2020 (in force from 21 Nov 2025).

ESIC (RO Vijayawada circular 62-P/11/12/CoSS/PICI/2026, 18 Sep 2026) and EPFO (wage-ceiling FAQ Q25)
apply the statutory ceilings and contributions to these wages, not to gross pay:

	wages = all remuneration - excluded items, where the excluded items (HRA, employer PF / pension
	contributions, bonus, commission, overtime, conveyance ...) count only up to one half of all
	remuneration; any excess is deemed remuneration and added back to wages.

On a salary slip the excluded items are the company's HRA component, employer PF / NPS contributions
carried as earnings by CTC-style structures, and anything paid through an Additional Salary
(incentives, bonus, arrears). Employer ESI is not remuneration payable to the employee, so it is left
out of both sides; this also keeps the employer ESI leg from depending on itself.

A Salary Component can override that default with "Code Wage Treatment":

	Wages                       counted in wages even when paid through an Additional Salary
	Excluded item               counted toward the one-half limit (HRA, statutory bonus, ...)
	Outside wages               not wages and not counted toward the limit at all: performance-based
	                            incentives, variable and one-time pay. MoLE FAQ No. 3 (30.12.2025) and
	                            the 25.10.2026 compilation (Q2, Q14, Q62): such payments "shall not be
	                            part of the wages"; the additional FAQ of 16.03.2026 counts only
	                            statutory components (employer PF/pension, statutory bonus) toward 50%.

"Outside wages" applies to slips starting on or after OUTSIDE_WAGES_FROM, so wages already levied and
filed for earlier months are reproduced unchanged by the registers.
"""

import datetime

import frappe
from frappe.utils import flt, getdate

EXCLUSION_LIMIT = 0.5

# Employer contributions to a provident or pension fund — excluded item (c) of section 2(88).
EMPLOYER_FUND_EARNINGS = frozenset({"Employer PF", "Employer NPS Contribution"})

# Paid to ESIC by the employer, never to the employee: not remuneration at all.
NOT_REMUNERATION_EARNINGS = frozenset({"Employer ESI"})

# Salary Component "code_wage_treatment" values (see module docstring).
TREATMENT_FIELD = "code_wage_treatment"
TREATMENT_WAGES = "Wages"
TREATMENT_EXCLUDED = "Excluded item"
TREATMENT_OUTSIDE = "Outside wages"

# First slip month on which "Outside wages" is honoured.
OUTSIDE_WAGES_FROM = datetime.date(2026, 12, 1)


def get_wage_treatment(component: str | None) -> str:
	"""The component's Code Wage Treatment, or "" when unset (or the field is not installed)."""
	if not component or not frappe.get_meta("Salary Component").has_field(TREATMENT_FIELD):
		return ""
	return frappe.db.get_value("Salary Component", component, TREATMENT_FIELD, cache=True) or ""


def split_remuneration(
	rows, hra_component: str | None, field: str = "amount", on_date=None, treatment_of=None
) -> tuple[float, float]:
	"""Return (all remuneration, excluded items) for a slip's earning rows.

	``on_date`` is the slip's start date; ``treatment_of`` maps a component to its Code Wage
	Treatment (defaults to the Salary Component field).
	"""
	treatment_of = treatment_of or get_wage_treatment
	outside_applies = bool(on_date) and getdate(on_date) >= OUTSIDE_WAGES_FROM
	total = excluded = 0.0
	for row in rows:
		component = row.get("salary_component")
		if row.get("do_not_include_in_total") or component in NOT_REMUNERATION_EARNINGS:
			continue
		treatment = treatment_of(component)
		if treatment == TREATMENT_OUTSIDE and outside_applies:
			continue
		amount = flt(row.get(field))
		total += amount
		if treatment == TREATMENT_WAGES:
			continue
		if (
			treatment == TREATMENT_EXCLUDED
			or (hra_component and component == hra_component)
			or component in EMPLOYER_FUND_EARNINGS
			or row.get("additional_salary")
		):
			excluded += amount
	return total, excluded


def wages_from_split(total: float, excluded: float) -> float:
	"""Section 2(88): remuneration less exclusions, plus exclusions above one half of remuneration."""
	return flt(total - excluded + max(0.0, excluded - EXCLUSION_LIMIT * total), 2)


def get_hra_component(company: str | None) -> str | None:
	return frappe.db.get_value("Company", company, "hra_component") if company else None


def get_code_wages(doc, *, use_default_amount: bool = False) -> float:
	"""
	Section 2(88) wages on a salary slip.

	``use_default_amount`` reads the full-month (unprorated) amounts for coverage tests; Additional
	Salary rows carry no default amount, so a one-off payment never decides coverage. The plain
	``amount`` gives the wages actually paid this month, which contributions are levied on.
	"""
	field = "default_amount" if use_default_amount else "amount"
	return wages_from_split(
		*split_remuneration(
			doc.earnings, get_hra_component(doc.company), field, on_date=doc.get("start_date")
		)
	)
