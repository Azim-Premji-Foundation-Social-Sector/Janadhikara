# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe

from janadhikara.naming import autoname_with_code
from janadhikara.urban_mis.record import UrbanRecord, set_point


class UrbanSettlement(UrbanRecord):
	def autoname(self):
		autoname_with_code(self, "URB-SET-", "settlement_code")

	def validate(self):
		super().validate()
		set_point(self)
		if len(self.street_photos or []) > 3:
			frappe.throw(frappe._("Add up to three street view photos."))


def refresh_counts(settlement):
	"""The streets of a settlement and the households listed in it, kept up to date by the app."""
	if not settlement or not frappe.db.exists("Urban Settlement", settlement):
		return
	frappe.db.set_value(
		"Urban Settlement",
		settlement,
		{
			"streets_count": frappe.db.count("Urban Street", {"settlement": settlement}),
			"households_listed": frappe.db.count("Urban Household", {"settlement": settlement}),
		},
		update_modified=False,
	)
